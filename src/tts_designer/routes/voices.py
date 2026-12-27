"""Voice catalog, profile CRUD, cloning, clipping, and import/export HTTP routes."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse

from tts_designer.audio import (
    AudioProcessingError,
    convert_to_reference_wav,
    trim_audio_to_reference_wav,
)
from tts_designer.routes import AppContext
from tts_designer.schemas import (
    AvatarUploadResponse,
    RefAudioUploadResponse,
    VoiceClipRequest,
    VoiceDeprecateRequest,
    VoiceDetail,
    VoiceDuplicateRequest,
    VoiceFavoriteRequest,
    VoiceFromGenerationRequest,
    VoiceInfo,
    VoicePatchRequest,
    VoicePublishRequest,
    VoicesResponse,
    VoiceUpsertRequest,
)
from tts_designer.voices import (
    AVATAR_MEDIA_TYPES,
    PAUSE_PRESET_VALUES,
    SAMPLING_PRESET_VALUES,
    VoiceConfigurationError,
    VoiceGender,
    VoiceMode,
    VoiceNotFoundError,
    VoiceProfile,
    validate_voice_name,
)


def register_voice_routes(application: FastAPI, ctx: AppContext) -> None:
    """Register public /v1/voices, /voices/{name}/*, and /admin/voices/* routes."""
    cfg = ctx.cfg
    reg = ctx.reg
    hist_store = ctx.hist_store
    mgr = ctx.mgr
    eng = ctx.eng
    job_store = ctx.job_store

    def _clean_tags(raw_tags: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in raw_tags:
            t = item.strip().lstrip("#")
            if t and t not in seen:
                seen.add(t)
                cleaned.append(t)
        return cleaned

    def _ensure_not_published(voice_name: str) -> None:
        try:
            existing = reg.get_profile(voice_name)
        except VoiceNotFoundError:
            return
        if existing.published:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Published profiles cannot be edited or deleted. Unpublish the profile first.",
            )

    def _build_voice_profile(
        payload: VoiceUpsertRequest,
        ref_audio_override: str | None = None,
        avatar_override: str | None = None,
        favorite_override: bool | None = None,
        published_override: bool | None = None,
        deprecated_override: bool | None = None,
    ) -> VoiceProfile:
        if payload.mode == "custom_voice" and not (payload.speaker and payload.speaker.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CustomVoice profile requires a non-empty 'speaker'.",
            )
        if payload.mode == "voice_design" and not (payload.instruct and payload.instruct.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="VoiceDesign profile requires a non-empty 'instruct'.",
            )
        raw_ref = ref_audio_override if ref_audio_override is not None else payload.ref_audio
        raw_avatar = avatar_override if avatar_override is not None else payload.avatar
        fav_val = (
            favorite_override
            if favorite_override is not None
            else (payload.favorite if payload.favorite is not None else False)
        )
        pub_val = (
            published_override
            if published_override is not None
            else (payload.published if payload.published is not None else False)
        )
        dep_val = (
            deprecated_override
            if deprecated_override is not None
            else (payload.deprecated if payload.deprecated is not None else False)
        )
        return VoiceProfile(
            name=payload.name,
            display_name=payload.display_name.strip(),
            mode=payload.mode,
            gender=payload.gender,
            language=payload.language,
            speaker=payload.speaker.strip() if payload.speaker else None,
            instruct=payload.instruct.strip() if payload.instruct and payload.instruct.strip() else None,
            ref_audio=raw_ref.strip() if raw_ref and raw_ref.strip() else None,
            ref_text=payload.ref_text.strip() if payload.ref_text and payload.ref_text.strip() else None,
            avatar=raw_avatar.strip() if raw_avatar and raw_avatar.strip() else None,
            model=payload.model.strip() if payload.model and payload.model.strip() else None,
            sampling_preset=payload.sampling_preset,
            pause_preset=payload.pause_preset,
            target_lufs=payload.target_lufs,
            description=payload.description.strip(),
            tags=_clean_tags(payload.tags),
            favorite=bool(fav_val),
            published=bool(pub_val),
            deprecated=bool(dep_val),
        )

    async def _create_clone_from_audio_bytes(
        *,
        name: str,
        raw_bytes: bytes,
        filename: str,
        display_name: str = "",
        gender: VoiceGender | None = None,
        language: str = "Korean",
        ref_text: str | None = None,
        description: str = "",
        tags: list[str] | None = None,
        sampling_preset=None,
        pause_preset=None,
        target_lufs: float | None = None,
        start_sec: float | None = None,
        end_sec: float | None = None,
        auto_transcribe: bool = False,
        overwrite: bool = False,
    ) -> VoiceProfile:
        cleaned_name = validate_voice_name(name)
        has_start = start_sec is not None
        has_end = end_sec is not None
        if has_start != has_end:
            raise VoiceConfigurationError(
                "Both start_sec and end_sec are required when trimming."
            )
        try:
            existing = reg.get_profile(cleaned_name)
        except VoiceNotFoundError:
            existing = None

        if existing is not None:
            if not overwrite:
                raise VoiceConfigurationError(
                    f"Voice '{cleaned_name}' already exists. Choose a different name or pass overwrite=true."
                )
            if existing.published:
                raise VoiceConfigurationError(
                    f"Voice '{cleaned_name}' is published and cannot be overwritten."
                )

        if has_start and has_end:
            wav_bytes, _dur = await mgr.run_in_worker(
                trim_audio_to_reference_wav,
                raw_bytes,
                filename,
                float(start_sec),
                float(end_sec),
            )
        else:
            wav_bytes, _dur = await mgr.run_in_worker(
                convert_to_reference_wav,
                raw_bytes,
                filename,
            )

        final_ref_text = ref_text.strip() if ref_text and ref_text.strip() else None
        if auto_transcribe and not final_ref_text:
            final_ref_text = await eng.transcribe_wav_bytes(wav_bytes, language=language)
        if not final_ref_text:
            raise VoiceConfigurationError(
                "Clone profile requires non-empty 'ref_text' (or enable auto_transcribe)."
            )

        rel_path = reg.save_reference_audio(cleaned_name, wav_bytes)
        profile = VoiceProfile(
            name=cleaned_name,
            display_name=display_name.strip() or cleaned_name,
            mode="clone",
            gender=gender,
            language=language.strip() or cfg.default_language,
            ref_audio=rel_path,
            ref_text=final_ref_text,
            description=description.strip(),
            tags=_clean_tags(tags or []),
            sampling_preset=sampling_preset,
            pause_preset=pause_preset,
            target_lufs=target_lufs,
            favorite=existing.favorite if existing is not None else False,
            published=False,
            deprecated=False,
        )
        return reg.upsert_profile(profile)

    def _apply_voice_patch(name: str, payload: VoicePatchRequest) -> VoiceProfile:
        current = reg.get_profile(name)
        fields = payload.model_fields_set
        updates: dict[str, object] = {}

        next_published = (
            bool(payload.published)
            if "published" in fields and payload.published is not None
            else current.published
        )
        next_deprecated = (
            bool(payload.deprecated)
            if "deprecated" in fields and payload.deprecated is not None
            else current.deprecated
        )

        non_flag_fields = fields - {"favorite", "published", "deprecated"}
        if next_published and non_flag_fields:
            raise VoiceConfigurationError(
                f"Voice '{current.name}' is published. Unpublish it before editing metadata or presets."
            )
        if next_published and next_deprecated:
            raise VoiceConfigurationError(
                f"Voice '{current.name}' cannot be both published and deprecated."
            )

        if "display_name" in fields and payload.display_name is not None:
            updates["display_name"] = payload.display_name.strip()
        if "description" in fields and payload.description is not None:
            updates["description"] = payload.description.strip()
        if "gender" in fields:
            updates["gender"] = payload.gender
        if "language" in fields and payload.language is not None and payload.language.strip():
            updates["language"] = payload.language.strip()
        if "tags" in fields and payload.tags is not None:
            updates["tags"] = _clean_tags(payload.tags)
        if "favorite" in fields and payload.favorite is not None:
            updates["favorite"] = bool(payload.favorite)
        if "sampling_preset" in fields:
            updates["sampling_preset"] = payload.sampling_preset
        if "pause_preset" in fields:
            updates["pause_preset"] = payload.pause_preset
        if "target_lufs" in fields:
            updates["target_lufs"] = payload.target_lufs
        updates["published"] = next_published
        updates["deprecated"] = next_deprecated

        candidate = current.model_copy(update=updates)
        if next_published:
            ready, err = reg.is_ready(candidate)
            if not ready:
                raise VoiceConfigurationError(
                    f"Cannot publish '{current.name}' until it is ready: {err}"
                )
        return reg.upsert_profile(candidate)

    async def _clip_voice_profile(name: str, payload: VoiceClipRequest) -> VoiceProfile:
        src_profile = reg.get_profile(name)
        if src_profile.mode != "clone":
            raise VoiceConfigurationError(
                "Audio clipping is only supported for 'clone' voices."
            )
        if not src_profile.ref_audio:
            raise VoiceNotFoundError(f"Source voice '{name}' has no reference audio.")
        src_path = reg.resolve_ref_audio_path(src_profile.ref_audio, src_profile.name)
        if not src_path.is_file():
            raise VoiceNotFoundError("Source reference audio file not found.")

        src_raw = await asyncio.to_thread(src_path.read_bytes)
        wav_bytes, _dur = await mgr.run_in_worker(
            trim_audio_to_reference_wav,
            src_raw,
            "ref.wav",
            payload.start_sec,
            payload.end_sec,
        )

        target_raw = payload.new_name.strip() if payload.new_name and payload.new_name.strip() else src_profile.name
        cleaned_target = validate_voice_name(target_raw)
        is_in_place = cleaned_target.lower() == src_profile.name.lower()

        if is_in_place:
            if src_profile.published:
                raise VoiceConfigurationError(
                    f"Voice '{src_profile.name}' is published. Unpublish it before clipping in-place."
                )
            existing: VoiceProfile | None = src_profile
        else:
            try:
                existing = reg.get_profile(cleaned_target)
            except VoiceNotFoundError:
                existing = None
            if existing is not None:
                if not payload.overwrite:
                    raise VoiceConfigurationError(
                        f"Voice '{cleaned_target}' already exists. Choose a different name or pass overwrite=true."
                    )
                if existing.published:
                    raise VoiceConfigurationError(
                        f"Voice '{cleaned_target}' is published and cannot be overwritten."
                    )

        fields = payload.model_fields_set
        final_ref_text: str | None
        if payload.ref_text is not None and payload.ref_text.strip():
            final_ref_text = payload.ref_text.strip()
        elif payload.auto_transcribe:
            final_ref_text = await eng.transcribe_wav_bytes(
                wav_bytes, language=src_profile.language
            )
        elif is_in_place:
            final_ref_text = src_profile.ref_text
        else:
            final_ref_text = src_profile.ref_text

        rel_path = reg.save_reference_audio(cleaned_target, wav_bytes)
        base = existing if existing is not None else src_profile
        updated = base.model_copy(
            update={
                "name": cleaned_target,
                "mode": "clone",
                "ref_audio": rel_path,
                "ref_text": final_ref_text,
                "display_name": (
                    payload.display_name.strip()
                    if "display_name" in fields and payload.display_name is not None
                    else (
                        src_profile.display_name
                        if is_in_place
                        else f"{src_profile.display_name} (Clip)" if src_profile.display_name else cleaned_target
                    )
                ),
                "description": (
                    payload.description.strip()
                    if "description" in fields and payload.description is not None
                    else base.description
                ),
                "tags": (
                    _clean_tags(payload.tags)
                    if "tags" in fields and payload.tags is not None
                    else list(base.tags)
                ),
                "sampling_preset": (
                    payload.sampling_preset
                    if "sampling_preset" in fields
                    else base.sampling_preset
                ),
                "pause_preset": (
                    payload.pause_preset
                    if "pause_preset" in fields
                    else base.pause_preset
                ),
                "target_lufs": (
                    payload.target_lufs
                    if "target_lufs" in fields
                    else base.target_lufs
                ),
                "published": False,
                "deprecated": False,
            }
        )
        return reg.upsert_profile(updated)

    async def _duplicate_voice_profile(
        name: str,
        payload: VoiceDuplicateRequest | None = None,
    ) -> VoiceProfile:
        try:
            src_profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

        requested_new_name = (
            payload.new_name.strip()
            if payload and payload.new_name and payload.new_name.strip()
            else None
        )
        if requested_new_name is not None:
            try:
                if reg.voice_exists(requested_new_name):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Voice '{requested_new_name}' already exists.",
                    )
            except VoiceConfigurationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                ) from exc

        trimmed_wav_bytes: bytes | None = None
        resolved_ref_text: str | None = None
        update_ref_text = False
        instruct_override: str | None = None
        update_instruct = False

        if payload is not None:
            has_start = payload.start_sec is not None
            has_end = payload.end_sec is not None
            if has_start != has_end:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Both start_sec and end_sec are required when trimming.",
                )

            if has_start and has_end:
                if src_profile.mode != "clone":
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Audio trimming is only supported for 'clone' voices.",
                    )
                if not src_profile.ref_audio:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Source voice '{name}' has no reference audio.",
                    )
                src_path = reg.resolve_ref_audio_path(src_profile.ref_audio, src_profile.name)
                if not src_path.is_file():
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Source reference audio file not found.",
                    )
                try:
                    src_raw = await asyncio.to_thread(src_path.read_bytes)
                    trimmed_wav_bytes, _dur = await mgr.run_in_worker(
                        trim_audio_to_reference_wav,
                        src_raw,
                        "ref.wav",
                        payload.start_sec,
                        payload.end_sec,
                    )
                except AudioProcessingError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                    ) from exc

                if payload.ref_text is not None and payload.ref_text.strip():
                    resolved_ref_text = payload.ref_text.strip()
                    update_ref_text = True
                elif payload.auto_transcribe:
                    resolved_ref_text = await eng.transcribe_wav_bytes(
                        trimmed_wav_bytes, language=src_profile.language
                    )
                    update_ref_text = True
                elif payload.ref_text is not None:
                    resolved_ref_text = None
                    update_ref_text = True
            elif payload.ref_text is not None:
                resolved_ref_text = payload.ref_text
                update_ref_text = True

            if payload.instruct is not None and src_profile.mode == "custom_voice":
                instruct_override = payload.instruct
                update_instruct = True

        try:
            return reg.duplicate_profile(
                name,
                new_name=requested_new_name,
                ref_audio_bytes=trimmed_wav_bytes,
                ref_text_override=resolved_ref_text,
                update_ref_text=update_ref_text,
                instruct_override=instruct_override,
                update_instruct=update_instruct,
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @application.get(
        "/v1/voices",
        response_model=VoicesResponse,
        tags=["TTS API"],
        summary="List, filter, sort, and paginate voice profiles",
    )
    async def list_voices(
        request: Request,
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        sort: Literal["newest", "oldest", "name_asc", "name_desc"] = Query(default="newest"),
        q: str | None = Query(default=None),
        gender: VoiceGender | None = Query(default=None),
        language: str | None = Query(default=None),
        mode: VoiceMode | None = Query(default=None),
        tag: list[str] | None = Query(default=None),
        favorite: bool | None = Query(default=None),
        published: bool | None = Query(default=None),
        deprecated: Literal["false", "true", "all"] = Query(default="false"),
        ready: bool | None = Query(default=None),
        all: bool = Query(default=False),
        force_reload: bool = Query(default=False),
    ) -> VoicesResponse:
        if force_reload:
            reg.reload()
        root_path = ctx.request_root_path(request)
        dep_filter: bool | None = (
            False if deprecated == "false" else (True if deprecated == "true" else None)
        )
        matched_profiles, total = reg.query_profiles(
            limit=limit,
            offset=offset,
            sort=sort,
            q=q,
            gender=gender,
            language=language,
            mode=mode,
            tags=tag,
            favorite=favorite,
            published=published,
            deprecated=dep_filter,
            ready=ready,
            fetch_all=all,
        )
        voices = [ctx.to_voice_info(profile, root_path=root_path) for profile in matched_profiles]
        res_limit = total if all else limit
        res_offset = 0 if all else offset
        has_more = False if all else (offset + len(voices)) < total

        return VoicesResponse(
            total=total,
            limit=res_limit,
            offset=res_offset,
            has_more=has_more,
            voices=voices,
        )

    @application.get(
        "/v1/voices/{name}",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Get a single voice profile by ID",
    )
    async def get_voice_catalog_item(name: str, request: Request) -> VoiceInfo:
        try:
            profile = reg.resolve(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return ctx.to_voice_info(profile, root_path=ctx.request_root_path(request))

    @application.get(
        "/admin/voices/{name}",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_get_voice(name: str, request: Request) -> VoiceDetail:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return ctx.to_voice_detail(profile, root_path=ctx.request_root_path(request))

    @application.post(
        "/admin/voices",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_upsert_voice(
        payload: VoiceUpsertRequest, request: Request
    ) -> VoiceDetail:
        profile = _build_voice_profile(payload)
        try:
            saved = reg.upsert_profile(profile)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_detail(saved, root_path=ctx.request_root_path(request))

    @application.put(
        "/admin/voices/{name}",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_update_voice(
        name: str, payload: VoiceUpsertRequest, request: Request
    ) -> VoiceDetail:
        try:
            existing = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if existing.published:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Published profiles cannot be edited or deleted. Unpublish the profile first.",
            )

        effective_ref = payload.ref_audio
        effective_avatar = payload.avatar
        if name.strip().lower() != payload.name.strip().lower() or name.strip() != payload.name.strip():
            try:
                renamed = reg.rename_profile(name, payload.name)
            except VoiceNotFoundError as exc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
            except VoiceConfigurationError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

            old_prefix = f"voices/{name.strip().lower()}/"
            if effective_ref and (effective_ref.strip().startswith(old_prefix) or effective_ref == existing.ref_audio):
                effective_ref = renamed.ref_audio
            if effective_avatar and (effective_avatar.strip().startswith(old_prefix) or effective_avatar == existing.avatar):
                effective_avatar = renamed.avatar

        fav_override = existing.favorite if payload.favorite is None else payload.favorite
        pub_override = existing.published if payload.published is None else payload.published
        dep_override = existing.deprecated if payload.deprecated is None else payload.deprecated
        profile = _build_voice_profile(
            payload,
            ref_audio_override=effective_ref,
            avatar_override=effective_avatar,
            favorite_override=fav_override,
            published_override=pub_override,
            deprecated_override=dep_override,
        )
        try:
            saved = reg.upsert_profile(profile)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_detail(saved, root_path=ctx.request_root_path(request))

    @application.patch(
        "/admin/voices/{name}/favorite",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_toggle_favorite(
        name: str,
        request: Request,
        payload: VoiceFavoriteRequest | None = None,
    ) -> VoiceDetail:
        try:
            updated = reg.set_favorite(
                name, favorite=payload.favorite if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return ctx.to_voice_detail(updated, root_path=ctx.request_root_path(request))

    @application.patch(
        "/admin/voices/{name}/publish",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_toggle_publish(
        name: str,
        request: Request,
        payload: VoicePublishRequest | None = None,
    ) -> VoiceDetail:
        try:
            updated = reg.set_published(
                name, published=payload.published if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_detail(updated, root_path=ctx.request_root_path(request))

    @application.patch(
        "/admin/voices/{name}/deprecate",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_toggle_deprecate(
        name: str,
        request: Request,
        payload: VoiceDeprecateRequest | None = None,
    ) -> VoiceDetail:
        try:
            updated = reg.set_deprecated(
                name, deprecated=payload.deprecated if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_detail(updated, root_path=ctx.request_root_path(request))

    @application.post(
        "/v1/voices/from-generation",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Create a clone voice profile directly from a generated job or history item",
    )
    async def api_create_voice_from_generation(
        payload: VoiceFromGenerationRequest,
        request: Request,
    ) -> VoiceInfo:
        try:
            raw_bytes, filename, meta = await asyncio.to_thread(
                job_store.resolve_generation_audio,
                source_job_id=payload.source_job_id,
                source_history_id=payload.source_history_id,
            )
            eff_language = (
                payload.language.strip()
                if payload.language and payload.language.strip()
                else str(meta.get("language") or cfg.default_language)
            )
            eff_gender = payload.gender if payload.gender is not None else meta.get("gender")
            eff_ref_text = payload.ref_text
            if (eff_ref_text is None or not eff_ref_text.strip()) and not payload.auto_transcribe:
                eff_ref_text = str(meta.get("text") or "").strip() or None
            eff_desc = payload.description.strip() or str(meta.get("instructions") or "").strip()
            saved = await _create_clone_from_audio_bytes(
                name=payload.name,
                raw_bytes=raw_bytes,
                filename=filename,
                display_name=payload.display_name,
                gender=eff_gender,
                language=eff_language,
                ref_text=eff_ref_text,
                description=eff_desc,
                tags=payload.tags,
                sampling_preset=payload.sampling_preset,
                pause_preset=payload.pause_preset,
                target_lufs=payload.target_lufs,
                start_sec=payload.start_sec,
                end_sec=payload.end_sec,
                auto_transcribe=payload.auto_transcribe,
                overwrite=payload.overwrite,
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except (VoiceConfigurationError, AudioProcessingError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_info(saved, root_path=ctx.request_root_path(request))

    @application.post(
        "/v1/voices/from-audio",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Create a clone voice profile from an uploaded audio file",
    )
    async def api_create_voice_from_audio(
        request: Request,
        name: str = Form(...),
        file: UploadFile = File(...),
        display_name: str = Form(""),
        gender: VoiceGender | None = Form(None),
        language: str = Form("Korean"),
        ref_text: str | None = Form(None),
        description: str = Form(""),
        tags: str = Form(""),
        sampling_preset: str | None = Form(None),
        pause_preset: str | None = Form(None),
        target_lufs: float | None = Form(None),
        start_sec: float | None = Form(None),
        end_sec: float | None = Form(None),
        auto_transcribe: bool = Form(False),
        overwrite: bool = Form(False),
    ) -> VoiceInfo:
        raw_bytes = await file.read()
        if sampling_preset and sampling_preset not in SAMPLING_PRESET_VALUES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid sampling_preset: {sampling_preset}",
            )
        if pause_preset and pause_preset not in PAUSE_PRESET_VALUES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid pause_preset: {pause_preset}",
            )
        if target_lufs is not None and not (-36.0 <= float(target_lufs) <= -6.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="target_lufs must be between -36.0 and -6.0.",
            )
        try:
            saved = await _create_clone_from_audio_bytes(
                name=name,
                raw_bytes=raw_bytes,
                filename=file.filename or "upload.wav",
                display_name=display_name,
                gender=gender,
                language=language,
                ref_text=ref_text,
                description=description,
                tags=[t for t in tags.split(",") if t.strip()] if tags else [],
                sampling_preset=sampling_preset or None,
                pause_preset=pause_preset or None,
                target_lufs=target_lufs,
                start_sec=start_sec,
                end_sec=end_sec,
                auto_transcribe=auto_transcribe,
                overwrite=overwrite,
            )
        except (VoiceConfigurationError, AudioProcessingError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_info(saved, root_path=ctx.request_root_path(request))

    @application.patch(
        "/v1/voices/{name}",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Update voice metadata, tags, presets, favorite, publish, or deprecated state",
    )
    async def api_patch_voice(
        name: str,
        payload: VoicePatchRequest,
        request: Request,
    ) -> VoiceInfo:
        try:
            updated = _apply_voice_patch(name, payload)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_info(updated, root_path=ctx.request_root_path(request))

    @application.patch(
        "/v1/voices/{name}/publish",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Publish or unpublish a voice profile",
    )
    async def api_toggle_publish_voice(
        name: str,
        request: Request,
        payload: VoicePublishRequest | None = None,
    ) -> VoiceInfo:
        try:
            updated = reg.set_published(
                name, published=payload.published if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_info(updated, root_path=ctx.request_root_path(request))

    @application.patch(
        "/v1/voices/{name}/deprecate",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Soft-deprecate or restore a voice profile",
    )
    async def api_toggle_deprecate_voice(
        name: str,
        request: Request,
        payload: VoiceDeprecateRequest | None = None,
    ) -> VoiceInfo:
        try:
            updated = reg.set_deprecated(
                name, deprecated=payload.deprecated if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_info(updated, root_path=ctx.request_root_path(request))

    @application.post(
        "/v1/voices/{name}/duplicate",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Duplicate a voice profile with optional trimming and preset overrides",
    )
    async def api_duplicate_voice(
        name: str,
        request: Request,
        payload: VoiceDuplicateRequest | None = None,
    ) -> VoiceInfo:
        duplicated = await _duplicate_voice_profile(name, payload)
        if payload is not None:
            patch_fields = {
                k: getattr(payload, k)
                for k in (
                    "display_name",
                    "description",
                    "tags",
                    "sampling_preset",
                    "pause_preset",
                    "target_lufs",
                )
                if k in payload.model_fields_set and getattr(payload, k) is not None
            }
            if patch_fields:
                updated = _apply_voice_patch(
                    duplicated.name, VoicePatchRequest(**patch_fields)
                )
                return ctx.to_voice_info(updated, root_path=ctx.request_root_path(request))
        return ctx.to_voice_info(duplicated, root_path=ctx.request_root_path(request))

    @application.post(
        "/v1/voices/{name}/clip",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Clip a clone voice's reference audio in-place or into a new profile",
    )
    async def api_clip_voice(
        name: str,
        payload: VoiceClipRequest,
        request: Request,
    ) -> VoiceInfo:
        try:
            saved = await _clip_voice_profile(name, payload)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except (VoiceConfigurationError, AudioProcessingError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ctx.to_voice_info(saved, root_path=ctx.request_root_path(request))

    @application.get("/admin/voices/{name}/export", include_in_schema=False)
    async def admin_export_voice(name: str) -> Response:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

        def _build_voice_zip() -> bytes:
            buf = io.BytesIO()
            voice_dir = reg.get_voice_dir(profile.name)

            with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                written: set[str] = set()
                if voice_dir.is_dir():
                    for file_path in sorted(voice_dir.rglob("*")):
                        if not file_path.is_file() or file_path.name.startswith("."):
                            continue
                        rel = file_path.relative_to(voice_dir).as_posix()
                        if rel == "profile.yaml":
                            continue
                        zf.write(file_path, arcname=rel)
                        written.add(rel)

                export_ref: str | None = None
                if profile.ref_audio:
                    ref_path = reg.resolve_ref_audio_path(profile.ref_audio, profile.name)
                    if ref_path.is_file():
                        if voice_dir.is_dir() and ref_path.is_relative_to(voice_dir):
                            export_ref = ref_path.relative_to(voice_dir).as_posix()
                        else:
                            arc_ref = f"ref{ref_path.suffix.lower() or '.wav'}"
                            if arc_ref not in written:
                                zf.write(ref_path, arcname=arc_ref)
                                written.add(arc_ref)
                            export_ref = arc_ref

                export_av: str | None = None
                if profile.avatar:
                    av_path = reg.resolve_avatar_path(profile.avatar, profile.name)
                    if av_path.is_file():
                        if voice_dir.is_dir() and av_path.is_relative_to(voice_dir):
                            export_av = av_path.relative_to(voice_dir).as_posix()
                        else:
                            arc_av = f"avatar{av_path.suffix.lower() or '.png'}"
                            if arc_av not in written:
                                zf.write(av_path, arcname=arc_av)
                                written.add(arc_av)
                            export_av = arc_av

                export_prof = profile.model_copy(
                    update={
                        "ref_audio": export_ref,
                        "avatar": export_av,
                    }
                )
                entry = export_prof.model_dump(exclude_none=True)
                for opt_k in ("display_name", "description", "tags", "favorite", "published"):
                    if not entry.get(opt_k):
                        entry.pop(opt_k, None)
                zf.writestr(
                    "profile.yaml",
                    yaml.safe_dump(entry, allow_unicode=True, sort_keys=False),
                )

            return buf.getvalue()

        zip_bytes = await asyncio.to_thread(_build_voice_zip)

        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{profile.name}.zip"',
            },
        )

    @application.post(
        "/admin/voices/import",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_import_voice(
        request: Request,
        response: Response,
        file: UploadFile = File(...),
        new_name: str | None = Form(None),
        on_conflict: Literal["rename", "error"] = Form("rename"),
    ) -> VoiceDetail:
        raw_bytes = await file.read()
        max_zip_bytes = 50 * 1024 * 1024
        max_uncompressed = 100 * 1024 * 1024
        if len(raw_bytes) > max_zip_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ZIP archive exceeds 50 MB limit.",
            )

        def _parse_zip_archive() -> tuple[dict[str, Any], bytes | None, str | None, bytes | None]:
            try:
                zf_ctx = zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r")
            except zipfile.BadZipFile as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid ZIP archive.",
                ) from exc

            with zf_ctx as zf:
                total_uncompressed = 0
                raw_entries: dict[str, zipfile.ZipInfo] = {}
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    arc = info.filename.replace("\\", "/").lstrip("./")
                    parts = [p for p in arc.split("/") if p]
                    if not parts or arc.startswith("/") or ".." in parts:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Unsafe path in ZIP archive: {info.filename}",
                        )
                    if parts[0] == "__MACOSX" or any(p.startswith(".") for p in parts):
                        continue
                    total_uncompressed += info.file_size
                    if total_uncompressed > max_uncompressed:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="ZIP contents exceed 100 MB limit.",
                        )
                    raw_entries[arc] = info

                entries_by_name = raw_entries
                if raw_entries:
                    top_dirs = {k.split("/", 1)[0] for k in raw_entries if "/" in k}
                    has_root_files = any("/" not in k for k in raw_entries)
                    if not has_root_files and len(top_dirs) == 1:
                        wrapper = next(iter(top_dirs)) + "/"
                        entries_by_name = {
                            k.removeprefix(wrapper): v for k, v in raw_entries.items()
                        }

                if "profile.yaml" in entries_by_name:
                    try:
                        parsed_manifest = yaml.safe_load(
                            zf.read(entries_by_name["profile.yaml"]).decode("utf-8")
                        )
                    except Exception as exc:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Failed to parse profile.yaml: {exc}",
                        ) from exc
                elif "voice.json" in entries_by_name:
                    try:
                        parsed_manifest = json.loads(
                            zf.read(entries_by_name["voice.json"]).decode("utf-8")
                        )
                    except Exception as exc:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Failed to parse voice.json: {exc}",
                        ) from exc
                else:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="ZIP archive must contain 'profile.yaml' (or 'voice.json').",
                    )

                if not isinstance(parsed_manifest, dict):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Profile metadata must be a mapping/object.",
                    )

                ref_raw_bytes: bytes | None = None
                ref_key_name: str | None = None
                ref_entry_name = parsed_manifest.get("ref_audio") or parsed_manifest.get("ref_audio_file")
                if not ref_entry_name and "ref.wav" in entries_by_name:
                    ref_entry_name = "ref.wav"
                if isinstance(ref_entry_name, str) and ref_entry_name.strip():
                    ref_key = ref_entry_name.strip().lstrip("./")
                    if ref_key not in entries_by_name and "/" in ref_key:
                        ref_key = Path(ref_key).name
                    if ref_key in entries_by_name:
                        ref_raw_bytes = zf.read(entries_by_name[ref_key])
                        ref_key_name = ref_key

                avatar_raw_bytes: bytes | None = None
                avatar_entry_name = parsed_manifest.get("avatar") or parsed_manifest.get("avatar_file")
                if not avatar_entry_name:
                    avatar_entry_name = next(
                        (k for k in entries_by_name if k.startswith("avatar.")), None
                    )
                if isinstance(avatar_entry_name, str) and avatar_entry_name.strip():
                    av_key = avatar_entry_name.strip().lstrip("./")
                    if av_key not in entries_by_name and "/" in av_key:
                        av_key = Path(av_key).name
                    if av_key in entries_by_name:
                        avatar_raw_bytes = zf.read(entries_by_name[av_key])

                return parsed_manifest, ref_raw_bytes, ref_key_name, avatar_raw_bytes

        manifest, ref_raw, ref_key, avatar_raw = await asyncio.to_thread(_parse_zip_archive)

        raw_mode = manifest.get("mode")
        if raw_mode not in ("clone", "custom_voice", "voice_design"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported voice mode: {raw_mode!r}",
            )

        requested_name = (
            new_name.strip()
            if new_name and new_name.strip()
            else str(manifest.get("name") or "").strip()
        )
        try:
            target_name = validate_voice_name(requested_name)
        except VoiceConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        orig_target_name = target_name
        if reg.voice_exists(target_name):
            if on_conflict == "error":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Voice '{target_name}' already exists.",
                )
            base = target_name[:40]
            candidate = f"{base}_import"
            idx = 2
            while reg.voice_exists(candidate):
                suffix = f"_import_{idx}"
                candidate = f"{target_name[: 48 - len(suffix)]}{suffix}"
                idx += 1
            target_name = candidate

        ref_rel_saved: str | None = None
        if ref_raw is not None and ref_key is not None:
            if Path(ref_key).suffix.lower() == ".wav":
                wav_bytes = ref_raw
            else:
                try:
                    wav_bytes, _dur = await mgr.run_in_worker(
                        convert_to_reference_wav, ref_raw, ref_key
                    )
                except AudioProcessingError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=str(exc),
                    ) from exc
            ref_rel_saved = reg.save_reference_audio(target_name, wav_bytes)

        avatar_rel_saved: str | None = None
        if avatar_raw is not None:
            try:
                avatar_rel_saved = reg.save_avatar_image(target_name, avatar_raw)
            except VoiceConfigurationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=str(exc),
                ) from exc

        speaker_val = manifest.get("speaker")
        instruct_val = manifest.get("instruct")
        if raw_mode == "custom_voice" and not (isinstance(speaker_val, str) and speaker_val.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CustomVoice profile requires a non-empty 'speaker'.",
            )
        if raw_mode == "voice_design" and not (isinstance(instruct_val, str) and instruct_val.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="VoiceDesign profile requires a non-empty 'instruct'.",
            )

        raw_gender = manifest.get("gender")
        gender_val = raw_gender if raw_gender in ("male", "female", "neutral") else None
        raw_tags = manifest.get("tags")
        tags_val = _clean_tags([str(t) for t in raw_tags]) if isinstance(raw_tags, list) else []

        profile = VoiceProfile(
            name=target_name,
            display_name=str(manifest.get("display_name") or "").strip(),
            mode=raw_mode,
            gender=gender_val,
            language=str(manifest.get("language") or "Korean").strip() or "Korean",
            speaker=speaker_val.strip() if isinstance(speaker_val, str) and speaker_val.strip() else None,
            instruct=instruct_val.strip() if isinstance(instruct_val, str) and instruct_val.strip() else None,
            ref_audio=ref_rel_saved,
            ref_text=(
                str(manifest.get("ref_text")).strip()
                if manifest.get("ref_text") and str(manifest.get("ref_text")).strip()
                else None
            ),
            avatar=avatar_rel_saved,
            model=(
                str(manifest.get("model")).strip()
                if manifest.get("model") and str(manifest.get("model")).strip()
                else None
            ),
            sampling_preset=(
                manifest.get("sampling_preset")
                if manifest.get("sampling_preset") in SAMPLING_PRESET_VALUES
                else None
            ),
            pause_preset=(
                manifest.get("pause_preset")
                if manifest.get("pause_preset") in PAUSE_PRESET_VALUES
                else None
            ),
            target_lufs=(
                float(manifest["target_lufs"])
                if isinstance(manifest.get("target_lufs"), (int, float))
                and -36.0 <= float(manifest["target_lufs"]) <= -6.0
                else None
            ),
            description=str(manifest.get("description") or "").strip(),
            tags=tags_val,
            favorite=bool(manifest.get("favorite", False)),
            published=False,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        saved = reg.upsert_profile(profile)
        if target_name != orig_target_name:
            response.headers["X-Original-Voice-Name"] = orig_target_name
        return ctx.to_voice_detail(saved, root_path=ctx.request_root_path(request))

    @application.delete(
        "/admin/voices/{name}",
        include_in_schema=False,
    )
    async def admin_delete_voice(name: str) -> dict[str, object]:
        _ensure_not_published(name)
        try:
            reg.delete_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"deleted": True, "name": name}

    @application.post(
        "/admin/voices/{name}/duplicate",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_duplicate_voice(
        name: str,
        request: Request,
        payload: VoiceDuplicateRequest | None = None,
    ) -> VoiceDetail:
        duplicated = await _duplicate_voice_profile(name, payload)
        return ctx.to_voice_detail(duplicated, root_path=ctx.request_root_path(request))

    @application.post(
        "/admin/voices/{name}/ref-audio",
        response_model=RefAudioUploadResponse,
        include_in_schema=False,
    )
    async def admin_upload_ref_audio(
        name: str,
        file: UploadFile = File(...),
        auto_transcribe: bool = Form(False),
        language: str | None = Form(None),
        start_sec: float | None = Form(None),
        end_sec: float | None = Form(None),
    ) -> RefAudioUploadResponse:
        _ensure_not_published(name)
        raw_bytes = await file.read()
        try:
            if start_sec is not None and end_sec is not None:
                wav_bytes, dur = await mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    raw_bytes,
                    file.filename or "upload.webm",
                    start_sec,
                    end_sec,
                )
            else:
                wav_bytes, dur = await mgr.run_in_worker(
                    convert_to_reference_wav, raw_bytes, file.filename or "upload.webm"
                )
            rel_path = reg.save_reference_audio(name, wav_bytes)
        except AudioProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        try:
            existing = reg.get_profile(name)
            reg.upsert_profile(existing.model_copy(update={"ref_audio": rel_path}))
        except VoiceNotFoundError:
            pass

        transcript: str | None = None
        if auto_transcribe:
            transcript = await eng.transcribe_wav_bytes(wav_bytes, language=language)

        return RefAudioUploadResponse(
            voice=name,
            ref_audio=rel_path,
            duration_sec=dur,
            transcript=transcript,
        )

    @application.get(
        "/admin/voices/{name}/ref-audio",
        include_in_schema=False,
    )
    async def admin_get_ref_audio(name: str) -> FileResponse:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if not profile.ref_audio:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No reference audio configured.")
        ref_path = reg.resolve_ref_audio_path(profile.ref_audio, profile.name)
        if not ref_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reference audio file not found.")
        return FileResponse(ref_path, media_type="audio/wav")

    @application.get(
        "/voices/{name}/sample",
        tags=["TTS API"],
        summary="Stream reference sample WAV audio for a voice",
    )
    async def get_voice_sample(name: str) -> FileResponse:
        try:
            profile = reg.resolve(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if not profile.ref_audio:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No sample audio configured.")
        ref_path = reg.resolve_ref_audio_path(profile.ref_audio, profile.name)
        if not ref_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sample audio file not found.")
        return FileResponse(ref_path, media_type="audio/wav")

    @application.post(
        "/admin/voices/{name}/avatar",
        response_model=AvatarUploadResponse,
        include_in_schema=False,
    )
    async def admin_upload_avatar(
        name: str,
        request: Request,
        file: UploadFile = File(...),
    ) -> AvatarUploadResponse:
        _ensure_not_published(name)
        raw_bytes = await file.read()
        try:
            rel_path = reg.save_avatar_image(name, raw_bytes)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        resolved_name = name.strip()
        try:
            existing = reg.get_profile(name)
            saved = reg.upsert_profile(existing.model_copy(update={"avatar": rel_path}))
            resolved_name = saved.name
        except VoiceNotFoundError:
            pass

        avatar_path = reg.resolve_avatar_path(rel_path, resolved_name)
        root_path = ctx.request_root_path(request)
        return AvatarUploadResponse(
            voice=resolved_name,
            avatar=rel_path,
            avatar_url=f"{root_path}/voices/{resolved_name}/avatar?v={int(avatar_path.stat().st_mtime)}",
        )

    @application.delete(
        "/admin/voices/{name}/avatar",
        include_in_schema=False,
    )
    async def admin_delete_avatar(name: str) -> dict[str, object]:
        _ensure_not_published(name)
        try:
            reg.delete_avatar_image(name)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"deleted": True, "voice": name}

    @application.get(
        "/voices/{name}/avatar",
        tags=["TTS API"],
        summary="Fetch avatar image for a voice",
    )
    async def get_voice_avatar(name: str) -> FileResponse:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if not profile.avatar:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No avatar configured.")
        avatar_path = reg.resolve_avatar_path(profile.avatar, profile.name)
        if not avatar_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar image file not found.")
        media_type = AVATAR_MEDIA_TYPES.get(avatar_path.suffix.lower(), "application/octet-stream")
        return FileResponse(avatar_path, media_type=media_type, headers={"Cache-Control": "no-cache"})

    @application.post(
        "/admin/voices/{name}/clip",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_clip_voice(
        name: str,
        request: Request,
        file: UploadFile | None = File(None),
        source_voice: str | None = Form(None),
        source_history_id: str | None = Form(None),
        start_sec: float = Form(...),
        end_sec: float = Form(...),
        mode: VoiceMode = Form("clone"),
        display_name: str = Form(""),
        gender: VoiceGender | None = Form(None),
        language: str = Form("Korean"),
        ref_text: str | None = Form(None),
        instruct: str | None = Form(None),
        description: str = Form(""),
        tags: str = Form(""),
        auto_transcribe: bool = Form(False),
    ) -> VoiceDetail:
        if mode != "clone":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Clipped sample can only be saved as 'clone' mode.",
            )
        try:
            cleaned_name = validate_voice_name(name)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        try:
            reg.get_profile(cleaned_name)
        except VoiceNotFoundError:
            pass
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Voice '{cleaned_name}' already exists. Choose a new profile ID.",
            )

        if file is not None:
            raw_bytes = await file.read()
            src_name = file.filename or "upload.wav"
        elif source_voice:
            try:
                src_profile = reg.get_profile(source_voice)
            except VoiceNotFoundError as exc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
            if not src_profile.ref_audio:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Source voice '{source_voice}' has no reference audio.",
                )
            src_path = reg.resolve_ref_audio_path(src_profile.ref_audio, src_profile.name)
            if not src_path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Source reference audio file not found.",
                )
            raw_bytes = await asyncio.to_thread(src_path.read_bytes)
            src_name = "ref.wav"
        elif source_history_id:
            hist_path = hist_store.get_audio_path(source_history_id)
            if hist_path is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"History audio '{source_history_id}' not found.",
                )
            raw_bytes = await asyncio.to_thread(hist_path.read_bytes)
            src_name = hist_path.name
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either 'file', 'source_voice', or 'source_history_id' is required.",
            )

        try:
            wav_bytes, _dur = await mgr.run_in_worker(
                trim_audio_to_reference_wav, raw_bytes, src_name, start_sec, end_sec
            )
            rel_path = reg.save_reference_audio(cleaned_name, wav_bytes)
        except AudioProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        final_ref_text = ref_text.strip() if ref_text and ref_text.strip() else None
        if auto_transcribe and not final_ref_text:
            final_ref_text = await eng.transcribe_wav_bytes(wav_bytes, language=language)

        profile = VoiceProfile(
            name=cleaned_name,
            display_name=display_name.strip(),
            mode=mode,
            gender=gender,
            language=language,
            ref_audio=rel_path,
            ref_text=final_ref_text,
            instruct=instruct.strip() if instruct and instruct.strip() else None,
            description=description.strip(),
            tags=_clean_tags(tags.split(",")) if tags else [],
        )
        saved = reg.upsert_profile(profile)
        return ctx.to_voice_detail(saved, root_path=ctx.request_root_path(request))
