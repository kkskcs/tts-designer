"""SQLite WAL + FTS5 storage layer for voices and generation history."""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_REGEX_META_RE = re.compile(r"[\^\$\.\*\+\?\(\)\[\]\{\}\|\\]")


def _sqlite_regexp(pattern: str | None, value: str | None) -> int:
    """Case-insensitive REGEXP implementation with literal substring fallback."""
    if pattern is None or value is None:
        return 0
    try:
        return 1 if re.search(pattern, value, re.IGNORECASE) else 0
    except re.error:
        return 1 if pattern.lower() in value.lower() else 0


def database_size_bytes(db_path: Path) -> int:
    """Return total bytes used by a SQLite database and its WAL/SHM sidecars."""
    total = 0
    for candidate in (
        db_path,
        Path(f"{db_path}-wal"),
        Path(f"{db_path}-shm"),
    ):
        if candidate.is_file():
            try:
                total += candidate.stat().st_size
            except OSError:
                continue
    return total


def build_search_clause(
    q: str,
    *,
    fts_table: str,
    fts_id_col: str,
    row_id_col: str,
    search_col: str,
) -> tuple[str, list[Any]]:
    """Build a SQL WHERE predicate using REGEXP, FTS5 trigram, or INSTR."""
    if _REGEX_META_RE.search(q):
        return f"{search_col} REGEXP ?", [q]
    if len(q) >= 3:
        fts_query = '"' + q.replace('"', '""') + '"'
        return (
            f"{row_id_col} IN (SELECT {fts_id_col} FROM {fts_table} WHERE {fts_table} MATCH ?)",
            [fts_query],
        )
    return f"INSTR(LOWER({search_col}), ?) > 0", [q.lower()]


