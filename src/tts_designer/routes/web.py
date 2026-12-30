"""Web UI HTML pages, locales, OpenAPI docs, and /llms.txt routes."""

from __future__ import annotations

import html
import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, PlainTextResponse

from tts_designer.routes import AppContext

logger = logging.getLogger(__name__)


def register_web_routes(application: FastAPI, ctx: AppContext) -> None:
    @application.get("/admin/locales", include_in_schema=False)
    async def admin_list_locales() -> dict[str, list[dict[str, str]]]:
        locales_dir = ctx.static_dir / "locales"
        locales: list[dict[str, str]] = []
        if locales_dir.is_dir():
            for entry in locales_dir.iterdir():
                if not entry.is_file() or entry.suffix != ".json":
                    continue
                code = entry.stem
                name = code
                try:
                    parsed = json.loads(entry.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        meta_name = (parsed.get("_meta") or {}).get("name")
                        if meta_name:
                            name = str(meta_name)
                except Exception as exc:
                    logger.debug("Failed to read locale %s: %s", entry, exc)
                locales.append({"code": code, "name": name})
        locales.sort(key=lambda item: (0 if item["code"] == "en" else 1, item["code"]))
        return {"locales": locales}

    def _render_index_html(request: Request, route_path: str) -> HTMLResponse:
        raw_html = (ctx.static_dir / "index.html").read_text(encoding="utf-8")
        root_path = ctx.request_root_path(request)
        escaped_root = html.escape(root_path, quote=True)
        escaped_route = html.escape(route_path, quote=True)
        if root_path:
            raw_html = raw_html.replace(
                '<meta name="app-root-path" content="">',
                f'<base href="{escaped_root}/">\n  <meta name="app-root-path" content="{escaped_root}">',
                1,
            )
        raw_html = raw_html.replace(
            '<meta name="app-route" content="">',
            f'<meta name="app-route" content="{escaped_route}">',
            1,
        )
        asset_ver = ctx.static_asset_version()
        raw_html = raw_html.replace(
            '<meta name="app-asset-version" content="">',
            f'<meta name="app-asset-version" content="{asset_ver}">',
            1,
        )
        raw_html = raw_html.replace(
            'href="static/app.css"',
            f'href="static/app.css?v={asset_ver}"',
            1,
        )
        raw_html = raw_html.replace(
            'src="static/i18n.js"',
            f'src="static/i18n.js?v={asset_ver}"',
            1,
        )
        raw_html = raw_html.replace(
            'src="static/app.js"',
            f'src="static/app.js?v={asset_ver}"',
            1,
        )
        active_tab = (
            "history"
            if route_path == "/history"
            else (
                "api"
                if route_path == "/api"
                else ("settings" if route_path == "/settings" else "studio")
            )
        )
        if active_tab != "studio":
            raw_html = raw_html.replace(
                'id="tab-btn-studio" aria-selected="true"',
                'id="tab-btn-studio" aria-selected="false"',
                1,
            )
            raw_html = raw_html.replace(
                f'id="tab-btn-{active_tab}" aria-selected="false"',
                f'id="tab-btn-{active_tab}" aria-selected="true"',
                1,
            )
            raw_html = raw_html.replace(
                'id="panel-studio" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-studio" data-drawer="closed"',
                'id="panel-studio" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-studio" data-drawer="closed" hidden',
                1,
            )
            raw_html = raw_html.replace(
                f'id="panel-{active_tab}" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-{active_tab}" hidden',
                f'id="panel-{active_tab}" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-{active_tab}"',
                1,
            )
        return HTMLResponse(content=raw_html, headers={"Cache-Control": "no-cache"})

    @application.get("/docs", include_in_schema=False)
    async def custom_swagger_ui_html(request: Request) -> HTMLResponse:
        root_path = ctx.request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "openapi.json"
        return get_swagger_ui_html(
            openapi_url=openapi_url,
            title=f"{application.title} - Swagger UI",
        )

    @application.get("/docs/", include_in_schema=False)
    async def custom_swagger_ui_html_slash(request: Request) -> HTMLResponse:
        root_path = ctx.request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "../openapi.json"
        return get_swagger_ui_html(
            openapi_url=openapi_url,
            title=f"{application.title} - Swagger UI",
        )

    @application.get("/redoc", include_in_schema=False)
    async def custom_redoc_html(request: Request) -> HTMLResponse:
        root_path = ctx.request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "openapi.json"
        return get_redoc_html(
            openapi_url=openapi_url,
            title=f"{application.title} - ReDoc",
        )

    @application.get("/redoc/", include_in_schema=False)
    async def custom_redoc_html_slash(request: Request) -> HTMLResponse:
        root_path = ctx.request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "../openapi.json"
        return get_redoc_html(
            openapi_url=openapi_url,
            title=f"{application.title} - ReDoc",
        )

    @application.get("/", include_in_schema=False)
    async def index(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/")

    @application.get("/studio", include_in_schema=False)
    @application.get("/studio/", include_in_schema=False)
    async def index_studio(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/studio")

    @application.get("/history", include_in_schema=False)
    @application.get("/history/", include_in_schema=False)
    async def index_history(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/history")

    @application.get("/api", include_in_schema=False)
    @application.get("/api/", include_in_schema=False)
    async def index_api(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/api")

    @application.get("/settings", include_in_schema=False)
    @application.get("/settings/", include_in_schema=False)
    async def index_settings(request: Request) -> HTMLResponse:
        return _render_index_html(request, "/settings")

    @application.get("/llms.txt", include_in_schema=False)
    async def llms_txt() -> PlainTextResponse:
        docs_dir = ctx.cfg.project_root / "docs"
        if not docs_dir.is_dir():
            pkg_docs = Path(__file__).resolve().parent.parent.parent.parent / "docs"
            if pkg_docs.is_dir():
                docs_dir = pkg_docs
        sections: list[str] = []
        for rel_name in ("api.md", "mcp.md"):
            doc_path = docs_dir / rel_name
            if doc_path.is_file():
                sections.append(doc_path.read_text(encoding="utf-8").strip())
        if sections:
            return PlainTextResponse("\n\n---\n\n".join(sections) + "\n")
        fallback = (
            "# tts-designer API\n\n"
            "- OpenAPI JSON: /openapi.json\n"
            "- Swagger UI: /docs\n"
            "- Key endpoints: GET /v1/voices, GET /v1/presets, POST /v1/audio/speech, "
            "POST /v1/audio/speech-with-timings, POST /v1/voices/from-generation, "
            "POST /v1/voices/from-audio, PATCH /v1/voices/{name}, PATCH /v1/voices/{name}/publish, "
            "PATCH /v1/voices/{name}/deprecate, POST /v1/voices/{name}/duplicate, "
            "POST /v1/voices/{name}/clip, GET /v1/history, GET /v1/jobs, "
            "POST /v1/jobs/{job_id}/cancel, POST /v1/unload, GET /v1/status\n"
        )
        return PlainTextResponse(fallback)
