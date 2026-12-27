"""Thread-safe MLX model lifecycle manager with single-slot TTS and idle unload."""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import sys
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
_INITIAL_HF_HUB_CACHE = os.environ.get("HF_HUB_CACHE")


def _default_model_loader(model_id: str) -> Any:
    from mlx_audio.tts.utils import load_model

    return load_model(model_id)


def _default_cache_clearer() -> None:
    try:
        import mlx.core as mx

        if hasattr(mx, "clear_cache"):
            mx.clear_cache()
        elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
            mx.metal.clear_cache()
    except Exception:
        logger.debug("MLX cache clear skipped", exc_info=True)


def _clear_whisper_model_holder() -> None:
    mod = sys.modules.get("mlx_whisper.transcribe")
    if mod is not None:
        holder = getattr(mod, "ModelHolder", None)
        if holder is not None:
            holder.model = None
            holder.model_path = None


@dataclass(frozen=True)
class ActivityLogEntry:
    """Timestamped activity log entry for the management UI."""

    time: str
    stage: str
    message: str


@dataclass(frozen=True)
class ManagerStatus:
    """Snapshot of current model memory and activity state."""

    loaded_tts_model: str | None
    whisper_loaded: bool
    busy: bool
    idle_seconds: float | None
    idle_timeout_seconds: float
    stage: str = "idle"
    detail: str = ""
    active_model_id: str | None = None
    progress: float | None = None
    elapsed_seconds: float | None = None
    queued_requests: int = 0
    unload_pending: bool = False
    unload_in_seconds: float | None = None


def _short_model_name(model_id: str) -> str:
    return model_id.rsplit("/", 1)[-1]


def _format_bytes(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024.0 or unit == "GB":
            return f"{num_bytes:.1f}{unit}" if unit != "B" else f"{int(num_bytes)}B"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f}GB"


