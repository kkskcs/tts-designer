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

from tts_designer.audio import AudioFormat, AudioProcessingError, convert_to_reference_wav
from tts_designer.config import Settings
from tts_designer.engine import SynthesisCancelledError, TTSEngine
from tts_designer.history import HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.schemas import (
    JobListResponse,
    SpeechJobRequest,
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
    get_base_url: Callable[[], str],
) -> tuple[MCPServer, Starlette]:
    """Build an in-process MCPServer and its Starlette Streamable HTTP ASGI app."""

    def _abs_url(path: str) -> str:
        base = get_base_url().rstrip("/")
        clean = path if path.startswith("/") else f"/{path}"
        return f"{base}{clean}" if base else clean

    mcp = MCPServer(
        "tts-designer",
        instructions=(
            "Local Qwen3-TTS Voice Studio & synthesis server. "
            "Use list_voices and get_voice to discover profiles, get_presets to inspect "
            "sampling/pause/loudness preset values, design_voice to create a new reusable "
            "voice from text instructions, synthesize_speech for short/medium scripts, "
            "start_speech_job + get_speech_job for long scripts with live progress tracking, "
            "list_speech_jobs and cancel_speech_job to inspect or cancel active/queued jobs, "
            "and server_status / unload_models to check state or free RAM."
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
        ready: bool | None = True,
        sort: Literal["newest", "oldest", "name_asc", "name_desc"] = "newest",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List, filter, sort, and paginate configured voice profiles."""
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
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
        instructions: str,
        sample_text: str,
        language: str = "Korean",
        gender: VoiceGender = "female",
        display_name: str = "",
        description: str = "",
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
        """Design a new synthetic voice from instructions and save it as a reusable clone profile."""
        clean_name = name.strip()
        if not _VOICE_NAME_RE.match(clean_name):
            raise ToolError(
                "Invalid voice name. Use 1-48 chars matching ^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$."
            )
        clean_instructions = instructions.strip()
        if not clean_instructions:
            raise ToolError("instructions must not be empty.")
        clean_sample_text = sample_text.strip()
        if not clean_sample_text:
            raise ToolError("sample_text must not be empty.")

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

        try:
            audition_req = SpeechRequest(
                model="qwen3-tts",
                input=clean_sample_text,
                voice="voice-design",
                response_format="wav",
                instructions=clean_instructions,
                language=language,
                gender=gender,
                trim_silence=False,
                normalize_loudness=False,
                auto_chunk=False,
                save_history=False,
            )
            synth = await eng.synthesize(audition_req)
            wav_bytes, duration_sec = await mgr.run_in_worker(
                convert_to_reference_wav, synth.encoded_bytes, "ref.wav"
            )
            rel_path = reg.save_reference_audio(clean_name, wav_bytes)
            profile = VoiceProfile(
                name=clean_name,
                display_name=display_name.strip() or clean_name,
                mode="clone",
                gender=gender,
                language=language,
                ref_audio=rel_path,
                ref_text=clean_sample_text,
                description=description.strip() or clean_instructions,
                tags=list(tags or []),
                sampling_preset=sampling_preset,
                pause_preset=pause_preset,
                target_lufs=target_lufs,
                favorite=existing.favorite if existing is not None else False,
                published=False,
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
        voice: str,
        response_format: AudioFormat = "mp3",
        speed: float = 1.0,
        language: str | None = None,
        instructions: str | None = None,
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
                if track_sync_job_fn is not None:
                    async with track_sync_job_fn(req, with_timings=True) as job:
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
                    )
                    audio_url = _abs_url(f"/v1/jobs/{temp_job_id}/audio")
                    timings_url = _abs_url(f"/v1/jobs/{temp_job_id}/timings")

                result: dict[str, Any] = {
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
            if track_sync_job_fn is not None:
                async with track_sync_job_fn(req_basic, with_timings=False) as job:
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
                )
                audio_url = _abs_url(f"/v1/jobs/{temp_job_id}/audio")
            return {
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

    http_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return mcp, http_app
