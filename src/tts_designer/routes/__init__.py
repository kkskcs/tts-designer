"""Domain HTTP route modules and shared application context."""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request

from tts_designer.backends import InferenceBackend
from tts_designer.config import Settings, normalize_root_path
from tts_designer.db import AppDatabase
from tts_designer.engine import TTSEngine
from tts_designer.history import HistoryStore
from tts_designer.jobs import SpeechJobStore
from tts_designer.manager import ModelManager
from tts_designer.presets import PresetStore
from tts_designer.runtime_settings import (
    MODEL_PRESETS,
    RuntimeSettingsStore,
    StorageStateStore,
    build_storage_info,
    detect_runtime_environment,
    recommended_max_batch_size,
)
from tts_designer.schemas import (
    LoudnessPresetInfo,
    PausePresetInfo,
    RuntimeSettingsResponse,
    SamplingPresetInfo,
    SpeechRequest,
    StorageInfo,
    SynthesisPresetsResponse,
    VoiceDetail,
    VoiceInfo,
)
from tts_designer.voices import (
    LOUDNESS_PRESET_VALUES,
    PAUSE_PRESET_VALUES,
    SAMPLING_PRESET_DESCRIPTIONS,
    SAMPLING_PRESET_VALUES,
    VoiceNotFoundError,
    VoiceProfile,
    VoiceRegistry,
)


