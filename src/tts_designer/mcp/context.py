"""Shared context and helpers for embedded MCP tool groups."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

from tts_designer.audio import AudioFormat
from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.history import HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.schemas import (
    JobListResponse,
    SpeechJobRequest,
    SpeechJobStatusResponse,
    SpeechRequest,
    SynthesisPresetsResponse,
)
from tts_designer.voices import VoiceNotFoundError, VoiceRegistry

VOICE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


@dataclass
class MCPToolContext:
    """Shared dependencies and helpers passed to MCP tool registrars."""

    cfg: Settings
    mgr: ModelManager
    reg: VoiceRegistry
    eng: TTSEngine
    hist_store: HistoryStore
    start_job_fn: Callable[[SpeechJobRequest], Any]
    register_temp_audio_fn: Callable[..., str]
    get_job_response_fn: Callable[[str], SpeechJobStatusResponse | None]
    list_jobs_fn: Callable[[bool], JobListResponse] | None
    cancel_job_fn: Callable[[str], SpeechJobStatusResponse | None] | None
    track_sync_job_fn: Callable[..., AsyncIterator[Any]] | None
    get_presets_fn: Callable[[], SynthesisPresetsResponse] | None
    resolve_generation_audio_fn: Callable[[str | None, str | None], tuple[bytes, str, dict[str, Any]]] | None
    get_base_url: Callable[[], str]

    def abs_url(self, path: str) -> str:
        base = self.get_base_url().rstrip("/")
        clean = path if path.startswith("/") else f"/{path}"
        return f"{base}{clean}" if base else clean

    @staticmethod
    def clean_tags(raw_tags: list[str] | None) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for t in raw_tags or []:
            cleaned = str(t).strip().lstrip("#")
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                out.append(cleaned)
        return out

    def record_mcp_history(
        self,
        *,
        req: SpeechRequest,
        voice: str,
        audio_bytes: bytes,
        audio_format: AudioFormat,
        duration_sec: float,
        sample_rate: int,
        language: str,
        timings_payload: dict[str, Any] | None = None,
        speaker_similarity: float | None = None,
        generation_time_sec: float | None = None,
        chunk_count: int = 1,
        request_params: dict[str, Any] | None = None,
    ) -> str:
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
            source="mcp",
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
