"""Persistent disk-backed generation history store."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from tts_designer.audio import AudioFormat


class HistoryItem(BaseModel):
    """Metadata for a single generated TTS history entry."""

    id: str
    created_at: str
    voice: str
    voice_label: str
    is_voice_design: bool = False
    voice_design_engine: str | None = None
    gender: str | None = None
    language: str = "Korean"
    instructions: str | None = None
    text: str
    response_format: AudioFormat = "mp3"
    duration_sec: float = 0.0
    sample_rate: int = 24000
    has_timings: bool = False
    audio_url: str


class HistoryStore:
    """Thread-safe JSON + file store for generated speech samples."""

    def __init__(
        self,
        history_dir: Path,
        project_root: Path | None = None,
        max_items: int = 30,
    ) -> None:
        self._project_root = (project_root or Path.cwd()).resolve()
        self._history_dir = (
            history_dir if history_dir.is_absolute() else (self._project_root / history_dir)
        ).resolve()
        self._index_path = self._history_dir / "index.json"
        self._max_items = max(1, int(max_items))
        self._lock = threading.RLock()
        self._items: list[HistoryItem] = []
        self._load_locked()

    def _load_locked(self) -> None:
        if not self._index_path.is_file():
            self._items = []
            return
        try:
            raw = json.loads(self._index_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._items = [HistoryItem.model_validate(entry) for entry in raw]
            else:
                self._items = []
        except Exception:
            self._items = []

    def _save_locked(self) -> None:
        self._history_dir.mkdir(parents=True, exist_ok=True)
        payload = [item.model_dump(mode="json") for item in self._items]
        dumped = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self._history_dir),
            prefix=".index-",
            suffix=".json.tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(dumped)
            os.replace(tmp_path, self._index_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def _prune_locked(self) -> None:
        if len(self._items) <= self._max_items:
            return
        removed = self._items[self._max_items :]
        self._items = self._items[: self._max_items]
        for item in removed:
            item_dir = (self._history_dir / item.id).resolve()
            if item_dir.parent == self._history_dir and item_dir.is_dir():
                shutil.rmtree(item_dir, ignore_errors=True)

    def set_max_items(self, max_items: int) -> None:
        with self._lock:
            self._max_items = max(1, int(max_items))
            self._prune_locked()
            self._save_locked()

    def rebind(
        self,
        history_dir: Path,
        project_root: Path,
        max_items: int | None = None,
    ) -> None:
        """Switch history store to a new data root and reload immediately."""
        with self._lock:
            self._project_root = project_root.resolve()
            self._history_dir = (
                history_dir if history_dir.is_absolute() else (self._project_root / history_dir)
            ).resolve()
            self._index_path = self._history_dir / "index.json"
            if max_items is not None:
                self._max_items = max(1, int(max_items))
            self._items = []
            self._load_locked()

    def add_entry(
        self,
        *,
        voice: str,
        voice_label: str,
        is_voice_design: bool,
        voice_design_engine: str | None,
        gender: str | None,
        language: str,
        instructions: str | None,
        text: str,
        response_format: AudioFormat,
        duration_sec: float,
        sample_rate: int,
        audio_bytes: bytes,
        timings_payload: dict[str, Any] | None = None,
    ) -> HistoryItem:
        with self._lock:
            self._history_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            item_id = f"{ts}-{secrets.token_hex(3)}"
            item_dir = (self._history_dir / item_id).resolve()
            item_dir.mkdir(parents=True, exist_ok=True)

            audio_file = item_dir / f"audio.{response_format}"
            audio_file.write_bytes(audio_bytes)

            has_timings = timings_payload is not None
            if timings_payload is not None:
                timings_file = item_dir / "timings.json"
                timings_file.write_text(
                    json.dumps(timings_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

            item = HistoryItem(
                id=item_id,
                created_at=datetime.now(timezone.utc).isoformat(),
                voice=voice,
                voice_label=voice_label,
                is_voice_design=is_voice_design,
                voice_design_engine=voice_design_engine,
                gender=gender,
                language=language,
                instructions=instructions,
                text=text,
                response_format=response_format,
                duration_sec=round(float(duration_sec), 3),
                sample_rate=int(sample_rate),
                has_timings=has_timings,
                audio_url=f"/history/{item_id}/audio",
            )
            self._items.insert(0, item)
            self._prune_locked()
            self._save_locked()
            return item

    def list_items(self) -> list[HistoryItem]:
        with self._lock:
            return [item.model_copy() for item in self._items]

    def get_item(self, item_id: str) -> HistoryItem | None:
        with self._lock:
            for item in self._items:
                if item.id == item_id:
                    return item.model_copy()
            return None

    def get_audio_path(self, item_id: str) -> Path | None:
        with self._lock:
            item = self.get_item(item_id)
            if item is None:
                return None
            p = (self._history_dir / item.id / f"audio.{item.response_format}").resolve()
            return p if p.is_file() else None

    def get_timings(self, item_id: str) -> dict[str, Any] | None:
        with self._lock:
            item = self.get_item(item_id)
            if item is None or not item.has_timings:
                return None
            p = (self._history_dir / item.id / "timings.json").resolve()
            if not p.is_file():
                return None
            return json.loads(p.read_text(encoding="utf-8"))

    def delete_item(self, item_id: str) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = [item for item in self._items if item.id != item_id]
            if len(self._items) == before:
                return False
            item_dir = (self._history_dir / item_id).resolve()
            if item_dir.parent == self._history_dir and item_dir.is_dir():
                shutil.rmtree(item_dir, ignore_errors=True)
            self._save_locked()
            return True

    def clear_all(self) -> int:
        with self._lock:
            count = len(self._items)
            for item in self._items:
                item_dir = (self._history_dir / item.id).resolve()
                if item_dir.parent == self._history_dir and item_dir.is_dir():
                    shutil.rmtree(item_dir, ignore_errors=True)
            self._items = []
            self._save_locked()
            return count