@dataclass
class AppContext:
    """Shared dependencies and helpers passed to domain route registrars."""

    cfg: Settings
    db: AppDatabase
    reg: VoiceRegistry
    presets: PresetStore
    hist_store: HistoryStore
    rt_store: RuntimeSettingsStore
    storage_state: StorageStateStore
    mgr: ModelManager
    eng: TTSEngine
    job_store: SpeechJobStore
    active_backend: InferenceBackend
    base_runtime_defaults: dict[str, Any]
    initial_env_data_root: str | None
    static_dir: Path
    bootstrap_data_root_fn: Callable[[Settings, VoiceRegistry, PresetStore | None], None]
    _asset_ver_cache: tuple[float, str] | None = field(default=None, init=False, repr=False)

    def static_asset_version(self) -> str:
        now = time.monotonic()
        if self._asset_ver_cache is not None and (now - self._asset_ver_cache[0]) < 2.0:
            return self._asset_ver_cache[1]
        digest = hashlib.sha1()
        for entry in sorted(self.static_dir.rglob("*")):
            if not entry.is_file() or entry.name.startswith("."):
                continue
            try:
                st = entry.stat()
            except OSError:
                continue
            rel = entry.relative_to(self.static_dir).as_posix()
            digest.update(f"{rel}:{st.st_mtime_ns}:{st.st_size}\n".encode("utf-8"))
        val = digest.hexdigest()[:10]
        self._asset_ver_cache = (now, val)
        return val

    @staticmethod
    def request_root_path(request: Request) -> str:
        return normalize_root_path(request.scope.get("root_path", ""))

    def avatar_url(self, profile: VoiceProfile, root_path: str = "") -> str | None:
        if not profile.avatar:
            return None
        avatar_path = self.reg.resolve_avatar_path(profile.avatar, profile.name)
        if not avatar_path.is_file():
            return None
        return f"{root_path}/voices/{profile.name}/avatar?v={int(avatar_path.stat().st_mtime)}"

    @staticmethod
    def sample_audio_url(profile: VoiceProfile, has_ref: bool, root_path: str = "") -> str | None:
        return f"{root_path}/voices/{profile.name}/sample" if has_ref else None

    def _voice_base_fields(self, profile: VoiceProfile, root_path: str = "") -> dict[str, Any]:
        ready, error = self.reg.is_ready(profile)
        has_ref = bool(
            profile.ref_audio
            and self.reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
        )
        return {
            "name": profile.name,
            "display_name": profile.display_name,
            "mode": profile.mode,
            "gender": profile.gender,
            "language": profile.language,
            "speaker": profile.speaker,
            "description": profile.description,
            "ready": ready,
            "error": error,
            "has_ref_audio": has_ref,
            "sample_audio_url": self.sample_audio_url(profile, has_ref, root_path=root_path),
            "avatar_url": self.avatar_url(profile, root_path=root_path),
            "tags": list(profile.tags),
            "favorite": profile.favorite,
            "published": profile.published,
            "deprecated": profile.deprecated,
            "sampling_preset": profile.sampling_preset,
            "pause_preset": profile.pause_preset,
            "target_lufs": profile.target_lufs,
            "created_at": profile.created_at,
        }

    def to_voice_info(self, profile: VoiceProfile, root_path: str = "") -> VoiceInfo:
        return VoiceInfo(**self._voice_base_fields(profile, root_path=root_path))

    def to_voice_detail(self, profile: VoiceProfile, root_path: str = "") -> VoiceDetail:
        return VoiceDetail(
            **self._voice_base_fields(profile, root_path=root_path),
            instruct=profile.instruct,
            ref_audio=profile.ref_audio,
            ref_text=profile.ref_text,
            avatar=profile.avatar,
            model=profile.model,
        )

    def build_presets_response(self) -> SynthesisPresetsResponse:
        return SynthesisPresetsResponse(
            sampling_presets=[
                SamplingPresetInfo(
                    name=name,
                    temperature=float(vals["temperature"]),
                    top_p=float(vals["top_p"]),
                    repetition_penalty=float(vals["repetition_penalty"]),
                    description=SAMPLING_PRESET_DESCRIPTIONS.get(name, ""),
                )
                for name, vals in SAMPLING_PRESET_VALUES.items()
            ],
            pause_presets=[
                PausePresetInfo(
                    name=name,
                    sentence_pause_ms=int(vals["sentence_pause_ms"]),
                    paragraph_pause_ms=int(vals["paragraph_pause_ms"]),
                )
                for name, vals in PAUSE_PRESET_VALUES.items()
            ],
            loudness_presets=[
                LoudnessPresetInfo(
                    name=name,
                    target_lufs=float(vals["target_lufs"]),
                    description=str(vals["description"]),
                )
                for name, vals in LOUDNESS_PRESET_VALUES.items()
            ],
            defaults={
                "default_language": self.cfg.default_language,
                "normalize_text": self.cfg.normalize_text,
                "temperature": self.cfg.temperature,
                "top_p": self.cfg.top_p,
                "repetition_penalty": self.cfg.repetition_penalty,
                "trim_silence": self.cfg.trim_silence,
                "normalize_loudness": self.cfg.normalize_loudness,
                "target_lufs": self.cfg.target_lufs,
                "auto_chunk": self.cfg.auto_chunk,
                "dynamic_batch": self.cfg.dynamic_batch,
                "chunk_max_words": self.cfg.chunk_max_words,
                "chunk_batch_size": self.cfg.chunk_batch_size,
                "chunk_max_batch_size": self.cfg.chunk_max_batch_size,
                "crossfade_ms": self.cfg.crossfade_ms,
                "sentence_pause_ms": self.cfg.sentence_pause_ms,
                "paragraph_pause_ms": self.cfg.paragraph_pause_ms,
            },
            precedence={
                "sampling": "explicit numeric param > request sampling_preset > profile sampling_preset > global defaults",
                "pause": "explicit sentence_pause_ms/paragraph_pause_ms > request pause_preset > profile pause_preset > global defaults",
                "loudness": "request target_lufs > profile target_lufs > global defaults",
            },
        )

    def record_history(
        self,
        req: SpeechRequest,
        *,
        voice: str,
        audio_bytes: bytes,
        audio_format: str,
        duration_sec: float,
        sample_rate: int,
        language: str,
        timings_payload: dict | None = None,
        speaker_similarity: float | None = None,
        generation_time_sec: float | None = None,
        chunk_count: int = 1,
        request_params: dict | None = None,
    ) -> str | None:
        should_save = (
            req.save_history
            if req.save_history is not None
            else self.cfg.record_external_history
        )
        if not should_save:
            return None
        is_vd = req.voice.strip().lower() in ("voice-design", "__voice_design__")
        resolved_gender = req.gender
        if is_vd:
            voice_label = "VoiceDesign"
        else:
            try:
                p = self.reg.get_profile(voice)
                voice_label = p.display_name or p.name
                if resolved_gender is None:
                    resolved_gender = p.gender
            except VoiceNotFoundError:
                voice_label = voice
        item = self.hist_store.add_entry(
            source="api",
            voice=voice,
            voice_label=voice_label,
            is_voice_design=is_vd,
            voice_design_engine=None,
            gender=resolved_gender,
            language=language,
            instructions=req.instructions,
            text=req.input,
            response_format=audio_format,
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            audio_bytes=audio_bytes,
            timings_payload=timings_payload,
            speaker_similarity=speaker_similarity,
            generation_time_sec=generation_time_sec,
            chunk_count=chunk_count,
            request_params=request_params,
        )
        return item.id

    async def build_runtime_settings_response(self) -> RuntimeSettingsResponse:
        env = detect_runtime_environment()
        effective = (
            self.active_backend.name
            if self.cfg.tts_backend == "auto"
            else self.cfg.tts_backend.lower()
        )
        if effective == self.active_backend.name:
            presets_map = self.active_backend.model_presets()
        else:
            preset_key = "torch" if effective in ("cuda", "torch") else "mlx"
            presets_map = MODEL_PRESETS[preset_key]
        storage_data = await asyncio.to_thread(build_storage_info, self.cfg)
        return RuntimeSettingsResponse(
            tts_backend=self.cfg.tts_backend,
            tts_custom_voice_model=self.cfg.tts_custom_voice_model,
            tts_base_model=self.cfg.tts_base_model,
            tts_voice_design_model=self.cfg.tts_voice_design_model,
            whisper_model=self.cfg.whisper_model,
            idle_timeout_seconds=self.cfg.idle_timeout_seconds,
            history_max_items=self.cfg.history_max_items,
            record_external_history=self.cfg.record_external_history,
            default_language=self.cfg.default_language,
            model_cache_dir=self.cfg.model_cache_dir,
            mcp_enabled=self.cfg.mcp_enabled,
            normalize_text=self.cfg.normalize_text,
            temperature=self.cfg.temperature,
            top_p=self.cfg.top_p,
            repetition_penalty=self.cfg.repetition_penalty,
            trim_silence=self.cfg.trim_silence,
            normalize_loudness=self.cfg.normalize_loudness,
            target_lufs=self.cfg.target_lufs,
            auto_chunk=self.cfg.auto_chunk,
            dynamic_batch=self.cfg.dynamic_batch,
            chunk_max_words=self.cfg.chunk_max_words,
            chunk_batch_size=self.cfg.chunk_batch_size,
            chunk_max_batch_size=self.cfg.chunk_max_batch_size,
            recommended_max_batch_size=recommended_max_batch_size(),
            crossfade_ms=self.cfg.crossfade_ms,
            sentence_pause_ms=self.cfg.sentence_pause_ms,
            paragraph_pause_ms=self.cfg.paragraph_pause_ms,
            environment=env,
            model_presets=presets_map,
            storage=StorageInfo(**storage_data),
        )


def register_routes(application: FastAPI, ctx: AppContext) -> None:
    """Register all HTTP routes on ``application`` in canonical order."""
    from tts_designer.routes.history import register_history_routes
    from tts_designer.routes.jobs import register_job_routes
    from tts_designer.routes.settings import register_settings_routes
    from tts_designer.routes.speech import register_speech_routes
    from tts_designer.routes.voices import register_voice_routes
    from tts_designer.routes.web import register_web_routes

    register_web_routes(application, ctx)
    register_speech_routes(application, ctx)
    register_job_routes(application, ctx)
    register_voice_routes(application, ctx)
    register_history_routes(application, ctx)
    register_settings_routes(application, ctx)


__all__ = ["AppContext", "register_routes"]
