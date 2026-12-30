"""In-memory speech synthesis job queue, chunk progress, cancellation, and history bridge."""

from __future__ import annotations

import asyncio
import base64
import threading
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from fastapi import status

from tts_designer.audio import AudioFormat, AudioProcessingError, duration_seconds, encode_audio
from tts_designer.config import Settings
from tts_designer.engine import ChunkProgressCallbacks, SynthesisCancelledError, TTSEngine
from tts_designer.history import HistorySource, HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.schemas import (
    JobChunkInfo,
    JobListResponse,
    SpeechJobRequest,
    SpeechJobResult,
    SpeechJobStatus,
    SpeechJobStatusResponse,
    SpeechRequest,
    VoiceGender,
)
from tts_designer.voices import VoiceConfigurationError, VoiceNotFoundError, VoiceRegistry


@dataclass
class SpeechJob:
    """In-memory state for a queued, running, or recently completed speech job."""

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
    request: SpeechRequest | None = None
    history_recorded: bool = False
    chunks_lock: threading.Lock = field(default_factory=threading.Lock)
    chunk_items: list[JobChunkInfo] = field(default_factory=list)
    chunk_wavs: dict[int, bytes] = field(default_factory=dict)
    chunk_callbacks: ChunkProgressCallbacks | None = None

    def mark_running(self) -> None:
        """Transition a queued job to running once it acquires the synthesis worker."""
        if not self.cancel_event.is_set():
            self.status = "running"
            self.started_at = datetime.now(timezone.utc).isoformat()


def _extract_request_params(req: SpeechRequest) -> dict[str, Any] | None:
    keys = (
        "speed",
        "sampling_preset",
        "temperature",
        "top_p",
        "repetition_penalty",
        "pause_preset",
        "sentence_pause_ms",
        "paragraph_pause_ms",
        "normalize_text",
        "trim_silence",
        "normalize_loudness",
        "target_lufs",
        "auto_chunk",
        "dynamic_batch",
        "chunk_max_words",
        "chunk_batch_size",
        "crossfade_ms",
        "whisper_language",
    )
    params = {k: getattr(req, k, None) for k in keys if getattr(req, k, None) is not None}
    return params or None


