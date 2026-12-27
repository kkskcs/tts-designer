"""Pydantic schemas for OpenAI-compatible and extended TTS endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from tts_designer.audio import AudioFormat
from tts_designer.history import HistoryItem, HistorySource, HistoryStatus
from tts_designer.voices import (
    PAUSE_PRESET_HELP,
    SAMPLING_PRESET_HELP,
    TARGET_LUFS_HELP,
    PausePreset,
    SamplingPreset,
    VoiceGender,
    VoiceMode,
)


class SpeechRequest(BaseModel):
    """OpenAI-compatible POST /v1/audio/speech payload."""

    model: str = "qwen3-tts"
    input: str = Field(..., min_length=1, description="Text to synthesize.")
    voice: str = Field(..., min_length=1, description="Voice profile ID or 'voice-design'.")
    response_format: AudioFormat = "mp3"
    speed: float = Field(1.0, ge=0.25, le=4.0)
    instructions: str | None = None
    language: str | None = None
    gender: VoiceGender | None = None
    save_history: bool | None = None
    normalize_text: bool | None = None
    sampling_preset: SamplingPreset | None = Field(
        default=None, description=SAMPLING_PRESET_HELP
    )
    temperature: float | None = Field(default=None, ge=0.05, le=2.0)
    top_p: float | None = Field(default=None, ge=0.1, le=1.0)
    repetition_penalty: float | None = Field(default=None, ge=1.0, le=2.0)
    trim_silence: bool | None = None
    normalize_loudness: bool | None = None
    target_lufs: float | None = Field(
        default=None, ge=-36.0, le=-6.0, description=TARGET_LUFS_HELP
    )
    auto_chunk: bool | None = None
    dynamic_batch: bool | None = None
    chunk_max_words: int | None = Field(default=None, ge=5, le=200)
    chunk_batch_size: int | None = Field(default=None, ge=1, le=16)
    chunk_max_batch_size: int | None = Field(default=None, ge=1, le=32)
    crossfade_ms: int | None = Field(default=None, ge=0, le=500)
    pause_preset: PausePreset | None = Field(
        default=None, description=PAUSE_PRESET_HELP
    )
    sentence_pause_ms: int | None = Field(default=None, ge=0, le=5000)
    paragraph_pause_ms: int | None = Field(default=None, ge=0, le=8000)


class WordTiming(BaseModel):
    """Single word timestamp extracted via Whisper."""

    word: str
    start: float
    end: float


class SpeechWithTimingsRequest(SpeechRequest):
    """Extended speech request with optional Whisper language override."""

    whisper_language: str | None = None


class SpeechWithTimingsResponse(BaseModel):
    """JSON response containing base64 audio and word-level timestamps."""

    audio_base64: str
    format: AudioFormat
    sample_rate: int
    duration_sec: float
    text: str
    language: str
    voice: str
    words: list[WordTiming]
    job_id: str | None = None
    history_id: str | None = None
    speaker_similarity: float | None = None
    chunk_count: int = 1
    generation_time_sec: float | None = None
    request_params: dict[str, Any] | None = None


class SpeechJobRequest(SpeechWithTimingsRequest):
    """Async speech synthesis job payload (avoids proxy request timeouts)."""

    with_timings: bool = False


class SpeechJobResult(BaseModel):
    """Completed async speech job metadata and optional word timestamps."""

    voice: str
    language: str
    format: AudioFormat
    sample_rate: int
    duration_sec: float
    text: str
    history_id: str | None = None
    audio_url: str | None = None
    timings_url: str | None = None
    speaker_similarity: float | None = None
    chunk_count: int = 1
    generation_time_sec: float | None = None
    words: list[WordTiming] | None = None


JobChunkStatus = Literal["pending", "running", "done"]


class JobChunkInfo(BaseModel):
    """Status and optional preview metadata for a chunk in a multi-chunk job."""

    index: int
    text: str
    status: JobChunkStatus = "pending"
    duration_sec: float | None = None
    speaker_similarity: float | None = None
    audio_url: str | None = None


SpeechJobStatus = Literal[
    "queued", "running", "cancelling", "done", "error", "cancelled"
]


class SpeechJobStatusResponse(BaseModel):
    """Status and result payload for a speech synthesis job."""

    job_id: str
    status: SpeechJobStatus
    source: HistorySource = "studio"
    voice: str = ""
    voice_label: str = ""
    text_preview: str = ""
    response_format: str = "mp3"
    with_timings: bool = False
    queue_position: int | None = None
    error: str | None = None
    error_status: int | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    stage: str | None = None
    detail: str | None = None
    progress: float | None = None
    elapsed_seconds: float | None = None
    chunks: list[JobChunkInfo] | None = None
    result: SpeechJobResult | None = None


class JobListResponse(BaseModel):
    """Unified list of active (running/queued) and recently finished speech jobs."""

    active: list[SpeechJobStatusResponse] = Field(default_factory=list)
    recent: list[SpeechJobStatusResponse] = Field(default_factory=list)
    running_count: int = 0
    queued_count: int = 0


class HealthResponse(BaseModel):
    """Server health and memory status."""

    status: str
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
    voices_revision: int = 0


class ActivityLogItem(BaseModel):
    """Single activity log entry."""

    time: str
    stage: str
    message: str


class ActivityResponse(BaseModel):
    """Detailed live activity, logs, and local model cache status."""

    status: str
    busy: bool
    stage: str
    detail: str
    active_model_id: str | None
    progress: float | None
    elapsed_seconds: float | None
    loaded_tts_model: str | None
    whisper_loaded: bool
    idle_seconds: float | None
    idle_timeout_seconds: float
    logs: list[ActivityLogItem]
    cached_models: dict[str, bool]
    queued_requests: int = 0
    unload_pending: bool = False
    unload_in_seconds: float | None = None
    voices_revision: int = 0


class VoiceInfo(BaseModel):
    """Public description of a configured voice profile."""

    name: str
    display_name: str = ""
    mode: VoiceMode
    gender: VoiceGender | None = None
    language: str
    speaker: str | None = None
    description: str = ""
    ready: bool = True
    error: str | None = None
    has_ref_audio: bool = False
    sample_audio_url: str | None = None
    avatar_url: str | None = None
    tags: list[str] = Field(default_factory=list)
    favorite: bool = False
    published: bool = False
    deprecated: bool = False
    sampling_preset: SamplingPreset | None = None
    pause_preset: PausePreset | None = None
    target_lufs: float | None = Field(default=None, ge=-36.0, le=-6.0)
    created_at: str | None = None


class VoiceDetail(VoiceInfo):
    """Full editable voice profile details for the admin UI."""

    instruct: str | None = None
    ref_audio: str | None = None
    ref_text: str | None = None
    avatar: str | None = None
    model: str | None = None


class VoiceUpsertRequest(BaseModel):
    """Payload to create or update a voice profile."""

    name: str = Field(..., min_length=1, max_length=48)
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
    favorite: bool | None = None
    published: bool | None = None
    deprecated: bool | None = None


class AvatarUploadResponse(BaseModel):
    """Response after uploading a voice profile avatar image."""

    voice: str
    avatar: str
    avatar_url: str


class VoiceDuplicateRequest(BaseModel):
    """Optional payload for POST /v1/voices/{name}/duplicate and /admin/voices/{name}/duplicate."""

    new_name: str | None = None
    display_name: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    sampling_preset: SamplingPreset | None = Field(
        default=None, description=SAMPLING_PRESET_HELP
    )
    pause_preset: PausePreset | None = Field(
        default=None, description=PAUSE_PRESET_HELP
    )
    target_lufs: float | None = Field(
        default=None, ge=-36.0, le=-6.0, description=TARGET_LUFS_HELP
    )
    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, gt=0.0)
    ref_text: str | None = None
    auto_transcribe: bool = False
    instruct: str | None = None


class VoiceFavoriteRequest(BaseModel):
    """Optional payload for PATCH /admin/voices/{name}/favorite."""

    favorite: bool | None = None


class VoicePublishRequest(BaseModel):
    """Optional payload for PATCH /v1/voices/{name}/publish and /admin/voices/{name}/publish."""

    published: bool | None = None


class VoiceDeprecateRequest(BaseModel):
    """Optional payload for PATCH /v1/voices/{name}/deprecate and /admin/voices/{name}/deprecate."""

    deprecated: bool | None = None


class VoicePatchRequest(BaseModel):
    """Partial update payload for PATCH /v1/voices/{name}."""

    display_name: str | None = None
    description: str | None = None
    gender: VoiceGender | None = None
    language: str | None = None
    tags: list[str] | None = None
    favorite: bool | None = None
    published: bool | None = None
    deprecated: bool | None = None
    sampling_preset: SamplingPreset | None = Field(
        default=None, description=SAMPLING_PRESET_HELP
    )
    pause_preset: PausePreset | None = Field(
        default=None, description=PAUSE_PRESET_HELP
    )
    target_lufs: float | None = Field(
        default=None, ge=-36.0, le=-6.0, description=TARGET_LUFS_HELP
    )


class VoiceFromGenerationRequest(BaseModel):
    """Payload for POST /v1/voices/from-generation."""

    name: str = Field(..., min_length=1, max_length=48)
    source_job_id: str | None = None
    source_history_id: str | None = None
    display_name: str = ""
    gender: VoiceGender | None = None
    language: str | None = None
    ref_text: str | None = None
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    sampling_preset: SamplingPreset | None = Field(
        default=None, description=SAMPLING_PRESET_HELP
    )
    pause_preset: PausePreset | None = Field(
        default=None, description=PAUSE_PRESET_HELP
    )
    target_lufs: float | None = Field(
        default=None, ge=-36.0, le=-6.0, description=TARGET_LUFS_HELP
    )
    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, gt=0.0)
    auto_transcribe: bool = False
    overwrite: bool = False


class VoiceClipRequest(BaseModel):
    """Payload for POST /v1/voices/{name}/clip."""

    new_name: str | None = None
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    ref_text: str | None = None
    auto_transcribe: bool = False
    display_name: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    sampling_preset: SamplingPreset | None = Field(
        default=None, description=SAMPLING_PRESET_HELP
    )
    pause_preset: PausePreset | None = Field(
        default=None, description=PAUSE_PRESET_HELP
    )
    target_lufs: float | None = Field(
        default=None, ge=-36.0, le=-6.0, description=TARGET_LUFS_HELP
    )
    overwrite: bool = False

    published: bool | None = None


class RefAudioUploadResponse(BaseModel):
    """Response after uploading/recording reference audio for a clone voice."""

    voice: str
    ref_audio: str
    duration_sec: float
    transcript: str | None = None


class TranscribeResponse(BaseModel):
    """Response for POST /admin/transcribe."""

    text: str
    duration_sec: float
    language: str | None = None


class VoicesResponse(BaseModel):
    """Response for GET /v1/voices."""

    total: int
    limit: int
    offset: int
    has_more: bool
    voices: list[VoiceInfo]


class ModelCard(BaseModel):
    """OpenAI-compatible model descriptor."""

    id: str
    object: str = "model"
    owned_by: str = "local-mlx"


class ModelsResponse(BaseModel):
    """Response for GET /v1/models."""

    object: str = "list"
    data: list[ModelCard]


class UnloadRequest(BaseModel):
    """Optional payload for POST /v1/unload."""

    mode: Literal["if_idle", "now"] = "if_idle"
    grace_seconds: float = Field(default=5.0, ge=0.0, le=300.0)


class UnloadResponse(BaseModel):
    """Response for POST /v1/unload and POST /admin/unload."""

    status: Literal["unloaded", "scheduled", "already_unloaded"] = "unloaded"
    unloaded: bool
    scheduled: bool = False
    previous_tts_model: str | None
    whisper_was_loaded: bool
    grace_seconds: float | None = None
    queued_requests: int = 0


class HistoryListResponse(BaseModel):
    """Response for GET /admin/history."""

    items: list[HistoryItem]
    max_items: int
    total: int = 0
    counts: dict[str, int] = Field(default_factory=dict)


class RuntimeSettingsUpdateRequest(BaseModel):
    """Payload for PUT /admin/settings."""

    tts_backend: str | None = None
    tts_custom_voice_model: str | None = None
    tts_base_model: str | None = None
    tts_voice_design_model: str | None = None
    whisper_model: str | None = None
    idle_timeout_seconds: float | None = Field(default=None, ge=0.0, le=86400.0)
    history_max_items: int | None = Field(default=None, ge=1, le=10000)
    record_external_history: bool | None = None
    default_language: str | None = None
    model_cache_dir: str | None = None
    mcp_enabled: bool | None = None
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
    chunk_max_batch_size: int | None = Field(default=None, ge=0, le=32)
    crossfade_ms: int | None = Field(default=None, ge=0, le=500)
    pause_preset: PausePreset | None = None
    sentence_pause_ms: int | None = Field(default=None, ge=0, le=5000)
    paragraph_pause_ms: int | None = Field(default=None, ge=0, le=8000)


class StorageInfo(BaseModel):
    """Resolved storage paths and disk usage summary."""

    data_root: str
    is_custom_data_root: bool
    voices_dir: str
    history_dir: str
    database_path: str = ""
    database_bytes: int = 0
    hf_cache_dir: str
    model_cache_dir: str = ""
    is_custom_model_cache: bool = False
    voices_bytes: int
    history_bytes: int
    total_data_bytes: int


class StorageSwitchRequest(BaseModel):
    """Payload for POST /admin/storage/switch."""

    data_root: str | None = None


class RuntimeSettingsResponse(BaseModel):
    """Response for GET/PUT /admin/settings."""

    tts_backend: str
    tts_custom_voice_model: str
    tts_base_model: str
    tts_voice_design_model: str
    whisper_model: str
    idle_timeout_seconds: float
    history_max_items: int = 100
    record_external_history: bool = True
    default_language: str = "English"
    model_cache_dir: str | None = None
    mcp_enabled: bool = False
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
    recommended_max_batch_size: int = 8
    crossfade_ms: int = 50
    sentence_pause_ms: int = 1000
    paragraph_pause_ms: int = 2000
    environment: dict[str, str]
    model_presets: dict[str, list[dict[str, str]]]
    storage: StorageInfo


class SamplingPresetInfo(BaseModel):
    """Numeric parameters and usage guidance for a sampling preset."""

    name: SamplingPreset
    temperature: float
    top_p: float
    repetition_penalty: float
    description: str


class PausePresetInfo(BaseModel):
    """Sentence and paragraph pause durations (ms) for a pause preset."""

    name: PausePreset
    sentence_pause_ms: int
    paragraph_pause_ms: int


class LoudnessPresetInfo(BaseModel):
    """Recommended EBU R128 loudness target."""

    name: str
    target_lufs: float
    description: str


class SynthesisPresetsResponse(BaseModel):
    """Built-in synthesis presets and current server defaults for AI/API callers."""

    sampling_presets: list[SamplingPresetInfo]
    pause_presets: list[PausePresetInfo]
    loudness_presets: list[LoudnessPresetInfo]
    defaults: dict[str, Any]
    precedence: dict[str, str]
