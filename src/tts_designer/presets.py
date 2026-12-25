"""Persistent preset store for sample scripts and voice design prompts."""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class ScriptPreset(BaseModel):
    """Reusable sample text preset for quick synthesis testing."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=60)
    language: str = Field(default="English", min_length=1, max_length=32)
    text: str = Field(..., min_length=1, max_length=4000)


class DesignPreset(BaseModel):
    """Reusable VoiceDesign prompt preset."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=60)
    language: str = Field(default="English", min_length=1, max_length=32)
    gender: Literal["male", "female", "neutral", ""] = ""
    instruct: str = Field(..., min_length=1, max_length=2000)


class PresetsFile(BaseModel):
    """Root YAML schema for voices/presets.yaml."""

    scripts: list[ScriptPreset] = Field(default_factory=list)
    voice_designs: list[DesignPreset] = Field(default_factory=list)


class PresetStore:
    """Thread-safe YAML-backed store for scripts and voice design presets."""

    def __init__(self, config_path: Path, project_root: Path | None = None) -> None:
        self._project_root = project_root or Path.cwd()
        self._config_path = (
            config_path if config_path.is_absolute() else (self._project_root / config_path)
        )
        self._lock = threading.RLock()
        self._data = PresetsFile()
        self._last_mtime: float | None = None
        self._reload_if_needed(force=True)

    def _reload_if_needed(self, force: bool = False) -> None:
        if not self._config_path.exists():
            if force:
                self._data = PresetsFile()
                self._last_mtime = None
            return
        mtime = self._config_path.stat().st_mtime
        if not force and self._last_mtime is not None and mtime == self._last_mtime:
            return
        raw = yaml.safe_load(self._config_path.read_text(encoding="utf-8")) or {}
        self._data = PresetsFile.model_validate(raw)
        self._last_mtime = mtime

    def _save(self) -> None:
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = self._data.model_dump(mode="json")
        dumped = yaml.safe_dump(payload, allow_unicode=True, sort_keys=False)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self._config_path.parent),
            prefix=".presets-",
            suffix=".yaml.tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(dumped)
            os.replace(tmp_path, self._config_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise
        self._last_mtime = self._config_path.stat().st_mtime

    def get_all(self) -> PresetsFile:
        with self._lock:
            self._reload_if_needed()
            return self._data.model_copy(deep=True)

    def rebind(self, config_path: Path, project_root: Path) -> None:
        """Switch preset store to a new data root and reload immediately."""
        with self._lock:
            self._project_root = project_root.resolve()
            self._config_path = (
                config_path if config_path.is_absolute() else (self._project_root / config_path)
            )
            self._last_mtime = None
            self._reload_if_needed(force=True)

    def upsert_script(self, preset: ScriptPreset) -> ScriptPreset:
        with self._lock:
            self._reload_if_needed()
            scripts = list(self._data.scripts)
            for idx, item in enumerate(scripts):
                if item.id == preset.id:
                    scripts[idx] = preset
                    break
            else:
                scripts.append(preset)
            self._data.scripts = scripts
            self._save()
            return preset

    def delete_script(self, preset_id: str) -> bool:
        with self._lock:
            self._reload_if_needed()
            before = len(self._data.scripts)
            self._data.scripts = [item for item in self._data.scripts if item.id != preset_id]
            if len(self._data.scripts) == before:
                return False
            self._save()
            return True

    def upsert_design(self, preset: DesignPreset) -> DesignPreset:
        with self._lock:
            self._reload_if_needed()
            designs = list(self._data.voice_designs)
            for idx, item in enumerate(designs):
                if item.id == preset.id:
                    designs[idx] = preset
                    break
            else:
                designs.append(preset)
            self._data.voice_designs = designs
            self._save()
            return preset

    def delete_design(self, preset_id: str) -> bool:
        with self._lock:
            self._reload_if_needed()
            before = len(self._data.voice_designs)
            self._data.voice_designs = [
                item for item in self._data.voice_designs if item.id != preset_id
            ]
            if len(self._data.voice_designs) == before:
                return False
            self._save()
            return True