class AppDatabase:
    """Thread-safe SQLite database connection with WAL mode and FTS5 indexes."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._lock = threading.RLock()
        self._tx_depth = 0
        self._conn: sqlite3.Connection | None = None
        with self._lock:
            self._open_locked()

    @property
    def db_path(self) -> Path:
        """Return resolved path to the SQLite database file."""
        return self._db_path

    def _ensure_open_locked(self) -> sqlite3.Connection:
        if self._conn is None:
            self._open_locked()
        assert self._conn is not None
        return self._conn

    def _open_locked(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self._db_path),
            check_same_thread=False,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.create_function("REGEXP", 2, _sqlite_regexp, deterministic=True)
        self._init_schema_locked(conn)
        self._conn = conn

    def _init_schema_locked(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            INSERT OR IGNORE INTO schema_meta (key, value)
            VALUES ('schema_version', '1');

            CREATE TABLE IF NOT EXISTS voices (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL,
                gender TEXT,
                language TEXT NOT NULL DEFAULT 'Korean',
                speaker TEXT,
                instruct TEXT,
                ref_audio TEXT,
                ref_text TEXT,
                avatar TEXT,
                model TEXT,
                sampling_preset TEXT,
                pause_preset TEXT,
                target_lufs REAL,
                description TEXT NOT NULL DEFAULT '',
                tags_json TEXT NOT NULL DEFAULT '[]',
                tags_text TEXT NOT NULL DEFAULT '',
                search_text TEXT NOT NULL DEFAULT '',
                favorite INTEGER NOT NULL DEFAULT 0,
                published INTEGER NOT NULL DEFAULT 0,
                deprecated INTEGER NOT NULL DEFAULT 0,
                created_at TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_voices_mode ON voices(mode);
            CREATE INDEX IF NOT EXISTS idx_voices_gender ON voices(gender);
            CREATE INDEX IF NOT EXISTS idx_voices_language ON voices(language COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_voices_favorite ON voices(favorite);
            CREATE INDEX IF NOT EXISTS idx_voices_published ON voices(published);
            CREATE INDEX IF NOT EXISTS idx_voices_created_at ON voices(created_at DESC, sort_order DESC);

            CREATE TABLE IF NOT EXISTS voice_tags (
                voice_id TEXT NOT NULL,
                tag TEXT NOT NULL,
                PRIMARY KEY (voice_id, tag),
                FOREIGN KEY (voice_id) REFERENCES voices(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_voice_tags_tag ON voice_tags(tag);

            CREATE VIRTUAL TABLE IF NOT EXISTS voices_fts USING fts5(
                voice_id UNINDEXED,
                search_text,
                tokenize='trigram case_sensitive 0'
            );

            CREATE TABLE IF NOT EXISTS history (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                seq INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'studio',
                voice TEXT NOT NULL,
                voice_label TEXT NOT NULL,
                is_voice_design INTEGER NOT NULL DEFAULT 0,
                voice_design_engine TEXT,
                gender TEXT,
                language TEXT NOT NULL DEFAULT 'Korean',
                instructions TEXT,
                text TEXT NOT NULL,
                response_format TEXT NOT NULL DEFAULT 'mp3',
                duration_sec REAL NOT NULL DEFAULT 0.0,
                sample_rate INTEGER NOT NULL DEFAULT 24000,
                has_timings INTEGER NOT NULL DEFAULT 0,
                timings_json TEXT,
                speaker_similarity REAL,
                generation_time_sec REAL,
                chunk_count INTEGER NOT NULL DEFAULT 1,
                request_params_json TEXT,
                status TEXT NOT NULL DEFAULT 'done',
                error TEXT,
                audio_url TEXT NOT NULL,
                search_text TEXT NOT NULL DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_history_created_at ON history(created_at DESC, seq DESC);
            CREATE INDEX IF NOT EXISTS idx_history_voice ON history(voice COLLATE NOCASE);

            CREATE VIRTUAL TABLE IF NOT EXISTS history_fts USING fts5(
                history_id UNINDEXED,
                search_text,
                tokenize='trigram case_sensitive 0'
            );

            CREATE TABLE IF NOT EXISTS script_presets (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'English',
                text TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS design_presets (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'English',
                gender TEXT NOT NULL DEFAULT '',
                instruct TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS runtime_settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
            """
        )
        voice_cols = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(voices)").fetchall()
        }
        if "sampling_preset" not in voice_cols:
            if "tone_preset" in voice_cols:
                conn.execute("ALTER TABLE voices RENAME COLUMN tone_preset TO sampling_preset")
            elif "clone_preset" in voice_cols:
                conn.execute("ALTER TABLE voices RENAME COLUMN clone_preset TO sampling_preset")
            else:
                conn.execute("ALTER TABLE voices ADD COLUMN sampling_preset TEXT")
        if "pause_preset" not in voice_cols:
            conn.execute("ALTER TABLE voices ADD COLUMN pause_preset TEXT")
        if "target_lufs" not in voice_cols:
            conn.execute("ALTER TABLE voices ADD COLUMN target_lufs REAL")
        if "deprecated" not in voice_cols:
            conn.execute("ALTER TABLE voices ADD COLUMN deprecated INTEGER NOT NULL DEFAULT 0")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_voices_deprecated ON voices(deprecated)")
        history_cols = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(history)").fetchall()
        }
        if "speaker_similarity" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN speaker_similarity REAL")
        if "source" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN source TEXT NOT NULL DEFAULT 'studio'")
        if "generation_time_sec" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN generation_time_sec REAL")
        if "chunk_count" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN chunk_count INTEGER NOT NULL DEFAULT 1")
        if "request_params_json" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN request_params_json TEXT")
        if "status" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN status TEXT NOT NULL DEFAULT 'done'")
        if "error" not in history_cols:
            conn.execute("ALTER TABLE history ADD COLUMN error TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_history_source ON history(source)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_history_status ON history(status)")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Re-entrant write transaction under the database lock."""
        with self._lock:
            conn = self._ensure_open_locked()
            is_outer = self._tx_depth == 0
            if is_outer:
                conn.execute("BEGIN IMMEDIATE")
            self._tx_depth += 1
            try:
                yield conn
            except Exception:
                self._tx_depth -= 1
                if is_outer:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                raise
            else:
                self._tx_depth -= 1
                if is_outer:
                    conn.execute("COMMIT")

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> sqlite3.Cursor:
        """Execute a single SQL statement under the lock."""
        with self._lock:
            conn = self._ensure_open_locked()
            return conn.execute(sql, params)

    def query_all(
        self, sql: str, params: tuple[Any, ...] | list[Any] = ()
    ) -> list[sqlite3.Row]:
        """Execute a SELECT query and return all rows."""
        with self._lock:
            conn = self._ensure_open_locked()
            return conn.execute(sql, params).fetchall()

    def query_one(
        self, sql: str, params: tuple[Any, ...] | list[Any] = ()
    ) -> sqlite3.Row | None:
        """Execute a SELECT query and return the first row or None."""
        with self._lock:
            conn = self._ensure_open_locked()
            return conn.execute(sql, params).fetchone()

    def get_meta(self, key: str) -> str | None:
        """Read a metadata value from schema_meta."""
        row = self.query_one("SELECT value FROM schema_meta WHERE key = ?", (key,))
        return str(row["value"]) if row is not None else None

    def set_meta(self, key: str, value: str) -> None:
        """Write a metadata value into schema_meta."""
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO schema_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def backup_to(self, dest_path: Path) -> None:
        """Create a WAL-safe snapshot of this database at dest_path."""
        resolved_dest = dest_path.resolve()
        resolved_dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            conn = self._ensure_open_locked()
            dst_conn = sqlite3.connect(str(resolved_dest))
            try:
                conn.backup(dst_conn)
            finally:
                dst_conn.close()

    def rebind(self, new_db_path: Path) -> None:
        """Close the current connection and open the database at new_db_path."""
        with self._lock:
            self.close()
            self._db_path = new_db_path.resolve()
            self._tx_depth = 0
            self._open_locked()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None
                    self._tx_depth = 0
