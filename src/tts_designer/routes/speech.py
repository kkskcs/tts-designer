"""Speech synthesis, status, model unloading, and transcription HTTP routes."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, Response, UploadFile, status

from tts_designer.audio import (
    MEDIA_TYPES,
    AudioProcessingError,
    trim_audio_to_reference_wav,
)
from tts_designer.engine import SynthesisCancelledError
from tts_designer.routes import AppContext
from tts_designer.schemas import (
    ActivityLogItem,
    ActivityResponse,
    HealthResponse,
    ModelCard,
    ModelsResponse,
    SpeechJobResult,
    SpeechRequest,
    SpeechWithTimingsRequest,
    SpeechWithTimingsResponse,
    SynthesisPresetsResponse,
    TranscribeResponse,
    UnloadRequest,
    UnloadResponse,
)
from tts_designer.voices import VoiceConfigurationError, VoiceNotFoundError


def register_speech_routes(application: FastAPI, ctx: AppContext) -> None:
    """Register TTS synthesis, status, presets, unload, and transcribe routes."""
    cfg = ctx.cfg
    mgr = ctx.mgr
    eng = ctx.eng
    job_store = ctx.job_store
    active_backend = ctx.active_backend

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["TTS API"],
        summary="Server health, queue, and memory status",
    )
    @application.get(
        "/v1/status",
        response_model=HealthResponse,
        tags=["TTS API"],
        summary="Server health, queue, and memory status",
    )
    async def health() -> HealthResponse:
        st = mgr.status()
        return HealthResponse(
            status="ok",
            loaded_tts_model=st.loaded_tts_model,
            whisper_loaded=st.whisper_loaded,
            busy=st.busy,
            idle_seconds=st.idle_seconds,
            idle_timeout_seconds=st.idle_timeout_seconds,
            stage=st.stage,
            detail=st.detail,
            active_model_id=st.active_model_id,
            progress=st.progress,
            elapsed_seconds=st.elapsed_seconds,
            queued_requests=st.queued_requests,
            unload_pending=st.unload_pending,
            unload_in_seconds=st.unload_in_seconds,
            voices_revision=ctx.reg.revision,
        )

    @application.get(
        "/admin/activity",
        response_model=ActivityResponse,
        include_in_schema=False,
    )
    async def admin_activity() -> ActivityResponse:
        st = mgr.status()
        logs = [
            ActivityLogItem(time=entry.time, stage=entry.stage, message=entry.message)
            for entry in mgr.get_logs()
        ]
        cached_models = {
            "custom_voice": mgr.is_model_cached(cfg.tts_custom_voice_model),
            "base": mgr.is_model_cached(cfg.tts_base_model),
            "voice_design": mgr.is_model_cached(cfg.tts_voice_design_model),
            "whisper": mgr.is_model_cached(cfg.whisper_model),
        }
        return ActivityResponse(
            status="ok",
            busy=st.busy,
            stage=st.stage,
            detail=st.detail,
            active_model_id=st.active_model_id,
            progress=st.progress,
            elapsed_seconds=st.elapsed_seconds,
            loaded_tts_model=st.loaded_tts_model,
            whisper_loaded=st.whisper_loaded,
            idle_seconds=st.idle_seconds,
            idle_timeout_seconds=st.idle_timeout_seconds,
            logs=logs,
            cached_models=cached_models,
            queued_requests=st.queued_requests,
            unload_pending=st.unload_pending,
            unload_in_seconds=st.unload_in_seconds,
            voices_revision=ctx.reg.revision,
        )

    @application.get(
        "/v1/presets",
        response_model=SynthesisPresetsResponse,
        tags=["TTS API"],
        summary="List built-in sampling, pause, and loudness presets with numeric values and server defaults",
    )
    async def list_presets() -> SynthesisPresetsResponse:
        return ctx.build_presets_response()

    @application.get(
        "/v1/models",
        response_model=ModelsResponse,
        tags=["TTS API"],
        summary="List available TTS model identifiers",
    )
    async def list_models() -> ModelsResponse:
        return ModelsResponse(
            data=[
                ModelCard(id="qwen3-tts", owned_by=active_backend.owned_by),
                ModelCard(id="qwen3-tts-custom-voice", owned_by=active_backend.owned_by),
                ModelCard(id="qwen3-tts-base", owned_by=active_backend.owned_by),
                ModelCard(id="qwen3-tts-voice-design", owned_by=active_backend.owned_by),
                ModelCard(id=cfg.tts_custom_voice_model, owned_by=active_backend.owned_by),
                ModelCard(id=cfg.tts_base_model, owned_by=active_backend.owned_by),
                ModelCard(id=cfg.tts_voice_design_model, owned_by=active_backend.owned_by),
            ]
        )

    @application.post(
        "/v1/audio/speech",
        tags=["TTS API"],
        summary="Synthesize speech audio (OpenAI-compatible)",
        responses={
            200: {
                "description": "Encoded audio stream",
                "headers": {
                    "X-Audio-Duration": {
                        "description": "Audio duration in seconds",
                        "schema": {"type": "string"},
                    },
                    "X-Audio-Sample-Rate": {
                        "description": "Output sample rate in Hz",
                        "schema": {"type": "string"},
                    },
                    "X-Resolved-Voice": {
                        "description": "Resolved voice profile ID",
                        "schema": {"type": "string"},
                    },
                    "X-History-Id": {
                        "description": "Saved history ID when save_history=true",
                        "schema": {"type": "string"},
                    },
                    "X-Speaker-Similarity": {
                        "description": "Calibrated speaker similarity score between reference and cloned voice (0.0 to 1.0)",
                        "schema": {"type": "string"},
                    },
                },
            }
        },
    )
    async def create_speech(request: SpeechRequest) -> Response:
        try:
            async with job_store.track_sync_job(request, source="api", with_timings=False) as job:
                def _on_acquire() -> None:
                    if not job.cancel_event.is_set():
                        job.status = "running"
                        job.started_at = datetime.now(timezone.utc).isoformat()

                result = await eng.synthesize(
                    request,
                    cancel_event=job.cancel_event,
                    cancel_waiter=job.cancel_async_event,
                    on_acquire=_on_acquire,
                    chunk_callbacks=job.chunk_callbacks,
                )
        except SynthesisCancelledError as exc:
            raise HTTPException(status_code=499, detail=str(exc)) from exc
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except AudioProcessingError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
            ) from exc

        hist_id = ctx.record_history(
            request,
            voice=result.voice,
            audio_bytes=result.encoded_bytes,
            audio_format=result.audio_format,
            duration_sec=result.duration_sec,
            sample_rate=result.sample_rate,
            language=request.language or cfg.default_language,
            speaker_similarity=result.speaker_similarity,
            generation_time_sec=result.generation_time_sec,
            chunk_count=result.chunk_count,
            request_params=result.request_params,
        )
        job.audio_bytes = None if hist_id else result.encoded_bytes
        job.result = SpeechJobResult(
            voice=result.voice,
            language=result.language,
            format=result.audio_format,
            sample_rate=result.sample_rate,
            duration_sec=result.duration_sec,
            text=request.input,
            history_id=hist_id,
            speaker_similarity=result.speaker_similarity,
            chunk_count=result.chunk_count,
            generation_time_sec=result.generation_time_sec,
        )
        headers = {
            "X-Audio-Duration": f"{result.duration_sec:.3f}",
            "X-Audio-Sample-Rate": str(result.sample_rate),
            "X-Resolved-Voice": result.voice,
            "X-Chunk-Count": str(result.chunk_count),
            "X-Job-Id": job.job_id,
        }
        if result.generation_time_sec is not None:
            headers["X-Generation-Time"] = f"{result.generation_time_sec:.3f}"
        if hist_id:
            headers["X-History-Id"] = hist_id
        if result.speaker_similarity is not None:
            headers["X-Speaker-Similarity"] = f"{result.speaker_similarity:.4f}"

        return Response(
            content=result.encoded_bytes,
            media_type=MEDIA_TYPES[result.audio_format],
            headers=headers,
        )

    @application.post(
        "/v1/audio/speech-with-timings",
        response_model=SpeechWithTimingsResponse,
        tags=["TTS API"],
        summary="Synthesize speech with Whisper word-level timestamps",
    )
    async def create_speech_with_timings(
        request: SpeechWithTimingsRequest,
    ) -> SpeechWithTimingsResponse:
        try:
            async with job_store.track_sync_job(request, source="api", with_timings=True) as job:
                def _on_acquire() -> None:
                    if not job.cancel_event.is_set():
                        job.status = "running"
                        job.started_at = datetime.now(timezone.utc).isoformat()

                resp = await eng.synthesize_with_timings(
                    request,
                    cancel_event=job.cancel_event,
                    cancel_waiter=job.cancel_async_event,
                    on_acquire=_on_acquire,
                    chunk_callbacks=job.chunk_callbacks,
                )
        except SynthesisCancelledError as exc:
            raise HTTPException(status_code=499, detail=str(exc)) from exc
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except AudioProcessingError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
            ) from exc

        audio_bytes = base64.b64decode(resp.audio_base64)
        timings_payload = {
            "voice": resp.voice,
            "language": resp.language,
            "duration_sec": resp.duration_sec,
            "sample_rate": resp.sample_rate,
            "speaker_similarity": resp.speaker_similarity,
            "text": resp.text,
            "words": [w.model_dump() for w in resp.words],
        }
        hist_id = ctx.record_history(
            request,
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
        job.audio_bytes = None if hist_id else audio_bytes
        job.timings_payload = timings_payload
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
        return resp.model_copy(update={"job_id": job.job_id, "history_id": hist_id})

    @application.post(
        "/v1/unload",
        response_model=UnloadResponse,
        tags=["TTS API"],
        summary="Unload models now or schedule deferred unload when idle",
    )
    async def api_unload(
        payload: UnloadRequest | None = None,
        mode: Literal["if_idle", "now"] | None = Query(default=None),
        grace_seconds: float | None = Query(default=None, ge=0.0, le=300.0),
    ) -> UnloadResponse:
        eff_mode = mode if mode is not None else (payload.mode if payload else "if_idle")
        eff_grace = (
            grace_seconds
            if grace_seconds is not None
            else (payload.grace_seconds if payload else 5.0)
        )
        res = await mgr.request_unload(
            mode=eff_mode,
            grace_seconds=eff_grace,
            reason="api_unload",
        )
        return UnloadResponse(**res)

    @application.post(
        "/admin/unload",
        response_model=UnloadResponse,
        include_in_schema=False,
    )
    async def admin_unload() -> UnloadResponse:
        res = await mgr.request_unload(
            mode="now",
            grace_seconds=0.0,
            reason="admin_endpoint",
        )
        return UnloadResponse(**res)

    @application.post(
        "/admin/transcribe",
        response_model=TranscribeResponse,
        include_in_schema=False,
    )
    async def admin_transcribe(
        file: UploadFile = File(...),
        language: str | None = Form(None),
        start_sec: float | None = Form(None),
        end_sec: float | None = Form(None),
    ) -> TranscribeResponse:
        raw_bytes = await file.read()
        try:
            if start_sec is not None and end_sec is not None:
                wav_bytes, dur = await mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    raw_bytes,
                    file.filename or "upload.wav",
                    start_sec,
                    end_sec,
                )
                text = await eng.transcribe_wav_bytes(wav_bytes, language=language)
            else:
                text, dur = await eng.transcribe_audio(
                    raw_bytes, filename=file.filename or "upload.wav", language=language
                )
        except AudioProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return TranscribeResponse(text=text, duration_sec=dur, language=language)
