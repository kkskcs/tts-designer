"""Application configuration via environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_root_path(raw: str | None) -> str:
    """Normalize an ASGI/reverse-proxy root path prefix, rejecting unsafe values."""
    if raw is None or not isinstance(raw, str):
        return ""
    candidate = raw.strip()
    if "," in candidate:
        candidate = next((part.strip() for part in candidate.split(",") if part.strip()), "")
    if not candidate or candidate == "/":
        return ""
    if "://" in candidate or candidate.startswith("//"):
        return ""
    if any(ch in candidate for ch in ('<', '>', '"', "'", '\\', '?', '#')) or any(
        ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in candidate
    ):
        return ""
    parts = [seg for seg in candidate.split("/") if seg]
    if not parts or any(seg in (".", "..") for seg in parts):
        return ""
    return "/" + "/".join(parts)


class Settings(BaseSettings):
    """Runtime configuration loaded from environment and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tts_host: str = "127.0.0.1"
    tts_port: int = 8880
    tts_root_path: str = ""
    mcp_enabled: bool = False

    tts_custom_voice_model: str = "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit"
    tts_base_model: str = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"
    tts_voice_design_model: str = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit"
    whisper_model: str = "mlx-community/whisper-large-v3-turbo-q4"

    idle_timeout_seconds: float = 300.0
    idle_check_interval_seconds: float = 30.0
    tts_backend: str = "auto"

    default_language: str = "English"
    normalize_text: bool = True
    temperature: float = 0.9
    top_p: float = 1.0
    repetition_penalty: float = 1.05
    trim_silence: bool = False
    normalize_loudness: bool = True
    target_lufs: float = -16.0
    auto_chunk: bool = True
    dynamic_batch: bool = True
    chunk_max_words: int = 25
    chunk_batch_size: int = 4
    chunk_max_batch_size: int | None = None
    crossfade_ms: int = 50
    sentence_pause_ms: int = 1000
    paragraph_pause_ms: int = 2000
    data_root: Path | None = None
    model_cache_dir: str | None = None
    database_path: Path = Path("tts_designer.db")
    voices_dir: Path = Path("voices")
    history_dir: Path = Path("history")
    history_max_items: int = 100
    record_external_history: bool = True
    storage_state_path: Path = Path(".run/storage.yaml")
    project_root: Path = Path(__file__).resolve().parents[2]

    @field_validator("tts_root_path", mode="before")
    @classmethod
    def _normalize_tts_root_path(cls, value: object) -> str:
        if value is None:
            return ""
        return normalize_root_path(str(value))

    @field_validator("data_root", "model_cache_dir", mode="before")
    @classmethod
    def _empty_path_str_to_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("chunk_max_batch_size", mode="before")
    @classmethod
    def _normalize_chunk_max_batch_size(cls, value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            value = stripped
        iv = int(value)
        if iv <= 0:
            return None
        return max(1, min(32, iv))

    def effective_data_root(self) -> Path:
        """Return resolved data root directory (defaults to project_root/data)."""
        if self.data_root is not None:
            return self.data_root.expanduser().resolve()
        return (self.project_root / "data").resolve()

    def resolve_data_path(self, path: Path) -> Path:
        """Resolve a config/data path against effective_data_root unless absolute."""
        expanded = path.expanduser()
        if expanded.is_absolute():
            return expanded.resolve()
        return (self.effective_data_root() / expanded).resolve()

    def resolve_model_cache_dir(self) -> Path | None:
        """Resolve custom model cache dir (supports {data_root} template), or None for OS default."""
        raw = (self.model_cache_dir or "").strip()
        if not raw:
            return None
        data_root_str = str(self.effective_data_root())
        rendered = (
            raw.replace("{data_root}", data_root_str)
            .replace("${data_root}", data_root_str)
            .replace("${DATA_ROOT}", data_root_str)
        )
        p = Path(rendered).expanduser()
        if not p.is_absolute():
            p = self.effective_data_root() / p
        return p.resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
