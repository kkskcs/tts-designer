"""MCP tools for voice discovery, design, cloning, editing, clipping, and deprecation."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field, ValidationError

from tts_designer.audio import (
    AudioProcessingError,
    convert_to_reference_wav,
    trim_audio_to_reference_wav,
)
from tts_designer.engine import SynthesisCancelledError
from tts_designer.mcp.context import MCPToolContext, VOICE_NAME_RE
from tts_designer.schemas import SpeechRequest
from tts_designer.voices import (
    PAUSE_PRESET_HELP,
    SAMPLING_PRESET_HELP,
    TARGET_LUFS_HELP,
    PausePreset,
    SamplingPreset,
    VoiceConfigurationError,
    VoiceGender,
    VoiceMode,
    VoiceNotFoundError,
    VoiceProfile,
    validate_voice_name,
)


def register_voice_tools(mcp: MCPServer, ctx: MCPToolContext) -> None:
    """Register voice profile management tools on ``mcp``."""
    cfg = ctx.cfg
    mgr = ctx.mgr
    reg = ctx.reg
    eng = ctx.eng

    @mcp.tool()
    async def list_voices(
        q: str | None = None,
        language: str | None = None,
        gender: VoiceGender | None = None,
        mode: VoiceMode | None = None,
        tags: list[str] | None = None,
        favorite: bool | None = None,
        published: bool | None = None,
        deprecated: Literal["false", "true", "all"] = "false",
        ready: bool | None = True,
        sort: Literal["newest", "oldest", "name_asc", "name_desc"] = "newest",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List, filter, sort, and paginate configured voice profiles."""
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        dep_filter: bool | None = (
            False if deprecated == "false" else (True if deprecated == "true" else None)
        )
        matched, total = reg.query_profiles(
            limit=safe_limit,
            offset=safe_offset,
            sort=sort,
            q=q,
            gender=gender,
            language=language,
            mode=mode,
            tags=tags,
            favorite=favorite,
            published=published,
            deprecated=dep_filter,
            ready=ready,
        )
        voices = []
        for profile in matched:
            is_ready, _err = reg.is_ready(profile)
            has_ref = bool(
                profile.ref_audio
                and reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
            )
            voices.append(
                {
                    "name": profile.name,
                    "display_name": profile.display_name,
                    "mode": profile.mode,
                    "gender": profile.gender,
                    "language": profile.language,
                    "description": profile.description,
                    "tags": list(profile.tags),
                    "favorite": profile.favorite,
                    "published": profile.published,
                    "deprecated": profile.deprecated,
                    "ready": is_ready,
                    "sampling_preset": profile.sampling_preset,
                    "pause_preset": profile.pause_preset,
                    "target_lufs": profile.target_lufs,
                    "sample_audio_url": (
                        ctx.abs_url(f"/voices/{profile.name}/sample") if has_ref else None
                    ),
                }
            )
        return {
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "has_more": (safe_offset + len(voices)) < total,
            "voices": voices,
        }

    @mcp.tool()
    async def get_voice(name: str) -> dict[str, Any]:
        """Get full details for a single voice profile by ID."""
        try:
            profile = reg.resolve(name)
        except VoiceNotFoundError as exc:
            raise ToolError(str(exc)) from exc

        is_ready, err = reg.is_ready(profile)
        has_ref = bool(
            profile.ref_audio
            and reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
        )
        return {
            "name": profile.name,
            "display_name": profile.display_name,
            "mode": profile.mode,
            "gender": profile.gender,
            "language": profile.language,
            "speaker": profile.speaker,
            "description": profile.description,
            "instruct": profile.instruct,
            "ref_text": profile.ref_text,
            "has_ref_audio": has_ref,
            "sample_audio_url": (
                ctx.abs_url(f"/voices/{profile.name}/sample") if has_ref else None
            ),
            "tags": list(profile.tags),
            "favorite": profile.favorite,
            "published": profile.published,
            "deprecated": profile.deprecated,
            "ready": is_ready,
            "error": err,
            "sampling_preset": profile.sampling_preset,
            "pause_preset": profile.pause_preset,
            "target_lufs": profile.target_lufs,
            "created_at": profile.created_at,
        }

    @mcp.tool()
    async def design_voice(
        name: str,
        instructions: Annotated[
            str | None,
            Field(
                description=(
                    "VoiceDesign prompt (required when source_job_id/source_history_id is not given). "
                    "Tip: English acoustic descriptions with explicit gender & register first "
                    "(e.g. 'Young adult Korean male, warm baritone, zero laughter or sighs') lock voice character much more reliably."
                )
            ),
        ] = None,
        sample_text: str | None = None,
        source_job_id: str | None = None,
        source_history_id: str | None = None,
        ref_text: str | None = None,
        start_sec: Annotated[
            float | None,
            Field(
                description="Optional trim start (sec). Optimal clone reference length is 12-15s (max 18s)."
            ),
        ] = None,
        end_sec: Annotated[
            float | None,
            Field(
                description="Optional trim end (sec). Avoid cutting tightly against a final syllable; leave tail margin or keep a clean full take."
            ),
        ] = None,
        auto_transcribe: bool = False,
        language: str | None = None,
        gender: VoiceGender | None = None,
        display_name: str = "",
        description: str = "",
        tags: list[str] | None = None,
        sampling_preset: Annotated[
            SamplingPreset | None,
            Field(
                description=f"Optional (leave null for general-purpose profiles). {SAMPLING_PRESET_HELP}"
            ),
        ] = None,
        pause_preset: Annotated[
            PausePreset | None,
            Field(
                description=f"Optional (leave null for general-purpose profiles). {PAUSE_PRESET_HELP}"
            ),
        ] = None,
        target_lufs: Annotated[
            float | None,
            Field(
                description=f"Optional (leave null for general-purpose profiles). {TARGET_LUFS_HELP}"
            ),
        ] = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Create a reusable clone voice profile either from an existing audition/generation (source_job_id or source_history_id) or by synthesizing from instructions."""
        clean_name = name.strip()
        if not VOICE_NAME_RE.match(clean_name):
            raise ToolError(
                "Invalid voice name. Use 1-48 chars matching ^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$."
            )

        try:
            existing = reg.get_profile(clean_name)
        except VoiceNotFoundError:
            existing = None

        if existing is not None:
            if not overwrite:
                raise ToolError(
                    f"Voice '{clean_name}' already exists. "
                    "Choose a different name or pass overwrite=True."
                )
            if existing.published:
                raise ToolError(
                    f"Voice '{clean_name}' is published and cannot be overwritten."
                )

        has_source = bool(
            (source_job_id and source_job_id.strip())
            or (source_history_id and source_history_id.strip())
        )
        try:
            if has_source:
                if ctx.resolve_generation_audio_fn is None:
                    raise ToolError("Resolving audio from job/history is not configured.")
                has_start = start_sec is not None
                has_end = end_sec is not None
                if has_start != has_end:
                    raise ToolError("Both start_sec and end_sec are required when trimming.")

                raw_bytes, filename, meta = await asyncio.to_thread(
                    ctx.resolve_generation_audio_fn,
                    source_job_id,
                    source_history_id,
                )
                eff_language = (
                    language.strip()
                    if language and language.strip()
                    else str(meta.get("language") or cfg.default_language)
                )
                eff_gender = gender if gender is not None else meta.get("gender")
                if has_start and has_end:
                    wav_bytes, duration_sec = await mgr.run_in_worker(
                        trim_audio_to_reference_wav,
                        raw_bytes,
                        filename,
                        float(start_sec),
                        float(end_sec),
                    )
                else:
                    wav_bytes, duration_sec = await mgr.run_in_worker(
                        convert_to_reference_wav,
                        raw_bytes,
                        filename,
                    )

                final_ref_text = ref_text.strip() if ref_text and ref_text.strip() else None
                if not final_ref_text and auto_transcribe:
                    final_ref_text = await eng.transcribe_wav_bytes(
                        wav_bytes, language=eff_language
                    )
                if not final_ref_text:
                    final_ref_text = str(meta.get("text") or "").strip() or None
                if not final_ref_text:
                    raise ToolError(
                        "Clone profile requires non-empty 'ref_text' (or enable auto_transcribe)."
                    )
                eff_desc = (
                    description.strip()
                    or str(meta.get("instructions") or "").strip()
                )
            else:
                clean_instructions = instructions.strip() if instructions else ""
                if not clean_instructions:
                    raise ToolError(
                        "instructions must not be empty when source_job_id/source_history_id is omitted."
                    )
                clean_sample_text = sample_text.strip() if sample_text else ""
                if not clean_sample_text:
                    raise ToolError(
                        "sample_text must not be empty when source_job_id/source_history_id is omitted."
                    )
                eff_language = (
                    language.strip() if language and language.strip() else "Korean"
                )
                eff_gender = gender if gender is not None else "female"
                audition_req = SpeechRequest(
                    model="qwen3-tts",
                    input=clean_sample_text,
                    voice="voice-design",
                    response_format="wav",
                    instructions=clean_instructions,
                    language=eff_language,
                    gender=eff_gender,
                    trim_silence=False,
                    normalize_loudness=False,
                    auto_chunk=False,
                    save_history=False,
                )
                synth = await eng.synthesize(audition_req)
                wav_bytes, duration_sec = await mgr.run_in_worker(
                    convert_to_reference_wav, synth.encoded_bytes, "ref.wav"
                )
                final_ref_text = clean_sample_text
                eff_desc = description.strip() or clean_instructions

            rel_path = reg.save_reference_audio(clean_name, wav_bytes)
            profile = VoiceProfile(
                name=clean_name,
                display_name=display_name.strip() or clean_name,
                mode="clone",
                gender=eff_gender,
                language=eff_language,
                ref_audio=rel_path,
                ref_text=final_ref_text,
                description=eff_desc,
                tags=ctx.clean_tags(tags),
                sampling_preset=sampling_preset,
                pause_preset=pause_preset,
                target_lufs=target_lufs,
                favorite=existing.favorite if existing is not None else False,
                published=False,
                deprecated=False,
            )
            saved = reg.upsert_profile(profile)
        except (
            SynthesisCancelledError,
            ValidationError,
            VoiceNotFoundError,
            VoiceConfigurationError,
            AudioProcessingError,
        ) as exc:
            raise ToolError(str(exc)) from exc

        is_ready, _err = reg.is_ready(saved)
        return {
            "name": saved.name,
            "display_name": saved.display_name,
            "mode": saved.mode,
            "language": saved.language,
            "gender": saved.gender,
            "duration_sec": round(duration_sec, 3),
            "description": saved.description,
            "tags": list(saved.tags),
            "ready": is_ready,
            "deprecated": saved.deprecated,
            "sampling_preset": saved.sampling_preset,
            "pause_preset": saved.pause_preset,
            "target_lufs": saved.target_lufs,
            "sample_audio_url": ctx.abs_url(f"/voices/{saved.name}/sample"),
        }

    @mcp.tool()
    async def update_voice(
        name: str,
        display_name: str | None = None,
        description: str | None = None,
        gender: VoiceGender | None = None,
        language: str | None = None,
        tags: list[str] | None = None,
        favorite: bool | None = None,
        published: bool | None = None,
        deprecated: bool | None = None,
        sampling_preset: Annotated[
            SamplingPreset | None, Field(description=SAMPLING_PRESET_HELP)
        ] = None,
        pause_preset: Annotated[
            PausePreset | None, Field(description=PAUSE_PRESET_HELP)
        ] = None,
        target_lufs: Annotated[
            float | None, Field(description=TARGET_LUFS_HELP)
        ] = None,
    ) -> dict[str, Any]:
        """Update metadata, tags, presets, favorite, publish, or deprecated state for an existing voice profile."""
        try:
            current = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise ToolError(str(exc)) from exc

        next_published = bool(published) if published is not None else current.published
        next_deprecated = bool(deprecated) if deprecated is not None else current.deprecated
        has_non_flag_edits = any(
            val is not None
            for val in (
                display_name,
                description,
                gender,
                language,
                tags,
                sampling_preset,
                pause_preset,
                target_lufs,
            )
        )
        if next_published and has_non_flag_edits:
            raise ToolError(
                f"Voice '{current.name}' is published. Unpublish it (published=False) before editing metadata or presets."
            )
        if next_published and next_deprecated:
            raise ToolError(
                f"Voice '{current.name}' cannot be both published and deprecated."
            )

        updates: dict[str, Any] = {
            "published": next_published,
            "deprecated": next_deprecated,
        }
        if display_name is not None:
            updates["display_name"] = display_name.strip()
        if description is not None:
            updates["description"] = description.strip()
        if gender is not None:
            updates["gender"] = gender
        if language is not None and language.strip():
            updates["language"] = language.strip()
        if tags is not None:
            updates["tags"] = ctx.clean_tags(tags)
        if favorite is not None:
            updates["favorite"] = bool(favorite)
        if sampling_preset is not None:
            updates["sampling_preset"] = sampling_preset
        if pause_preset is not None:
            updates["pause_preset"] = pause_preset
        if target_lufs is not None:
            if not (-36.0 <= float(target_lufs) <= -6.0):
                raise ToolError("target_lufs must be between -36.0 and -6.0.")
            updates["target_lufs"] = float(target_lufs)

        candidate = current.model_copy(update=updates)
        try:
            if next_published:
                ready, err = reg.is_ready(candidate)
                if not ready:
                    raise VoiceConfigurationError(
                        f"Cannot publish '{current.name}' until it is ready: {err}"
                    )
            saved = reg.upsert_profile(candidate)
        except VoiceConfigurationError as exc:
            raise ToolError(str(exc)) from exc

        is_ready, _err = reg.is_ready(saved)
        return {
            "name": saved.name,
            "display_name": saved.display_name,
            "mode": saved.mode,
            "gender": saved.gender,
            "language": saved.language,
            "description": saved.description,
            "tags": list(saved.tags),
            "favorite": saved.favorite,
            "published": saved.published,
            "deprecated": saved.deprecated,
            "ready": is_ready,
            "sampling_preset": saved.sampling_preset,
            "pause_preset": saved.pause_preset,
            "target_lufs": saved.target_lufs,
        }

    @mcp.tool()
    async def deprecate_voice(
        name: str,
        deprecated: bool = True,
    ) -> dict[str, Any]:
        """Soft-deprecate or restore a voice profile so humans can review and permanently delete deprecated voices in Web Studio."""
        try:
            updated = reg.set_deprecated(name, deprecated=deprecated)
        except (VoiceNotFoundError, VoiceConfigurationError) as exc:
            raise ToolError(str(exc)) from exc
        return {
            "name": updated.name,
            "display_name": updated.display_name,
            "published": updated.published,
            "deprecated": updated.deprecated,
        }

    @mcp.tool()
    async def duplicate_voice(
        source_name: str,
        new_name: str | None = None,
        display_name: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        sampling_preset: Annotated[
            SamplingPreset | None, Field(description=SAMPLING_PRESET_HELP)
        ] = None,
        pause_preset: Annotated[
            PausePreset | None, Field(description=PAUSE_PRESET_HELP)
        ] = None,
        target_lufs: Annotated[
            float | None, Field(description=TARGET_LUFS_HELP)
        ] = None,
        start_sec: float | None = None,
        end_sec: float | None = None,
        ref_text: str | None = None,
        auto_transcribe: bool = False,
    ) -> dict[str, Any]:
        """Duplicate an existing voice profile with optional reference trimming and preset overrides."""
        try:
            src_profile = reg.get_profile(source_name)
        except VoiceNotFoundError as exc:
            raise ToolError(str(exc)) from exc

        has_start = start_sec is not None
        has_end = end_sec is not None
        if has_start != has_end:
            raise ToolError("Both start_sec and end_sec are required when trimming.")

        trimmed_wav_bytes: bytes | None = None
        resolved_ref_text: str | None = None
        update_ref_text = False
        try:
            if has_start and has_end:
                if src_profile.mode != "clone":
                    raise VoiceConfigurationError(
                        "Audio trimming is only supported for 'clone' voices."
                    )
                if not src_profile.ref_audio:
                    raise VoiceNotFoundError(
                        f"Source voice '{source_name}' has no reference audio."
                    )
                src_path = reg.resolve_ref_audio_path(
                    src_profile.ref_audio, src_profile.name
                )
                if not src_path.is_file():
                    raise VoiceNotFoundError("Source reference audio file not found.")
                src_raw = await asyncio.to_thread(src_path.read_bytes)
                trimmed_wav_bytes, _dur = await mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    src_raw,
                    "ref.wav",
                    float(start_sec),
                    float(end_sec),
                )
                if ref_text is not None and ref_text.strip():
                    resolved_ref_text = ref_text.strip()
                    update_ref_text = True
                elif auto_transcribe:
                    resolved_ref_text = await eng.transcribe_wav_bytes(
                        trimmed_wav_bytes, language=src_profile.language
                    )
                    update_ref_text = True
            elif ref_text is not None:
                resolved_ref_text = ref_text.strip() or None
                update_ref_text = True

            duplicated = reg.duplicate_profile(
                source_name,
                new_name=new_name.strip() if new_name and new_name.strip() else None,
                ref_audio_bytes=trimmed_wav_bytes,
                ref_text_override=resolved_ref_text,
                update_ref_text=update_ref_text,
            )
            override_updates: dict[str, Any] = {}
            if display_name is not None:
                override_updates["display_name"] = display_name.strip()
            if description is not None:
                override_updates["description"] = description.strip()
            if tags is not None:
                override_updates["tags"] = ctx.clean_tags(tags)
            if sampling_preset is not None:
                override_updates["sampling_preset"] = sampling_preset
            if pause_preset is not None:
                override_updates["pause_preset"] = pause_preset
            if target_lufs is not None:
                override_updates["target_lufs"] = float(target_lufs)
            if override_updates:
                duplicated = reg.upsert_profile(
                    duplicated.model_copy(update=override_updates)
                )
        except (
            VoiceNotFoundError,
            VoiceConfigurationError,
            AudioProcessingError,
        ) as exc:
            raise ToolError(str(exc)) from exc

        has_ref = bool(
            duplicated.ref_audio
            and reg.resolve_ref_audio_path(
                duplicated.ref_audio, duplicated.name
            ).is_file()
        )
        return {
            "name": duplicated.name,
            "display_name": duplicated.display_name,
            "mode": duplicated.mode,
            "gender": duplicated.gender,
            "language": duplicated.language,
            "tags": list(duplicated.tags),
            "published": duplicated.published,
            "deprecated": duplicated.deprecated,
            "sampling_preset": duplicated.sampling_preset,
            "pause_preset": duplicated.pause_preset,
            "target_lufs": duplicated.target_lufs,
            "sample_audio_url": (
                ctx.abs_url(f"/voices/{duplicated.name}/sample") if has_ref else None
            ),
        }

    @mcp.tool()
    async def clip_voice(
        source_name: str,
        start_sec: float,
        end_sec: float,
        new_name: str | None = None,
        ref_text: str | None = None,
        auto_transcribe: bool = False,
        display_name: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        sampling_preset: Annotated[
            SamplingPreset | None, Field(description=SAMPLING_PRESET_HELP)
        ] = None,
        pause_preset: Annotated[
            PausePreset | None, Field(description=PAUSE_PRESET_HELP)
        ] = None,
        target_lufs: Annotated[
            float | None, Field(description=TARGET_LUFS_HELP)
        ] = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Clip a clone voice's reference audio to [start_sec, end_sec] in-place or into a new profile."""
        try:
            src_profile = reg.get_profile(source_name)
            if src_profile.mode != "clone":
                raise VoiceConfigurationError(
                    "Audio clipping is only supported for 'clone' voices."
                )
            if not src_profile.ref_audio:
                raise VoiceNotFoundError(
                    f"Source voice '{source_name}' has no reference audio."
                )
            src_path = reg.resolve_ref_audio_path(src_profile.ref_audio, src_profile.name)
            if not src_path.is_file():
                raise VoiceNotFoundError("Source reference audio file not found.")

            src_raw = await asyncio.to_thread(src_path.read_bytes)
            wav_bytes, duration_sec = await mgr.run_in_worker(
                trim_audio_to_reference_wav,
                src_raw,
                "ref.wav",
                float(start_sec),
                float(end_sec),
            )
            target_raw = (
                new_name.strip() if new_name and new_name.strip() else src_profile.name
            )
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
                    if not overwrite:
                        raise VoiceConfigurationError(
                            f"Voice '{cleaned_target}' already exists. Choose a different name or pass overwrite=True."
                        )
                    if existing.published:
                        raise VoiceConfigurationError(
                            f"Voice '{cleaned_target}' is published and cannot be overwritten."
                        )

            if ref_text is not None and ref_text.strip():
                final_ref_text = ref_text.strip()
            elif auto_transcribe:
                final_ref_text = await eng.transcribe_wav_bytes(
                    wav_bytes, language=src_profile.language
                )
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
                        display_name.strip()
                        if display_name is not None
                        else (
                            src_profile.display_name
                            if is_in_place
                            else (
                                f"{src_profile.display_name} (Clip)"
                                if src_profile.display_name
                                else cleaned_target
                            )
                        )
                    ),
                    "description": (
                        description.strip()
                        if description is not None
                        else base.description
                    ),
                    "tags": ctx.clean_tags(tags) if tags is not None else list(base.tags),
                    "sampling_preset": (
                        sampling_preset
                        if sampling_preset is not None
                        else base.sampling_preset
                    ),
                    "pause_preset": (
                        pause_preset if pause_preset is not None else base.pause_preset
                    ),
                    "target_lufs": (
                        float(target_lufs)
                        if target_lufs is not None
                        else base.target_lufs
                    ),
                    "published": False,
                    "deprecated": False,
                }
            )
            saved = reg.upsert_profile(updated)
        except (
            VoiceNotFoundError,
            VoiceConfigurationError,
            AudioProcessingError,
        ) as exc:
            raise ToolError(str(exc)) from exc

        return {
            "name": saved.name,
            "display_name": saved.display_name,
            "duration_sec": round(duration_sec, 3),
            "ref_text": saved.ref_text,
            "sampling_preset": saved.sampling_preset,
            "pause_preset": saved.pause_preset,
            "target_lufs": saved.target_lufs,
            "sample_audio_url": ctx.abs_url(f"/voices/{saved.name}/sample"),
        }
