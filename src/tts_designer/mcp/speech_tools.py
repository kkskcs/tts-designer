"""MCP tools for synchronous speech synthesis and async speech jobs."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field, ValidationError

from tts_designer.audio import AudioFormat, AudioProcessingError
from tts_designer.engine import SynthesisCancelledError
from tts_designer.mcp.context import MCPToolContext
from tts_designer.schemas import (
    SpeechJobRequest,
    SpeechJobResult,
    SpeechRequest,
    SpeechWithTimingsRequest,
)
from tts_designer.voices import (
    PAUSE_PRESET_HELP,
    SAMPLING_PRESET_HELP,
    TARGET_LUFS_HELP,
    PausePreset,
    SamplingPreset,
    VoiceConfigurationError,
    VoiceGender,
    VoiceNotFoundError,
)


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


def register_speech_tools(mcp: MCPServer, ctx: MCPToolContext) -> None:
    """Register speech synthesis and job management tools on ``mcp``."""
    cfg = ctx.cfg
    eng = ctx.eng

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
                if ctx.track_sync_job_fn is not None:
                    async with ctx.track_sync_job_fn(req, with_timings=True) as job:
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
                            "speaker_similarity": resp.speaker_similarity,
                            "text": resp.text,
                            "words": words_dump,
                        }
                        if should_save:
                            hist_id = ctx.record_mcp_history(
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
                            audio_url = ctx.abs_url(f"/history/{hist_id}/audio")
                            timings_url = ctx.abs_url(f"/admin/history/{hist_id}/timings")
                        else:
                            hist_id = None
                            temp_job_id = ctx.register_temp_audio_fn(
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
                            audio_url = ctx.abs_url(f"/v1/jobs/{temp_job_id}/audio")
                            timings_url = ctx.abs_url(f"/v1/jobs/{temp_job_id}/timings")
                else:
                    resp = await eng.synthesize_with_timings(req)
                    audio_bytes = base64.b64decode(resp.audio_base64)
                    words_dump = [w.model_dump() for w in resp.words]
                    timings_payload = {
                        "voice": resp.voice,
                        "language": resp.language,
                        "duration_sec": resp.duration_sec,
                        "sample_rate": resp.sample_rate,
                        "speaker_similarity": resp.speaker_similarity,
                        "text": resp.text,
                        "words": words_dump,
                    }
                    if should_save:
                        hist_id = ctx.record_mcp_history(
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
                        audio_url = ctx.abs_url(f"/history/{hist_id}/audio")
                        timings_url = ctx.abs_url(f"/admin/history/{hist_id}/timings")
                    else:
                        hist_id = None
                        temp_job_id = ctx.register_temp_audio_fn(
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
                        audio_url = ctx.abs_url(f"/v1/jobs/{temp_job_id}/audio")
                        timings_url = ctx.abs_url(f"/v1/jobs/{temp_job_id}/timings")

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
            if ctx.track_sync_job_fn is not None:
                async with ctx.track_sync_job_fn(req_basic, with_timings=False) as job:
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
                        hist_id = ctx.record_mcp_history(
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
                        audio_url = ctx.abs_url(f"/history/{hist_id}/audio")
                    else:
                        hist_id = None
                        temp_job_id = ctx.register_temp_audio_fn(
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
                        audio_url = ctx.abs_url(f"/v1/jobs/{temp_job_id}/audio")
            else:
                synth = await eng.synthesize(req_basic)
                if should_save:
                    hist_id = ctx.record_mcp_history(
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
                    audio_url = ctx.abs_url(f"/history/{hist_id}/audio")
                else:
                    hist_id = None
                    temp_job_id = ctx.register_temp_audio_fn(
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
                    audio_url = ctx.abs_url(f"/v1/jobs/{temp_job_id}/audio")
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

        job = ctx.start_job_fn(job_req)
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
        job_resp = ctx.get_job_response_fn(job_id)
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
    async def list_speech_jobs(
        include_recent: bool = False,
        limit: int = 20,
        ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """List currently running and queued speech synthesis jobs across Studio, HTTP API, and MCP."""
        if ctx.list_jobs_fn is None:
            raise ToolError("Job listing is not configured.")
        return ctx.list_jobs_fn(include_recent, limit, ids).model_dump(exclude_none=False)

    @mcp.tool()
    async def cancel_speech_job(
        job_id: str,
    ) -> dict[str, Any]:
        """Cancel a queued or running speech synthesis job by job_id."""
        if ctx.cancel_job_fn is None:
            raise ToolError("Job cancellation is not configured.")
        res = ctx.cancel_job_fn(job_id)
        if res is None:
            raise ToolError(f"Job '{job_id}' not found.")
        return res.model_dump(exclude_none=False)
