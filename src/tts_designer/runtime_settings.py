"""Runtime environment detection and persistent model/server settings."""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import tempfile
import threading
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from tts_designer.config import Settings
from tts_designer.db import AppDatabase, database_size_bytes


def detect_total_memory_gb() -> float | None:
    """Return physical system memory in GiB, or None if unavailable."""
    try:
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        phys_pages = int(os.sysconf("SC_PHYS_PAGES"))
    except (ValueError, OSError, AttributeError):
        return None
    if page_size <= 0 or phys_pages <= 0:
        return None
    return round((page_size * phys_pages) / (1024**3), 1)


def recommended_max_batch_size(total_memory_gb: float | None = None) -> int:
    """Return a safe dynamic batch upper cap based on host unified/system RAM."""
    mem_gb = detect_total_memory_gb() if total_memory_gb is None else total_memory_gb
    if mem_gb is None or mem_gb <= 18.0:
        return 8
    if mem_gb <= 36.0:
        return 12
    return 16


def detect_runtime_environment() -> dict[str, str]:
    """Detect OS, CPU architecture, and available acceleration backend."""
    sys_name = platform.system()
    arch = platform.machine()

    has_mlx = importlib.util.find_spec("mlx") is not None
    has_cuda = False
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch

            has_cuda = bool(torch.cuda.is_available())
        except Exception:
            has_cuda = False

    if sys_name == "Darwin" and arch == "arm64" and has_mlx:
        backend = "mlx"
        device_label = f"macOS Apple Silicon ({arch}) · MLX"
    elif has_cuda:
        backend = "cuda"
        device_label = f"{sys_name} ({arch}) · NVIDIA CUDA"
    else:
        backend = "mlx" if has_mlx else "cpu"
        device_label = f"{sys_name} ({arch}) · {'MLX' if has_mlx else 'CPU'}"

    return {
        "os": sys_name,
        "arch": arch,
        "detected_backend": backend,
        "device_label": device_label,
    }


MODEL_PRESETS: dict[str, dict[str, list[dict[str, str]]]] = {
    "mlx": {
        "tts_custom_voice_model": [
            {
                "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit",
                "label": "Qwen3-TTS 1.7B CustomVoice (8-bit, Recommended)",
            },
            {
                "id": "mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit",
                "label": "Qwen3-TTS 0.6B CustomVoice (8-bit, Fast)",
            },
        ],
        "tts_base_model": [
            {
                "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit",
                "label": "Qwen3-TTS 1.7B Base (8-bit, Recommended)",
            },
            {
                "id": "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit",
                "label": "Qwen3-TTS 0.6B Base (8-bit, Fast)",
            },
        ],
        "tts_voice_design_model": [
            {
                "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit",
                "label": "Qwen3-TTS 1.7B VoiceDesign (8-bit, Recommended)",
            },
        ],
        "whisper_model": [
            {
                "id": "mlx-community/whisper-large-v3-turbo-q4",
                "label": "Whisper large-v3-turbo (q4, Recommended)",
            },
            {
                "id": "mlx-community/whisper-small-mlx",
                "label": "Whisper small (Light)",
            },
        ],
    },
    "torch": {
        "tts_custom_voice_model": [
            {
                "id": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
                "label": "Qwen3-TTS 1.7B CustomVoice (BF16)",
            },
            {
                "id": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
                "label": "Qwen3-TTS 0.6B CustomVoice (Fast)",
            },
        ],
        "tts_base_model": [
            {
                "id": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
                "label": "Qwen3-TTS 1.7B Base (BF16)",
            },
            {
                "id": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
                "label": "Qwen3-TTS 0.6B Base (Fast)",
            },
        ],
        "tts_voice_design_model": [
            {
                "id": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
                "label": "Qwen3-TTS 1.7B VoiceDesign (BF16)",
            },
        ],
        "whisper_model": [
            {
                "id": "large-v3-turbo",
                "label": "Whisper large-v3-turbo",
            },
            {
                "id": "small",
                "label": "Whisper small (Light)",
            },
        ],
    },
}


def dir_size_bytes(path: Path) -> int:
    """Return total byte size of a file or directory tree (0 if missing)."""
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    if not path.is_dir():
        return 0
    total = 0
    for entry in path.rglob("*"):
        if entry.is_file():
            try:
                total += entry.stat().st_size
            except OSError:
                continue
    return total


