"""FastAPI server exposing OpenAI-compatible TTS and word-timing endpoints."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import io
import json
import re
import shutil
import threading
import time
import uuid
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from tts_designer.audio import (
    MEDIA_TYPES,
    AudioFormat,
    AudioProcessingError,
    convert_to_reference_wav,
    duration_seconds,
    encode_audio,
    trim_audio_to_reference_wav,
)
from tts_designer.backends import apply_backend_model_defaults, resolve_backend
from tts_designer.config import Settings, get_settings, normalize_root_path
from tts_designer.db import AppDatabase
from tts_designer.engine import ChunkProgressCallbacks, SynthesisCancelledError, TTSEngine
from tts_designer.history import HistorySource, HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.mcp_server import create_embedded_mcp_server
from tts_designer.presets import DesignPreset, PresetsFile, PresetStore, ScriptPreset
from tts_designer.runtime_settings import (
    MODEL_PRESETS,
    RuntimeSettingsStore,
    StorageStateStore,
    build_storage_info,
    detect_runtime_environment,
    recommended_max_batch_size,
)
from tts_designer.schemas import (
    ActivityLogItem,
    ActivityResponse,
    AvatarUploadResponse,
    HealthResponse,
    HistoryItem,
    HistoryListResponse,
    JobChunkInfo,
    JobListResponse,
    LoudnessPresetInfo,
    ModelCard,
    ModelsResponse,
    PausePresetInfo,
    RefAudioUploadResponse,
    RuntimeSettingsResponse,
    RuntimeSettingsUpdateRequest,
    SamplingPresetInfo,
    SpeechJobRequest,
    SpeechJobResult,
    SpeechJobStatus,
    SpeechJobStatusResponse,
    SpeechRequest,
    SpeechWithTimingsRequest,
    SpeechWithTimingsResponse,
    StorageInfo,
    StorageSwitchRequest,
    SynthesisPresetsResponse,
    TranscribeResponse,
    UnloadRequest,
    UnloadResponse,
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
    LOUDNESS_PRESET_VALUES,
    PAUSE_PRESET_VALUES,
    SAMPLING_PRESET_DESCRIPTIONS,
    SAMPLING_PRESET_VALUES,
    VoiceConfigurationError,
    VoiceGender,
    VoiceMode,
    VoiceNotFoundError,
    VoiceProfile,
    VoiceRegistry,
    validate_voice_name,
)


_STARTER_VOICES: list[dict[str, object]] = [
    {
        "name": "vivian",
        "display_name": "English Standard",
        "mode": "custom_voice",
        "gender": "female",
        "language": "English",
        "speaker": "Vivian",
        "description": "Default built-in English female voice",
    },
    {
        "name": "vivian-calm",
        "display_name": "Calm Narrator",
        "mode": "custom_voice",
        "gender": "female",
        "language": "English",
        "speaker": "Vivian",
        "instruct": "Speak in a calm, warm, unhurried documentary narrator tone with soft pacing.",
        "description": "Same Vivian speaker with a calm narrator style instruction",
        "tags": ["narrator", "calm"],
    },
    {
        "name": "sohee",
        "display_name": "Korean Standard",
        "mode": "custom_voice",
        "gender": "female",
        "language": "Korean",
        "speaker": "Sohee",
        "description": "Default built-in Korean female voice",
    },
]


def _bootstrap_data_root(
    cfg: Settings,
    registry: VoiceRegistry | None = None,
    presets: PresetStore | None = None,
) -> None:
    """Seed minimal starter profiles and default presets when DATA_ROOT (or ./data) is empty."""
    data_root = cfg.effective_data_root()
    data_root.mkdir(parents=True, exist_ok=True)
    cfg.resolve_data_path(cfg.voices_dir).mkdir(parents=True, exist_ok=True)

    if registry is not None:
        registry.seed_starter_profiles([VoiceProfile(**entry) for entry in _STARTER_VOICES])

    if presets is not None:
        default_presets = Path(__file__).resolve().parent / "defaults" / "presets.yaml"
        presets.seed_default_presets(default_presets)


class _ForwardedPrefixMiddleware:
    """ASGI middleware that resolves proxy prefix into scope['root_path']."""

    def __init__(self, app: object, default_root_path: str = "") -> None:
        self.app = app
        self.default_root_path = normalize_root_path(default_root_path)

    async def __call__(self, scope: dict, receive: object, send: object) -> None:
        if scope.get("type") in ("http", "websocket"):
            header_val: str | None = None
            script_name_val: str | None = None
            for raw_name, raw_value in scope.get("headers", ()):
                name_low = raw_name.decode("latin-1").lower()
                if name_low == "x-forwarded-prefix" and header_val is None:
                    header_val = raw_value.decode("latin-1")
                elif name_low == "x-script-name" and script_name_val is None:
                    script_name_val = raw_value.decode("latin-1")

            header_prefix = normalize_root_path(header_val or script_name_val)
            scope_root = normalize_root_path(scope.get("root_path", ""))
            effective = header_prefix or scope_root or self.default_root_path
            if effective:
                path = scope.get("path", "")
                need_path_prefix = path != effective and not path.startswith(effective + "/")
                if effective != scope.get("root_path", "") or need_path_prefix:
                    scope = dict(scope)
                    scope["root_path"] = effective
                    if need_path_prefix:
                        scope["path"] = (
                            f"{effective}{path}" if path.startswith("/") else f"{effective}/{path}"
                        )

        await self.app(scope, receive, send)


def create_app(
    settings: Settings | None = None,
    manager: ModelManager | None = None,
    registry: VoiceRegistry | None = None,
    engine: TTSEngine | None = None,
    preset_store: PresetStore | None = None,
    history_store: HistoryStore | None = None,
    runtime_settings_store: RuntimeSettingsStore | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application."""
    cfg = settings or get_settings()
    if engine is not None:
        active_backend = engine.backend
    elif manager is not None:
        active_backend = manager.backend
    else:
        active_backend = resolve_backend(cfg.tts_backend, allow_unavailable=True)
    apply_backend_model_defaults(cfg, active_backend)
    base_runtime_defaults = {
        "tts_backend": cfg.tts_backend,
        "tts_custom_voice_model": cfg.tts_custom_voice_model,
        "tts_base_model": cfg.tts_base_model,
        "tts_voice_design_model": cfg.tts_voice_design_model,
        "whisper_model": cfg.whisper_model,
        "idle_timeout_seconds": cfg.idle_timeout_seconds,
        "history_max_items": cfg.history_max_items,
        "record_external_history": cfg.record_external_history,
        "default_language": cfg.default_language,
        "model_cache_dir": cfg.model_cache_dir,
        "mcp_enabled": cfg.mcp_enabled,
        "normalize_text": cfg.normalize_text,
        "temperature": cfg.temperature,
        "top_p": cfg.top_p,
        "repetition_penalty": cfg.repetition_penalty,
        "trim_silence": cfg.trim_silence,
        "normalize_loudness": cfg.normalize_loudness,
        "target_lufs": cfg.target_lufs,
        "auto_chunk": cfg.auto_chunk,
        "dynamic_batch": cfg.dynamic_batch,
        "chunk_max_words": cfg.chunk_max_words,
        "chunk_batch_size": cfg.chunk_batch_size,
        "chunk_max_batch_size": cfg.chunk_max_batch_size,
        "crossfade_ms": cfg.crossfade_ms,
        "sentence_pause_ms": cfg.sentence_pause_ms,
        "paragraph_pause_ms": cfg.paragraph_pause_ms,
    }
    storage_state = StorageStateStore(cfg.storage_state_path, cfg.project_root)
    initial_env_data_root = storage_state.apply_to(cfg)

    data_root = cfg.effective_data_root()
    db = registry.db if registry is not None else AppDatabase(cfg.resolve_data_path(cfg.database_path))
    rt_store = runtime_settings_store or RuntimeSettingsStore(data_root, db=db)
    rt_store.apply_to(cfg)
    reg = registry or VoiceRegistry(data_root, db=db)
    presets = preset_store or PresetStore(data_root, db=db)
    if registry is None:
        _bootstrap_data_root(cfg, reg, presets if preset_store is None else None)
    hist_store = history_store or HistoryStore(
        cfg.history_dir, data_root, max_items=cfg.history_max_items, db=db
    )
    mgr = manager or ModelManager(
        idle_timeout_seconds=cfg.idle_timeout_seconds,
        idle_check_interval_seconds=cfg.idle_check_interval_seconds,
        backend=active_backend,
    )
    mgr.set_idle_timeout(cfg.idle_timeout_seconds)
    mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())
    eng = engine or TTSEngine(cfg, mgr, reg, backend=active_backend)

    @dataclass
    class _SpeechJob:
        job_id: str
        status: SpeechJobStatus
        created_at: str
        source: HistorySource = "studio"
        voice: str = ""
        voice_label: str = ""
        text_preview: str = ""
        response_format: str = "mp3"
        with_timings: bool = False
        full_text: str = ""
        gender: VoiceGender | None = None
        language: str | None = None
        instructions: str | None = None
        started_at: str | None = None
        finished_at: str | None = None
        error: str | None = None
        error_status: int | None = None
        result: SpeechJobResult | None = None
        audio_bytes: bytes | None = None
        timings_payload: dict | None = None
        task: asyncio.Task[None] | None = None
        cancel_event: threading.Event = field(default_factory=threading.Event)
        cancel_async_event: asyncio.Event = field(default_factory=asyncio.Event)
        is_sync: bool = False
        chunks_lock: threading.Lock = field(default_factory=threading.Lock)
        chunk_items: list[JobChunkInfo] = field(default_factory=list)
        chunk_wavs: dict[int, bytes] = field(default_factory=dict)
        chunk_callbacks: ChunkProgressCallbacks | None = None

    speech_jobs: dict[str, _SpeechJob] = {}
    _mcp_base_url_var: ContextVar[str] = ContextVar("tts_designer_mcp_base_url", default="")

    def _make_chunk_callbacks(job: _SpeechJob) -> ChunkProgressCallbacks:
        def _on_planned(texts: list[str]) -> None:
            with job.chunks_lock:
                job.chunk_wavs.clear()
                job.chunk_items = [
                    JobChunkInfo(index=idx, text=text, status="pending")
                    for idx, text in enumerate(texts)
                ]

        def _on_batch_started(indices: list[int]) -> None:
            with job.chunks_lock:
                for idx in indices:
                    if 0 <= idx < len(job.chunk_items) and job.chunk_items[idx].status == "pending":
                        job.chunk_items[idx] = job.chunk_items[idx].model_copy(
                            update={"status": "running"}
                        )

        def _on_chunk_done(
            index: int,
            audio_np,
            sample_rate: int,
            speaker_similarity: float | None,
        ) -> None:
            wav_bytes = encode_audio(audio_np, sample_rate, "wav")
            dur = round(duration_seconds(audio_np, sample_rate), 2)
            sim = round(float(speaker_similarity), 4) if speaker_similarity is not None else None
            with job.chunks_lock:
                job.chunk_wavs[index] = wav_bytes
                if 0 <= index < len(job.chunk_items):
                    job.chunk_items[index] = job.chunk_items[index].model_copy(
                        update={
                            "status": "done",
                            "duration_sec": dur,
                            "speaker_similarity": sim,
                        }
                    )

        return ChunkProgressCallbacks(
            on_planned=_on_planned,
            on_batch_started=_on_batch_started,
            on_chunk_done=_on_chunk_done,
        )

    def _clear_job_chunks(job: _SpeechJob) -> None:
        with job.chunks_lock:
            job.chunk_wavs.clear()

    def _resolve_job_voice_label(voice: str) -> str:
        if voice.strip().lower() in ("voice-design", "__voice_design__"):
            return "VoiceDesign"
        try:
            p = reg.get_profile(voice)
            return p.display_name or p.name
        except VoiceNotFoundError:
            return voice

    def _make_text_preview(text: str, max_len: int = 120) -> str:
        cleaned = " ".join(str(text or "").split())
        if len(cleaned) <= max_len:
            return cleaned
        return cleaned[: max_len - 1].rstrip() + "…"

    _MAX_FINISHED_JOB_AUDIO_BYTES = 64 * 1024 * 1024

    def _prune_finished_jobs() -> None:
        finished = [
            jid
            for jid, job in speech_jobs.items()
            if job.status in ("done", "error", "cancelled")
        ]
        while len(finished) > 32:
            oldest = finished.pop(0)
            speech_jobs.pop(oldest, None)

        retained_bytes = sum(
            len(speech_jobs[jid].audio_bytes)
            for jid in finished
            if speech_jobs[jid].audio_bytes is not None
        )
        for jid in finished:
            if retained_bytes <= _MAX_FINISHED_JOB_AUDIO_BYTES:
                break
            job_obj = speech_jobs[jid]
            if job_obj.audio_bytes is not None:
                retained_bytes -= len(job_obj.audio_bytes)
                job_obj.audio_bytes = None

    def _queue_positions() -> dict[str, int]:
        pos: dict[str, int] = {}
        idx = 1
        for jid, job in speech_jobs.items():
            if job.status == "queued":
                pos[jid] = idx
                idx += 1
        return pos

    def _job_to_response(
        job: _SpeechJob,
        *,
        root_path: str = "",
        public_base_url: str = "",
        url_prefix: str = "/admin",
        queue_pos: int | None = None,
    ) -> SpeechJobStatusResponse:
        base = public_base_url.rstrip("/") if public_base_url else root_path
        res = job.result
        if res is not None:
            updates: dict[str, object] = {
                "audio_url": f"{base}{url_prefix}/jobs/{job.job_id}/audio",
            }
            if job.timings_payload is not None:
                updates["timings_url"] = f"{base}{url_prefix}/jobs/{job.job_id}/timings"
            res = res.model_copy(update=updates)

        stage: str | None = None
        detail: str | None = None
        progress: float | None = None
        elapsed_seconds: float | None = None
        chunks: list[JobChunkInfo] | None = None
        if job.status in ("running", "cancelling"):
            st = mgr.status()
            stage = st.stage
            detail = st.detail
            progress = st.progress
            elapsed_seconds = st.elapsed_seconds
            with job.chunks_lock:
                if len(job.chunk_items) >= 2:
                    chunks = [
                        item.model_copy(
                            update={
                                "audio_url": (
                                    f"{base}/admin/jobs/{job.job_id}/chunks/{item.index}"
                                    if (
                                        url_prefix == "/admin"
                                        and item.status == "done"
                                        and item.index in job.chunk_wavs
                                    )
                                    else None
                                )
                            }
                        )
                        for item in job.chunk_items
                    ]
        elif job.status == "queued" and queue_pos is None:
            queue_pos = _queue_positions().get(job.job_id)

        return SpeechJobStatusResponse(
            job_id=job.job_id,
            status=job.status,
            source=job.source,
            voice=job.voice,
            voice_label=job.voice_label or job.voice,
            text_preview=job.text_preview,
            response_format=job.response_format,
            with_timings=job.with_timings,
            queue_position=queue_pos if job.status == "queued" else None,
            error=job.error,
            error_status=job.error_status,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            stage=stage,
            detail=detail,
            progress=progress,
            elapsed_seconds=elapsed_seconds,
            chunks=chunks,
            result=res,
        )

    def _list_jobs_response(
        *,
        root_path: str = "",
        public_base_url: str = "",
        url_prefix: str = "/admin",
        include_recent: bool = True,
    ) -> JobListResponse:
        q_pos = _queue_positions()
        running_jobs = [
            job for job in speech_jobs.values() if job.status in ("running", "cancelling")
        ]
        queued_jobs = [job for job in speech_jobs.values() if job.status == "queued"]
        active = [
            _job_to_response(
                job,
                root_path=root_path,
                public_base_url=public_base_url,
                url_prefix=url_prefix,
                queue_pos=q_pos.get(job.job_id),
            )
            for job in (*running_jobs, *queued_jobs)
        ]
        recent: list[SpeechJobStatusResponse] = []
        if include_recent:
            terminal = [
                job
                for job in speech_jobs.values()
                if job.status in ("done", "error", "cancelled")
            ]
            for job in reversed(terminal[-10:]):
                recent.append(
                    _job_to_response(
                        job,
                        root_path=root_path,
                        public_base_url=public_base_url,
                        url_prefix=url_prefix,
                    )
                )
        return JobListResponse(
            active=active,
            recent=recent,
            running_count=len(running_jobs),
            queued_count=len(queued_jobs),
        )

    def _cancel_speech_job(job_id: str) -> _SpeechJob | None:
        job = speech_jobs.get(job_id)
        if job is None:
            return None
        if job.status in ("done", "error", "cancelled"):
            return job
        job.cancel_event.set()
        job.cancel_async_event.set()
        if job.status == "queued":
            job.status = "cancelled"
            job.error = "Cancelled by user."
            job.error_status = 499
            job.finished_at = datetime.now(timezone.utc).isoformat()
            mgr.log_event(
                f"Cancelled queued job ({job.source} · {job.voice_label or job.voice})",
                stage="idle",
            )
            _prune_finished_jobs()
        elif job.status == "running":
            job.status = "cancelling"
            mgr.log_event(
                f"Cancelling active job ({job.source} · {job.voice_label or job.voice})",
                stage=mgr.status().stage,
            )
        return job

    @asynccontextmanager
    async def _track_sync_job(
        req: SpeechRequest,
        *,
        source: HistorySource,
        with_timings: bool = False,
    ) -> AsyncIterator[_SpeechJob]:
        job_id = uuid.uuid4().hex[:16]
        job = _SpeechJob(
            job_id=job_id,
            status="queued",
            source=source,
            voice=req.voice,
            voice_label=_resolve_job_voice_label(req.voice),
            text_preview=_make_text_preview(req.input),
            response_format=req.response_format,
            with_timings=with_timings,
            full_text=req.input,
            gender=req.gender,
            language=req.language,
            instructions=req.instructions,
            created_at=datetime.now(timezone.utc).isoformat(),
            is_sync=True,
        )
        speech_jobs[job_id] = job
        job.chunk_callbacks = _make_chunk_callbacks(job)
        try:
            yield job
            if job.status not in ("done", "error", "cancelled"):
                job.status = "done"
        except SynthesisCancelledError:
            job.status = "cancelled"
            job.error = "Cancelled by user."
            job.error_status = 499
            raise
        except asyncio.CancelledError:
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.error = "Cancelled by user."
                job.error_status = 499
            else:
                job.status = "error"
                job.error = "Request cancelled."
                job.error_status = 499
            raise
        except Exception as exc:
            job.status = "error"
            job.error = str(exc) or "Speech synthesis failed."
            raise
        finally:
            _clear_job_chunks(job)
            if job.finished_at is None:
                job.finished_at = datetime.now(timezone.utc).isoformat()
            _prune_finished_jobs()

    def _record_job_history(
        req: SpeechJobRequest,
        *,
        source: HistorySource = "studio",
        voice: str,
        audio_bytes: bytes,
        audio_format: str,
        duration_sec: float,
        sample_rate: int,
        language: str,
        timings_payload: dict | None = None,
        speaker_similarity: float | None = None,
        generation_time_sec: float | None = None,
        chunk_count: int = 1,
        request_params: dict | None = None,
    ) -> str | None:
        should_save = (
            (req.save_history is not False)
            if source == "studio"
            else (
                req.save_history
                if req.save_history is not None
                else cfg.record_external_history
            )
        )
        if not should_save:
            return None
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
            source=source,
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

    async def _run_speech_job(
        job: _SpeechJob,
        req: SpeechJobRequest,
        *,
        source: HistorySource = "studio",
    ) -> None:
        def _on_acquire() -> None:
            if not job.cancel_event.is_set():
                job.status = "running"
                job.started_at = datetime.now(timezone.utc).isoformat()

        chunk_callbacks = _make_chunk_callbacks(job)
        try:
            if req.with_timings:
                resp = await eng.synthesize_with_timings(
                    req,
                    cancel_event=job.cancel_event,
                    cancel_waiter=job.cancel_async_event,
                    on_acquire=_on_acquire,
                    chunk_callbacks=chunk_callbacks,
                )
                audio_bytes = base64.b64decode(resp.audio_base64)
                timings_payload = {
                    "voice": resp.voice,
                    "language": resp.language,
                    "duration_sec": resp.duration_sec,
                    "sample_rate": resp.sample_rate,
                    "text": resp.text,
                    "words": [w.model_dump() for w in resp.words],
                }
                hist_id = _record_job_history(
                    req,
                    source=source,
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
            else:
                synth = await eng.synthesize(
                    req,
                    cancel_event=job.cancel_event,
                    cancel_waiter=job.cancel_async_event,
                    on_acquire=_on_acquire,
                    chunk_callbacks=chunk_callbacks,
                )
                hist_id = _record_job_history(
                    req,
                    source=source,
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
                job.audio_bytes = None if hist_id else synth.encoded_bytes
                job.result = SpeechJobResult(
                    voice=synth.voice,
                    language=synth.language,
                    format=synth.audio_format,
                    sample_rate=synth.sample_rate,
                    duration_sec=synth.duration_sec,
                    text=req.input,
                    history_id=hist_id,
                    speaker_similarity=synth.speaker_similarity,
                    chunk_count=synth.chunk_count,
                    generation_time_sec=synth.generation_time_sec,
                )
            job.status = "done"
        except SynthesisCancelledError:
            job.status = "cancelled"
            job.error = "Cancelled by user."
            job.error_status = 499
        except asyncio.CancelledError:
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.error = "Cancelled by user."
                job.error_status = 499
            else:
                job.status = "error"
                job.error = "Speech synthesis interrupted."
                job.error_status = 499
        except VoiceNotFoundError as exc:
            job.status = "error"
            job.error = str(exc)
            job.error_status = status.HTTP_404_NOT_FOUND
        except VoiceConfigurationError as exc:
            job.status = "error"
            job.error = str(exc)
            job.error_status = status.HTTP_400_BAD_REQUEST
        except AudioProcessingError as exc:
            job.status = "error"
            job.error = str(exc)
            job.error_status = status.HTTP_500_INTERNAL_SERVER_ERROR
        except Exception as exc:
            job.status = "error"
            job.error = str(exc) or "Speech synthesis failed."
            job.error_status = status.HTTP_500_INTERNAL_SERVER_ERROR
        finally:
            _clear_job_chunks(job)
            job.finished_at = datetime.now(timezone.utc).isoformat()
            _prune_finished_jobs()

    def _start_speech_job(
        payload: SpeechJobRequest,
        *,
        source: HistorySource = "studio",
    ) -> _SpeechJob:
        job_id = uuid.uuid4().hex[:16]
        job = _SpeechJob(
            job_id=job_id,
            status="queued",
            source=source,
            voice=payload.voice,
            voice_label=_resolve_job_voice_label(payload.voice),
            text_preview=_make_text_preview(payload.input),
            response_format=payload.response_format,
            with_timings=payload.with_timings,
            full_text=payload.input,
            gender=payload.gender,
            language=payload.language,
            instructions=payload.instructions,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        speech_jobs[job_id] = job
        job.task = asyncio.create_task(_run_speech_job(job, payload, source=source))
        return job

    def _register_temp_audio_job(
        *,
        voice: str,
        language: str,
        audio_format: AudioFormat,
        sample_rate: int,
        duration_sec: float,
        text: str,
        audio_bytes: bytes,
        timings_payload: dict | None = None,
        speaker_similarity: float | None = None,
        chunk_count: int = 1,
        generation_time_sec: float | None = None,
        words: list | None = None,
        gender: VoiceGender | None = None,
        instructions: str | None = None,
    ) -> str:
        job_id = uuid.uuid4().hex[:16]
        now_iso = datetime.now(timezone.utc).isoformat()
        job = _SpeechJob(
            job_id=job_id,
            status="done",
            created_at=now_iso,
            finished_at=now_iso,
            full_text=text,
            gender=gender,
            language=language,
            instructions=instructions,
            response_format=audio_format,
            audio_bytes=audio_bytes,
            timings_payload=timings_payload,
            result=SpeechJobResult(
                voice=voice,
                language=language,
                format=audio_format,
                sample_rate=sample_rate,
                duration_sec=duration_sec,
                text=text,
                history_id=None,
                speaker_similarity=speaker_similarity,
                chunk_count=chunk_count,
                generation_time_sec=generation_time_sec,
                words=words,
            ),
        )
        speech_jobs[job_id] = job
        _prune_finished_jobs()
        return job_id

    def _resolve_generation_audio(
        source_job_id: str | None = None,
        source_history_id: str | None = None,
    ) -> tuple[bytes, str, dict[str, Any]]:
        clean_job = source_job_id.strip() if source_job_id and source_job_id.strip() else None
        clean_hist = source_history_id.strip() if source_history_id and source_history_id.strip() else None
        if not clean_job and not clean_hist:
            raise VoiceConfigurationError(
                "Either 'source_job_id' or 'source_history_id' is required."
            )

        if clean_job:
            job = speech_jobs.get(clean_job)
            if job is None:
                raise VoiceNotFoundError(f"Speech job '{clean_job}' not found.")
            if job.status != "done" or job.result is None:
                raise VoiceConfigurationError(
                    f"Speech job '{clean_job}' is not completed (status={job.status})."
                )
            raw_bytes: bytes | None = job.audio_bytes
            if raw_bytes is None and job.result.history_id:
                hist_path = hist_store.get_audio_path(job.result.history_id)
                if hist_path is not None:
                    raw_bytes = hist_path.read_bytes()
            if raw_bytes is None:
                raise VoiceNotFoundError(f"Audio for speech job '{clean_job}' is no longer available.")
            resolved_gender = job.gender
            if resolved_gender is None and job.result.voice:
                try:
                    resolved_gender = reg.get_profile(job.result.voice).gender
                except VoiceNotFoundError:
                    pass
            return (
                raw_bytes,
                f"job.{job.result.format}",
                {
                    "text": job.result.text or job.full_text,
                    "language": job.result.language or job.language or cfg.default_language,
                    "gender": resolved_gender,
                    "instructions": job.instructions,
                },
            )

        assert clean_hist is not None
        item = hist_store.get_item(clean_hist)
        hist_path = hist_store.get_audio_path(clean_hist)
        if item is None or hist_path is None:
            raise VoiceNotFoundError(f"History item '{clean_hist}' not found.")
        return (
            hist_path.read_bytes(),
            hist_path.name,
            {
                "text": item.text,
                "language": item.language or cfg.default_language,
                "gender": item.gender,
                "instructions": item.instructions,
            },
        )

    def _build_presets_response() -> SynthesisPresetsResponse:
        return SynthesisPresetsResponse(
            sampling_presets=[
                SamplingPresetInfo(
                    name=name,
                    temperature=float(vals["temperature"]),
                    top_p=float(vals["top_p"]),
                    repetition_penalty=float(vals["repetition_penalty"]),
                    description=SAMPLING_PRESET_DESCRIPTIONS.get(name, ""),
                )
                for name, vals in SAMPLING_PRESET_VALUES.items()
            ],
            pause_presets=[
                PausePresetInfo(
                    name=name,
                    sentence_pause_ms=int(vals["sentence_pause_ms"]),
                    paragraph_pause_ms=int(vals["paragraph_pause_ms"]),
                )
                for name, vals in PAUSE_PRESET_VALUES.items()
            ],
            loudness_presets=[
                LoudnessPresetInfo(
                    name=name,
                    target_lufs=float(vals["target_lufs"]),
                    description=str(vals["description"]),
                )
                for name, vals in LOUDNESS_PRESET_VALUES.items()
            ],
            defaults={
                "default_language": cfg.default_language,
                "normalize_text": cfg.normalize_text,
                "temperature": cfg.temperature,
                "top_p": cfg.top_p,
                "repetition_penalty": cfg.repetition_penalty,
                "trim_silence": cfg.trim_silence,
                "normalize_loudness": cfg.normalize_loudness,
                "target_lufs": cfg.target_lufs,
                "auto_chunk": cfg.auto_chunk,
                "dynamic_batch": cfg.dynamic_batch,
                "chunk_max_words": cfg.chunk_max_words,
                "chunk_batch_size": cfg.chunk_batch_size,
                "chunk_max_batch_size": cfg.chunk_max_batch_size,
                "crossfade_ms": cfg.crossfade_ms,
                "sentence_pause_ms": cfg.sentence_pause_ms,
                "paragraph_pause_ms": cfg.paragraph_pause_ms,
            },
            precedence={
                "sampling": "explicit numeric param > request sampling_preset > profile sampling_preset > global defaults",
                "pause": "explicit sentence_pause_ms/paragraph_pause_ms > request pause_preset > profile pause_preset > global defaults",
                "loudness": "request target_lufs > profile target_lufs > global defaults",
            },
        )

    mcp_server, mcp_http_app = create_embedded_mcp_server(
        cfg=cfg,
        mgr=mgr,
        reg=reg,
        eng=eng,
        hist_store=hist_store,
        start_job_fn=lambda req: _start_speech_job(req, source="mcp"),
        register_temp_audio_fn=_register_temp_audio_job,
        get_job_response_fn=lambda jid: (
            _job_to_response(
                speech_jobs[jid],
                public_base_url=_mcp_base_url_var.get(),
                url_prefix="/v1",
            )
            if jid in speech_jobs
            else None
        ),
        list_jobs_fn=lambda include_recent=False: _list_jobs_response(
            public_base_url=_mcp_base_url_var.get(),
            url_prefix="/v1",
            include_recent=include_recent,
        ),
        cancel_job_fn=lambda jid: (
            _job_to_response(
                cancelled,
                public_base_url=_mcp_base_url_var.get(),
                url_prefix="/v1",
            )
            if (cancelled := _cancel_speech_job(jid)) is not None
            else None
        ),
        track_sync_job_fn=lambda req, with_timings=False: _track_sync_job(
            req, source="mcp", with_timings=with_timings
        ),
        get_presets_fn=_build_presets_response,
        resolve_generation_audio_fn=_resolve_generation_audio,
        get_base_url=lambda: _mcp_base_url_var.get(),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        mgr.start_idle_reaper()
        try:
            async with mcp_server.session_manager.run():
                yield
        finally:
            pending_tasks = [
                job.task
                for job in speech_jobs.values()
                if job.task is not None and not job.task.done()
            ]
            for task in pending_tasks:
                task.cancel()
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)
            await mgr.shutdown()
            if registry is None:
                db.close()

    application = FastAPI(
        title="tts-designer",
        version="0.1.0",
        description="Local Apple Silicon OpenAI-compatible TTS server (Qwen3-TTS + mlx-whisper)",
        docs_url=None,
        redoc_url=None,
        servers=[{"url": "."}],
        openapi_tags=[
            {
                "name": "TTS API",
                "description": (
                    "Public OpenAI-compatible TTS synthesis, voice catalog, asset streaming, "
                    "status, and memory management endpoints for external apps."
                ),
            },
        ],
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Audio-Duration",
            "X-Audio-Sample-Rate",
            "X-Resolved-Voice",
            "X-Job-Id",
            "X-History-Id",
            "X-Speaker-Similarity",
            "X-Chunk-Count",
            "X-Generation-Time",
        ],
    )
    application.add_middleware(
        _ForwardedPrefixMiddleware,
        default_root_path=cfg.tts_root_path,
    )

    class _NoCacheStaticFiles(StaticFiles):
        async def get_response(self, path: str, scope) -> Response:
            resp = await super().get_response(path, scope)
            resp.headers["Cache-Control"] = "no-cache"
            return resp

    static_dir = Path(__file__).resolve().parent / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    application.mount("/static", _NoCacheStaticFiles(directory=static_dir), name="static")

    _asset_ver_cache: tuple[float, str] | None = None

    def _static_asset_version() -> str:
        nonlocal _asset_ver_cache
        now = time.monotonic()
        if _asset_ver_cache is not None and (now - _asset_ver_cache[0]) < 2.0:
            return _asset_ver_cache[1]
        digest = hashlib.sha1()
        for entry in sorted(static_dir.rglob("*")):
            if not entry.is_file() or entry.name.startswith("."):
                continue
            try:
                st = entry.stat()
            except OSError:
                continue
            rel = entry.relative_to(static_dir).as_posix()
            digest.update(f"{rel}:{st.st_mtime_ns}:{st.st_size}\n".encode("utf-8"))
        val = digest.hexdigest()[:10]
        _asset_ver_cache = (now, val)
        return val

    import yaml

    def _request_root_path(request: Request) -> str:
        return normalize_root_path(request.scope.get("root_path", ""))

    def _avatar_url(profile: VoiceProfile, root_path: str = "") -> str | None:
        if not profile.avatar:
            return None
        avatar_path = reg.resolve_avatar_path(profile.avatar, profile.name)
        if not avatar_path.is_file():
            return None
        return f"{root_path}/voices/{profile.name}/avatar?v={int(avatar_path.stat().st_mtime)}"

    def _sample_audio_url(
        profile: VoiceProfile, has_ref: bool, root_path: str = ""
    ) -> str | None:
        return f"{root_path}/voices/{profile.name}/sample" if has_ref else None

    def _to_voice_detail(profile: VoiceProfile, root_path: str = "") -> VoiceDetail:
        ready, error = reg.is_ready(profile)
        has_ref = bool(
            profile.ref_audio and reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
        )
        return VoiceDetail(
            name=profile.name,
            display_name=profile.display_name,
            mode=profile.mode,
            gender=profile.gender,
            language=profile.language,
            speaker=profile.speaker,
            description=profile.description,
            ready=ready,
            error=error,
            has_ref_audio=has_ref,
            sample_audio_url=_sample_audio_url(profile, has_ref, root_path=root_path),
            avatar_url=_avatar_url(profile, root_path=root_path),
            tags=list(profile.tags),
            favorite=profile.favorite,
            published=profile.published,
            deprecated=profile.deprecated,
            sampling_preset=profile.sampling_preset,
            pause_preset=profile.pause_preset,
            target_lufs=profile.target_lufs,
            created_at=profile.created_at,
            instruct=profile.instruct,
            ref_audio=profile.ref_audio,
            ref_text=profile.ref_text,
            avatar=profile.avatar,
            model=profile.model,
        )

    @application.get("/admin/locales", include_in_schema=False)
    async def admin_list_locales() -> dict[str, list[dict[str, str]]]:
        locales_dir = static_dir / "locales"
        locales: list[dict[str, str]] = []
        if locales_dir.is_dir():
            for entry in locales_dir.iterdir():
                if not entry.is_file() or entry.suffix != ".json":
                    continue
                code = entry.stem
                name = code
                try:
                    parsed = json.loads(entry.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        meta_name = (parsed.get("_meta") or {}).get("name")
                        if meta_name:
                            name = str(meta_name)
                except Exception:
                    pass
                locales.append({"code": code, "name": name})
        locales.sort(key=lambda item: (0 if item["code"] == "en" else 1, item["code"]))
        return {"locales": locales}

    def _render_index_html(request: Request, route_path: str) -> HTMLResponse:
        raw_html = (static_dir / "index.html").read_text(encoding="utf-8")
        root_path = _request_root_path(request)
        escaped_root = html.escape(root_path, quote=True)
        escaped_route = html.escape(route_path, quote=True)
        if root_path:
            raw_html = raw_html.replace(
                '<meta name="app-root-path" content="">',
                f'<base href="{escaped_root}/">\n  <meta name="app-root-path" content="{escaped_root}">',
                1,
            )
        raw_html = raw_html.replace(
            '<meta name="app-route" content="">',
            f'<meta name="app-route" content="{escaped_route}">',
            1,
        )
        asset_ver = _static_asset_version()
        raw_html = raw_html.replace(
            '<meta name="app-asset-version" content="">',
            f'<meta name="app-asset-version" content="{asset_ver}">',
            1,
        )
        raw_html = raw_html.replace(
            'href="static/app.css"',
            f'href="static/app.css?v={asset_ver}"',
            1,
        )
        raw_html = raw_html.replace(
            'src="static/i18n.js"',
            f'src="static/i18n.js?v={asset_ver}"',
            1,
        )
        raw_html = raw_html.replace(
            'src="static/app.js"',
            f'src="static/app.js?v={asset_ver}"',
            1,
        )
        active_tab = (
            "history"
            if route_path == "/history"
            else (
                "api"
                if route_path == "/api"
                else ("settings" if route_path == "/settings" else "studio")
            )
        )
        if active_tab != "studio":
            raw_html = raw_html.replace(
                'id="tab-btn-studio" aria-selected="true"',
                'id="tab-btn-studio" aria-selected="false"',
                1,
            )
            raw_html = raw_html.replace(
                f'id="tab-btn-{active_tab}" aria-selected="false"',
                f'id="tab-btn-{active_tab}" aria-selected="true"',
                1,
            )
            raw_html = raw_html.replace(
                'id="panel-studio" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-studio" data-drawer="closed"',
                'id="panel-studio" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-studio" data-drawer="closed" hidden',
                1,
            )
            raw_html = raw_html.replace(
                f'id="panel-{active_tab}" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-{active_tab}" hidden',
                f'id="panel-{active_tab}" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-{active_tab}"',
                1,
            )
        return HTMLResponse(content=raw_html, headers={"Cache-Control": "no-cache"})

    @application.get("/docs", include_in_schema=False)
    async def custom_swagger_ui_html(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "openapi.json"
        return get_swagger_ui_html(
            openapi_url=openapi_url,
            title=f"{application.title} - Swagger UI",
        )

    @application.get("/docs/", include_in_schema=False)
    async def custom_swagger_ui_html_slash(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "../openapi.json"
        return get_swagger_ui_html(
            openapi_url=openapi_url,
            title=f"{application.title} - Swagger UI",
        )

    @application.get("/redoc", include_in_schema=False)
    async def custom_redoc_html(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "openapi.json"
        return get_redoc_html(
            openapi_url=openapi_url,
            title=f"{application.title} - ReDoc",
        )

    @application.get("/redoc/", include_in_schema=False)
    async def custom_redoc_html_slash(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "../openapi.json"
        return get_redoc_html(
            openapi_url=openapi_url,
            title=f"{application.title} - ReDoc",
        )

    @application.get("/", include_in_schema=False)
    async def index(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/")

    @application.get("/studio", include_in_schema=False)
    @application.get("/studio/", include_in_schema=False)
    async def index_studio(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/studio")

    @application.get("/history", include_in_schema=False)
    @application.get("/history/", include_in_schema=False)
    async def index_history(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/history")

    @application.get("/api", include_in_schema=False)
    @application.get("/api/", include_in_schema=False)
    async def index_api(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/api")

    @application.get("/settings", include_in_schema=False)
    @application.get("/settings/", include_in_schema=False)
    async def index_settings(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/settings")

    @application.get("/llms.txt", include_in_schema=False)
    async def llms_txt() -> PlainTextResponse:
        docs_dir = cfg.project_root / "docs"
        if not docs_dir.is_dir():
            pkg_docs = Path(__file__).resolve().parent.parent.parent / "docs"
            if pkg_docs.is_dir():
                docs_dir = pkg_docs
        sections: list[str] = []
        for rel_name in ("api.md", "mcp.md"):
            doc_path = docs_dir / rel_name
            if doc_path.is_file():
                sections.append(doc_path.read_text(encoding="utf-8").strip())
        if sections:
            return PlainTextResponse("\n\n---\n\n".join(sections) + "\n")
        fallback = (
            "# tts-designer API\n\n"
            "- OpenAPI JSON: /openapi.json\n"
            "- Swagger UI: /docs\n"
            "- Key endpoints: GET /v1/voices, GET /v1/presets, POST /v1/audio/speech, "
            "POST /v1/audio/speech-with-timings, POST /v1/voices/from-generation, "
            "POST /v1/voices/from-audio, PATCH /v1/voices/{name}, PATCH /v1/voices/{name}/publish, "
            "PATCH /v1/voices/{name}/deprecate, POST /v1/voices/{name}/duplicate, "
            "POST /v1/voices/{name}/clip, GET /v1/history, GET /v1/jobs, "
            "POST /v1/jobs/{job_id}/cancel, POST /v1/unload, GET /v1/status\n"
        )
        return PlainTextResponse(fallback)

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
        )

    @application.get(
        "/v1/presets",
        response_model=SynthesisPresetsResponse,
        tags=["TTS API"],
        summary="List built-in sampling, pause, and loudness presets with numeric values and server defaults",
    )
    async def list_presets() -> SynthesisPresetsResponse:
        return _build_presets_response()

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

    def _to_voice_info(profile: VoiceProfile, root_path: str = "") -> VoiceInfo:
        ready, error = reg.is_ready(profile)
        has_ref = bool(
            profile.ref_audio and reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
        )
        return VoiceInfo(
            name=profile.name,
            display_name=profile.display_name,
            mode=profile.mode,
            gender=profile.gender,
            language=profile.language,
            speaker=profile.speaker,
            description=profile.description,
            ready=ready,
            error=error,
            has_ref_audio=has_ref,
            sample_audio_url=_sample_audio_url(profile, has_ref, root_path=root_path),
            avatar_url=_avatar_url(profile, root_path=root_path),
            tags=list(profile.tags),
            favorite=profile.favorite,
            published=profile.published,
            deprecated=profile.deprecated,
            sampling_preset=profile.sampling_preset,
            pause_preset=profile.pause_preset,
            target_lufs=profile.target_lufs,
            created_at=profile.created_at,
        )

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
        root_path = _request_root_path(request)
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
        voices = [_to_voice_info(profile, root_path=root_path) for profile in matched_profiles]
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
        return _to_voice_info(profile, root_path=_request_root_path(request))

    def _record_history(
        request: SpeechRequest,
        *,
        source: HistorySource = "api",
        voice: str,
        audio_bytes: bytes,
        audio_format: str,
        duration_sec: float,
        sample_rate: int,
        language: str,
        timings_payload: dict | None = None,
        speaker_similarity: float | None = None,
        generation_time_sec: float | None = None,
        chunk_count: int = 1,
        request_params: dict | None = None,
    ) -> str | None:
        should_save = (
            (request.save_history is not False)
            if source == "studio"
            else (
                request.save_history
                if request.save_history is not None
                else cfg.record_external_history
            )
        )
        if not should_save:
            return None
        is_vd = request.voice.strip().lower() in ("voice-design", "__voice_design__")
        resolved_gender = request.gender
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
            source=source,
            voice=voice,
            voice_label=voice_label,
            is_voice_design=is_vd,
            voice_design_engine=None,
            gender=resolved_gender,
            language=language,
            instructions=request.instructions,
            text=request.input,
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
            async with _track_sync_job(request, source="api", with_timings=False) as job:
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

        hist_id = _record_history(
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
            async with _track_sync_job(request, source="api", with_timings=True) as job:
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
            "text": resp.text,
            "words": [w.model_dump() for w in resp.words],
        }
        hist_id = _record_history(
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

    def _get_job_audio_response(job_id: str):
        job = speech_jobs.get(job_id)
        if job is None or job.status != "done" or job.result is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job audio not found.")
        if job.audio_bytes is not None:
            return Response(
                content=job.audio_bytes,
                media_type=MEDIA_TYPES[job.result.format],
                headers={"Cache-Control": "no-cache"},
            )
        if job.result.history_id:
            audio_path = hist_store.get_audio_path(job.result.history_id)
            if audio_path is not None:
                return FileResponse(
                    audio_path,
                    media_type=MEDIA_TYPES[job.result.format],
                    headers={"Cache-Control": "no-cache"},
                )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job audio not found.")

    def _get_job_chunk_audio_response(job_id: str, chunk_index: int):
        job = speech_jobs.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Job not found.",
            )
        with job.chunks_lock:
            wav_bytes = job.chunk_wavs.get(chunk_index)
        if wav_bytes is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chunk preview is not available.",
            )
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"Cache-Control": "no-store"},
        )

    def _get_job_timings_payload(job_id: str) -> dict:
        job = speech_jobs.get(job_id)
        if job is None or job.status != "done" or job.timings_payload is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job timings not found.")
        return job.timings_payload

    @application.get(
        "/v1/jobs",
        response_model=JobListResponse,
        tags=["TTS API"],
        summary="List active (running/queued) and recently finished speech jobs",
    )
    async def api_list_speech_jobs(
        request: Request,
        include_recent: bool = Query(default=False),
    ) -> JobListResponse:
        return _list_jobs_response(
            root_path=_request_root_path(request),
            url_prefix="/v1",
            include_recent=include_recent,
        )

    @application.post(
        "/v1/jobs/speech",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Start an async speech synthesis job",
    )
    async def api_create_speech_job(
        request: Request,
        payload: SpeechJobRequest,
    ) -> SpeechJobStatusResponse:
        job = _start_speech_job(payload, source="api")
        return _job_to_response(
            job,
            root_path=_request_root_path(request),
            url_prefix="/v1",
        )

    @application.get(
        "/v1/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Get async speech job status, progress, and download URLs",
    )
    async def api_get_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = speech_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return _job_to_response(
            job,
            root_path=_request_root_path(request),
            url_prefix="/v1",
        )

    @application.get(
        "/v1/jobs/{job_id}/audio",
        tags=["TTS API"],
        summary="Download completed async speech job audio",
    )
    async def api_get_speech_job_audio(job_id: str):
        return _get_job_audio_response(job_id)

    @application.get(
        "/v1/jobs/{job_id}/timings",
        tags=["TTS API"],
        summary="Get completed async speech job word timestamps JSON",
    )
    async def api_get_speech_job_timings(job_id: str) -> dict:
        return _get_job_timings_payload(job_id)

    @application.post(
        "/v1/jobs/{job_id}/cancel",
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Cancel a queued or running speech job",
    )
    async def api_cancel_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = _cancel_speech_job(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return _job_to_response(
            job,
            root_path=_request_root_path(request),
            url_prefix="/v1",
        )

    @application.delete(
        "/v1/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        tags=["TTS API"],
        summary="Cancel a queued or running speech job",
    )
    async def api_delete_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        return await api_cancel_speech_job(request, job_id)

    @application.get(
        "/admin/jobs",
        response_model=JobListResponse,
        include_in_schema=False,
    )
    async def admin_list_speech_jobs(
        request: Request,
        include_recent: bool = Query(default=False),
    ) -> JobListResponse:
        return _list_jobs_response(
            root_path=_request_root_path(request),
            url_prefix="/admin",
            include_recent=include_recent,
        )

    @application.post(
        "/admin/jobs/speech",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_create_speech_job(
        request: Request,
        payload: SpeechJobRequest,
    ) -> SpeechJobStatusResponse:
        job = _start_speech_job(payload, source="studio")
        return _job_to_response(
            job,
            root_path=_request_root_path(request),
            url_prefix="/admin",
        )

    @application.get(
        "/admin/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_get_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = speech_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return _job_to_response(
            job,
            root_path=_request_root_path(request),
            url_prefix="/admin",
        )

    @application.post(
        "/admin/jobs/{job_id}/cancel",
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_cancel_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        job = _cancel_speech_job(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        return _job_to_response(
            job,
            root_path=_request_root_path(request),
            url_prefix="/admin",
        )

    @application.delete(
        "/admin/jobs/{job_id}",
        response_model=SpeechJobStatusResponse,
        include_in_schema=False,
    )
    async def admin_delete_speech_job(
        request: Request,
        job_id: str,
    ) -> SpeechJobStatusResponse:
        return await admin_cancel_speech_job(request, job_id)

    @application.get(
        "/admin/jobs/{job_id}/audio",
        include_in_schema=False,
    )
    async def admin_get_speech_job_audio(job_id: str):
        return _get_job_audio_response(job_id)

    @application.get(
        "/admin/jobs/{job_id}/timings",
        include_in_schema=False,
    )
    async def admin_get_speech_job_timings(job_id: str) -> dict:
        return _get_job_timings_payload(job_id)

    @application.get(
        "/admin/jobs/{job_id}/chunks/{chunk_index}",
        include_in_schema=False,
    )
    async def admin_get_speech_job_chunk_audio(job_id: str, chunk_index: int):
        return _get_job_chunk_audio_response(job_id, chunk_index)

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
        return _to_voice_detail(profile, root_path=_request_root_path(request))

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
        return _to_voice_detail(saved, root_path=_request_root_path(request))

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
        return _to_voice_detail(saved, root_path=_request_root_path(request))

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
        return _to_voice_detail(updated, root_path=_request_root_path(request))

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
        return _to_voice_detail(updated, root_path=_request_root_path(request))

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
        return _to_voice_detail(updated, root_path=_request_root_path(request))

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
            raw_bytes, filename, meta = _resolve_generation_audio(
                payload.source_job_id, payload.source_history_id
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
        return _to_voice_info(saved, root_path=_request_root_path(request))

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
        return _to_voice_info(saved, root_path=_request_root_path(request))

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
        return _to_voice_info(updated, root_path=_request_root_path(request))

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
        return _to_voice_info(updated, root_path=_request_root_path(request))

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
        return _to_voice_info(updated, root_path=_request_root_path(request))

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
        detail = await admin_duplicate_voice(name, request, payload)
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
                    detail.name, VoicePatchRequest(**patch_fields)
                )
                return _to_voice_info(updated, root_path=_request_root_path(request))
        return _to_voice_info(
            reg.get_profile(detail.name), root_path=_request_root_path(request)
        )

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
        return _to_voice_info(saved, root_path=_request_root_path(request))

    @application.get(
        "/v1/history",
        response_model=HistoryListResponse,
        tags=["TTS API"],
        summary="List and search generation history (read-only)",
    )
    async def api_list_history(
        request: Request,
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        q: str | None = Query(default=None),
        voice: str | None = Query(default=None),
        source: HistorySource | None = Query(default=None),
        response_format: AudioFormat | None = Query(default=None),
        has_timings: bool | None = Query(default=None),
    ) -> HistoryListResponse:
        root_path = _request_root_path(request)
        items, total = hist_store.query_items(
            limit=limit,
            offset=offset,
            q=q,
            voice=voice,
            source=source,
            response_format=response_format,
            has_timings=has_timings,
        )
        items = [
            item.model_copy(update={"audio_url": f"{root_path}/v1/history/{item.id}/audio"})
            for item in items
        ]
        return HistoryListResponse(
            items=items,
            max_items=cfg.history_max_items,
            total=total,
            counts=hist_store.count_by_source(),
        )

    @application.get(
        "/v1/history/{item_id}",
        response_model=HistoryItem,
        tags=["TTS API"],
        summary="Get a single generation history item",
    )
    async def api_get_history_item(item_id: str, request: Request) -> HistoryItem:
        item = hist_store.get_item(item_id)
        if item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="History item not found."
            )
        root_path = _request_root_path(request)
        return item.model_copy(update={"audio_url": f"{root_path}/v1/history/{item.id}/audio"})

    @application.get(
        "/v1/history/{item_id}/audio",
        tags=["TTS API"],
        summary="Download audio for a generation history item",
    )
    async def api_get_history_audio(item_id: str) -> FileResponse:
        return await get_history_audio(item_id)

    @application.get(
        "/v1/history/{item_id}/timings",
        tags=["TTS API"],
        summary="Get word timestamps JSON for a generation history item",
    )
    async def api_get_history_timings(item_id: str) -> dict:
        return await admin_get_history_timings(item_id)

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
        return _to_voice_detail(saved, root_path=_request_root_path(request))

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
            duplicated = reg.duplicate_profile(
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
        return _to_voice_detail(duplicated, root_path=_request_root_path(request))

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

        # If profile already exists, update its ref_audio pointer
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
        root_path = _request_root_path(request)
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
        return _to_voice_detail(saved, root_path=_request_root_path(request))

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

    @application.get(
        "/admin/presets",
        response_model=PresetsFile,
        include_in_schema=False,
    )
    async def admin_get_presets() -> PresetsFile:
        return presets.get_all()

    @application.post(
        "/admin/presets/scripts",
        response_model=ScriptPreset,
        include_in_schema=False,
    )
    async def admin_upsert_script_preset(req: ScriptPreset) -> ScriptPreset:
        cleaned = ScriptPreset(
            id=validate_voice_name(req.id),
            label=req.label.strip(),
            language=req.language.strip() or "English",
            text=req.text.strip(),
        )
        return presets.upsert_script(cleaned)

    @application.delete(
        "/admin/presets/scripts/{preset_id}",
        include_in_schema=False,
    )
    async def admin_delete_script_preset(preset_id: str) -> dict[str, object]:
        deleted = presets.delete_script(preset_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Script preset '{preset_id}' not found.",
            )
        return {"status": "deleted", "id": preset_id}

    @application.post(
        "/admin/presets/voice-designs",
        response_model=DesignPreset,
        include_in_schema=False,
    )
    async def admin_upsert_design_preset(req: DesignPreset) -> DesignPreset:
        cleaned = DesignPreset(
            id=validate_voice_name(req.id),
            label=req.label.strip(),
            language=req.language.strip() or "English",
            gender=req.gender,
            instruct=req.instruct.strip(),
        )
        return presets.upsert_design(cleaned)

    @application.delete(
        "/admin/presets/voice-designs/{preset_id}",
        include_in_schema=False,
    )
    async def admin_delete_design_preset(preset_id: str) -> dict[str, object]:
        deleted = presets.delete_design(preset_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Design preset '{preset_id}' not found.",
            )
        return {"status": "deleted", "id": preset_id}

    @application.get(
        "/admin/history",
        response_model=HistoryListResponse,
        include_in_schema=False,
    )
    async def admin_list_history(
        request: Request,
        limit: int | None = Query(default=None, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        q: str | None = Query(default=None),
        voice: str | None = Query(default=None),
        source: HistorySource | None = Query(default=None),
        response_format: AudioFormat | None = Query(default=None),
        has_timings: bool | None = Query(default=None),
    ) -> HistoryListResponse:
        root_path = _request_root_path(request)
        items, total = hist_store.query_items(
            limit=limit,
            offset=offset,
            q=q,
            voice=voice,
            source=source,
            response_format=response_format,
            has_timings=has_timings,
        )
        if root_path:
            items = [
                item.model_copy(update={"audio_url": f"{root_path}{item.audio_url}"})
                for item in items
            ]
        return HistoryListResponse(
            items=items,
            max_items=cfg.history_max_items,
            total=total,
            counts=hist_store.count_by_source(),
        )

    @application.get("/history/{item_id}/audio", include_in_schema=False)
    async def get_history_audio(item_id: str) -> FileResponse:
        item = hist_store.get_item(item_id)
        audio_path = hist_store.get_audio_path(item_id)
        if item is None or audio_path is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History audio not found.")
        return FileResponse(
            audio_path,
            media_type=MEDIA_TYPES[item.response_format],
            headers={"Cache-Control": "no-cache"},
        )

    @application.get(
        "/admin/history/{item_id}/timings",
        include_in_schema=False,
    )
    async def admin_get_history_timings(item_id: str) -> dict:
        timings = hist_store.get_timings(item_id)
        if timings is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History timings not found.")
        return timings

    @application.delete(
        "/admin/history/{item_id}",
        include_in_schema=False,
    )
    async def admin_delete_history_item(item_id: str) -> dict[str, object]:
        if not hist_store.delete_item(item_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History item not found.")
        return {"deleted": True, "id": item_id}

    @application.delete(
        "/admin/history",
        include_in_schema=False,
    )
    async def admin_clear_history(
        source: HistorySource | None = Query(default=None),
    ) -> dict[str, object]:
        count = hist_store.clear_all(source=source)
        return {"deleted": count}

    async def _build_runtime_settings_response() -> RuntimeSettingsResponse:
        env = detect_runtime_environment()
        effective = (
            active_backend.name
            if cfg.tts_backend == "auto"
            else cfg.tts_backend.lower()
        )
        if effective == active_backend.name:
            presets_map = active_backend.model_presets()
        else:
            preset_key = "torch" if effective in ("cuda", "torch") else "mlx"
            presets_map = MODEL_PRESETS[preset_key]
        storage_data = await asyncio.to_thread(build_storage_info, cfg)
        return RuntimeSettingsResponse(
            tts_backend=cfg.tts_backend,
            tts_custom_voice_model=cfg.tts_custom_voice_model,
            tts_base_model=cfg.tts_base_model,
            tts_voice_design_model=cfg.tts_voice_design_model,
            whisper_model=cfg.whisper_model,
            idle_timeout_seconds=cfg.idle_timeout_seconds,
            history_max_items=cfg.history_max_items,
            record_external_history=cfg.record_external_history,
            default_language=cfg.default_language,
            model_cache_dir=cfg.model_cache_dir,
            mcp_enabled=cfg.mcp_enabled,
            normalize_text=cfg.normalize_text,
            temperature=cfg.temperature,
            top_p=cfg.top_p,
            repetition_penalty=cfg.repetition_penalty,
            trim_silence=cfg.trim_silence,
            normalize_loudness=cfg.normalize_loudness,
            target_lufs=cfg.target_lufs,
            auto_chunk=cfg.auto_chunk,
            dynamic_batch=cfg.dynamic_batch,
            chunk_max_words=cfg.chunk_max_words,
            chunk_batch_size=cfg.chunk_batch_size,
            chunk_max_batch_size=cfg.chunk_max_batch_size,
            recommended_max_batch_size=recommended_max_batch_size(),
            crossfade_ms=cfg.crossfade_ms,
            sentence_pause_ms=cfg.sentence_pause_ms,
            paragraph_pause_ms=cfg.paragraph_pause_ms,
            environment=env,
            model_presets=presets_map,
            storage=StorageInfo(**storage_data),
        )

    @application.get(
        "/admin/settings",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_get_settings() -> RuntimeSettingsResponse:
        return await _build_runtime_settings_response()

    @application.put(
        "/admin/settings",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_update_settings(
        req: RuntimeSettingsUpdateRequest,
    ) -> RuntimeSettingsResponse:
        updates = req.model_dump(exclude_none=True)
        if "chunk_max_batch_size" in req.model_fields_set and (
            req.chunk_max_batch_size is None or req.chunk_max_batch_size == 0
        ):
            updates["chunk_max_batch_size"] = None
        changed_models = rt_store.update(cfg, updates)
        mgr.set_idle_timeout(cfg.idle_timeout_seconds)
        mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())
        hist_store.set_max_items(cfg.history_max_items)
        if changed_models:
            await mgr.unload_all(reason="settings_updated")
        return await _build_runtime_settings_response()

    @application.post(
        "/admin/storage/switch",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_switch_storage(
        req: StorageSwitchRequest,
    ) -> RuntimeSettingsResponse:
        if mgr.status().busy:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot switch data folder while synthesis or model operations are in progress.",
            )

        raw_target = (req.data_root or "").strip()
        old_root = cfg.effective_data_root()
        default_data_root = (cfg.project_root / "data").resolve()

        if raw_target:
            target_path = Path(raw_target).expanduser().resolve()
            if target_path.exists() and not target_path.is_dir():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Specified path is not a directory.",
                )
            if target_path == default_data_root:
                new_data_root = None
                new_root = default_data_root
            else:
                new_data_root = target_path
                new_root = target_path
        else:
            new_data_root = None
            new_root = default_data_root

        new_root.mkdir(parents=True, exist_ok=True)

        prev_models = (
            cfg.tts_custom_voice_model,
            cfg.tts_base_model,
            cfg.tts_voice_design_model,
            cfg.whisper_model,
            cfg.resolve_model_cache_dir(),
        )

        cfg.data_root = new_data_root
        db.rebind(cfg.resolve_data_path(cfg.database_path))

        for field, val in base_runtime_defaults.items():
            setattr(cfg, field, val)
        rt_store.rebind(new_root, db=db)
        rt_store.apply_to(cfg)
        mgr.set_idle_timeout(cfg.idle_timeout_seconds)
        mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())

        reg.rebind(new_root, db=db)
        presets.rebind(new_root, db=db)
        hist_store.rebind(cfg.history_dir, new_root, max_items=cfg.history_max_items, db=db)
        _bootstrap_data_root(cfg, reg, presets)

        new_models = (
            cfg.tts_custom_voice_model,
            cfg.tts_base_model,
            cfg.tts_voice_design_model,
            cfg.whisper_model,
            cfg.resolve_model_cache_dir(),
        )
        if new_models != prev_models:
            await mgr.unload_all(reason="data_root_switched")

        storage_state.record_switch(
            new_data_root=new_data_root,
            overridden_env=initial_env_data_root,
        )
        mgr.log_event(f"Switched data folder and reloaded: {new_root}", stage="idle")
        return await _build_runtime_settings_response()

    class _MCPASGIHandler:
        async def __call__(self, scope, receive, send) -> None:
            if not cfg.mcp_enabled:
                resp = JSONResponse(
                    {
                        "detail": (
                            "MCP server is disabled. Enable it in Settings "
                            "or set MCP_ENABLED=true."
                        )
                    },
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                await resp(scope, receive, send)
                return

            raw_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in scope.get("headers", [])
            }
            proto = (
                (raw_headers.get("x-forwarded-proto") or scope.get("scheme") or "http")
                .split(",")[0]
                .strip()
            )
            host = (
                (raw_headers.get("x-forwarded-host") or raw_headers.get("host") or "")
                .split(",")[0]
                .strip()
            )
            root_path = normalize_root_path(scope.get("root_path", ""))
            public_base = f"{proto}://{host}{root_path}" if host else root_path
            token = _mcp_base_url_var.set(public_base)
            try:
                forwarded_scope = dict(scope, path="/mcp", root_path="")
                await mcp_http_app(forwarded_scope, receive, send)
            finally:
                _mcp_base_url_var.reset(token)

    mcp_handler = _MCPASGIHandler()
    application.router.routes.append(
        Route(
            "/mcp",
            endpoint=mcp_handler,
            methods=["GET", "POST", "DELETE"],
            include_in_schema=False,
        )
    )
    application.router.routes.append(
        Route(
            "/mcp/",
            endpoint=mcp_handler,
            methods=["GET", "POST", "DELETE"],
            include_in_schema=False,
        )
    )

    return application


app = create_app()
