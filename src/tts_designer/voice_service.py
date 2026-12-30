"""Shared voice profile domain service used by HTTP routes and MCP tools."""

from __future__ import annotations

import asyncio
from typing import Any

from tts_designer.audio import convert_to_reference_wav, trim_audio_to_reference_wav
from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.schemas import VoiceClipRequest, VoiceDuplicateRequest, VoicePatchRequest
from tts_designer.voices import (
    PausePreset,
    SamplingPreset,
    VoiceConfigurationError,
    VoiceGender,
    VoiceNotFoundError,
    VoiceProfile,
    VoiceRegistry,
    validate_voice_name,
)


def clean_tags(raw_tags: list[str]) -> list[str]:
    """Normalize, deduplicate, and strip leading '#' from voice tags."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_tags:
        t = item.strip().lstrip("#")
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t)
    return cleaned


class VoiceService:
    """Domain operations for cloning, patching, clipping, and duplicating voice profiles."""

    def __init__(
        self,
        reg: VoiceRegistry,
        mgr: ModelManager,
        eng: TTSEngine,
        cfg: Settings,
    ) -> None:
        self._reg = reg
        self._mgr = mgr
        self._eng = eng
        self._cfg = cfg

    async def save_clone_from_bytes(
        self,
        *,
        name: str,
        raw_bytes: bytes,
        filename: str,
        display_name: str = "",
        gender: VoiceGender | None = None,
        language: str = "Korean",
        ref_text: str | None = None,
        fallback_ref_text: str | None = None,
        description: str = "",
        tags: list[str] | None = None,
        sampling_preset: SamplingPreset | None = None,
        pause_preset: PausePreset | None = None,
        target_lufs: float | None = None,
        start_sec: float | None = None,
        end_sec: float | None = None,
        auto_transcribe: bool = False,
        overwrite: bool = False,
    ) -> tuple[VoiceProfile, float]:
        """Convert or trim raw audio bytes and save a clone voice profile."""
        cleaned_name = validate_voice_name(name)
        has_start = start_sec is not None
        has_end = end_sec is not None
        if has_start != has_end:
            raise VoiceConfigurationError(
                "Both start_sec and end_sec are required when trimming."
            )
        try:
            existing = self._reg.get_profile(cleaned_name)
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
            wav_bytes, duration_sec = await self._mgr.run_in_worker(
                trim_audio_to_reference_wav,
                raw_bytes,
                filename,
                float(start_sec),
                float(end_sec),
            )
        else:
            wav_bytes, duration_sec = await self._mgr.run_in_worker(
                convert_to_reference_wav,
                raw_bytes,
                filename,
            )

        final_ref_text = ref_text.strip() if ref_text and ref_text.strip() else None
        if auto_transcribe and not final_ref_text:
            final_ref_text = await self._eng.transcribe_wav_bytes(
                wav_bytes, language=language
            )
        if not final_ref_text and fallback_ref_text and fallback_ref_text.strip():
            final_ref_text = fallback_ref_text.strip()
        if not final_ref_text:
            raise VoiceConfigurationError(
                "Clone profile requires non-empty 'ref_text' (or enable auto_transcribe)."
            )

        rel_path = self._reg.save_reference_audio(cleaned_name, wav_bytes)
        profile = VoiceProfile(
            name=cleaned_name,
            display_name=display_name.strip() or cleaned_name,
            mode="clone",
            gender=gender,
            language=language.strip() or self._cfg.default_language,
            ref_audio=rel_path,
            ref_text=final_ref_text,
            description=description.strip(),
            tags=clean_tags(tags or []),
            sampling_preset=sampling_preset,
            pause_preset=pause_preset,
            target_lufs=target_lufs,
            favorite=existing.favorite if existing is not None else False,
            published=False,
            deprecated=False,
        )
        return self._reg.upsert_profile(profile), float(duration_sec)

    def patch_voice(self, name: str, payload: VoicePatchRequest) -> VoiceProfile:
        """Apply partial updates and publish/deprecate transitions to an existing profile."""
        current = self._reg.get_profile(name)
        fields = payload.model_fields_set
        updates: dict[str, Any] = {}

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
            updates["tags"] = clean_tags(payload.tags)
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
            ready, err = self._reg.is_ready(candidate)
            if not ready:
                raise VoiceConfigurationError(
                    f"Cannot publish '{current.name}' until it is ready: {err}"
                )
        return self._reg.upsert_profile(candidate)

    async def clip_voice(
        self,
        name: str,
        payload: VoiceClipRequest,
    ) -> tuple[VoiceProfile, float]:
        """Clip a clone voice's reference audio in-place or into a new profile."""
        src_profile = self._reg.get_profile(name)
        if src_profile.mode != "clone":
            raise VoiceConfigurationError(
                "Audio clipping is only supported for 'clone' voices."
            )
        if not src_profile.ref_audio:
            raise VoiceNotFoundError(f"Source voice '{name}' has no reference audio.")
        src_path = self._reg.resolve_ref_audio_path(
            src_profile.ref_audio, src_profile.name
        )
        if not src_path.is_file():
            raise VoiceNotFoundError("Source reference audio file not found.")

        src_raw = await asyncio.to_thread(src_path.read_bytes)
        wav_bytes, duration_sec = await self._mgr.run_in_worker(
            trim_audio_to_reference_wav,
            src_raw,
            "ref.wav",
            payload.start_sec,
            payload.end_sec,
        )

        target_raw = (
            payload.new_name.strip()
            if payload.new_name and payload.new_name.strip()
            else src_profile.name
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
                existing = self._reg.get_profile(cleaned_target)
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
        if payload.ref_text is not None and payload.ref_text.strip():
            final_ref_text: str | None = payload.ref_text.strip()
        elif payload.auto_transcribe:
            final_ref_text = await self._eng.transcribe_wav_bytes(
                wav_bytes, language=src_profile.language
            )
        else:
            final_ref_text = src_profile.ref_text

        rel_path = self._reg.save_reference_audio(cleaned_target, wav_bytes)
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
                        else f"{src_profile.display_name} (Clip)"
                        if src_profile.display_name
                        else cleaned_target
                    )
                ),
                "description": (
                    payload.description.strip()
                    if "description" in fields and payload.description is not None
                    else base.description
                ),
                "tags": (
                    clean_tags(payload.tags)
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
        return self._reg.upsert_profile(updated), float(duration_sec)

    async def duplicate_voice(
        self,
        name: str,
        payload: VoiceDuplicateRequest | None = None,
        *,
        display_name: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        sampling_preset: SamplingPreset | None = None,
        pause_preset: PausePreset | None = None,
        target_lufs: float | None = None,
    ) -> VoiceProfile:
        """Duplicate a voice profile with optional reference trimming and preset overrides."""
        src_profile = self._reg.get_profile(name)

        requested_new_name = (
            payload.new_name.strip()
            if payload and payload.new_name and payload.new_name.strip()
            else None
        )
        if requested_new_name is not None and self._reg.voice_exists(requested_new_name):
            raise VoiceConfigurationError(f"Voice '{requested_new_name}' already exists.")

        trimmed_wav_bytes: bytes | None = None
        resolved_ref_text: str | None = None
        update_ref_text = False
        instruct_override: str | None = None
        update_instruct = False

        if payload is not None:
            has_start = payload.start_sec is not None
            has_end = payload.end_sec is not None
            if has_start != has_end:
                raise VoiceConfigurationError(
                    "Both start_sec and end_sec are required when trimming."
                )

            if has_start and has_end:
                if src_profile.mode != "clone":
                    raise VoiceConfigurationError(
                        "Audio trimming is only supported for 'clone' voices."
                    )
                if not src_profile.ref_audio:
                    raise VoiceNotFoundError(
                        f"Source voice '{name}' has no reference audio."
                    )
                src_path = self._reg.resolve_ref_audio_path(
                    src_profile.ref_audio, src_profile.name
                )
                if not src_path.is_file():
                    raise VoiceNotFoundError("Source reference audio file not found.")
                src_raw = await asyncio.to_thread(src_path.read_bytes)
                trimmed_wav_bytes, _dur = await self._mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    src_raw,
                    "ref.wav",
                    payload.start_sec,
                    payload.end_sec,
                )
                if payload.ref_text is not None and payload.ref_text.strip():
                    resolved_ref_text = payload.ref_text.strip()
                    update_ref_text = True
                elif payload.auto_transcribe:
                    resolved_ref_text = await self._eng.transcribe_wav_bytes(
                        trimmed_wav_bytes, language=src_profile.language
                    )
                    update_ref_text = True
                elif payload.ref_text is not None:
                    resolved_ref_text = None
                    update_ref_text = True
            elif payload.ref_text is not None:
                resolved_ref_text = payload.ref_text.strip() or None
                update_ref_text = True

            if payload.instruct is not None and src_profile.mode == "custom_voice":
                instruct_override = payload.instruct
                update_instruct = True

        duplicated = self._reg.duplicate_profile(
            name,
            new_name=requested_new_name,
            ref_audio_bytes=trimmed_wav_bytes,
            ref_text_override=resolved_ref_text,
            update_ref_text=update_ref_text,
            instruct_override=instruct_override,
            update_instruct=update_instruct,
        )

        override_updates: dict[str, Any] = {}
        if display_name is not None:
            override_updates["display_name"] = display_name.strip()
        if description is not None:
            override_updates["description"] = description.strip()
        if tags is not None:
            override_updates["tags"] = clean_tags(tags)
        if sampling_preset is not None:
            override_updates["sampling_preset"] = sampling_preset
        if pause_preset is not None:
            override_updates["pause_preset"] = pause_preset
        if target_lufs is not None:
            override_updates["target_lufs"] = float(target_lufs)
        if override_updates:
            duplicated = self._reg.upsert_profile(
                duplicated.model_copy(update=override_updates)
            )
        return duplicated