def resolve_hf_cache_dir(cfg: Settings | None = None) -> Path:
    """Return the active Hugging Face hub cache directory."""
    if cfg is not None:
        custom = cfg.resolve_model_cache_dir()
        if custom is not None:
            return custom
    hub_cache = os.environ.get("HF_HUB_CACHE")
    if hub_cache and hub_cache.strip():
        return Path(hub_cache.strip()).expanduser().resolve()
    hf_home = os.environ.get("HF_HOME")
    if hf_home and hf_home.strip():
        return (Path(hf_home.strip()).expanduser() / "hub").resolve()
    return (Path.home() / ".cache" / "huggingface" / "hub").resolve()


def build_storage_info(
    cfg: Settings,
    recent_data_roots: list[str] | None = None,
) -> dict[str, Any]:
    """Build resolved storage paths and disk usage summary for Settings."""
    voices_dir = cfg.resolve_data_path(cfg.voices_dir)
    history_dir = cfg.resolve_data_path(cfg.history_dir)
    db_path = cfg.resolve_data_path(cfg.database_path)
    voices_bytes = dir_size_bytes(voices_dir)
    history_bytes = dir_size_bytes(history_dir)
    db_bytes = database_size_bytes(db_path)
    custom_cache = cfg.resolve_model_cache_dir()
    return {
        "data_root": str(cfg.effective_data_root()),
        "is_custom_data_root": cfg.data_root is not None,
        "voices_dir": str(voices_dir),
        "history_dir": str(history_dir),
        "database_path": str(db_path),
        "database_bytes": db_bytes,
        "hf_cache_dir": str(resolve_hf_cache_dir(cfg)),
        "model_cache_dir": cfg.model_cache_dir or "",
        "is_custom_model_cache": custom_cache is not None,
        "voices_bytes": voices_bytes,
        "history_bytes": history_bytes,
        "total_data_bytes": voices_bytes + history_bytes + db_bytes,
        "recent_data_roots": list(recent_data_roots or []),
    }


class RuntimeSettingsPayload(BaseModel):
    """Persisted runtime overrides stored in SQLite runtime_settings table."""

    tts_backend: str | None = None
    tts_custom_voice_model: str | None = None
    tts_base_model: str | None = None
    tts_voice_design_model: str | None = None
    whisper_model: str | None = None
    idle_timeout_seconds: float | None = Field(default=None, ge=0.0, le=86400.0)
    history_max_items: int | None = Field(default=None, ge=1, le=10000)
    default_language: str | None = None
    model_cache_dir: str | None = None
    normalize_text: bool | None = None
    temperature: float | None = Field(default=None, ge=0.05, le=2.0)
    top_p: float | None = Field(default=None, ge=0.1, le=1.0)
    repetition_penalty: float | None = Field(default=None, ge=1.0, le=2.0)
    trim_silence: bool | None = None
    normalize_loudness: bool | None = None
    target_lufs: float | None = Field(default=None, ge=-36.0, le=-6.0)
    auto_chunk: bool | None = None
    dynamic_batch: bool | None = None
    chunk_max_words: int | None = Field(default=None, ge=5, le=200)
    chunk_batch_size: int | None = Field(default=None, ge=1, le=16)
    chunk_max_batch_size: int | None = Field(default=None, ge=1, le=32)
    crossfade_ms: int | None = Field(default=None, ge=0, le=500)
    sentence_pause_ms: int | None = Field(default=None, ge=0, le=5000)
    paragraph_pause_ms: int | None = Field(default=None, ge=0, le=8000)


