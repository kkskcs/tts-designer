"""Persistent SQLite + disk audio store for generated speech history."""

from __future__ import annotations

import json
import secrets
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from tts_designer.audio import AudioFormat
from tts_designer.db import AppDatabase, build_search_clause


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
    speaker_similarity: float | None = None
    audio_url: str


def _history_search_text(item: HistoryItem) -> str:
    return " ".join(
        [
            item.text,
            item.voice,
            item.voice_label,
            item.instructions or "",
        ]
    )


def _row_to_history_item(row: sqlite3.Row) -> HistoryItem:
    return HistoryItem(
        id=row["id"],
        created_at=row["created_at"],
        voice=row["voice"],
        voice_label=row["voice_label"],
        is_voice_design=bool(row["is_voice_design"]),
        voice_design_engine=row["voice_design_engine"],
        gender=row["gender"],
        language=row["language"] or "Korean",
        instructions=row["instructions"],
        text=row["text"],
        response_format=row["response_format"],
        duration_sec=float(row["duration_sec"]),
        sample_rate=int(row["sample_rate"]),
        has_timings=bool(row["has_timings"]),
        speaker_similarity=float(row["speaker_similarity"])
        if row["speaker_similarity"] is not None
        else None,
        audio_url=row["audio_url"],
    )


