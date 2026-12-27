"""FastAPI server exposing OpenAI-compatible TTS and word-timing endpoints."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from tts_designer.backends import apply_backend_model_defaults, resolve_backend
from tts_designer.config import Settings, get_settings, normalize_root_path
from tts_designer.db import AppDatabase
from tts_designer.engine import TTSEngine
from tts_designer.history import HistoryStore
from tts_designer.jobs import SpeechJobStore
from tts_designer.manager import ModelManager
from tts_designer.mcp_server import create_embedded_mcp_server
from tts_designer.presets import PresetStore
from tts_designer.routes import AppContext, register_routes
from tts_designer.runtime_settings import RuntimeSettingsStore, StorageStateStore
from tts_designer.voices import VoiceProfile, VoiceRegistry

_STARTER_VOICES: list[dict[str, object]] = [
    {
        "name": "vivian",
        "display_name": "English Standard",
        "mode": "custom_voice",
        "gender": "female",
        "language": "English",
        "speaker": "Vivian",
        "description": "Default built-in English female voice",
    },
    {
        "name": "vivian-calm",
        "display_name": "Calm Narrator",
        "mode": "custom_voice",
        "gender": "female",
        "language": "English",
        "speaker": "Vivian",
        "instruct": "Speak in a calm, warm, unhurried documentary narrator tone with soft pacing.",
        "description": "Same Vivian speaker with a calm narrator style instruction",
        "tags": ["narrator", "calm"],
    },
    {
        "name": "sohee",
        "display_name": "Korean Standard",
        "mode": "custom_voice",
        "gender": "female",
        "language": "Korean",
        "speaker": "Sohee",
        "description": "Default built-in Korean female voice",
    },
]


def _bootstrap_data_root(
    cfg: Settings,
    registry: VoiceRegistry | None = None,
    presets: PresetStore | None = None,
) -> None:
    """Seed minimal starter profiles and default presets when DATA_ROOT (or ./data) is empty."""
    data_root = cfg.effective_data_root()
    data_root.mkdir(parents=True, exist_ok=True)
    cfg.resolve_data_path(cfg.voices_dir).mkdir(parents=True, exist_ok=True)

    if registry is not None:
        registry.seed_starter_profiles([VoiceProfile(**entry) for entry in _STARTER_VOICES])

    if presets is not None:
        default_presets = Path(__file__).resolve().parent / "defaults" / "presets.yaml"
        presets.seed_default_presets(default_presets)


class _ForwardedPrefixMiddleware:
    """ASGI middleware that resolves proxy prefix into scope['root_path']."""

    def __init__(self, app: object, default_root_path: str = "") -> None:
        self.app = app
        self.default_root_path = normalize_root_path(default_root_path)

    async def __call__(self, scope: dict, receive: object, send: object) -> None:
        if scope.get("type") in ("http", "websocket"):
            header_val: str | None = None
            script_name_val: str | None = None
            for raw_name, raw_value in scope.get("headers", ()):
                name_low = raw_name.decode("latin-1").lower()
                if name_low == "x-forwarded-prefix" and header_val is None:
                    header_val = raw_value.decode("latin-1")
                elif name_low == "x-script-name" and script_name_val is None:
                    script_name_val = raw_value.decode("latin-1")

            header_prefix = normalize_root_path(header_val or script_name_val)
            scope_root = normalize_root_path(scope.get("root_path", ""))
            effective = header_prefix or scope_root or self.default_root_path
            if effective:
                path = scope.get("path", "")
                need_path_prefix = path != effective and not path.startswith(effective + "/")
                if effective != scope.get("root_path", "") or need_path_prefix:
                    scope = dict(scope)
                    scope["root_path"] = effective
                    if need_path_prefix:
                        scope["path"] = (
                            f"{effective}{path}" if path.startswith("/") else f"{effective}/{path}"
                        )

        await self.app(scope, receive, send)


def create_app(
    settings: Settings | None = None,
    manager: ModelManager | None = None,
    registry: VoiceRegistry | None = None,
    engine: TTSEngine | None = None,
    preset_store: PresetStore | None = None,
    history_store: HistoryStore | None = None,
    runtime_settings_store: RuntimeSettingsStore | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application."""
    cfg = settings or get_settings()
    if engine is not None:
        active_backend = engine.backend
    elif manager is not None:
        active_backend = manager.backend
    else:
        active_backend = resolve_backend(cfg.tts_backend, allow_unavailable=True)
    apply_backend_model_defaults(cfg, active_backend)
    base_runtime_defaults = {
        "tts_backend": cfg.tts_backend,
        "tts_custom_voice_model": cfg.tts_custom_voice_model,
        "tts_base_model": cfg.tts_base_model,
        "tts_voice_design_model": cfg.tts_voice_design_model,
        "whisper_model": cfg.whisper_model,
        "idle_timeout_seconds": cfg.idle_timeout_seconds,
        "history_max_items": cfg.history_max_items,
        "record_external_history": cfg.record_external_history,
        "default_language": cfg.default_language,
        "model_cache_dir": cfg.model_cache_dir,
        "mcp_enabled": cfg.mcp_enabled,
        "normalize_text": cfg.normalize_text,
        "temperature": cfg.temperature,
        "top_p": cfg.top_p,
        "repetition_penalty": cfg.repetition_penalty,
        "trim_silence": cfg.trim_silence,
        "normalize_loudness": cfg.normalize_loudness,
        "target_lufs": cfg.target_lufs,
        "auto_chunk": cfg.auto_chunk,
        "dynamic_batch": cfg.dynamic_batch,
        "chunk_max_words": cfg.chunk_max_words,
        "chunk_batch_size": cfg.chunk_batch_size,
        "chunk_max_batch_size": cfg.chunk_max_batch_size,
        "crossfade_ms": cfg.crossfade_ms,
        "sentence_pause_ms": cfg.sentence_pause_ms,
        "paragraph_pause_ms": cfg.paragraph_pause_ms,
    }
    storage_state = StorageStateStore(cfg.storage_state_path, cfg.project_root)
    initial_env_data_root = storage_state.apply_to(cfg)

    data_root = cfg.effective_data_root()
    db = registry.db if registry is not None else AppDatabase(cfg.resolve_data_path(cfg.database_path))
    rt_store = runtime_settings_store or RuntimeSettingsStore(data_root, db=db)
    rt_store.apply_to(cfg)
    reg = registry or VoiceRegistry(data_root, db=db)
    presets = preset_store or PresetStore(data_root, db=db)
    if registry is None:
        _bootstrap_data_root(cfg, reg, presets if preset_store is None else None)
    hist_store = history_store or HistoryStore(
        cfg.history_dir, data_root, max_items=cfg.history_max_items, db=db
    )
    mgr = manager or ModelManager(
        idle_timeout_seconds=cfg.idle_timeout_seconds,
        idle_check_interval_seconds=cfg.idle_check_interval_seconds,
        backend=active_backend,
    )
    mgr.set_idle_timeout(cfg.idle_timeout_seconds)
    mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())
    eng = engine or TTSEngine(cfg, mgr, reg, backend=active_backend)
    job_store = SpeechJobStore(
        cfg=cfg,
        mgr=mgr,
        reg=reg,
        eng=eng,
        hist_store=hist_store,
    )
    static_dir = Path(__file__).resolve().parent / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    ctx = AppContext(
        cfg=cfg,
        db=db,
        reg=reg,
        presets=presets,
        hist_store=hist_store,
        rt_store=rt_store,
        storage_state=storage_state,
        mgr=mgr,
        eng=eng,
        job_store=job_store,
        active_backend=active_backend,
        base_runtime_defaults=base_runtime_defaults,
        initial_env_data_root=initial_env_data_root,
        static_dir=static_dir,
        bootstrap_data_root_fn=_bootstrap_data_root,
    )
    _mcp_base_url_var: ContextVar[str] = ContextVar("tts_designer_mcp_base_url", default="")

    mcp_server, mcp_http_app = create_embedded_mcp_server(
        cfg=cfg,
        mgr=mgr,
        reg=reg,
        eng=eng,
        hist_store=hist_store,
        start_job_fn=lambda req: job_store.start_job(req, source="mcp"),
        register_temp_audio_fn=job_store.register_temp_audio,
        get_job_response_fn=lambda jid: (
            job_store.to_response(
                found_job,
                public_base_url=_mcp_base_url_var.get(),
                url_prefix="/v1",
            )
            if (found_job := job_store.get(jid)) is not None
            else None
        ),
        list_jobs_fn=lambda include_recent=False, limit=20, ids=None: job_store.list_response(
            public_base_url=_mcp_base_url_var.get(),
            url_prefix="/v1",
            include_recent=include_recent,
            limit=limit,
            ids=ids,
        ),
        cancel_job_fn=lambda jid: (
            job_store.to_response(
                cancelled,
                public_base_url=_mcp_base_url_var.get(),
                url_prefix="/v1",
            )
            if (cancelled := job_store.cancel_job(jid)) is not None
            else None
        ),
        track_sync_job_fn=lambda req, with_timings=False: job_store.track_sync_job(
            req, source="mcp", with_timings=with_timings
        ),
        get_presets_fn=ctx.build_presets_response,
        resolve_generation_audio_fn=job_store.resolve_generation_audio,
        get_base_url=lambda: _mcp_base_url_var.get(),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        mgr.start_idle_reaper()
        try:
            async with mcp_server.session_manager.run():
                yield
        finally:
            pending_tasks = job_store.pending_tasks()
            for task in pending_tasks:
                task.cancel()
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)
            await mgr.shutdown()
            if registry is None:
                db.close()

    application = FastAPI(
        title="tts-designer",
        version="0.1.0",
        description="Local Apple Silicon OpenAI-compatible TTS server (Qwen3-TTS + mlx-whisper)",
        docs_url=None,
        redoc_url=None,
        servers=[{"url": "."}],
        openapi_tags=[
            {
                "name": "TTS API",
                "description": (
                    "Public OpenAI-compatible TTS synthesis, voice catalog, asset streaming, "
                    "status, and memory management endpoints for external apps."
                ),
            },
        ],
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Audio-Duration",
            "X-Audio-Sample-Rate",
            "X-Resolved-Voice",
            "X-Job-Id",
            "X-History-Id",
            "X-Speaker-Similarity",
            "X-Chunk-Count",
            "X-Generation-Time",
        ],
    )
    application.add_middleware(
        _ForwardedPrefixMiddleware,
        default_root_path=cfg.tts_root_path,
    )

    class _NoCacheStaticFiles(StaticFiles):
        async def get_response(self, path: str, scope) -> Response:
            resp = await super().get_response(path, scope)
            resp.headers["Cache-Control"] = "no-cache"
            return resp

    application.mount("/static", _NoCacheStaticFiles(directory=static_dir), name="static")
    register_routes(application, ctx)

    class _MCPASGIHandler:
        async def __call__(self, scope, receive, send) -> None:
            if not cfg.mcp_enabled:
                resp = JSONResponse(
                    {
                        "detail": (
                            "MCP server is disabled. Enable it in Settings "
                            "or set MCP_ENABLED=true."
                        )
                    },
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                await resp(scope, receive, send)
                return

            raw_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in scope.get("headers", [])
            }
            proto = (
                (raw_headers.get("x-forwarded-proto") or scope.get("scheme") or "http")
                .split(",")[0]
                .strip()
            )
            host = (
                (raw_headers.get("x-forwarded-host") or raw_headers.get("host") or "")
                .split(",")[0]
                .strip()
            )
            root_path = normalize_root_path(scope.get("root_path", ""))
            public_base = f"{proto}://{host}{root_path}" if host else root_path
            token = _mcp_base_url_var.set(public_base)
            try:
                forwarded_scope = dict(scope, path="/mcp", root_path="")
                await mcp_http_app(forwarded_scope, receive, send)
            finally:
                _mcp_base_url_var.reset(token)

    mcp_handler = _MCPASGIHandler()
    application.router.routes.append(
        Route(
            "/mcp",
            endpoint=mcp_handler,
            methods=["GET", "POST", "DELETE"],
            include_in_schema=False,
        )
    )
    application.router.routes.append(
        Route(
            "/mcp/",
            endpoint=mcp_handler,
            methods=["GET", "POST", "DELETE"],
            include_in_schema=False,
        )
    )

    return application


_default_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    global _default_app
    if name == "app":
        if _default_app is None:
            _default_app = create_app()
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
