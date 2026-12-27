"""Voice profile registry backed by SQLite (WAL + FTS5)."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from tts_designer.db import AppDatabase, build_search_clause

VoiceMode = Literal["custom_voice", "clone", "voice_design"]
VoiceGender = Literal["male", "female", "neutral"]
SamplingPreset = Literal["expressive", "native", "balanced", "stable", "strict"]
PausePreset = Literal["4xs", "3xs", "2xs", "xs", "s", "m", "l", "xl", "2xl", "3xl", "4xl"]
PAUSE_PRESET_VALUES: dict[str, dict[str, int]] = {
    "4xs": {"sentence_pause_ms": 100, "paragraph_pause_ms": 200},
    "3xs": {"sentence_pause_ms": 200, "paragraph_pause_ms": 400},
    "2xs": {"sentence_pause_ms": 400, "paragraph_pause_ms": 800},
    "xs": {"sentence_pause_ms": 600, "paragraph_pause_ms": 1200},
    "s": {"sentence_pause_ms": 800, "paragraph_pause_ms": 1600},
    "m": {"sentence_pause_ms": 1000, "paragraph_pause_ms": 2000},
    "l": {"sentence_pause_ms": 1200, "paragraph_pause_ms": 2400},
    "xl": {"sentence_pause_ms": 1500, "paragraph_pause_ms": 3000},
    "2xl": {"sentence_pause_ms": 1800, "paragraph_pause_ms": 3600},
    "3xl": {"sentence_pause_ms": 2100, "paragraph_pause_ms": 4200},
    "4xl": {"sentence_pause_ms": 2400, "paragraph_pause_ms": 4800},
}
SAMPLING_PRESET_VALUES: dict[str, dict[str, Any]] = {
    "expressive": {
        "temperature": 1.15,
        "top_p": 1.0,
        "repetition_penalty": 1.05,
    },
    "native": {
        "temperature": 0.9,
        "top_p": 1.0,
        "repetition_penalty": 1.05,
    },
    "balanced": {
        "temperature": 0.8,
        "top_p": 0.95,
        "repetition_penalty": 1.1,
    },
    "stable": {
        "temperature": 0.7,
        "top_p": 0.9,
        "repetition_penalty": 1.15,
    },
    "strict": {
        "temperature": 0.4,
        "top_p": 0.8,
        "repetition_penalty": 1.22,
    },
}
SAMPLING_PRESET_DESCRIPTIONS: dict[str, str] = {
    "expressive": "Higher variation and emotional inflection; best for lively narration or dialogue.",
    "native": "Upstream Qwen3-TTS default sampling balance.",
    "balanced": "Slightly tighter sampling and mild repetition penalty for everyday clarity.",
    "stable": "Consistent pacing and pronunciation across long scripts.",
    "strict": "Minimal variation and strongest anti-repetition; best for flat/steady reads.",
}
LOUDNESS_PRESET_VALUES: dict[str, dict[str, Any]] = {
    "youtube": {
        "target_lufs": -14.0,
        "description": "Loudness target for YouTube, Shorts, and social video.",
    },
    "podcast": {
        "target_lufs": -16.0,
        "description": "Default balanced loudness for podcasts and general narration.",
    },
    "audiobook": {
        "target_lufs": -19.0,
        "description": "Softer dynamic range suited for long-form audiobooks.",
    },
    "broadcast": {
        "target_lufs": -23.0,
        "description": "EBU R128 broadcast standard.",
    },
}

SAMPLING_PRESET_HELP = (
    "Sampling preset: expressive (temp=1.15, top_p=1.0, rep=1.05), "
    "native (temp=0.9, top_p=1.0, rep=1.05), "
    "balanced (temp=0.8, top_p=0.95, rep=1.1), "
    "stable (temp=0.7, top_p=0.9, rep=1.15), "
    "strict (temp=0.4, top_p=0.8, rep=1.22)."
)
PAUSE_PRESET_HELP = (
    "Sentence/paragraph pause ms preset: "
    "4xs (100/200), 3xs (200/400), 2xs (400/800), xs (600/1200), s (800/1600), "
    "m (1000/2000, default), l (1200/2400), xl (1500/3000), "
    "2xl (1800/3600), 3xl (2100/4200), 4xl (2400/4800)."
)
TARGET_LUFS_HELP = (
    "EBU R128 target loudness (-36.0 to -6.0 LUFS). "
    "Common targets: -14 (YouTube/Shorts), -16 (Podcast/default), -19 (Audiobook), -23 (Broadcast)."
)
VOICE_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$")
AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def detect_avatar_image(raw_bytes: bytes) -> tuple[str, str]:
    """Validate uploaded avatar bytes and return (extension, media_type)."""
    if not raw_bytes:
        raise VoiceConfigurationError("Avatar image file is empty.")
    if len(raw_bytes) > AVATAR_MAX_BYTES:
        raise VoiceConfigurationError("Avatar image must be 5 MB or smaller.")
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if raw_bytes[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif", "image/gif"
    raise VoiceConfigurationError("Unsupported avatar image format. Use PNG, JPG, WEBP, or GIF.")


def validate_voice_name(name: str) -> str:
    """Validate a voice profile ID so it is safe for DB keys and subdirectories."""
    cleaned = name.strip()
    if not VOICE_NAME_RE.match(cleaned):
        raise VoiceConfigurationError(
            "Voice name must be 1-48 chars of letters, digits, '-' or '_', starting with a letter or digit."
        )
    return cleaned


class VoiceNotFoundError(KeyError):
    """Raised when a requested voice profile does not exist."""


class VoiceConfigurationError(ValueError):
    """Raised when a voice profile is missing required fields or files."""


class VoiceProfile(BaseModel):
    """Configured voice profile."""

    name: str
    display_name: str = ""
    mode: VoiceMode
    gender: VoiceGender | None = None
    language: str = "Korean"
    speaker: str | None = None
    instruct: str | None = None
    ref_audio: str | None = None
    ref_text: str | None = None
    avatar: str | None = None
    model: str | None = None
    sampling_preset: SamplingPreset | None = None
    pause_preset: PausePreset | None = None
    target_lufs: float | None = Field(default=None, ge=-36.0, le=-6.0)
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    favorite: bool = False
    published: bool = False
    deprecated: bool = False
    created_at: str | None = None


def _profile_search_text(profile: VoiceProfile) -> str:
    return " ".join(
        [
            profile.name,
            profile.display_name,
            profile.description,
            profile.language,
            profile.speaker or "",
            *profile.tags,
        ]
    )


def _row_to_profile(row: sqlite3.Row) -> VoiceProfile:
    raw_tags = row["tags_json"] or "[]"
    try:
        parsed_tags = json.loads(raw_tags)
        tags = [str(t) for t in parsed_tags] if isinstance(parsed_tags, list) else []
    except Exception:
        tags = []
    return VoiceProfile(
        name=row["name"],
        display_name=row["display_name"] or "",
        mode=row["mode"],
        gender=row["gender"],
        language=row["language"] or "Korean",
        speaker=row["speaker"],
        instruct=row["instruct"],
        ref_audio=row["ref_audio"],
        ref_text=row["ref_text"],
        avatar=row["avatar"],
        model=row["model"],
        sampling_preset=row["sampling_preset"] if row["sampling_preset"] in SAMPLING_PRESET_VALUES else None,
        pause_preset=row["pause_preset"] if row["pause_preset"] in PAUSE_PRESET_VALUES else None,
        target_lufs=float(row["target_lufs"]) if row["target_lufs"] is not None else None,
        description=row["description"] or "",
        tags=tags,
        favorite=bool(row["favorite"]),
        published=bool(row["published"]),
        deprecated=bool(row["deprecated"]) if "deprecated" in row.keys() else False,
        created_at=row["created_at"],
    )


class VoiceRegistry:
    """Stores and queries voice profiles in SQLite."""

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
        self._revision: int = 0

    @property
    def revision(self) -> int:
        """Monotonic in-process revision incremented whenever voice profiles or assets mutate."""
        return self._revision

    @property
    def db(self) -> AppDatabase:
        """Return the underlying AppDatabase instance."""
        return self._db

    @property
    def db_path(self) -> Path:
        """Return resolved path to the SQLite database file."""
        return self._db.db_path

    @property
    def _voices_dir(self) -> Path:
        return (self._project_root / "voices").resolve()

    @property
    def voices_dir(self) -> Path:
        """Return resolved voices/ directory."""
        return self._voices_dir

    def _upsert_row_locked(
        self,
        conn: sqlite3.Connection,
        profile: VoiceProfile,
        *,
        sort_order: int | None = None,
    ) -> None:
        vid = profile.name.strip().lower()
        if sort_order is None:
            existing_row = conn.execute(
                "SELECT sort_order FROM voices WHERE id = ?", (vid,)
            ).fetchone()
            if existing_row is not None:
                eff_order = int(existing_row["sort_order"])
            else:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM voices"
                ).fetchone()
                eff_order = int(max_row["next_order"]) if max_row is not None else 0
        else:
            eff_order = sort_order

        search_text = _profile_search_text(profile)
        tags_json = json.dumps(profile.tags, ensure_ascii=False)
        tags_text = " ".join(profile.tags)

        conn.execute(
            """
            INSERT INTO voices (
                id, name, display_name, mode, gender, language, speaker, instruct,
                ref_audio, ref_text, avatar, model, sampling_preset, pause_preset, target_lufs, description, tags_json, tags_text,
                search_text, favorite, published, deprecated, created_at, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                display_name = excluded.display_name,
                mode = excluded.mode,
                gender = excluded.gender,
                language = excluded.language,
                speaker = excluded.speaker,
                instruct = excluded.instruct,
                ref_audio = excluded.ref_audio,
                ref_text = excluded.ref_text,
                avatar = excluded.avatar,
                model = excluded.model,
                sampling_preset = excluded.sampling_preset,
                pause_preset = excluded.pause_preset,
                target_lufs = excluded.target_lufs,
                description = excluded.description,
                tags_json = excluded.tags_json,
                tags_text = excluded.tags_text,
                search_text = excluded.search_text,
                favorite = excluded.favorite,
                published = excluded.published,
                deprecated = excluded.deprecated,
                created_at = excluded.created_at,
                sort_order = excluded.sort_order
            """,
            (
                vid,
                profile.name,
                profile.display_name,
                profile.mode,
                profile.gender,
                profile.language,
                profile.speaker,
                profile.instruct,
                profile.ref_audio,
                profile.ref_text,
                profile.avatar,
                profile.model,
                profile.sampling_preset,
                profile.pause_preset,
                profile.target_lufs,
                profile.description,
                tags_json,
                tags_text,
                search_text,
                1 if profile.favorite else 0,
                1 if profile.published else 0,
                1 if profile.deprecated else 0,
                profile.created_at,
                eff_order,
            ),
        )

        conn.execute("DELETE FROM voice_tags WHERE voice_id = ?", (vid,))
        seen_tags: set[str] = set()
        for raw_tag in profile.tags:
            norm_tag = raw_tag.strip().lstrip("#").lower()
            if norm_tag and norm_tag not in seen_tags:
                seen_tags.add(norm_tag)
                conn.execute(
                    "INSERT INTO voice_tags (voice_id, tag) VALUES (?, ?)",
                    (vid, norm_tag),
                )

        conn.execute("DELETE FROM voices_fts WHERE voice_id = ?", (vid,))
        conn.execute(
            "INSERT INTO voices_fts (voice_id, search_text) VALUES (?, ?)",
            (vid, search_text),
        )
        self._revision += 1

    def _delete_row_locked(self, conn: sqlite3.Connection, vid: str) -> None:
        conn.execute("DELETE FROM voices WHERE id = ?", (vid,))
        conn.execute("DELETE FROM voices_fts WHERE voice_id = ?", (vid,))
        self._revision += 1

    def seed_starter_profiles(self, starter_profiles: list[VoiceProfile]) -> bool:
        """Seed initial starter profiles once into an unbootstrapped empty database."""
        with self._lock, self._db.transaction() as conn:
            boot_row = conn.execute(
                "SELECT value FROM schema_meta WHERE key = 'voices_bootstrapped'"
            ).fetchone()
            if boot_row is not None and boot_row["value"] == "1":
                return False

            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM voices").fetchone()
            if count_row is not None and int(count_row["cnt"]) > 0:
                conn.execute(
                    "INSERT INTO schema_meta (key, value) VALUES ('voices_bootstrapped', '1') "
                    "ON CONFLICT(key) DO UPDATE SET value = '1'"
                )
                return False

            now_iso = datetime.now(timezone.utc).isoformat()
            for idx, profile in enumerate(starter_profiles):
                normalized = profile.model_copy(
                    update={"created_at": profile.created_at or now_iso}
                )
                self._upsert_row_locked(conn, normalized, sort_order=idx)

            conn.execute(
                "INSERT INTO schema_meta (key, value) VALUES ('voices_bootstrapped', '1') "
                "ON CONFLICT(key) DO UPDATE SET value = '1'"
            )
            return True

    def get_voice_dir(self, voice_name: str) -> Path:
        """Return resolved per-profile directory under voices/<name>."""
        return (self._project_root / "voices" / voice_name.strip().lower()).resolve()

    def reload(self) -> None:
        """No-op kept for API compatibility (SQLite reads are always live)."""
        return None

    def count_profiles(self) -> int:
        """Return total number of stored voice profiles."""
        row = self._db.query_one("SELECT COUNT(*) AS cnt FROM voices")
        return int(row["cnt"]) if row is not None else 0

    def list_profiles(self) -> list[VoiceProfile]:
        """Return all configured voice profiles in insertion/oldest order."""
        rows = self._db.query_all("SELECT * FROM voices ORDER BY sort_order ASC, id ASC")
        return [_row_to_profile(row) for row in rows]

    def query_profiles(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        sort: Literal["newest", "oldest", "name_asc", "name_desc"] = "newest",
        q: str | None = None,
        gender: VoiceGender | None = None,
        language: str | None = None,
        mode: VoiceMode | None = None,
        tags: list[str] | None = None,
        favorite: bool | None = None,
        published: bool | None = None,
        deprecated: bool | None = False,
        ready: bool | None = None,
        fetch_all: bool = False,
    ) -> tuple[list[VoiceProfile], int]:
        """Query voice profiles using SQLite filtering, FTS5/REGEXP search, sorting, and pagination."""
        clauses: list[str] = []
        params: list[Any] = []

        if deprecated is not None:
            clauses.append("v.deprecated = ?")
            params.append(1 if deprecated else 0)

        if gender is not None:
            clauses.append("v.gender = ?")
            params.append(gender)
        if language is not None and language.strip():
            clauses.append("LOWER(v.language) = ?")
            params.append(language.strip().lower())
        if mode is not None:
            clauses.append("v.mode = ?")
            params.append(mode)
        if favorite is not None:
            clauses.append("v.favorite = ?")
            params.append(1 if favorite else 0)
        if published is not None:
            clauses.append("v.published = ?")
            params.append(1 if published else 0)
        if tags:
            wanted_tags = sorted(
                {
                    part.strip().lstrip("#").lower()
                    for raw in tags
                    for part in raw.split(",")
                    if part.strip().lstrip("#")
                }
            )
            for tag_val in wanted_tags:
                clauses.append(
                    "EXISTS (SELECT 1 FROM voice_tags vt WHERE vt.voice_id = v.id AND vt.tag = ?)"
                )
                params.append(tag_val)
        if q is not None and q.strip():
            search_sql, search_params = build_search_clause(
                q.strip(),
                fts_table="voices_fts",
                fts_id_col="voice_id",
                row_id_col="v.id",
                search_col="v.search_text",
            )
            clauses.append(search_sql)
            params.extend(search_params)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        if sort == "name_asc":
            order_sql = "LOWER(CASE WHEN v.display_name != '' THEN v.display_name ELSE v.name END) ASC, v.id ASC"
        elif sort == "name_desc":
            order_sql = "LOWER(CASE WHEN v.display_name != '' THEN v.display_name ELSE v.name END) DESC, v.id DESC"
        elif sort == "oldest":
            order_sql = "COALESCE(v.created_at, '') ASC, v.sort_order ASC"
        else:
            order_sql = "COALESCE(v.created_at, '') DESC, v.sort_order DESC"

        if ready is None:
            count_row = self._db.query_one(
                f"SELECT COUNT(*) AS cnt FROM voices v {where_sql}", params
            )
            total = int(count_row["cnt"]) if count_row is not None else 0
            if fetch_all or limit is None:
                rows = self._db.query_all(
                    f"SELECT v.* FROM voices v {where_sql} ORDER BY {order_sql}",
                    params,
                )
            else:
                rows = self._db.query_all(
                    f"SELECT v.* FROM voices v {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                    [*params, int(limit), int(offset)],
                )
            return [_row_to_profile(row) for row in rows], total

        rows = self._db.query_all(
            f"SELECT v.* FROM voices v {where_sql} ORDER BY {order_sql}",
            params,
        )
        matched = [
            profile
            for row in rows
            if self.is_ready(profile := _row_to_profile(row))[0] is ready
        ]
        total = len(matched)
        if fetch_all or limit is None:
            return matched, total
        return matched[offset : offset + limit], total

    def _resolve_asset_path(self, asset: str, voice_name: str | None = None) -> Path:
        path = Path(asset)
        if path.is_absolute():
            return path
        in_root = (self._project_root / path).resolve()
        if in_root.exists():
            return in_root
        if voice_name:
            in_voice = (self._voices_dir / voice_name.strip().lower() / path).resolve()
            if in_voice.exists():
                return in_voice
        return in_root

    def resolve_ref_audio_path(self, ref_audio: str, voice_name: str | None = None) -> Path:
        """Resolve a clone reference audio path relative to project root (or voice folder)."""
        return self._resolve_asset_path(ref_audio, voice_name=voice_name)

    def is_ready(self, profile: VoiceProfile) -> tuple[bool, str | None]:
        """Check whether a voice profile has all required fields/files to synthesize."""
        if profile.mode == "custom_voice":
            if not profile.speaker:
                return False, f"Voice '{profile.name}' (custom_voice) requires 'speaker'."
            return True, None

        if profile.mode == "voice_design":
            if not profile.instruct or not profile.instruct.strip():
                return False, f"Voice '{profile.name}' (voice_design) requires non-empty 'instruct'."
            return True, None

        if not profile.ref_audio:
            return False, f"Voice '{profile.name}' (clone) requires 'ref_audio'."
        ref_path = self.resolve_ref_audio_path(profile.ref_audio, profile.name)
        if not ref_path.is_file():
            return False, f"Reference audio not found for '{profile.name}': {ref_path}"
        if not profile.ref_text or not profile.ref_text.strip():
            return False, f"Voice '{profile.name}' (clone) requires non-empty 'ref_text'."
        return True, None

    def resolve(self, voice_name: str | None) -> VoiceProfile:
        """Resolve a profile name (case-insensitive)."""
        key = (voice_name or "").strip().lower()
        if key:
            row = self._db.query_one("SELECT * FROM voices WHERE id = ?", (key,))
            if row is not None:
                return _row_to_profile(row)

        rows = self._db.query_all("SELECT id FROM voices ORDER BY id ASC")
        available = ", ".join(str(r["id"]) for r in rows)
        raise VoiceNotFoundError(
            f"Unknown voice '{voice_name}'. Available voices: [{available}]"
        )

    def get_profile(self, voice_name: str) -> VoiceProfile:
        """Exact lookup of a configured profile by name."""
        key = voice_name.strip().lower()
        row = self._db.query_one("SELECT * FROM voices WHERE id = ?", (key,))
        if row is None:
            raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
        return _row_to_profile(row)

    def upsert_profile(self, profile: VoiceProfile) -> VoiceProfile:
        """Create or update a voice profile in SQLite."""
        cleaned_name = validate_voice_name(profile.name)
        key = cleaned_name.lower()
        with self._lock, self._db.transaction() as conn:
            row = conn.execute("SELECT created_at FROM voices WHERE id = ?", (key,)).fetchone()
            created_at = profile.created_at
            if not created_at:
                created_at = (
                    row["created_at"]
                    if row is not None and row["created_at"]
                    else datetime.now(timezone.utc).isoformat()
                )
            normalized = profile.model_copy(
                update={"name": cleaned_name, "created_at": created_at}
            )
            self._upsert_row_locked(conn, normalized)
            return normalized

    def voice_exists(self, voice_name: str) -> bool:
        """Return True if voice ID exists in SQLite or as a voices/<id> folder."""
        cleaned = validate_voice_name(voice_name)
        key = cleaned.lower()
        voices_root = self._voices_dir
        target_dir = (voices_root / key).resolve()
        if target_dir.parent != voices_root:
            raise VoiceConfigurationError("Invalid voice directory path.")
        row = self._db.query_one("SELECT 1 FROM voices WHERE id = ?", (key,))
        return row is not None or target_dir.exists()

    def duplicate_profile(
        self,
        source_name: str,
        new_name: str | None = None,
        *,
        ref_audio_bytes: bytes | None = None,
        ref_text_override: str | None = None,
        update_ref_text: bool = False,
        instruct_override: str | None = None,
        update_instruct: bool = False,
    ) -> VoiceProfile:
        """Duplicate an existing voice profile along with its ref audio and avatar."""
        with self._lock, self._db.transaction() as conn:
            src_key = source_name.strip().lower()
            src_row = conn.execute("SELECT * FROM voices WHERE id = ?", (src_key,)).fetchone()
            if src_row is None:
                raise VoiceNotFoundError(f"Voice profile '{source_name}' not found.")
            src = _row_to_profile(src_row)
            voices_root = self._voices_dir

            if new_name and new_name.strip():
                target_name = validate_voice_name(new_name)
                target_key_check = target_name.lower()
                exists_row = conn.execute(
                    "SELECT 1 FROM voices WHERE id = ?", (target_key_check,)
                ).fetchone()
                if exists_row is not None or (voices_root / target_key_check).exists():
                    raise VoiceConfigurationError(
                        f"Voice '{target_name}' already exists."
                    )
            else:
                base = src.name[:40]
                candidate = f"{base}-copy"
                idx = 2
                while (
                    conn.execute(
                        "SELECT 1 FROM voices WHERE id = ?", (candidate.lower(),)
                    ).fetchone()
                    is not None
                    or (voices_root / candidate.lower()).exists()
                ):
                    suffix = f"-copy-{idx}"
                    candidate = f"{src.name[: 48 - len(suffix)]}{suffix}"
                    idx += 1
                target_name = candidate

            new_ref_audio: str | None = None
            if ref_audio_bytes is not None:
                new_ref_audio = self.save_reference_audio(target_name, ref_audio_bytes)
            elif src.ref_audio:
                src_ref_path = self.resolve_ref_audio_path(src.ref_audio, src.name)
                if src_ref_path.is_file():
                    new_ref_audio = self.save_reference_audio(
                        target_name, src_ref_path.read_bytes()
                    )

            new_avatar: str | None = None
            if src.avatar:
                src_avatar_path = self.resolve_avatar_path(src.avatar, src.name)
                if src_avatar_path.is_file():
                    new_avatar = self.save_avatar_image(
                        target_name, src_avatar_path.read_bytes()
                    )

            dup_display = f"{src.display_name} (Copy)" if src.display_name else ""
            updates: dict[str, object] = {
                "name": target_name,
                "display_name": dup_display,
                "ref_audio": new_ref_audio,
                "avatar": new_avatar,
                "published": False,
                "deprecated": False,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            if update_ref_text:
                updates["ref_text"] = (
                    ref_text_override.strip()
                    if ref_text_override and ref_text_override.strip()
                    else None
                )
            if update_instruct:
                updates["instruct"] = (
                    instruct_override.strip()
                    if instruct_override and instruct_override.strip()
                    else None
                )
            duplicated = src.model_copy(update=updates)
            self._upsert_row_locked(conn, duplicated)
            return duplicated

    def rename_profile(self, old_name: str, new_name: str) -> VoiceProfile:
        """Rename an existing voice profile, moving its voices/<id>/ asset directory."""
        cleaned_new = validate_voice_name(new_name)
        new_key = cleaned_new.lower()
        old_key = old_name.strip().lower()

        with self._lock, self._db.transaction() as conn:
            old_row = conn.execute("SELECT * FROM voices WHERE id = ?", (old_key,)).fetchone()
            if old_row is None:
                raise VoiceNotFoundError(f"Voice profile '{old_name}' not found.")
            current = _row_to_profile(old_row)
            old_order = int(old_row["sort_order"])

            if new_key == old_key:
                renamed = current.model_copy(update={"name": cleaned_new})
                self._upsert_row_locked(conn, renamed, sort_order=old_order)
                return renamed

            if conn.execute("SELECT 1 FROM voices WHERE id = ?", (new_key,)).fetchone() is not None:
                raise VoiceConfigurationError(f"Voice '{cleaned_new}' already exists.")

            voices_root = self._voices_dir
            old_dir = (voices_root / old_key).resolve()
            new_dir = (voices_root / new_key).resolve()
            if old_dir.parent == voices_root and new_dir.parent == voices_root:
                if old_dir.is_dir() and not new_dir.exists():
                    shutil.move(str(old_dir), str(new_dir))

            def _remap_asset(val: str | None) -> str | None:
                if not val or not val.strip():
                    return None
                cleaned_val = val.strip()
                old_prefix = f"voices/{old_key}/"
                if cleaned_val.startswith(old_prefix):
                    return f"voices/{new_key}/{cleaned_val.removeprefix(old_prefix)}"
                if "/" not in cleaned_val and "\\" not in cleaned_val and (new_dir / cleaned_val).is_file():
                    return f"voices/{new_key}/{cleaned_val}"
                return cleaned_val

            renamed = current.model_copy(
                update={
                    "name": cleaned_new,
                    "ref_audio": _remap_asset(current.ref_audio),
                    "avatar": _remap_asset(current.avatar),
                }
            )
            self._delete_row_locked(conn, old_key)
            self._upsert_row_locked(conn, renamed, sort_order=old_order)
            return renamed

    def delete_profile(self, voice_name: str) -> bool:
        """Delete a voice profile and its voices/<name> asset directory."""
        cleaned_name = validate_voice_name(voice_name)
        key = cleaned_name.lower()
        with self._lock, self._db.transaction() as conn:
            row = conn.execute("SELECT 1 FROM voices WHERE id = ?", (key,)).fetchone()
            if row is None:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            self._delete_row_locked(conn, key)

            voices_root = self._voices_dir
            target_dir = (voices_root / key).resolve()
            if target_dir.parent == voices_root and target_dir.is_dir():
                shutil.rmtree(target_dir)
        return True

    def set_favorite(
        self, voice_name: str, favorite: bool | None = None
    ) -> VoiceProfile:
        """Set or toggle the favorite flag for a voice profile."""
        with self._lock, self._db.transaction() as conn:
            key = voice_name.strip().lower()
            row = conn.execute("SELECT * FROM voices WHERE id = ?", (key,)).fetchone()
            if row is None:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            current = _row_to_profile(row)
            next_val = (not current.favorite) if favorite is None else bool(favorite)
            updated = current.model_copy(update={"favorite": next_val})
            self._upsert_row_locked(conn, updated, sort_order=int(row["sort_order"]))
            return updated

    def set_published(
        self, voice_name: str, published: bool | None = None
    ) -> VoiceProfile:
        """Set or toggle the published flag for a voice profile."""
        with self._lock, self._db.transaction() as conn:
            key = voice_name.strip().lower()
            row = conn.execute("SELECT * FROM voices WHERE id = ?", (key,)).fetchone()
            if row is None:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            current = _row_to_profile(row)
            next_val = (not current.published) if published is None else bool(published)
            if next_val:
                if current.deprecated:
                    raise VoiceConfigurationError(
                        f"Voice '{current.name}' is deprecated. Restore it before publishing."
                    )
                ready, err = self.is_ready(current)
                if not ready:
                    raise VoiceConfigurationError(
                        f"Cannot publish '{current.name}' until it is ready: {err}"
                    )
            updated = current.model_copy(update={"published": next_val})
            self._upsert_row_locked(conn, updated, sort_order=int(row["sort_order"]))
            return updated

    def set_deprecated(
        self, voice_name: str, deprecated: bool | None = None
    ) -> VoiceProfile:
        """Set or toggle the deprecated flag for a voice profile."""
        with self._lock, self._db.transaction() as conn:
            key = voice_name.strip().lower()
            row = conn.execute("SELECT * FROM voices WHERE id = ?", (key,)).fetchone()
            if row is None:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            current = _row_to_profile(row)
            next_val = (not current.deprecated) if deprecated is None else bool(deprecated)
            if next_val and current.published:
                raise VoiceConfigurationError(
                    f"Voice '{current.name}' is published. Unpublish it before deprecating."
                )
            updated = current.model_copy(update={"deprecated": next_val})
            self._upsert_row_locked(conn, updated, sort_order=int(row["sort_order"]))
            return updated

    def save_reference_audio(self, voice_name: str, wav_bytes: bytes) -> str:
        """Save normalized reference WAV under voices/<voice_name>/ref.wav."""
        cleaned_name = validate_voice_name(voice_name)
        key = cleaned_name.lower()
        voices_root = self._voices_dir
        target_dir = (voices_root / key).resolve()
        if target_dir.parent != voices_root:
            raise VoiceConfigurationError("Invalid voice directory path.")
        target_dir.mkdir(parents=True, exist_ok=True)
        ref_file = target_dir / "ref.wav"
        ref_file.write_bytes(wav_bytes)
        with self._lock:
            self._revision += 1
        return f"voices/{key}/ref.wav"

    def resolve_avatar_path(self, avatar: str, voice_name: str | None = None) -> Path:
        """Resolve an avatar path relative to project root (or voice folder)."""
        return self._resolve_asset_path(avatar, voice_name=voice_name)

    def save_avatar_image(self, voice_name: str, raw_bytes: bytes) -> str:
        """Validate and save avatar image under voices/<voice_name>/avatar<ext>."""
        cleaned_name = validate_voice_name(voice_name)
        key = cleaned_name.lower()
        ext, _media_type = detect_avatar_image(raw_bytes)
        voices_root = self._voices_dir
        target_dir = (voices_root / key).resolve()
        if target_dir.parent != voices_root:
            raise VoiceConfigurationError("Invalid voice directory path.")
        target_dir.mkdir(parents=True, exist_ok=True)
        for existing in target_dir.glob("avatar.*"):
            existing.unlink(missing_ok=True)
        avatar_file = target_dir / f"avatar{ext}"
        avatar_file.write_bytes(raw_bytes)
        with self._lock:
            self._revision += 1
        return f"voices/{key}/avatar{ext}"

    def delete_avatar_image(self, voice_name: str) -> None:
        """Remove any saved avatar image and clear avatar field if profile exists."""
        cleaned_name = validate_voice_name(voice_name)
        key = cleaned_name.lower()
        voices_root = self._voices_dir
        target_dir = (voices_root / key).resolve()
        if target_dir.parent == voices_root and target_dir.is_dir():
            for existing in target_dir.glob("avatar.*"):
                existing.unlink(missing_ok=True)
        with self._lock, self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM voices WHERE id = ?", (key,)).fetchone()
            if row is not None and row["avatar"] is not None:
                updated = _row_to_profile(row).model_copy(update={"avatar": None})
                self._upsert_row_locked(conn, updated, sort_order=int(row["sort_order"]))

    def rebind(
        self,
        project_root: Path,
        *,
        db: AppDatabase | None = None,
    ) -> None:
        """Switch registry to a new data root."""
        with self._lock:
            self._project_root = project_root.resolve()
            if db is not None:
                self._db = db
                self._owns_db = False
            elif self._owns_db:
                self._db.rebind((self._project_root / "tts_designer.db").resolve())
            self._revision += 1

    def close(self) -> None:
        """Close owned database connection if created internally."""
        if self._owns_db:
            self._db.close()