class RuntimeSettingsStore:
    """Thread-safe SQLite store for runtime server/model overrides."""

    def __init__(
        self,
        project_root: Path | None = None,
        *,
        db: AppDatabase | None = None,
    ) -> None:
        self._project_root = (project_root or Path.cwd()).resolve()
        self._db = db if db is not None else AppDatabase((self._project_root / "tts_designer.db").resolve())
        self._owns_db = db is None
        self._lock = threading.RLock()

    @property
    def db(self) -> AppDatabase:
        """Return the underlying AppDatabase instance."""
        return self._db

    def _read_locked(self) -> RuntimeSettingsPayload:
        rows = self._db.query_all("SELECT key, value_json FROM runtime_settings")
        raw: dict[str, Any] = {}
        for row in rows:
            try:
                raw[str(row["key"])] = json.loads(str(row["value_json"]))
            except Exception:
                continue
        return RuntimeSettingsPayload.model_validate(raw)

    def _write_locked(self, payload: RuntimeSettingsPayload) -> None:
        data = payload.model_dump(exclude_none=True)
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM runtime_settings")
            for k, v in data.items():
                conn.execute(
                    "INSERT INTO runtime_settings (key, value_json) VALUES (?, ?)",
                    (k, json.dumps(v, ensure_ascii=False)),
                )

    def apply_to(self, cfg: Settings) -> None:
        with self._lock:
            overrides = self._read_locked()
            for field, val in overrides.model_dump(exclude_none=True).items():
                setattr(cfg, field, val)

    def update(self, cfg: Settings, updates: dict[str, Any]) -> bool:
        model_fields = {
            "tts_custom_voice_model",
            "tts_base_model",
            "tts_voice_design_model",
            "whisper_model",
        }
        changed_models = False
        with self._lock:
            prev_cache_dir = cfg.resolve_model_cache_dir()
            current = self._read_locked().model_dump(exclude_none=True)
            for k, v in updates.items():
                if k == "chunk_max_batch_size":
                    if v is None or int(v) <= 0:
                        current.pop(k, None)
                        setattr(cfg, k, None)
                    else:
                        iv = int(v)
                        current[k] = iv
                        setattr(cfg, k, iv)
                    continue
                if v is None:
                    continue
                if k == "model_cache_dir":
                    cleaned = str(v).strip()
                    if cleaned:
                        current[k] = cleaned
                        setattr(cfg, k, cleaned)
                    else:
                        current.pop(k, None)
                        setattr(cfg, k, None)
                    continue
                if k in model_fields and getattr(cfg, k, None) != v:
                    changed_models = True
                current[k] = v
                setattr(cfg, k, v)
            if cfg.resolve_model_cache_dir() != prev_cache_dir:
                changed_models = True
            validated = RuntimeSettingsPayload.model_validate(current)
            self._write_locked(validated)
        return changed_models

    def rebind(
        self,
        project_root: Path,
        *,
        db: AppDatabase | None = None,
    ) -> None:
        """Switch runtime settings store to a new data root."""
        with self._lock:
            self._project_root = project_root.resolve()
            if db is not None:
                self._db = db
                self._owns_db = False
            elif self._owns_db:
                self._db.rebind((self._project_root / "tts_designer.db").resolve())

    def close(self) -> None:
        """Close owned database connection if created internally."""
        if self._owns_db:
            self._db.close()


class StorageStatePayload(BaseModel):
    """Persisted app-level pointer for the active DATA_ROOT and recent vaults."""

    data_root: str | None = None
    recent_data_roots: list[str] = Field(default_factory=list)
    overridden_env: str = ""


class StorageStateStore:
    """Thread-safe YAML store for active and recent DATA_ROOT folders."""

    def __init__(self, state_path: Path, project_root: Path | None = None) -> None:
        self._project_root = (project_root or Path.cwd()).resolve()
        self._state_path = (
            state_path if state_path.is_absolute() else (self._project_root / state_path)
        ).resolve()
        self._lock = threading.RLock()

    def _read_locked(self) -> StorageStatePayload:
        if not self._state_path.is_file():
            return StorageStatePayload()
        raw = yaml.safe_load(self._state_path.read_text(encoding="utf-8")) or {}
        return StorageStatePayload.model_validate(raw)

    def _write_locked(self, payload: StorageStatePayload) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        dumped = yaml.safe_dump(
            payload.model_dump(),
            allow_unicode=True,
            sort_keys=False,
        )
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self._state_path.parent),
            prefix=".storage-",
            suffix=".yaml.tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(dumped)
            os.replace(tmp_path, self._state_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def apply_to(self, cfg: Settings) -> str:
        """Apply persisted DATA_ROOT if startup env matches overridden_env."""
        initial_cfg_root = str(cfg.data_root) if cfg.data_root is not None else ""
        with self._lock:
            if not self._state_path.is_file():
                return initial_cfg_root
            payload = self._read_locked()
            if initial_cfg_root == payload.overridden_env:
                cfg.data_root = Path(payload.data_root) if payload.data_root else None
        return initial_cfg_root

    def record_switch(
        self,
        *,
        new_data_root: Path | None,
        previous_root: Path,
        new_resolved_root: Path,
        overridden_env: str,
    ) -> list[str]:
        """Persist new active DATA_ROOT and update recent_data_roots (up to 6)."""
        with self._lock:
            existing = self._read_locked()
            candidates = [str(new_resolved_root), str(previous_root), *existing.recent_data_roots]
            recents: list[str] = []
            for item in candidates:
                cleaned = item.strip()
                if cleaned and cleaned not in recents:
                    recents.append(cleaned)
                if len(recents) >= 6:
                    break
            payload = StorageStatePayload(
                data_root=str(new_data_root) if new_data_root else None,
                recent_data_roots=recents,
                overridden_env=overridden_env,
            )
            self._write_locked(payload)
            return recents

    def recent_roots(self) -> list[str]:
        """Return saved recent_data_roots."""
        with self._lock:
            return list(self._read_locked().recent_data_roots)
