"""Generation history HTTP routes (public read-only /v1 and admin)."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse

from tts_designer.audio import MEDIA_TYPES
from tts_designer.history import HistorySource, HistoryStatus
from tts_designer.routes import AppContext
from tts_designer.schemas import AudioFormat, HistoryItem, HistoryListResponse


def register_history_routes(application: FastAPI, ctx: AppContext) -> None:
    """Register public /v1/history and admin /admin/history routes."""
    cfg = ctx.cfg
    hist_store = ctx.hist_store

    def _history_audio_response(item_id: str) -> FileResponse:
        item = hist_store.get_item(item_id)
        audio_path = hist_store.get_audio_path(item_id)
        if item is None or audio_path is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History audio not found.")
        return FileResponse(
            audio_path,
            media_type=MEDIA_TYPES[item.response_format],
            headers={"Cache-Control": "no-cache"},
        )

    def _history_timings_payload(item_id: str) -> dict:
        timings = hist_store.get_timings(item_id)
        if timings is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History timings not found.")
        return timings

    @application.get(
        "/v1/history",
        response_model=HistoryListResponse,
        tags=["TTS API"],
        summary="List and search generation history (read-only)",
    )
    async def api_list_history(
        request: Request,
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        q: str | None = Query(default=None),
        voice: str | None = Query(default=None),
        source: HistorySource | None = Query(default=None),
        status_filter: HistoryStatus | None = Query(default=None, alias="status"),
        response_format: AudioFormat | None = Query(default=None),
        has_timings: bool | None = Query(default=None),
    ) -> HistoryListResponse:
        root_path = ctx.request_root_path(request)
        items, total = hist_store.query_items(
            limit=limit,
            offset=offset,
            q=q,
            voice=voice,
            source=source,
            status=status_filter,
            response_format=response_format,
            has_timings=has_timings,
        )
        items = [
            item.model_copy(
                update={
                    "audio_url": (
                        f"{root_path}/v1/history/{item.id}/audio"
                        if item.audio_url
                        else None
                    )
                }
            )
            for item in items
        ]
        return HistoryListResponse(
            items=items,
            max_items=cfg.history_max_items,
            total=total,
            counts=hist_store.count_by_source(),
        )

    @application.get(
        "/v1/history/{item_id}",
        response_model=HistoryItem,
        tags=["TTS API"],
        summary="Get a single generation history item",
    )
    async def api_get_history_item(item_id: str, request: Request) -> HistoryItem:
        item = hist_store.get_item(item_id)
        if item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="History item not found."
            )
        root_path = ctx.request_root_path(request)
        return item.model_copy(
            update={
                "audio_url": (
                    f"{root_path}/v1/history/{item.id}/audio"
                    if item.audio_url
                    else None
                )
            }
        )

    @application.get(
        "/v1/history/{item_id}/audio",
        tags=["TTS API"],
        summary="Download audio for a generation history item",
    )
    async def api_get_history_audio(item_id: str) -> FileResponse:
        return _history_audio_response(item_id)

    @application.get(
        "/v1/history/{item_id}/timings",
        tags=["TTS API"],
        summary="Get word timestamps JSON for a generation history item",
    )
    async def api_get_history_timings(item_id: str) -> dict:
        return _history_timings_payload(item_id)

    @application.get(
        "/admin/history",
        response_model=HistoryListResponse,
        include_in_schema=False,
    )
    async def admin_list_history(
        request: Request,
        limit: int | None = Query(default=None, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        q: str | None = Query(default=None),
        voice: str | None = Query(default=None),
        source: HistorySource | None = Query(default=None),
        status_filter: HistoryStatus | None = Query(default=None, alias="status"),
        response_format: AudioFormat | None = Query(default=None),
        has_timings: bool | None = Query(default=None),
    ) -> HistoryListResponse:
        root_path = ctx.request_root_path(request)
        items, total = hist_store.query_items(
            limit=limit,
            offset=offset,
            q=q,
            voice=voice,
            source=source,
            status=status_filter,
            response_format=response_format,
            has_timings=has_timings,
        )
        if root_path:
            items = [
                item.model_copy(
                    update={"audio_url": f"{root_path}{item.audio_url}" if item.audio_url else None}
                )
                for item in items
            ]
        return HistoryListResponse(
            items=items,
            max_items=cfg.history_max_items,
            total=total,
            counts=hist_store.count_by_source(),
        )

    @application.get("/history/{item_id}/audio", include_in_schema=False)
    async def get_history_audio(item_id: str) -> FileResponse:
        return _history_audio_response(item_id)

    @application.get(
        "/admin/history/{item_id}/timings",
        include_in_schema=False,
    )
    async def admin_get_history_timings(item_id: str) -> dict:
        return _history_timings_payload(item_id)

    @application.delete(
        "/admin/history/{item_id}",
        include_in_schema=False,
    )
    async def admin_delete_history_item(item_id: str) -> dict[str, object]:
        if not hist_store.delete_item(item_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History item not found.")
        return {"deleted": True, "id": item_id}

    @application.delete(
        "/admin/history",
        include_in_schema=False,
    )
    async def admin_clear_history(
        source: HistorySource | None = Query(default=None),
    ) -> dict[str, object]:
        count = hist_store.clear_all(source=source)
        return {"deleted": count}
