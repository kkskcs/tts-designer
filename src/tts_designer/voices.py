"""Voice profile registry with hot-reload support."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

VoiceMode = Literal["custom_voice", "clone", "voice_design"]
VoiceGender = Literal["male", "female", "neutral"]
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
    """Validate a voice profile ID so it is safe for YAML keys and subdirectories."""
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
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    favorite: bool = False
    published: bool = False
    created_at: str | None = None


class VoicesConfigFile(BaseModel):
    """Schema for voices/profiles.yaml."""

    voices: dict[str, dict] = Field(default_factory=dict)


class VoiceRegistry:
    """Loads and resolves voice profiles from voices/profiles.yaml, auto-reloading on mtime change."""

    def __init__(self, config_path: Path, project_root: Path | None = None) -> None:
        self._project_root = (project_root or Path.cwd()).resolve()
        self._config_path = (
            config_path if config_path.is_absolute() else (self._project_root / config_path)
        )
        self._lock = threading.RLock()
        self._mtime: float | None = None
        self._profiles: dict[str, VoiceProfile] = {}
        self._reload_if_needed(force=True)

    @property
    def config_path(self) -> Path:
        """Return resolved path to voices/profiles.yaml."""
        return self._config_path

    @property
    def _voices_dir(self) -> Path:
        return (self._project_root / "voices").resolve()

    def _save_locked(self) -> None:
        voices_dict: dict[str, dict] = {}
        for profile in self._profiles.values():
            entry = profile.model_dump(exclude={"name"}, exclude_none=True)
            for opt_k in ("display_name", "description", "tags", "favorite", "published"):
                if not entry.get(opt_k):
                    entry.pop(opt_k, None)
            voices_dict[profile.name] = entry

        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self._config_path.parent,
            prefix=".profiles-",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            yaml.safe_dump({"voices": voices_dict}, tmp, allow_unicode=True, sort_keys=False)
            tmp_path = Path(tmp.name)

        os.replace(tmp_path, self._config_path)
        self._mtime = self._config_path.stat().st_mtime

    def _reload_if_needed(self, force: bool = False) -> None:
        with self._lock:
            if not force and self._config_path.exists():
                mtime = self._config_path.stat().st_mtime
                if self._mtime == mtime:
                    return

            profiles: dict[str, VoiceProfile] = {}
            if self._config_path.exists():
                raw = yaml.safe_load(self._config_path.read_text(encoding="utf-8")) or {}
                parsed = VoicesConfigFile.model_validate(raw)
                for name, data in (parsed.voices or {}).items():
                    cleaned_name = name.strip()
                    key = cleaned_name.lower()
                    profiles[key] = VoiceProfile(name=cleaned_name, **data)

            if force or not self._config_path.exists():
                migrated_pfiles: list[tuple[Path, Path]] = []
                vdir = self._voices_dir
                if vdir.is_dir():
                    for child in sorted(vdir.iterdir(), key=lambda p: p.name.lower()):
                        if not child.is_dir():
                            continue
                        pfile = child / "profile.yaml"
                        if not pfile.is_file():
                            continue
                        data = yaml.safe_load(pfile.read_text(encoding="utf-8")) or {}
                        if not isinstance(data, dict):
                            continue
                        migrated_pfiles.append((pfile, child))
                        raw_name = str(data.get("name") or child.name).strip()
                        key = raw_name.lower()
                        data_clean = {k: v for k, v in data.items() if k != "name"}
                        for asset_field in ("ref_audio", "avatar"):
                            val = data_clean.get(asset_field)
                            if (
                                isinstance(val, str)
                                and val.strip()
                                and "/" not in val
                                and "\\" not in val
                                and (child / val.strip()).is_file()
                            ):
                                data_clean[asset_field] = (
                                    f"voices/{child.name.lower()}/{val.strip()}"
                                )
                        if key not in profiles:
                            profiles[key] = VoiceProfile(name=raw_name, **data_clean)

                if migrated_pfiles:
                    self._profiles = profiles
                    self._save_locked()
                    for pfile, child in migrated_pfiles:
                        pfile.unlink(missing_ok=True)
                        if child.is_dir() and not any(child.iterdir()):
                            child.rmdir()
                    return

            self._profiles = profiles
            self._mtime = (
                self._config_path.stat().st_mtime if self._config_path.exists() else None
            )

    @property
    def voices_dir(self) -> Path:
        """Return resolved voices/ directory."""
        return self._voices_dir

    def get_voice_dir(self, voice_name: str) -> Path:
        """Return resolved per-profile directory under voices/<name>."""
        return (self._project_root / "voices" / voice_name.strip().lower()).resolve()

    def reload(self) -> None:
        """Force reload voices/profiles.yaml from disk."""
        self._reload_if_needed(force=True)

    def list_profiles(self) -> list[VoiceProfile]:
        """Return all configured voice profiles."""
        self._reload_if_needed()
        return list(self._profiles.values())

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
        self._reload_if_needed()
        key = (voice_name or "").strip().lower()

        if key and key in self._profiles:
            return self._profiles[key]

        available = ", ".join(sorted(self._profiles.keys()))
        raise VoiceNotFoundError(
            f"Unknown voice '{voice_name}'. Available voices: [{available}]"
        )

    def get_profile(self, voice_name: str) -> VoiceProfile:
        """Exact lookup of a configured profile by name."""
        with self._lock:
            self._reload_if_needed()
            key = voice_name.strip().lower()
            if key not in self._profiles:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            return self._profiles[key]

    def upsert_profile(self, profile: VoiceProfile) -> VoiceProfile:
        """Create or update a voice profile and persist to voices/profiles.yaml."""
        cleaned_name = validate_voice_name(profile.name)
        key = cleaned_name.lower()
        with self._lock:
            self._reload_if_needed()
            existing = self._profiles.get(key)
            created_at = profile.created_at
            if not created_at:
                created_at = (
                    existing.created_at
                    if existing and existing.created_at
                    else datetime.now(timezone.utc).isoformat()
                )
            normalized = profile.model_copy(
                update={"name": cleaned_name, "created_at": created_at}
            )
            self._profiles[key] = normalized
            self._save_locked()
            return normalized

    def voice_exists(self, voice_name: str) -> bool:
        """Return True if voice ID exists in profiles.yaml or as a voices/<id> folder."""
        cleaned = validate_voice_name(voice_name)
        key = cleaned.lower()
        voices_root = (self._project_root / "voices").resolve()
        target_dir = (voices_root / key).resolve()
        if target_dir.parent != voices_root:
            raise VoiceConfigurationError("Invalid voice directory path.")
        with self._lock:
            self._reload_if_needed()
            return key in self._profiles or target_dir.exists()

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
        with self._lock:
            self._reload_if_needed()
            src_key = source_name.strip().lower()
            if src_key not in self._profiles:
                raise VoiceNotFoundError(f"Voice profile '{source_name}' not found.")
            src = self._profiles[src_key]
            voices_root = (self._project_root / "voices").resolve()

            if new_name and new_name.strip():
                target_name = validate_voice_name(new_name)
                target_key_check = target_name.lower()
                if target_key_check in self._profiles or (voices_root / target_key_check).exists():
                    raise VoiceConfigurationError(
                        f"Voice '{target_name}' already exists."
                    )
            else:
                base = src.name[:40]
                candidate = f"{base}-copy"
                idx = 2
                while candidate.lower() in self._profiles or (voices_root / candidate.lower()).exists():
                    suffix = f"-copy-{idx}"
                    candidate = f"{src.name[: 48 - len(suffix)]}{suffix}"
                    idx += 1
                target_name = candidate

            target_key = target_name.lower()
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
            self._profiles[target_key] = duplicated
            self._save_locked()
            return duplicated

    def rename_profile(self, old_name: str, new_name: str) -> VoiceProfile:
        """Rename an existing voice profile, moving its voices/<id>/ asset directory."""
        cleaned_new = validate_voice_name(new_name)
        new_key = cleaned_new.lower()
        old_key = old_name.strip().lower()

        with self._lock:
            self._reload_if_needed()
            if old_key not in self._profiles:
                raise VoiceNotFoundError(f"Voice profile '{old_name}' not found.")

            current = self._profiles[old_key]
            if new_key == old_key:
                renamed = current.model_copy(update={"name": cleaned_new})
                self._profiles[old_key] = renamed
                self._save_locked()
                return renamed

            if new_key in self._profiles:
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

            rebuilt: dict[str, VoiceProfile] = {}
            for k, v in self._profiles.items():
                if k == old_key:
                    rebuilt[new_key] = renamed
                else:
                    rebuilt[k] = v
            self._profiles = rebuilt
            self._save_locked()
            return renamed

    def delete_profile(self, voice_name: str) -> bool:
        """Delete a voice profile and its voices/<name> asset directory."""
        cleaned_name = validate_voice_name(voice_name)
        key = cleaned_name.lower()
        with self._lock:
            self._reload_if_needed()
            if key not in self._profiles:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            del self._profiles[key]
            self._save_locked()

            voices_root = self._voices_dir
            target_dir = (voices_root / key).resolve()
            if target_dir.parent == voices_root and target_dir.is_dir():
                shutil.rmtree(target_dir)
        return True

    def set_favorite(
        self, voice_name: str, favorite: bool | None = None
    ) -> VoiceProfile:
        """Set or toggle the favorite flag for a voice profile."""
        with self._lock:
            self._reload_if_needed()
            key = voice_name.strip().lower()
            if key not in self._profiles:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            current = self._profiles[key]
            next_val = (not current.favorite) if favorite is None else bool(favorite)
            updated = current.model_copy(update={"favorite": next_val})
            self._profiles[key] = updated
            self._save_locked()
            return updated

    def set_published(
        self, voice_name: str, published: bool | None = None
    ) -> VoiceProfile:
        """Set or toggle the published flag for a voice profile."""
        with self._lock:
            self._reload_if_needed()
            key = voice_name.strip().lower()
            if key not in self._profiles:
                raise VoiceNotFoundError(f"Voice profile '{voice_name}' not found.")
            current = self._profiles[key]
            next_val = (not current.published) if published is None else bool(published)
            if next_val:
                ready, err = self.is_ready(current)
                if not ready:
                    raise VoiceConfigurationError(
                        f"Cannot publish '{current.name}' until it is ready: {err}"
                    )
            updated = current.model_copy(update={"published": next_val})
            self._profiles[key] = updated
            self._save_locked()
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
        with self._lock:
            self._reload_if_needed()
            if key in self._profiles and self._profiles[key].avatar is not None:
                self._profiles[key] = self._profiles[key].model_copy(update={"avatar": None})
                self._save_locked()

    def rebind(self, config_path: Path, project_root: Path) -> None:
        """Switch registry to a new data root and reload profiles immediately."""
        with self._lock:
            self._project_root = project_root.resolve()
            self._config_path = (
                config_path if config_path.is_absolute() else (self._project_root / config_path)
            )
            self._mtime = None
            self._reload_if_needed(force=True)