class ModelManager:
    """Serializes MLX GPU access and unloads models after idle timeout."""

    def __init__(
        self,
        idle_timeout_seconds: float = 300.0,
        idle_check_interval_seconds: float = 30.0,
        model_loader: Callable[[str], Any] | None = None,
        cache_clearer: Callable[[], None] | None = None,
    ) -> None:
        self._idle_timeout_seconds = max(0.0, float(idle_timeout_seconds))
        self._idle_check_interval_seconds = max(0.05, float(idle_check_interval_seconds))
        self._use_hf_prefetch = model_loader is None
        self._model_loader = model_loader or _default_model_loader
        self._cache_clearer = cache_clearer or _default_cache_clearer

        self._lock = asyncio.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx-worker")

        self._tts_model: Any = None
        self._tts_model_id: str | None = None
        self._whisper_loaded: bool = False
        self._last_used_at: float | None = None
        self._busy: bool = False
        self._stage: str = "idle"
        self._detail: str = ""
        self._active_model_id: str | None = None
        self._progress: float | None = None
        self._task_started_at: float | None = None
        self._logs: deque[ActivityLogEntry] = deque(maxlen=80)
        self._reaper_task: asyncio.Task[None] | None = None
        self._model_cache_dir: str | None = None
        self._waiting_count: int = 0
        self._unload_pending: bool = False
        self._unload_grace_seconds: float = 0.0
        self._unload_scheduled_at: float | None = None
        self._deferred_unload_task: asyncio.Task[None] | None = None

    def log_event(self, message: str, stage: str | None = None) -> None:
        """Append a timestamped entry to the in-memory activity log."""
        now = datetime.now().strftime("%H:%M:%S")
        self._logs.append(ActivityLogEntry(time=now, stage=stage or self._stage, message=message))

    def set_activity(
        self,
        stage: str,
        detail: str,
        *,
        model_id: str | None = None,
        progress: float | None = None,
        log: bool = False,
    ) -> None:
        """Update current live stage/progress fields atomically."""
        self._stage = stage
        self._detail = detail
        if model_id is not None:
            self._active_model_id = model_id
        self._progress = round(min(100.0, max(0.0, float(progress))), 1) if progress is not None else None
        if log and detail:
            self.log_event(detail, stage=stage)

    def set_idle_timeout(self, seconds: float) -> None:
        """Update idle unload timeout dynamically."""
        self._idle_timeout_seconds = max(0.0, float(seconds))

    def set_model_cache_dir(self, cache_dir: Path | None) -> None:
        """Update active Hugging Face hub cache directory (None = OS default)."""
        if cache_dir is not None:
            resolved = cache_dir.expanduser().resolve()
            resolved.mkdir(parents=True, exist_ok=True)
            self._model_cache_dir = str(resolved)
            os.environ["HF_HUB_CACHE"] = self._model_cache_dir
        else:
            self._model_cache_dir = None
            if _INITIAL_HF_HUB_CACHE is not None:
                os.environ["HF_HUB_CACHE"] = _INITIAL_HF_HUB_CACHE
            else:
                os.environ.pop("HF_HUB_CACHE", None)

        hf_consts = sys.modules.get("huggingface_hub.constants")
        if hf_consts is not None:
            if self._model_cache_dir is not None:
                hf_consts.HF_HUB_CACHE = self._model_cache_dir
            else:
                hf_consts.HF_HUB_CACHE = (
                    _INITIAL_HF_HUB_CACHE
                    or str((Path.home() / ".cache" / "huggingface" / "hub").resolve())
                )

    def get_logs(self) -> list[ActivityLogEntry]:
        """Return recent activity log entries."""
        return list(self._logs)

    def is_model_cached(self, model_id: str) -> bool:
        """Check whether a Hugging Face model snapshot is already cached locally."""
        if Path(model_id).exists():
            return True
        try:
            from huggingface_hub import snapshot_download

            snapshot_download(
                model_id,
                local_files_only=True,
                cache_dir=self._model_cache_dir,
            )
            return True
        except Exception:
            return False

    def ensure_model_downloaded(self, model_id: str, stage: str, label: str) -> str:
        """Ensure HF model files are downloaded locally while reporting live tqdm progress."""
        from huggingface_hub import snapshot_download
        from huggingface_hub.utils import tqdm as hf_tqdm

        short_name = _short_model_name(model_id)
        try:
            local_path = snapshot_download(
                model_id,
                local_files_only=True,
                cache_dir=self._model_cache_dir,
            )
            self.log_event(f"{label} cached locally: {short_name}", stage=stage)
            return local_path
        except Exception:
            pass

        self.set_activity(
            stage,
            f"Downloading {label}: {short_name}",
            model_id=model_id,
            progress=0.0,
            log=True,
        )

        manager = self

        class _ProgressTqdm(hf_tqdm):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                kwargs.setdefault("disable", False)
                super().__init__(*args, **kwargs)
                self._sync_progress()

            def update(self, n: int = 1) -> bool | None:
                res = super().update(n)
                self._sync_progress()
                return res

            def _sync_progress(self) -> None:
                total = getattr(self, "total", None)
                current = getattr(self, "n", 0) or 0
                unit = getattr(self, "unit", "")
                if total and total > 0:
                    pct = min(100.0, (float(current) / float(total)) * 100.0)
                    if unit == "B":
                        detail = (
                            f"Downloading {label}: {short_name} "
                            f"({_format_bytes(current)} / {_format_bytes(total)} · {pct:.0f}%)"
                        )
                    else:
                        detail = (
                            f"Downloading {label}: {short_name} "
                            f"({int(current)}/{int(total)} files · {pct:.0f}%)"
                        )
                    manager.set_activity(stage, detail, model_id=model_id, progress=pct)

        local_path = snapshot_download(
            model_id,
            tqdm_class=_ProgressTqdm,
            cache_dir=self._model_cache_dir,
        )
        self.set_activity(
            stage,
            f"Downloaded {label}: {short_name}",
            model_id=model_id,
            progress=100.0,
            log=True,
        )
        return local_path

    def _cancel_deferred_unload(self, reason: str = "") -> None:
        was_pending = self._unload_pending
        self._unload_pending = False
        self._unload_scheduled_at = None
        task = self._deferred_unload_task
        self._deferred_unload_task = None
        current = asyncio.current_task()
        if task is not None and not task.done() and task is not current:
            task.cancel()
        if was_pending and reason:
            self.log_event(f"Cancelled scheduled unload ({reason})", stage=self._stage)

    def _start_deferred_unload_timer(self) -> None:
        task = self._deferred_unload_task
        current = asyncio.current_task()
        if task is not None and not task.done() and task is not current:
            task.cancel()
        grace = max(0.0, float(self._unload_grace_seconds))
        self._unload_scheduled_at = time.monotonic() + grace
        self._deferred_unload_task = asyncio.create_task(
            self._deferred_unload_worker(grace),
            name="mlx-deferred-unload",
        )

    async def _deferred_unload_worker(self, grace_seconds: float) -> None:
        try:
            if grace_seconds > 0:
                await asyncio.sleep(grace_seconds)
            if not self._unload_pending or self._busy or self._waiting_count > 0:
                return
            async with self._lock:
                if not self._unload_pending or self._busy or self._waiting_count > 0:
                    return
                self._unload_pending = False
                self._unload_scheduled_at = None
                self._deferred_unload_task = None
                await self.run_in_worker(self._unload_sync, "deferred_unload")
        except asyncio.CancelledError:
            pass

    @asynccontextmanager
    async def inference_session(
        self,
        *,
        cancel_waiter: asyncio.Event | None = None,
        on_acquire: Callable[[], None] | None = None,
    ) -> AsyncIterator[None]:
        """Serialize MLX operations and mark the manager busy while running."""
        if self._unload_pending:
            self._cancel_deferred_unload(reason="new_inference_request")
        self._waiting_count += 1
        acquired = False
        try:
            if cancel_waiter is None:
                await self._lock.acquire()
            else:
                if cancel_waiter.is_set():
                    raise asyncio.CancelledError("Cancelled while queued")
                acquire_task = asyncio.create_task(self._lock.acquire())
                cancel_task = asyncio.create_task(cancel_waiter.wait())
                try:
                    _done, pending = await asyncio.wait(
                        {acquire_task, cancel_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                    if cancel_waiter.is_set():
                        if (
                            acquire_task.done()
                            and not acquire_task.cancelled()
                            and acquire_task.exception() is None
                        ):
                            self._lock.release()
                        raise asyncio.CancelledError("Cancelled while queued")
                    await acquire_task
                except BaseException:
                    if not acquire_task.done():
                        acquire_task.cancel()
                        await asyncio.gather(acquire_task, return_exceptions=True)
                    if not cancel_task.done():
                        cancel_task.cancel()
                        await asyncio.gather(cancel_task, return_exceptions=True)
                    raise

            self._waiting_count -= 1
            acquired = True
            self._busy = True
            self._task_started_at = time.monotonic()
            if on_acquire is not None:
                on_acquire()
            try:
                yield
            finally:
                self._busy = False
                self._stage = "idle"
                self._detail = ""
                self._active_model_id = None
                self._progress = None
                self._task_started_at = None
                self._last_used_at = time.monotonic()
                self._lock.release()
        finally:
            if not acquired:
                self._waiting_count = max(0, self._waiting_count - 1)
            if self._unload_pending and not self._busy and self._waiting_count == 0:
                self._start_deferred_unload_timer()

    async def run_in_worker(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Execute blocking MLX/audio work on the dedicated single worker thread."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, lambda: fn(*args, **kwargs))

    def get_tts_model(self, model_id: str) -> Any:
        """Load the requested TTS model, evicting any different active TTS model first."""
        short_name = _short_model_name(model_id)
        if self._tts_model is not None and self._tts_model_id == model_id:
            return self._tts_model

        if self._tts_model is not None:
            prev_short = _short_model_name(self._tts_model_id or "")
            logger.info("Evicting TTS model '%s' to load '%s'", self._tts_model_id, model_id)
            self.set_activity(
                "unloading",
                f"Evicting active TTS model ({prev_short} -> {short_name})",
                model_id=model_id,
                log=True,
            )
            self._tts_model = None
            self._tts_model_id = None
            gc.collect()
            self._cache_clearer()

        load_target = model_id
        if self._use_hf_prefetch and not Path(model_id).exists():
            load_target = self.ensure_model_downloaded(
                model_id, stage="downloading_tts", label="TTS model"
            )

        logger.info("Loading TTS model '%s'...", model_id)
        self.set_activity(
            "loading_tts",
            f"Loading TTS model into memory: {short_name}",
            model_id=model_id,
            log=True,
        )
        model = self._model_loader(load_target)
        self._tts_model = model
        self._tts_model_id = model_id
        self._last_used_at = time.monotonic()
        self.log_event(f"Loaded TTS model: {short_name}", stage="loading_tts")
        return model

    def mark_whisper_used(self) -> None:
        """Record that Whisper was invoked during this session."""
        self._whisper_loaded = True
        self._last_used_at = time.monotonic()

    def _unload_sync(self, reason: str) -> tuple[str | None, bool]:
        prev_tts = self._tts_model_id
        prev_whisper = self._whisper_loaded
        if prev_tts is None and not prev_whisper:
            return None, False

        logger.info("Unloading models (reason=%s, tts=%s, whisper=%s)", reason, prev_tts, prev_whisper)
        self._tts_model = None
        self._tts_model_id = None
        self._whisper_loaded = False
        self._last_used_at = None
        _clear_whisper_model_holder()
        gc.collect()
        self._cache_clearer()
        self.log_event(f"Unloaded models from RAM (reason={reason})", stage="unloading")
        return prev_tts, prev_whisper

    async def unload_all(self, reason: str = "manual") -> tuple[str | None, bool]:
        """Acquire the MLX lock and unload all cached models."""
        self._cancel_deferred_unload()
        async with self._lock:
            return await self.run_in_worker(self._unload_sync, reason)

    async def request_unload(
        self,
        *,
        mode: str = "if_idle",
        grace_seconds: float = 5.0,
        reason: str = "api_unload",
    ) -> dict[str, Any]:
        """Unload immediately ('now') or defer until idle + grace period ('if_idle')."""
        if (
            self._tts_model is None
            and not self._whisper_loaded
            and not self._busy
            and self._waiting_count == 0
        ):
            self._cancel_deferred_unload()
            return {
                "status": "already_unloaded",
                "unloaded": False,
                "scheduled": False,
                "previous_tts_model": None,
                "whisper_was_loaded": False,
                "grace_seconds": 0.0,
                "queued_requests": 0,
            }

        if mode == "now":
            self._cancel_deferred_unload()
            prev_tts, prev_whisper = await self.unload_all(reason=reason)
            did = bool(prev_tts or prev_whisper)
            return {
                "status": "unloaded" if did else "already_unloaded",
                "unloaded": did,
                "scheduled": False,
                "previous_tts_model": prev_tts,
                "whisper_was_loaded": prev_whisper,
                "grace_seconds": 0.0,
                "queued_requests": self._waiting_count,
            }

        grace = max(0.0, float(grace_seconds))
        if grace == 0.0 and not self._busy and self._waiting_count == 0:
            self._cancel_deferred_unload()
            async with self._lock:
                if self._waiting_count == 0:
                    prev_tts, prev_whisper = await self.run_in_worker(self._unload_sync, reason)
                    did = bool(prev_tts or prev_whisper)
                    return {
                        "status": "unloaded" if did else "already_unloaded",
                        "unloaded": did,
                        "scheduled": False,
                        "previous_tts_model": prev_tts,
                        "whisper_was_loaded": prev_whisper,
                        "grace_seconds": 0.0,
                        "queued_requests": self._waiting_count,
                    }

        self._unload_pending = True
        self._unload_grace_seconds = grace
        if not self._busy and self._waiting_count == 0:
            self._start_deferred_unload_timer()
            self.log_event(f"Scheduled idle unload (in {grace:.1f}s)", stage="idle")
        else:
            self._unload_scheduled_at = None
            self.log_event(
                f"Scheduled unload after active/queued jobs (grace {grace:.1f}s)",
                stage=self._stage,
            )

        return {
            "status": "scheduled",
            "unloaded": False,
            "scheduled": True,
            "previous_tts_model": None,
            "whisper_was_loaded": False,
            "grace_seconds": grace,
            "queued_requests": self._waiting_count,
        }

    def status(self) -> ManagerStatus:
        """Return a non-blocking snapshot of model and idle state."""
        idle_sec: float | None = None
        if self._last_used_at is not None and not self._busy and (
            self._tts_model is not None or self._whisper_loaded
        ):
            idle_sec = round(max(0.0, time.monotonic() - self._last_used_at), 2)

        elapsed_sec: float | None = None
        if self._busy and self._task_started_at is not None:
            elapsed_sec = round(max(0.0, time.monotonic() - self._task_started_at), 1)

        unload_in: float | None = None
        if self._unload_pending and not self._busy and self._unload_scheduled_at is not None:
            unload_in = round(max(0.0, self._unload_scheduled_at - time.monotonic()), 1)
        elif idle_sec is not None and self._idle_timeout_seconds > 0:
            unload_in = round(max(0.0, self._idle_timeout_seconds - idle_sec), 1)

        return ManagerStatus(
            loaded_tts_model=self._tts_model_id,
            whisper_loaded=self._whisper_loaded,
            busy=self._busy,
            idle_seconds=idle_sec,
            idle_timeout_seconds=self._idle_timeout_seconds,
            stage=self._stage,
            detail=self._detail,
            active_model_id=self._active_model_id,
            progress=self._progress,
            elapsed_seconds=elapsed_sec,
            queued_requests=self._waiting_count,
            unload_pending=self._unload_pending,
            unload_in_seconds=unload_in,
        )

    async def _reaper_loop(self) -> None:
        while True:
            await asyncio.sleep(self._idle_check_interval_seconds)
            if self._idle_timeout_seconds <= 0:
                continue
            if self._busy or self._last_used_at is None:
                continue
            if self._tts_model is None and not self._whisper_loaded:
                continue

            elapsed = time.monotonic() - self._last_used_at
            if elapsed < self._idle_timeout_seconds:
                continue

            async with self._lock:
                if self._busy or self._last_used_at is None:
                    continue
                if time.monotonic() - self._last_used_at >= self._idle_timeout_seconds:
                    await self.run_in_worker(self._unload_sync, "idle_timeout")

    def start_idle_reaper(self) -> None:
        """Start the background idle-unload task if enabled."""
        if self._idle_timeout_seconds > 0 and (self._reaper_task is None or self._reaper_task.done()):
            self._reaper_task = asyncio.create_task(self._reaper_loop(), name="mlx-idle-reaper")

    async def stop_idle_reaper(self) -> None:
        """Cancel and await the background idle-unload task."""
        if self._reaper_task is not None and not self._reaper_task.done():
            self._reaper_task.cancel()
            try:
                await self._reaper_task
            except asyncio.CancelledError:
                pass
        self._reaper_task = None

    async def shutdown(self) -> None:
        """Stop background tasks, unload models, and shut down worker executor."""
        await self.stop_idle_reaper()
        await self.unload_all(reason="shutdown")
        self._executor.shutdown(wait=True)
