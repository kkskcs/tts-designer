"""MCP tools for presets, server status, model unloading, and history browsing."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tts_designer.audio import AudioFormat
from tts_designer.history import HistorySource, HistoryStatus
from tts_designer.mcp.context import MCPToolContext


def register_system_tools(mcp: MCPServer, ctx: MCPToolContext) -> None:
    """Register presets, server status, model unload, and history tools on ``mcp``."""
    cfg = ctx.cfg
    mgr = ctx.mgr
    hist_store = ctx.hist_store

    @mcp.tool()
    async def get_presets() -> dict[str, Any]:
        """List built-in sampling, pause, and loudness presets with exact numeric values and current server defaults."""
        if ctx.get_presets_fn is None:
            raise ToolError("Presets listing is not configured.")
        return ctx.get_presets_fn().model_dump()

    @mcp.tool()
    async def server_status() -> dict[str, Any]:
        """Check tts-designer server health, active synthesis stage/progress, and loaded models."""
        st = mgr.status()
        return {
            "status": "ok",
            "loaded_tts_model": st.loaded_tts_model,
            "whisper_loaded": st.whisper_loaded,
            "busy": st.busy,
            "idle_seconds": st.idle_seconds,
            "idle_timeout_seconds": cfg.idle_timeout_seconds,
            "stage": st.stage,
            "detail": st.detail,
            "active_model_id": st.active_model_id,
            "progress": st.progress,
            "elapsed_seconds": st.elapsed_seconds,
            "queued_requests": st.queued_requests,
            "unload_pending": st.unload_pending,
            "unload_in_seconds": st.unload_in_seconds,
        }

    @mcp.tool()
    async def unload_models(
        mode: Literal["now", "if_idle"] = "now",
        grace_seconds: float = 5.0,
    ) -> dict[str, Any]:
        """Unload cached TTS and Whisper models from RAM immediately or after idle grace."""
        return await mgr.request_unload(
            mode=mode,
            grace_seconds=grace_seconds,
            reason="mcp_unload",
        )

    @mcp.tool()
    async def list_history(
        limit: int = 20,
        offset: int = 0,
        q: str | None = None,
        voice: str | None = None,
        source: HistorySource | None = None,
        status: HistoryStatus | None = None,
        response_format: AudioFormat | None = None,
        has_timings: bool | None = None,
    ) -> dict[str, Any]:
        """List and search Generation History (read-only) across Studio, API, and MCP."""
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        items, total = hist_store.query_items(
            limit=safe_limit,
            offset=safe_offset,
            q=q,
            voice=voice,
            source=source,
            status=status,
            response_format=response_format,
            has_timings=has_timings,
        )
        return {
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "has_more": (safe_offset + len(items)) < total,
            "counts": hist_store.count_by_source(),
            "items": [
                {
                    "id": item.id,
                    "created_at": item.created_at,
                    "source": item.source,
                    "status": item.status,
                    "error": item.error,
                    "voice": item.voice,
                    "voice_label": item.voice_label,
                    "gender": item.gender,
                    "language": item.language,
                    "text": item.text,
                    "response_format": item.response_format,
                    "duration_sec": item.duration_sec,
                    "generation_time_sec": item.generation_time_sec,
                    "chunk_count": item.chunk_count,
                    "speaker_similarity": item.speaker_similarity,
                    "has_timings": item.has_timings,
                    "audio_url": (
                        ctx.abs_url(f"/v1/history/{item.id}/audio")
                        if item.audio_url
                        else None
                    ),
                    "timings_url": (
                        ctx.abs_url(f"/v1/history/{item.id}/timings")
                        if item.has_timings
                        else None
                    ),
                }
                for item in items
            ],
        }