class HistoryStore:
    """Thread-safe SQLite + audio file store for generated speech samples."""

    def __init__(
        self,
        history_dir: Path,
        project_root: Path | None = None,
        max_items: int = 30,
        *,
        db: AppDatabase | None = None,
    ) -> None:
        self._project_root = (project_root or Path.cwd()).resolve()
        self._history_dir = (
            history_dir if history_dir.is_absolute() else (self._project_root / history_dir)
        ).resolve()
        self._max_items = max(1, int(max_items))
        self._db = db if db is not None else AppDatabase((self._project_root / "tts_designer.db").resolve())
        self._owns_db = db is None
        self._lock = threading.RLock()

    @property
    def db(self) -> AppDatabase:
        """Return the underlying AppDatabase instance."""
        return self._db

    def _insert_row_locked(
        self,
        conn: sqlite3.Connection,
        item: HistoryItem,
        *,
        seq: int,
        timings_json: str | None = None,
    ) -> None:
        search_text = _history_search_text(item)
        conn.execute(
            """
            INSERT INTO history (
                id, created_at, seq, voice, voice_label, is_voice_design,
                voice_design_engine, gender, language, instructions, text,
                response_format, duration_sec, sample_rate, has_timings,
                timings_json, speaker_similarity, audio_url, search_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                created_at = excluded.created_at,
                seq = excluded.seq,
                voice = excluded.voice,
                voice_label = excluded.voice_label,
                is_voice_design = excluded.is_voice_design,
                voice_design_engine = excluded.voice_design_engine,
                gender = excluded.gender,
                language = excluded.language,
                instructions = excluded.instructions,
                text = excluded.text,
                response_format = excluded.response_format,
                duration_sec = excluded.duration_sec,
                sample_rate = excluded.sample_rate,
                has_timings = excluded.has_timings,
                timings_json = excluded.timings_json,
                speaker_similarity = excluded.speaker_similarity,
                audio_url = excluded.audio_url,
                search_text = excluded.search_text
            """,
            (
                item.id,
                item.created_at,
                seq,
                item.voice,
                item.voice_label,
                1 if item.is_voice_design else 0,
                item.voice_design_engine,
                item.gender,
                item.language,
                item.instructions,
                item.text,
                item.response_format,
                float(item.duration_sec),
                int(item.sample_rate),
                1 if item.has_timings else 0,
                timings_json,
                item.speaker_similarity,
                item.audio_url,
                search_text,
            ),
        )
        conn.execute("DELETE FROM history_fts WHERE history_id = ?", (item.id,))
        conn.execute(
            "INSERT INTO history_fts (history_id, search_text) VALUES (?, ?)",
            (item.id, search_text),
        )

    def _prune_locked(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            "SELECT id FROM history ORDER BY created_at DESC, seq DESC LIMIT -1 OFFSET ?",
            (self._max_items,),
        ).fetchall()
        for row in rows:
            item_id = str(row["id"])
            conn.execute("DELETE FROM history WHERE id = ?", (item_id,))
            conn.execute("DELETE FROM history_fts WHERE history_id = ?", (item_id,))
            item_dir = (self._history_dir / item_id).resolve()
            if item_dir.parent == self._history_dir and item_dir.is_dir():
                shutil.rmtree(item_dir, ignore_errors=True)

    def set_max_items(self, max_items: int) -> None:
        with self._lock, self._db.transaction() as conn:
            self._max_items = max(1, int(max_items))
            self._prune_locked(conn)

    def rebind(
        self,
        history_dir: Path,
        project_root: Path,
        max_items: int | None = None,
        *,
        db: AppDatabase | None = None,
    ) -> None:
        """Switch history store to a new data root."""
        with self._lock:
            self._project_root = project_root.resolve()
            self._history_dir = (
                history_dir if history_dir.is_absolute() else (self._project_root / history_dir)
            ).resolve()
            if max_items is not None:
                self._max_items = max(1, int(max_items))
            if db is not None:
                self._db = db
                self._owns_db = False
            elif self._owns_db:
                self._db.rebind((self._project_root / "tts_designer.db").resolve())

    def insert_existing_item(
        self,
        item: HistoryItem,
        timings_payload: dict[str, Any] | None = None,
        *,
        seq: int,
    ) -> None:
        """Insert a pre-existing HistoryItem (used by data migration)."""
        timings_json = (
            json.dumps(timings_payload, ensure_ascii=False)
            if timings_payload is not None
            else None
        )
        normalized = item.model_copy(update={"has_timings": timings_payload is not None})
        with self._lock, self._db.transaction() as conn:
            self._insert_row_locked(conn, normalized, seq=seq, timings_json=timings_json)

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
        speaker_similarity: float | None = None,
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
            timings_json = (
                json.dumps(timings_payload, ensure_ascii=False)
                if timings_payload is not None
                else None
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
                speaker_similarity=speaker_similarity,
                audio_url=f"/history/{item_id}/audio",
            )
            with self._db.transaction() as conn:
                seq_row = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM history"
                ).fetchone()
                next_seq = int(seq_row["next_seq"]) if seq_row is not None else 1
                self._insert_row_locked(
                    conn, item, seq=next_seq, timings_json=timings_json
                )
                self._prune_locked(conn)
            return item

    def query_items(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        q: str | None = None,
        voice: str | None = None,
    ) -> tuple[list[HistoryItem], int]:
        """Query history items with optional voice filter, FTS5/REGEXP search, and pagination."""
        clauses: list[str] = []
        params: list[Any] = []

        if voice is not None and voice.strip():
            clauses.append("LOWER(h.voice) = ?")
            params.append(voice.strip().lower())
        if q is not None and q.strip():
            search_sql, search_params = build_search_clause(
                q.strip(),
                fts_table="history_fts",
                fts_id_col="history_id",
                row_id_col="h.id",
                search_col="h.search_text",
            )
            clauses.append(search_sql)
            params.extend(search_params)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        count_row = self._db.query_one(
            f"SELECT COUNT(*) AS cnt FROM history h {where_sql}",
            params,
        )
        total = int(count_row["cnt"]) if count_row is not None else 0

        if limit is None:
            rows = self._db.query_all(
                f"SELECT h.* FROM history h {where_sql} ORDER BY h.created_at DESC, h.seq DESC",
                params,
            )
        else:
            rows = self._db.query_all(
                f"SELECT h.* FROM history h {where_sql} ORDER BY h.created_at DESC, h.seq DESC LIMIT ? OFFSET ?",
                [*params, int(limit), int(offset)],
            )
        return [_row_to_history_item(row) for row in rows], total

    def list_items(self) -> list[HistoryItem]:
        """Return all history entries ordered newest first."""
        items, _ = self.query_items()
        return items

    def get_item(self, item_id: str) -> HistoryItem | None:
        row = self._db.query_one("SELECT * FROM history WHERE id = ?", (item_id,))
        return _row_to_history_item(row) if row is not None else None

    def get_audio_path(self, item_id: str) -> Path | None:
        item = self.get_item(item_id)
        if item is None:
            return None
        p = (self._history_dir / item.id / f"audio.{item.response_format}").resolve()
        return p if p.is_file() else None

    def get_timings(self, item_id: str) -> dict[str, Any] | None:
        row = self._db.query_one(
            "SELECT has_timings, timings_json FROM history WHERE id = ?", (item_id,)
        )
        if row is None or not bool(row["has_timings"]) or not row["timings_json"]:
            return None
        return json.loads(str(row["timings_json"]))

    def delete_item(self, item_id: str) -> bool:
        with self._lock, self._db.transaction() as conn:
            row = conn.execute("SELECT 1 FROM history WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                return False
            conn.execute("DELETE FROM history WHERE id = ?", (item_id,))
            conn.execute("DELETE FROM history_fts WHERE history_id = ?", (item_id,))
            item_dir = (self._history_dir / item_id).resolve()
            if item_dir.parent == self._history_dir and item_dir.is_dir():
                shutil.rmtree(item_dir, ignore_errors=True)
            return True

    def clear_all(self) -> int:
        with self._lock, self._db.transaction() as conn:
            rows = conn.execute("SELECT id FROM history").fetchall()
            count = len(rows)
            for row in rows:
                item_dir = (self._history_dir / str(row["id"])).resolve()
                if item_dir.parent == self._history_dir and item_dir.is_dir():
                    shutil.rmtree(item_dir, ignore_errors=True)
            conn.execute("DELETE FROM history")
            conn.execute("DELETE FROM history_fts")
            return count

    def close(self) -> None:
        """Close owned database connection if created internally."""
        if self._owns_db:
            self._db.close()