class SpeechJobStore:
    """Manages active/queued/recent speech jobs, chunk previews, and RAM bounds."""

    def __init__(
        self,
        *,
        cfg: Settings,
        mgr: ModelManager,
        reg: VoiceRegistry,
        eng: TTSEngine,
        hist_store: HistoryStore,
        max_finished_jobs: int = 500,
        max_finished_audio_bytes: int = 64 * 1024 * 1024,
    ) -> None:
        self._cfg = cfg
        self._mgr = mgr
        self._reg = reg
        self._eng = eng
        self._hist_store = hist_store
        self._max_finished_jobs = max(1, int(max_finished_jobs))
        self._max_finished_audio_bytes = max(0, int(max_finished_audio_bytes))
        self.jobs: dict[str, SpeechJob] = {}

    def get(self, job_id: str) -> SpeechJob | None:
        return self.jobs.get(job_id)

    def make_chunk_callbacks(self, job: SpeechJob) -> ChunkProgressCallbacks:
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
            audio_np: Any,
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

    def clear_job_chunks(self, job: SpeechJob) -> None:
        with job.chunks_lock:
            job.chunk_wavs.clear()

    def _resolve_job_voice_label(self, voice: str) -> str:
        if voice.strip().lower() in ("voice-design", "__voice_design__"):
            return "VoiceDesign"
        try:
            p = self._reg.get_profile(voice)
            return p.display_name or p.name
        except VoiceNotFoundError:
            return voice

    @staticmethod
    def _make_text_preview(text: str, max_len: int = 120) -> str:
        cleaned = " ".join(str(text or "").split())
        if len(cleaned) <= max_len:
            return cleaned
        return cleaned[: max_len - 1].rstrip() + "…"

    def prune_finished_jobs(self) -> None:
        finished = [
            jid
            for jid, job in self.jobs.items()
            if job.status in ("done", "error", "cancelled")
        ]
        while len(finished) > self._max_finished_jobs:
            oldest = finished.pop(0)
            self.jobs.pop(oldest, None)

        retained_bytes = sum(
            len(self.jobs[jid].audio_bytes)
            for jid in finished
            if self.jobs[jid].audio_bytes is not None
        )
        for jid in finished:
            if retained_bytes <= self._max_finished_audio_bytes:
                break
            job_obj = self.jobs[jid]
            if job_obj.audio_bytes is not None:
                retained_bytes -= len(job_obj.audio_bytes)
                job_obj.audio_bytes = None

    def _queue_positions(self) -> dict[str, int]:
        pos: dict[str, int] = {}
        idx = 1
        for jid, job in self.jobs.items():
            if job.status == "queued":
                pos[jid] = idx
                idx += 1
        return pos

    def to_response(
        self,
        job: SpeechJob,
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
            st = self._mgr.status()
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
            queue_pos = self._queue_positions().get(job.job_id)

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

    def list_response(
        self,
        *,
        root_path: str = "",
        public_base_url: str = "",
        url_prefix: str = "/admin",
        include_recent: bool = True,
        limit: int = 20,
        ids: list[str] | None = None,
    ) -> JobListResponse:
        safe_limit = max(1, min(int(limit), 500))
        id_set = {jid.strip() for jid in ids if jid and jid.strip()} if ids else None
        q_pos = self._queue_positions()
        running_jobs = [
            job
            for job in self.jobs.values()
            if job.status in ("running", "cancelling")
            and (id_set is None or job.job_id in id_set)
        ]
        queued_jobs = [
            job
            for job in self.jobs.values()
            if job.status == "queued"
            and (id_set is None or job.job_id in id_set)
        ]
        active = [
            self.to_response(
                job,
                root_path=root_path,
                public_base_url=public_base_url,
                url_prefix=url_prefix,
                queue_pos=q_pos.get(job.job_id),
            )
            for job in (*running_jobs, *queued_jobs)
        ]
        recent: list[SpeechJobStatusResponse] = []
        if include_recent or id_set is not None:
            terminal = [
                job
                for job in self.jobs.values()
                if job.status in ("done", "error", "cancelled")
                and (id_set is None or job.job_id in id_set)
            ]
            for job in reversed(terminal[-safe_limit:]):
                recent.append(
                    self.to_response(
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

    def cancel_job(self, job_id: str) -> SpeechJob | None:
        job = self.jobs.get(job_id)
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
            self._record_job_terminal_failure(job)
            self._mgr.log_event(
                f"Cancelled queued job ({job.source} · {job.voice_label or job.voice})",
                stage="idle",
            )
            self.prune_finished_jobs()
        elif job.status == "running":
            job.status = "cancelling"
            self._mgr.log_event(
                f"Cancelling active job ({job.source} · {job.voice_label or job.voice})",
                stage=self._mgr.status().stage,
            )
        return job

    @asynccontextmanager
    async def track_sync_job(
        self,
        req: SpeechRequest,
        *,
        source: HistorySource,
        with_timings: bool = False,
    ) -> AsyncIterator[SpeechJob]:
        job_id = uuid.uuid4().hex[:16]
        job = SpeechJob(
            job_id=job_id,
            status="queued",
            source=source,
            voice=req.voice,
            voice_label=self._resolve_job_voice_label(req.voice),
            text_preview=self._make_text_preview(req.input),
            response_format=req.response_format,
            with_timings=with_timings,
            full_text=req.input,
            gender=req.gender,
            language=req.language,
            instructions=req.instructions,
            created_at=datetime.now(timezone.utc).isoformat(),
            is_sync=True,
            request=req,
        )
        self.jobs[job_id] = job
        job.chunk_callbacks = self.make_chunk_callbacks(job)
        try:
            yield job
            if job.status not in ("done", "error", "cancelled"):
                job.status = "done"
                job.history_recorded = True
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
            if job.finished_at is None:
                job.finished_at = datetime.now(timezone.utc).isoformat()
            if job.status in ("error", "cancelled"):
                self._record_job_terminal_failure(job)
            self.clear_job_chunks(job)
            self.prune_finished_jobs()

    def _record_job_terminal_failure(self, job: SpeechJob) -> str | None:
        if job.history_recorded or job.request is None or job.status not in ("error", "cancelled"):
            return None
        req = job.request
        should_save = (
            (req.save_history is not False)
            if job.source == "studio"
            else (
                req.save_history
                if req.save_history is not None
                else self._cfg.record_external_history
            )
        )
        job.history_recorded = True
        if not should_save:
            return None

        is_vd = req.voice.strip().lower() in ("voice-design", "__voice_design__")
        resolved_gender = req.gender
        resolved_lang = req.language
        if is_vd:
            voice_label = "VoiceDesign"
        else:
            try:
                p = self._reg.get_profile(job.voice)
                voice_label = p.display_name or p.name
                if resolved_gender is None:
                    resolved_gender = p.gender
                if not resolved_lang:
                    resolved_lang = p.language
            except VoiceNotFoundError:
                voice_label = job.voice

        gen_time: float | None = None
        if job.started_at and job.finished_at:
            try:
                t0 = datetime.fromisoformat(job.started_at)
                t1 = datetime.fromisoformat(job.finished_at)
                gen_time = max(0.0, round((t1 - t0).total_seconds(), 3))
            except ValueError:
                gen_time = None

        with job.chunks_lock:
            chunk_count = max(1, len(job.chunk_items))

        item = self._hist_store.add_entry(
            source=job.source,
            status=job.status,
            error=job.error,
            voice=job.voice,
            voice_label=voice_label,
            is_voice_design=is_vd,
            voice_design_engine=None,
            gender=resolved_gender,
            language=resolved_lang or self._cfg.default_language,
            instructions=req.instructions,
            text=req.input,
            response_format=req.response_format,
            duration_sec=0.0,
            sample_rate=24000,
            audio_bytes=None,
            generation_time_sec=gen_time,
            chunk_count=chunk_count,
            request_params=_extract_request_params(req),
        )
        return item.id

    def _record_job_history(
        self,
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
                else self._cfg.record_external_history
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
                p = self._reg.get_profile(voice)
                voice_label = p.display_name or p.name
                if resolved_gender is None:
                    resolved_gender = p.gender
            except VoiceNotFoundError:
                voice_label = voice
        item = self._hist_store.add_entry(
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

    async def _run_job(
        self,
        job: SpeechJob,
        req: SpeechJobRequest,
        *,
        source: HistorySource = "studio",
    ) -> None:
        chunk_callbacks = self.make_chunk_callbacks(job)
        try:
            if req.with_timings:
                resp = await self._eng.synthesize_with_timings(
                    req,
                    cancel_event=job.cancel_event,
                    cancel_waiter=job.cancel_async_event,
                    on_acquire=job.mark_running,
                    chunk_callbacks=chunk_callbacks,
                )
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
                hist_id = self._record_job_history(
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
                synth = await self._eng.synthesize(
                    req,
                    cancel_event=job.cancel_event,
                    cancel_waiter=job.cancel_async_event,
                    on_acquire=job.mark_running,
                    chunk_callbacks=chunk_callbacks,
                )
                hist_id = self._record_job_history(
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
            job.history_recorded = True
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
            job.finished_at = datetime.now(timezone.utc).isoformat()
            if job.status in ("error", "cancelled"):
                self._record_job_terminal_failure(job)
            self.clear_job_chunks(job)
            self.prune_finished_jobs()

    def start_job(
        self,
        payload: SpeechJobRequest,
        *,
        source: HistorySource = "studio",
    ) -> SpeechJob:
        job_id = uuid.uuid4().hex[:16]
        job = SpeechJob(
            job_id=job_id,
            status="queued",
            source=source,
            voice=payload.voice,
            voice_label=self._resolve_job_voice_label(payload.voice),
            text_preview=self._make_text_preview(payload.input),
            response_format=payload.response_format,
            with_timings=payload.with_timings,
            full_text=payload.input,
            gender=payload.gender,
            language=payload.language,
            instructions=payload.instructions,
            created_at=datetime.now(timezone.utc).isoformat(),
            request=payload,
        )
        self.jobs[job_id] = job
        job.task = asyncio.create_task(self._run_job(job, payload, source=source))
        return job

    def register_temp_audio(
        self,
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
        job = SpeechJob(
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
        self.jobs[job_id] = job
        self.prune_finished_jobs()
        return job_id

    def resolve_generation_audio(
        self,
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
            job = self.jobs.get(clean_job)
            if job is None:
                raise VoiceNotFoundError(f"Speech job '{clean_job}' not found.")
            if job.status != "done" or job.result is None:
                raise VoiceConfigurationError(
                    f"Speech job '{clean_job}' is not completed (status={job.status})."
                )
            raw_bytes: bytes | None = job.audio_bytes
            if raw_bytes is None and job.result.history_id:
                hist_path = self._hist_store.get_audio_path(job.result.history_id)
                if hist_path is not None:
                    raw_bytes = hist_path.read_bytes()
            if raw_bytes is None:
                raise VoiceNotFoundError(f"Audio for speech job '{clean_job}' is no longer available.")
            resolved_gender = job.gender
            if resolved_gender is None and job.result.voice:
                try:
                    resolved_gender = self._reg.get_profile(job.result.voice).gender
                except VoiceNotFoundError:
                    pass
            return (
                raw_bytes,
                f"job.{job.result.format}",
                {
                    "text": job.result.text or job.full_text,
                    "language": job.result.language or job.language or self._cfg.default_language,
                    "gender": resolved_gender,
                    "instructions": job.instructions,
                },
            )

        assert clean_hist is not None
        item = self._hist_store.get_item(clean_hist)
        hist_path = self._hist_store.get_audio_path(clean_hist)
        if item is None or hist_path is None:
            raise VoiceNotFoundError(f"History item '{clean_hist}' not found.")
        return (
            hist_path.read_bytes(),
            hist_path.name,
            {
                "text": item.text,
                "language": item.language or self._cfg.default_language,
                "gender": item.gender,
                "instructions": item.instructions,
            },
        )

    def pending_tasks(self) -> list[asyncio.Task[None]]:
        return [
            job.task
            for job in self.jobs.values()
            if job.task is not None and not job.task.done()
        ]
