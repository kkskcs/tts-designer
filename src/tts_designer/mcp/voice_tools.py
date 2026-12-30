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
from tts_designer.schemas import (
    SpeechRequest,
    VoiceClipRequest,
    VoiceDuplicateRequest,
    VoicePatchRequest,
)
from tts_designer.voice_service import VoiceService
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
    voice_svc = VoiceService(reg, mgr, eng, cfg)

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
                eff_desc = description.strip() or str(meta.get("instructions") or "").strip()
                saved, duration_sec = await voice_svc.save_clone_from_bytes(
                    name=clean_name,
                    raw_bytes=raw_bytes,
                    filename=filename,
                    display_name=display_name,
                    gender=eff_gender,
                    language=eff_language,
                    ref_text=ref_text,
                    fallback_ref_text=str(meta.get("text") or "").strip() or None,
                    description=eff_desc,
                    tags=tags,
                    sampling_preset=sampling_preset,
                    pause_preset=pause_preset,
                    target_lufs=target_lufs,
                    start_sec=start_sec,
                    end_sec=end_sec,
                    auto_transcribe=auto_transcribe,
                    overwrite=overwrite,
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
                    auto_chunk=False,
                    save_history=False,
                )
                synth = await eng.synthesize(audition_req)
                saved, duration_sec = await voice_svc.save_clone_from_bytes(
                    name=clean_name,
                    raw_bytes=synth.encoded_bytes,
                    filename="ref.wav",
                    display_name=display_name,
                    gender=eff_gender,
                    language=eff_language,
                    ref_text=clean_sample_text,
                    description=description.strip() or clean_instructions,
                    tags=tags,
                    sampling_preset=sampling_preset,
                    pause_preset=pause_preset,
                    target_lufs=target_lufs,
                    overwrite=overwrite,
                )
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
        patch_kwargs: dict[str, Any] = {}
        for k, val in (
            ("display_name", display_name),
            ("description", description),
            ("gender", gender),
            ("language", language),
            ("tags", tags),
            ("favorite", favorite),
            ("published", published),
            ("deprecated", deprecated),
            ("sampling_preset", sampling_preset),
            ("pause_preset", pause_preset),
            ("target_lufs", target_lufs),
        ):
            if val is not None:
                patch_kwargs[k] = val
        try:
            patch_req = VoicePatchRequest(**patch_kwargs)
            saved = voice_svc.patch_voice(name, patch_req)
        except (ValidationError, VoiceNotFoundError, VoiceConfigurationError) as exc:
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
            dup_req = VoiceDuplicateRequest(
                new_name=new_name,
                start_sec=start_sec,
                end_sec=end_sec,
                ref_text=ref_text,
                auto_transcribe=auto_transcribe,
            )
            duplicated = await voice_svc.duplicate_voice(
                source_name,
                dup_req,
                display_name=display_name,
                description=description,
                tags=tags,
                sampling_preset=sampling_preset,
                pause_preset=pause_preset,
                target_lufs=target_lufs,
            )
        except (
            ValidationError,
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
        clip_kwargs: dict[str, Any] = {
            "start_sec": start_sec,
            "end_sec": end_sec,
            "new_name": new_name,
            "ref_text": ref_text,
            "auto_transcribe": auto_transcribe,
            "overwrite": overwrite,
        }
        for k, val in (
            ("display_name", display_name),
            ("description", description),
            ("tags", tags),
            ("sampling_preset", sampling_preset),
            ("pause_preset", pause_preset),
            ("target_lufs", target_lufs),
        ):
            if val is not None:
                clip_kwargs[k] = val
        try:
            clip_req = VoiceClipRequest(**clip_kwargs)
            saved, duration_sec = await voice_svc.clip_voice(source_name, clip_req)
        except (
            ValidationError,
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
