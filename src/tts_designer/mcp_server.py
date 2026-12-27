"""Server-embedded Streamable HTTP MCP server for tts-designer."""

from __future__ import annotations

import base64
import re
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field, ValidationError
from starlette.applications import Starlette

from tts_designer.audio import (
    AudioFormat,
    AudioProcessingError,
    convert_to_reference_wav,
    trim_audio_to_reference_wav,
)
from tts_designer.config import Settings
from tts_designer.engine import SynthesisCancelledError, TTSEngine
from tts_designer.history import HistorySource, HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.schemas import (
    JobListResponse,
    SpeechJobRequest,
    SpeechJobResult,
    SpeechJobStatusResponse,
    SpeechRequest,
    SpeechWithTimingsRequest,
    SynthesisPresetsResponse,
)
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
    VoiceRegistry,
    validate_voice_name,
)

_VOICE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


def create_embedded_mcp_server(
    *,
    cfg: Settings,
    mgr: ModelManager,
    reg: VoiceRegistry,
    eng: TTSEngine,
    hist_store: HistoryStore,
    start_job_fn: Callable[[SpeechJobRequest], Any],
    register_temp_audio_fn: Callable[..., str],
    get_job_response_fn: Callable[[str], SpeechJobStatusResponse | None],
    list_jobs_fn: Callable[[bool], JobListResponse] | None = None,
    cancel_job_fn: Callable[[str], SpeechJobStatusResponse | None] | None = None,
    track_sync_job_fn: Callable[..., AsyncIterator[Any]] | None = None,
    get_presets_fn: Callable[[], SynthesisPresetsResponse] | None = None,
    resolve_generation_audio_fn: Callable[[str | None, str | None], tuple[bytes, str, dict[str, Any]]] | None = None,
    get_base_url: Callable[[], str],
) -> tuple[MCPServer, Starlette]:
    """Build an in-process MCPServer and its Starlette Streamable HTTP ASGI app."""

    def _abs_url(path: str) -> str:
        base = get_base_url().rstrip("/")
        clean = path if path.startswith("/") else f"/{path}"
        return f"{base}{clean}" if base else clean

    def _clean_tags(raw_tags: list[str] | None) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for t in raw_tags or []:
            cleaned = str(t).strip().lstrip("#")
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                out.append(cleaned)
        return out

    mcp = MCPServer(
        "tts-designer",
        instructions=(
            "Local Qwen3-TTS Voice Studio & synthesis server. "
            "Recommended voice-creation workflow (Audition -> Listen -> Clone): "
            "1) Audition candidates without polluting profiles using synthesize_speech(voice='voice-design', save_history=False, instructions=..., text=...), "
            "writing instructions in English with explicit gender/register first (e.g. 'Young adult Korean male, resonant baritone-tenor, bright upbeat delivery, zero laughter or sighs') "
            "and a comma-joined single flowing sentence of 12-15s (max 18s) so periods do not trigger inter-sentence sighs. "
            "2) Listen to the returned audio_url; repeat until clean and accurate. "
            "3) Lock the exact winning audio as a reusable clone profile via design_voice(name=..., source_job_id=...) (or source_history_id), "
            "avoiding tight mid-speech cuts right against a final syllable (leave tail margin or keep a clean full take), then verify with one short synthesize_speech listen check. "
            "Presets (sampling_preset, pause_preset, target_lufs) are OPTIONAL: leave them unset (null) on general-purpose profiles so callers can choose different effects per request, "
            "and bind presets only when tailoring a profile to a specific format (e.g. Shorts or Documentary). "
            "You can also discover profiles (list_voices, get_voice), inspect presets (get_presets), update/publish/deprecate/duplicate/clip profiles "
            "(update_voice, deprecate_voice, duplicate_voice, clip_voice), browse Generation History (list_history), "
            "run short or long synthesis (synthesize_speech, start_speech_job, get_speech_job, list_speech_jobs, cancel_speech_job), "
            "and check or unload models (server_status, unload_models)."
        ),
    )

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
                        _abs_url(f"/voices/{profile.name}/sample") if has_ref else None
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
                _abs_url(f"/voices/{profile.name}/sample") if has_ref else None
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
        if not _VOICE_NAME_RE.match(clean_name):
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
                if resolve_generation_audio_fn is None:
                    raise ToolError("Resolving audio from job/history is not configured.")
                has_start = start_sec is not None
                has_end = end_sec is not None
                if has_start != has_end:
                    raise ToolError("Both start_sec and end_sec are required when trimming.")

                raw_bytes, filename, meta = resolve_generation_audio_fn(
                    source_job_id, source_history_id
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
                tags=_clean_tags(tags),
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
            "sample_audio_url": _abs_url(f"/voices/{saved.name}/sample"),
        }

    def _build_speech_kwargs(
        *,
        text: str,
        voice: str,
        response_format: AudioFormat,
        speed: float,
        language: str | None,
        instructions: str | None,
        gender: VoiceGender | None,
        sampling_preset: SamplingPreset | None,
        pause_preset: PausePreset | None,
        target_lufs: float | None,
        normalize_text: bool | None,
        trim_silence: bool | None,
        normalize_loudness: bool | None,
        auto_chunk: bool | None,
        save_history: bool | None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": "qwen3-tts",
            "input": text,
            "voice": voice,
            "response_format": response_format,
            "speed": speed,
            "save_history": save_history,
        }
        optional: dict[str, Any] = {
            "language": language,
            "instructions": instructions,
            "gender": gender,
            "sampling_preset": sampling_preset,
            "pause_preset": pause_preset,
            "target_lufs": target_lufs,
            "normalize_text": normalize_text,
            "trim_silence": trim_silence,
            "normalize_loudness": normalize_loudness,
            "auto_chunk": auto_chunk,
        }
        for k, v in optional.items():
            if v is not None:
                kwargs[k] = v
        return kwargs

    def _record_mcp_history(
        *,
        req: SpeechRequest,
        voice: str,
        audio_bytes: bytes,
        audio_format: AudioFormat,
        duration_sec: float,
        sample_rate: int,
        language: str,
        timings_payload: dict[str, Any] | None = None,
        speaker_similarity: float | None = None,
        generation_time_sec: float | None = None,
        chunk_count: int = 1,
        request_params: dict[str, Any] | None = None,
    ) -> str:
        is_vd = req.voice.strip().lower() in ("voice-design", "__voice_design__")
        resolved_gender = req.gender
        if is_vd:
            voice_label = "VoiceDesign"
        else:
            try:
                p = reg.get_profile(voice)
                voice_label = p.display_name or p.name
                if resolved_gender is None:
                    resolved_gender = p.gender
            except VoiceNotFoundError:
                voice_label = voice
        item = hist_store.add_entry(
            source="mcp",
            voice=voice,
            voice_label=voice_label,
            is_voice_design=is_vd,
            voice_design_engine=None,
            gender=resolved_gender,
            language=language,
            instructions=req.instructions,
            text=req.input,
            response_format=audio_format,
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            audio_bytes=audio_bytes,
            timings_payload=timings_payload,
            speaker_similarity=speaker_similarity,
            generation_time_sec=generation_time_sec,
            chunk_count=chunk_count,
            request_params=request_params,
        )
        return item.id

    @mcp.tool()
    async def synthesize_speech(
        text: str,
        voice: Annotated[
            str,
            Field(
                description=(
                    "Voice profile ID, or 'voice-design' to audition a new voice from instructions "
                    "(use save_history=False while auditioning, listen to audio_url, then pass the returned job_id to design_voice(source_job_id=...))."
                )
            ),
        ],
        response_format: AudioFormat = "mp3",
        speed: float = 1.0,
        language: str | None = None,
        instructions: Annotated[
            str | None,
            Field(
                description=(
                    "Style/delivery instructions (required when voice='voice-design'). "
                    "Tip: English acoustic descriptions with explicit gender & register first "
                    "(e.g. 'Young adult Korean male, warm baritone, zero laughter or sighs') lock voice character reliably."
                )
            ),
        ] = None,
        gender: VoiceGender | None = None,
        with_timings: bool = False,
        include_words: bool = True,
        whisper_language: str | None = None,
        sampling_preset: Annotated[
            SamplingPreset | None, Field(description=SAMPLING_PRESET_HELP)
        ] = None,
        pause_preset: Annotated[
            PausePreset | None, Field(description=PAUSE_PRESET_HELP)
        ] = None,
        target_lufs: Annotated[
            float | None, Field(description=TARGET_LUFS_HELP)
        ] = None,
        normalize_text: bool | None = None,
        trim_silence: bool | None = None,
        normalize_loudness: bool | None = None,
        auto_chunk: bool | None = None,
        save_history: bool | None = None,
    ) -> dict[str, Any]:
        """Synthesize speech synchronously and return downloadable audio_url/timings_url."""
        should_save = (
            save_history if save_history is not None else cfg.record_external_history
        )
        kwargs = _build_speech_kwargs(
            text=text,
            voice=voice,
            response_format=response_format,
            speed=speed,
            language=language,
            instructions=instructions,
            gender=gender,
            sampling_preset=sampling_preset,
            pause_preset=pause_preset,
            target_lufs=target_lufs,
            normalize_text=normalize_text,
            trim_silence=trim_silence,
            normalize_loudness=normalize_loudness,
            auto_chunk=auto_chunk,
            save_history=should_save,
        )
        try:
            if with_timings:
                if whisper_language is not None:
                    kwargs["whisper_language"] = whisper_language
                req = SpeechWithTimingsRequest(**kwargs)
                tracked_job_id: str | None = None
                if track_sync_job_fn is not None:
                    async with track_sync_job_fn(req, with_timings=True) as job:
                        tracked_job_id = job.job_id

                        def _on_acquire() -> None:
                            if not job.cancel_event.is_set():
                                job.status = "running"
                                job.started_at = datetime.now(timezone.utc).isoformat()

                        resp = await eng.synthesize_with_timings(
                            req,
                            cancel_event=job.cancel_event,
                            cancel_waiter=job.cancel_async_event,
                            on_acquire=_on_acquire,
                            chunk_callbacks=getattr(job, "chunk_callbacks", None),
                        )
                        audio_bytes = base64.b64decode(resp.audio_base64)
                        words_dump = [w.model_dump() for w in resp.words]
                        timings_payload = {
                            "voice": resp.voice,
                            "language": resp.language,
                            "duration_sec": resp.duration_sec,
                            "sample_rate": resp.sample_rate,
                            "text": resp.text,
                            "words": words_dump,
                        }
                        if should_save:
                            hist_id = _record_mcp_history(
                                req=req,
                                voice=resp.voice,
                                audio_bytes=audio_bytes,
                                audio_format=resp.format,
                                duration_sec=resp.duration_sec,
                                sample_rate=resp.sample_rate,
                                language=resp.language,
                                timings_payload=timings_payload,
                                speaker_similarity=resp.speaker_similarity,
                                generation_time_sec=resp.generation_time_sec,
                                chunk_count=resp.chunk_count,
                                request_params=resp.request_params,
                            )
                            job.result = SpeechJobResult(
                                voice=resp.voice,
                                language=resp.language,
                                format=resp.format,
                                sample_rate=resp.sample_rate,
                                duration_sec=resp.duration_sec,
                                text=resp.text,
                                history_id=hist_id,
                                speaker_similarity=resp.speaker_similarity,
                                chunk_count=resp.chunk_count,
                                generation_time_sec=resp.generation_time_sec,
                                words=resp.words,
                            )
                            audio_url = _abs_url(f"/history/{hist_id}/audio")
                            timings_url = _abs_url(f"/admin/history/{hist_id}/timings")
                        else:
                            hist_id = None
                            temp_job_id = register_temp_audio_fn(
                                voice=resp.voice,
                                language=resp.language,
                                audio_format=resp.format,
                                sample_rate=resp.sample_rate,
                                duration_sec=resp.duration_sec,
                                text=resp.text,
                                audio_bytes=audio_bytes,
                                timings_payload=timings_payload,
                                speaker_similarity=resp.speaker_similarity,
                                chunk_count=resp.chunk_count,
                                generation_time_sec=resp.generation_time_sec,
                                words=resp.words,
                                gender=req.gender,
                                instructions=req.instructions,
                            )
                            tracked_job_id = temp_job_id
                            audio_url = _abs_url(f"/v1/jobs/{temp_job_id}/audio")
                            timings_url = _abs_url(f"/v1/jobs/{temp_job_id}/timings")
                else:
                    resp = await eng.synthesize_with_timings(req)
                    audio_bytes = base64.b64decode(resp.audio_base64)
                    words_dump = [w.model_dump() for w in resp.words]
                    timings_payload = {
                        "voice": resp.voice,
                        "language": resp.language,
                        "duration_sec": resp.duration_sec,
                        "sample_rate": resp.sample_rate,
                        "text": resp.text,
                        "words": words_dump,
                    }
                    if should_save:
                        hist_id = _record_mcp_history(
                            req=req,
                            voice=resp.voice,
                            audio_bytes=audio_bytes,
                            audio_format=resp.format,
                            duration_sec=resp.duration_sec,
                            sample_rate=resp.sample_rate,
                            language=resp.language,
                            timings_payload=timings_payload,
                            speaker_similarity=resp.speaker_similarity,
                            generation_time_sec=resp.generation_time_sec,
                            chunk_count=resp.chunk_count,
                            request_params=resp.request_params,
                        )
                        audio_url = _abs_url(f"/history/{hist_id}/audio")
                        timings_url = _abs_url(f"/admin/history/{hist_id}/timings")
                    else:
                        hist_id = None
                        temp_job_id = register_temp_audio_fn(
                            voice=resp.voice,
                            language=resp.language,
                            audio_format=resp.format,
                            sample_rate=resp.sample_rate,
                            duration_sec=resp.duration_sec,
                            text=resp.text,
                            audio_bytes=audio_bytes,
                            timings_payload=timings_payload,
                            speaker_similarity=resp.speaker_similarity,
                            chunk_count=resp.chunk_count,
                            generation_time_sec=resp.generation_time_sec,
                            words=resp.words,
                            gender=req.gender,
                            instructions=req.instructions,
                        )
                        tracked_job_id = temp_job_id
                        audio_url = _abs_url(f"/v1/jobs/{temp_job_id}/audio")
                        timings_url = _abs_url(f"/v1/jobs/{temp_job_id}/timings")

                result: dict[str, Any] = {
                    "job_id": tracked_job_id,
                    "history_id": hist_id,
                    "audio_url": audio_url,
                    "timings_url": timings_url,
                    "format": resp.format,
                    "sample_rate": resp.sample_rate,
                    "duration_sec": resp.duration_sec,
                    "generation_time_sec": resp.generation_time_sec,
                    "bytes_size": len(audio_bytes),
                    "voice": resp.voice,
                    "language": resp.language,
                    "chunk_count": resp.chunk_count,
                    "speaker_similarity": resp.speaker_similarity,
                    "word_count": len(words_dump),
                }
                if include_words:
                    result["words"] = words_dump
                return result

            req_basic = SpeechRequest(**kwargs)
            tracked_basic_job_id: str | None = None
            if track_sync_job_fn is not None:
                async with track_sync_job_fn(req_basic, with_timings=False) as job:
                    tracked_basic_job_id = job.job_id

                    def _on_acquire_basic() -> None:
                        if not job.cancel_event.is_set():
                            job.status = "running"
                            job.started_at = datetime.now(timezone.utc).isoformat()

                    synth = await eng.synthesize(
                        req_basic,
                        cancel_event=job.cancel_event,
                        cancel_waiter=job.cancel_async_event,
                        on_acquire=_on_acquire_basic,
                        chunk_callbacks=getattr(job, "chunk_callbacks", None),
                    )
                    if should_save:
                        hist_id = _record_mcp_history(
                            req=req_basic,
                            voice=synth.voice,
                            audio_bytes=synth.encoded_bytes,
                            audio_format=synth.audio_format,
                            duration_sec=synth.duration_sec,
                            sample_rate=synth.sample_rate,
                            language=synth.language,
                            speaker_similarity=synth.speaker_similarity,
                            generation_time_sec=synth.generation_time_sec,
                            chunk_count=synth.chunk_count,
                            request_params=synth.request_params,
                        )
                        job.result = SpeechJobResult(
                            voice=synth.voice,
                            language=synth.language,
                            format=synth.audio_format,
                            sample_rate=synth.sample_rate,
                            duration_sec=synth.duration_sec,
                            text=req_basic.input,
                            history_id=hist_id,
                            speaker_similarity=synth.speaker_similarity,
                            chunk_count=synth.chunk_count,
                            generation_time_sec=synth.generation_time_sec,
                        )
                        audio_url = _abs_url(f"/history/{hist_id}/audio")
                    else:
                        hist_id = None
                        temp_job_id = register_temp_audio_fn(
                            voice=synth.voice,
                            language=synth.language,
                            audio_format=synth.audio_format,
                            sample_rate=synth.sample_rate,
                            duration_sec=synth.duration_sec,
                            text=req_basic.input,
                            audio_bytes=synth.encoded_bytes,
                            speaker_similarity=synth.speaker_similarity,
                            chunk_count=synth.chunk_count,
                            generation_time_sec=synth.generation_time_sec,
                            gender=req_basic.gender,
                            instructions=req_basic.instructions,
                        )
                        tracked_basic_job_id = temp_job_id
                        audio_url = _abs_url(f"/v1/jobs/{temp_job_id}/audio")
            else:
                synth = await eng.synthesize(req_basic)
                if should_save:
                    hist_id = _record_mcp_history(
                        req=req_basic,
                        voice=synth.voice,
                        audio_bytes=synth.encoded_bytes,
                        audio_format=synth.audio_format,
                        duration_sec=synth.duration_sec,
                        sample_rate=synth.sample_rate,
                        language=synth.language,
                        speaker_similarity=synth.speaker_similarity,
                        generation_time_sec=synth.generation_time_sec,
                        chunk_count=synth.chunk_count,
                        request_params=synth.request_params,
                    )
                    audio_url = _abs_url(f"/history/{hist_id}/audio")
                else:
                    hist_id = None
                    temp_job_id = register_temp_audio_fn(
                        voice=synth.voice,
                        language=synth.language,
                        audio_format=synth.audio_format,
                        sample_rate=synth.sample_rate,
                        duration_sec=synth.duration_sec,
                        text=req_basic.input,
                        audio_bytes=synth.encoded_bytes,
                        speaker_similarity=synth.speaker_similarity,
                        chunk_count=synth.chunk_count,
                        generation_time_sec=synth.generation_time_sec,
                        gender=req_basic.gender,
                        instructions=req_basic.instructions,
                    )
                    tracked_basic_job_id = temp_job_id
                    audio_url = _abs_url(f"/v1/jobs/{temp_job_id}/audio")
            return {
                "job_id": tracked_basic_job_id,
                "history_id": hist_id,
                "audio_url": audio_url,
                "timings_url": None,
                "format": synth.audio_format,
                "sample_rate": synth.sample_rate,
                "duration_sec": synth.duration_sec,
                "generation_time_sec": synth.generation_time_sec,
                "bytes_size": len(synth.encoded_bytes),
                "voice": synth.voice,
                "language": synth.language,
                "chunk_count": synth.chunk_count,
                "speaker_similarity": synth.speaker_similarity,
            }
        except (
            SynthesisCancelledError,
            ValidationError,
            VoiceNotFoundError,
            VoiceConfigurationError,
            AudioProcessingError,
        ) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool()
    async def start_speech_job(
        text: str,
        voice: str,
        response_format: AudioFormat = "mp3",
        speed: float = 1.0,
        language: str | None = None,
        instructions: str | None = None,
        gender: VoiceGender | None = None,
        with_timings: bool = False,
        whisper_language: str | None = None,
        sampling_preset: Annotated[
            SamplingPreset | None, Field(description=SAMPLING_PRESET_HELP)
        ] = None,
        pause_preset: Annotated[
            PausePreset | None, Field(description=PAUSE_PRESET_HELP)
        ] = None,
        target_lufs: Annotated[
            float | None, Field(description=TARGET_LUFS_HELP)
        ] = None,
        normalize_text: bool | None = None,
        trim_silence: bool | None = None,
        normalize_loudness: bool | None = None,
        auto_chunk: bool | None = None,
        save_history: bool | None = None,
    ) -> dict[str, Any]:
        """Start an async speech synthesis job for long scripts; poll with get_speech_job."""
        kwargs = _build_speech_kwargs(
            text=text,
            voice=voice,
            response_format=response_format,
            speed=speed,
            language=language,
            instructions=instructions,
            gender=gender,
            sampling_preset=sampling_preset,
            pause_preset=pause_preset,
            target_lufs=target_lufs,
            normalize_text=normalize_text,
            trim_silence=trim_silence,
            normalize_loudness=normalize_loudness,
            auto_chunk=auto_chunk,
            save_history=save_history,
        )
        kwargs["with_timings"] = with_timings
        if whisper_language is not None:
            kwargs["whisper_language"] = whisper_language
        try:
            job_req = SpeechJobRequest(**kwargs)
        except ValidationError as exc:
            raise ToolError(str(exc)) from exc

        job = start_job_fn(job_req)
        return {
            "job_id": job.job_id,
            "status": job.status,
            "created_at": job.created_at,
        }

    @mcp.tool()
    async def get_speech_job(
        job_id: str,
        include_words: bool = True,
    ) -> dict[str, Any]:
        """Get async speech job status, live progress, and completed audio_url/timings_url."""
        job_resp = get_job_response_fn(job_id)
        if job_resp is None:
            raise ToolError(f"Job '{job_id}' not found.")

        payload = job_resp.model_dump(exclude_none=False)
        res = payload.get("result")
        if isinstance(res, dict):
            words = res.get("words")
            if isinstance(words, list):
                res["word_count"] = len(words)
                if not include_words:
                    res.pop("words", None)
        return payload

    @mcp.tool()
    async def get_presets() -> dict[str, Any]:
        """List built-in sampling, pause, and loudness presets with exact numeric values and current server defaults."""
        if get_presets_fn is None:
            raise ToolError("Presets listing is not configured.")
        return get_presets_fn().model_dump()

    @mcp.tool()
    async def list_speech_jobs(
        include_recent: bool = False,
    ) -> dict[str, Any]:
        """List currently running and queued speech synthesis jobs across Studio, HTTP API, and MCP."""
        if list_jobs_fn is None:
            raise ToolError("Job listing is not configured.")
        return list_jobs_fn(include_recent).model_dump(exclude_none=False)

    @mcp.tool()
    async def cancel_speech_job(
        job_id: str,
    ) -> dict[str, Any]:
        """Cancel a queued or running speech synthesis job by job_id."""
        if cancel_job_fn is None:
            raise ToolError("Job cancellation is not configured.")
        res = cancel_job_fn(job_id)
        if res is None:
            raise ToolError(f"Job '{job_id}' not found.")
        return res.model_dump(exclude_none=False)

    @mcp.tool()
    async def server_status() -> dict[str, Any]:
        """Check tts-designer server health, active synthesis stage/progress, and loaded models."""
        st = mgr.status()
        return {
            "status": "ok",
            "loaded_tts_model": st.loaded_tts_model,
            "whisper_loaded": st.whisper_loaded,
            "busy": st.busy,
            "idle_seconds": st.idle_seconds,
            "idle_timeout_seconds": cfg.idle_timeout_seconds,
            "stage": st.stage,
            "detail": st.detail,
            "active_model_id": st.active_model_id,
            "progress": st.progress,
            "elapsed_seconds": st.elapsed_seconds,
            "queued_requests": st.queued_requests,
            "unload_pending": st.unload_pending,
            "unload_in_seconds": st.unload_in_seconds,
        }

    @mcp.tool()
    async def unload_models(
        mode: Literal["now", "if_idle"] = "now",
        grace_seconds: float = 5.0,
    ) -> dict[str, Any]:
        """Unload cached TTS and Whisper models from RAM immediately or after idle grace."""
        return await mgr.request_unload(
            mode=mode,
            grace_seconds=grace_seconds,
            reason="mcp_unload",
        )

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
            updates["tags"] = _clean_tags(tags)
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
                trimmed_wav_bytes, _dur = await mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    src_path.read_bytes(),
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
                override_updates["tags"] = _clean_tags(tags)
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
                _abs_url(f"/voices/{duplicated.name}/sample") if has_ref else None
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

            wav_bytes, duration_sec = await mgr.run_in_worker(
                trim_audio_to_reference_wav,
                src_path.read_bytes(),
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
                    "tags": _clean_tags(tags) if tags is not None else list(base.tags),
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
            "sample_audio_url": _abs_url(f"/voices/{saved.name}/sample"),
        }

    @mcp.tool()
    async def list_history(
        limit: int = 20,
        offset: int = 0,
        q: str | None = None,
        voice: str | None = None,
        source: HistorySource | None = None,
        response_format: AudioFormat | None = None,
        has_timings: bool | None = None,
    ) -> dict[str, Any]:
        """List and search Generation History (read-only) across Studio, API, and MCP."""
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        items, total = hist_store.query_items(
            limit=safe_limit,
            offset=safe_offset,
            q=q,
            voice=voice,
            source=source,
            response_format=response_format,
            has_timings=has_timings,
        )
        return {
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "has_more": (safe_offset + len(items)) < total,
            "counts": hist_store.count_by_source(),
            "items": [
                {
                    "id": item.id,
                    "created_at": item.created_at,
                    "source": item.source,
                    "voice": item.voice,
                    "voice_label": item.voice_label,
                    "gender": item.gender,
                    "language": item.language,
                    "text": item.text,
                    "response_format": item.response_format,
                    "duration_sec": item.duration_sec,
                    "generation_time_sec": item.generation_time_sec,
                    "chunk_count": item.chunk_count,
                    "speaker_similarity": item.speaker_similarity,
                    "has_timings": item.has_timings,
                    "audio_url": _abs_url(f"/v1/history/{item.id}/audio"),
                    "timings_url": (
                        _abs_url(f"/v1/history/{item.id}/timings")
                        if item.has_timings
                        else None
                    ),
                }
                for item in items
            ],
        }

    http_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return mcp, http_app
