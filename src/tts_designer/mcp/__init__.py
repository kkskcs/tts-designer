"""Embedded Streamable HTTP MCP server package for tts-designer."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.history import HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.mcp.context import MCPToolContext
from tts_designer.mcp.speech_tools import register_speech_tools
from tts_designer.mcp.system_tools import register_system_tools
from tts_designer.mcp.voice_tools import register_voice_tools
from tts_designer.schemas import (
    JobListResponse,
    SpeechJobRequest,
    SpeechJobStatusResponse,
    SynthesisPresetsResponse,
)
from tts_designer.voices import VoiceRegistry

_MCP_INSTRUCTIONS = (
    "Local Qwen3-TTS Voice Studio & synthesis server. "
    "Recommended voice-creation workflow (Audition -> Listen -> Clone): "
    "1) Audition candidates without polluting profiles using synthesize_speech(voice='voice-design', save_history=False, instructions=..., text=...), "
    "writing instructions in English with explicit gender/register first (e.g. 'Young adult Korean male, resonant baritone-tenor, bright upbeat delivery, zero laughter or sighs') "
    "and a comma-joined single flowing sentence of 12-15s (max 18s) so periods do not trigger inter-sentence sighs. "
    "2) Listen to the returned audio_url; repeat until clean and accurate. "
    "3) Lock the exact winning audio as a reusable clone profile via design_voice(name=..., source_job_id=...) (or source_history_id), "
    "avoiding tight mid-speech cuts right against a final syllable (leave tail margin or keep a clean full take), then verify with one short synthesize_speech listen check. "
    "Presets (sampling_preset, pause_preset, target_lufs) are OPTIONAL: leave them unset (null) on general-purpose profiles so callers can choose different effects per request, "
    "and bind presets only when tailoring a profile to a specific format (e.g. Shorts or Documentary). "
    "You can also discover profiles (list_voices, get_voice), inspect presets (get_presets), update/publish/deprecate/duplicate/clip profiles "
    "(update_voice, deprecate_voice, duplicate_voice, clip_voice), browse Generation History (list_history), "
    "run short or long synthesis (synthesize_speech, start_speech_job, get_speech_job, list_speech_jobs, cancel_speech_job), "
    "and check or unload models (server_status, unload_models)."
)


def create_embedded_mcp_server(
    *,
    cfg: Settings,
    mgr: ModelManager,
    reg: VoiceRegistry,
    eng: TTSEngine,
    hist_store: HistoryStore,
    start_job_fn: Callable[[SpeechJobRequest], Any],
    register_temp_audio_fn: Callable[..., str],
    get_job_response_fn: Callable[[str], SpeechJobStatusResponse | None],
    list_jobs_fn: Callable[[bool], JobListResponse] | None = None,
    cancel_job_fn: Callable[[str], SpeechJobStatusResponse | None] | None = None,
    track_sync_job_fn: Callable[..., AsyncIterator[Any]] | None = None,
    get_presets_fn: Callable[[], SynthesisPresetsResponse] | None = None,
    resolve_generation_audio_fn: Callable[[str | None, str | None], tuple[bytes, str, dict[str, Any]]] | None = None,
    get_base_url: Callable[[], str],
) -> tuple[MCPServer, Starlette]:
    """Build an in-process MCPServer and its Starlette Streamable HTTP ASGI app."""
    mcp = MCPServer("tts-designer", instructions=_MCP_INSTRUCTIONS)
    ctx = MCPToolContext(
        cfg=cfg,
        mgr=mgr,
        reg=reg,
        eng=eng,
        hist_store=hist_store,
        start_job_fn=start_job_fn,
        register_temp_audio_fn=register_temp_audio_fn,
        get_job_response_fn=get_job_response_fn,
        list_jobs_fn=list_jobs_fn,
        cancel_job_fn=cancel_job_fn,
        track_sync_job_fn=track_sync_job_fn,
        get_presets_fn=get_presets_fn,
        resolve_generation_audio_fn=resolve_generation_audio_fn,
        get_base_url=get_base_url,
    )
    register_voice_tools(mcp, ctx)
    register_speech_tools(mcp, ctx)
    register_system_tools(mcp, ctx)

    http_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return mcp, http_app


__all__ = ["MCPToolContext", "create_embedded_mcp_server"]
