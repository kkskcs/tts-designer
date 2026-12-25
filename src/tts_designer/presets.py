"""Persistent SQLite preset store for sample scripts and voice design prompts."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from tts_designer.db import AppDatabase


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
    """Collection schema for script and voice design presets."""

    scripts: list[ScriptPreset] = Field(default_factory=list)
    voice_designs: list[DesignPreset] = Field(default_factory=list)


class PresetStore:
    """Thread-safe SQLite-backed store for scripts and voice design presets."""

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

    def _upsert_script_locked(
        self,
        conn: sqlite3.Connection,
        preset: ScriptPreset,
        *,
        sort_order: int | None = None,
    ) -> None:
        if sort_order is None:
            existing = conn.execute(
                "SELECT sort_order FROM script_presets WHERE id = ?", (preset.id,)
            ).fetchone()
            if existing is not None:
                eff_order = int(existing["sort_order"])
            else:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM script_presets"
                ).fetchone()
                eff_order = int(max_row["next_order"]) if max_row is not None else 0
        else:
            eff_order = sort_order

        conn.execute(
            """
            INSERT INTO script_presets (id, label, language, text, sort_order)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                label = excluded.label,
                language = excluded.language,
                text = excluded.text,
                sort_order = excluded.sort_order
            """,
            (preset.id, preset.label, preset.language, preset.text, eff_order),
        )

    def _upsert_design_locked(
        self,
        conn: sqlite3.Connection,
        preset: DesignPreset,
        *,
        sort_order: int | None = None,
    ) -> None:
        if sort_order is None:
            existing = conn.execute(
                "SELECT sort_order FROM design_presets WHERE id = ?", (preset.id,)
            ).fetchone()
            if existing is not None:
                eff_order = int(existing["sort_order"])
            else:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM design_presets"
                ).fetchone()
                eff_order = int(max_row["next_order"]) if max_row is not None else 0
        else:
            eff_order = sort_order

        conn.execute(
            """
            INSERT INTO design_presets (id, label, language, gender, instruct, sort_order)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                label = excluded.label,
                language = excluded.language,
                gender = excluded.gender,
                instruct = excluded.instruct,
                sort_order = excluded.sort_order
            """,
            (
                preset.id,
                preset.label,
                preset.language,
                preset.gender,
                preset.instruct,
                eff_order,
            ),
        )

    def seed_default_presets(self, defaults_yaml_path: Path) -> bool:
        """Seed bundled default presets once into an unbootstrapped empty database."""
        with self._lock, self._db.transaction() as conn:
            boot_row = conn.execute(
                "SELECT value FROM schema_meta WHERE key = 'presets_bootstrapped'"
            ).fetchone()
            if boot_row is not None and boot_row["value"] == "1":
                return False

            s_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM script_presets").fetchone()
            d_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM design_presets").fetchone()
            if (s_cnt is not None and int(s_cnt["cnt"]) > 0) or (
                d_cnt is not None and int(d_cnt["cnt"]) > 0
            ):
                conn.execute(
                    "INSERT INTO schema_meta (key, value) VALUES ('presets_bootstrapped', '1') "
                    "ON CONFLICT(key) DO UPDATE SET value = '1'"
                )
                return False

            if defaults_yaml_path.is_file():
                raw = yaml.safe_load(defaults_yaml_path.read_text(encoding="utf-8")) or {}
                parsed = PresetsFile.model_validate(raw)
                for idx, item in enumerate(parsed.scripts):
                    self._upsert_script_locked(conn, item, sort_order=idx)
                for idx, item in enumerate(parsed.voice_designs):
                    self._upsert_design_locked(conn, item, sort_order=idx)

            conn.execute(
                "INSERT INTO schema_meta (key, value) VALUES ('presets_bootstrapped', '1') "
                "ON CONFLICT(key) DO UPDATE SET value = '1'"
            )
            return True

    def get_all(self) -> PresetsFile:
        with self._lock:
            s_rows = self._db.query_all(
                "SELECT id, label, language, text FROM script_presets ORDER BY sort_order ASC, id ASC"
            )
            d_rows = self._db.query_all(
                "SELECT id, label, language, gender, instruct FROM design_presets ORDER BY sort_order ASC, id ASC"
            )
            return PresetsFile(
                scripts=[
                    ScriptPreset(
                        id=r["id"],
                        label=r["label"],
                        language=r["language"],
                        text=r["text"],
                    )
                    for r in s_rows
                ],
                voice_designs=[
                    DesignPreset(
                        id=r["id"],
                        label=r["label"],
                        language=r["language"],
                        gender=r["gender"],
                        instruct=r["instruct"],
                    )
                    for r in d_rows
                ],
            )

    def rebind(
        self,
        project_root: Path,
        *,
        db: AppDatabase | None = None,
    ) -> None:
        """Switch preset store to a new data root."""
        with self._lock:
            self._project_root = project_root.resolve()
            if db is not None:
                self._db = db
                self._owns_db = False
            elif self._owns_db:
                self._db.rebind((self._project_root / "tts_designer.db").resolve())

    def upsert_script(self, preset: ScriptPreset) -> ScriptPreset:
        with self._lock, self._db.transaction() as conn:
            self._upsert_script_locked(conn, preset)
            return preset

    def delete_script(self, preset_id: str) -> bool:
        with self._lock, self._db.transaction() as conn:
            cur = conn.execute("DELETE FROM script_presets WHERE id = ?", (preset_id,))
            return cur.rowcount > 0

    def upsert_design(self, preset: DesignPreset) -> DesignPreset:
        with self._lock, self._db.transaction() as conn:
            self._upsert_design_locked(conn, preset)
            return preset

    def delete_design(self, preset_id: str) -> bool:
        with self._lock, self._db.transaction() as conn:
            cur = conn.execute("DELETE FROM design_presets WHERE id = ?", (preset_id,))
            return cur.rowcount > 0

    def close(self) -> None:
        """Close owned database connection if created internally."""
        if self._owns_db:
            self._db.close()
