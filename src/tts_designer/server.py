"""FastAPI server exposing OpenAI-compatible TTS and word-timing endpoints."""

from __future__ import annotations

import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from tts_designer.audio import (
    MEDIA_TYPES,
    AudioProcessingError,
    convert_to_reference_wav,
    trim_audio_to_reference_wav,
)
from tts_designer.config import Settings, get_settings, normalize_root_path
from tts_designer.engine import TTSEngine
from tts_designer.history import HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.presets import DesignPreset, PresetsFile, PresetStore, ScriptPreset
from tts_designer.runtime_settings import (
    MODEL_PRESETS,
    RuntimeSettingsStore,
    StorageStateStore,
    build_storage_info,
    detect_runtime_environment,
)
from tts_designer.schemas import (
    ActivityLogItem,
    ActivityResponse,
    AvatarUploadResponse,
    HealthResponse,
    HistoryListResponse,
    ModelCard,
    ModelsResponse,
    RefAudioUploadResponse,
    RuntimeSettingsResponse,
    RuntimeSettingsUpdateRequest,
    SpeechRequest,
    SpeechWithTimingsRequest,
    SpeechWithTimingsResponse,
    StorageInfo,
    StorageSwitchRequest,
    TranscribeResponse,
    UnloadRequest,
    UnloadResponse,
    VoiceDetail,
    VoiceDuplicateRequest,
    VoiceFavoriteRequest,
    VoiceInfo,
    VoicePublishRequest,
    VoicesResponse,
    VoiceUpsertRequest,
)
from tts_designer.voices import (
    AVATAR_MEDIA_TYPES,
    VoiceConfigurationError,
    VoiceGender,
    VoiceMode,
    VoiceNotFoundError,
    VoiceProfile,
    VoiceRegistry,
    validate_voice_name,
)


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


def _bootstrap_data_root(cfg: Settings) -> None:
    """Seed minimal starter profiles.yaml when DATA_ROOT (or ./data) has no voices yet."""
    import yaml

    data_root = cfg.effective_data_root()
    data_root.mkdir(parents=True, exist_ok=True)

    voices_cfg = cfg.resolve_data_path(cfg.voices_config_path)
    voices_dir = voices_cfg.parent
    voices_dir.mkdir(parents=True, exist_ok=True)
    has_existing_profiles = voices_cfg.exists() or any(voices_dir.glob("*/profile.yaml"))
    if not has_existing_profiles:
        starter_voices = {
            entry["name"]: {k: v for k, v in entry.items() if k != "name"}
            for entry in _STARTER_VOICES
        }
        voices_cfg.write_text(
            yaml.safe_dump({"voices": starter_voices}, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

    presets_cfg = cfg.resolve_data_path(cfg.presets_config_path)
    default_presets = Path(__file__).resolve().parent / "defaults" / "presets.yaml"
    if not presets_cfg.exists() and default_presets.is_file():
        presets_cfg.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(default_presets, presets_cfg)


def _default_reveal_path(path: Path, select_file: bool) -> None:
    """Open path in OS file manager (Finder on macOS, Explorer on Windows, xdg-open on Linux)."""
    if sys.platform == "darwin":
        cmd = ["open", "-R", str(path)] if select_file else ["open", str(path)]
        subprocess.Popen(cmd)
    elif sys.platform.startswith("win"):
        if select_file:
            subprocess.Popen(["explorer", f"/select,{path}"])
        else:
            os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        target = path.parent if select_file else path
        subprocess.Popen(["xdg-open", str(target)])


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
            if effective != scope.get("root_path", ""):
                scope = dict(scope)
                scope["root_path"] = effective

        await self.app(scope, receive, send)


def create_app(
    settings: Settings | None = None,
    manager: ModelManager | None = None,
    registry: VoiceRegistry | None = None,
    engine: TTSEngine | None = None,
    preset_store: PresetStore | None = None,
    history_store: HistoryStore | None = None,
    runtime_settings_store: RuntimeSettingsStore | None = None,
    path_revealer: Callable[[Path, bool], None] | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application."""
    cfg = settings or get_settings()
    base_runtime_defaults = {
        "tts_backend": cfg.tts_backend,
        "tts_custom_voice_model": cfg.tts_custom_voice_model,
        "tts_base_model": cfg.tts_base_model,
        "tts_voice_design_model": cfg.tts_voice_design_model,
        "whisper_model": cfg.whisper_model,
        "idle_timeout_seconds": cfg.idle_timeout_seconds,
        "history_max_items": cfg.history_max_items,
        "default_language": cfg.default_language,
        "model_cache_dir": cfg.model_cache_dir,
    }
    storage_state = StorageStateStore(cfg.storage_state_path, cfg.project_root)
    initial_env_data_root = storage_state.apply_to(cfg)

    data_root = cfg.effective_data_root()
    if registry is None or preset_store is None:
        _bootstrap_data_root(cfg)
    rt_store = runtime_settings_store or RuntimeSettingsStore(
        cfg.runtime_settings_path, data_root
    )
    rt_store.apply_to(cfg)
    reg = registry or VoiceRegistry(cfg.voices_config_path, data_root)
    presets = preset_store or PresetStore(cfg.presets_config_path, data_root)
    hist_store = history_store or HistoryStore(
        cfg.history_dir, data_root, max_items=cfg.history_max_items
    )
    mgr = manager or ModelManager(
        idle_timeout_seconds=cfg.idle_timeout_seconds,
        idle_check_interval_seconds=cfg.idle_check_interval_seconds,
    )
    mgr.set_idle_timeout(cfg.idle_timeout_seconds)
    mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())
    eng = engine or TTSEngine(cfg, mgr, reg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        mgr.start_idle_reaper()
        try:
            yield
        finally:
            await mgr.shutdown()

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
            "X-History-Id",
        ],
    )
    application.add_middleware(
        _ForwardedPrefixMiddleware,
        default_root_path=cfg.tts_root_path,
    )

    static_dir = Path(__file__).resolve().parent / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    application.mount("/static", StaticFiles(directory=static_dir), name="static")

    import yaml

    def _request_root_path(request: Request) -> str:
        return normalize_root_path(request.scope.get("root_path", ""))

    def _avatar_url(profile: VoiceProfile, root_path: str = "") -> str | None:
        if not profile.avatar:
            return None
        avatar_path = reg.resolve_avatar_path(profile.avatar, profile.name)
        if not avatar_path.is_file():
            return None
        return f"{root_path}/voices/{profile.name}/avatar?v={int(avatar_path.stat().st_mtime)}"

    def _sample_audio_url(
        profile: VoiceProfile, has_ref: bool, root_path: str = ""
    ) -> str | None:
        return f"{root_path}/voices/{profile.name}/sample" if has_ref else None

    def _to_voice_detail(profile: VoiceProfile, root_path: str = "") -> VoiceDetail:
        ready, error = reg.is_ready(profile)
        has_ref = bool(
            profile.ref_audio and reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
        )
        return VoiceDetail(
            name=profile.name,
            display_name=profile.display_name,
            mode=profile.mode,
            gender=profile.gender,
            language=profile.language,
            speaker=profile.speaker,
            description=profile.description,
            ready=ready,
            error=error,
            has_ref_audio=has_ref,
            sample_audio_url=_sample_audio_url(profile, has_ref, root_path=root_path),
            avatar_url=_avatar_url(profile, root_path=root_path),
            tags=list(profile.tags),
            favorite=profile.favorite,
            published=profile.published,
            created_at=profile.created_at,
            instruct=profile.instruct,
            ref_audio=profile.ref_audio,
            ref_text=profile.ref_text,
            avatar=profile.avatar,
            model=profile.model,
        )

    @application.get("/admin/locales", include_in_schema=False)
    async def admin_list_locales() -> dict[str, list[dict[str, str]]]:
        locales_dir = static_dir / "locales"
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
                except Exception:
                    pass
                locales.append({"code": code, "name": name})
        locales.sort(key=lambda item: (0 if item["code"] == "en" else 1, item["code"]))
        return {"locales": locales}

    def _render_index_html(request: Request, route_path: str) -> HTMLResponse:
        raw_html = (static_dir / "index.html").read_text(encoding="utf-8")
        root_path = _request_root_path(request)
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
        return HTMLResponse(content=raw_html)

    @application.get("/docs", include_in_schema=False)
    async def custom_swagger_ui_html(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "openapi.json"
        return get_swagger_ui_html(
            openapi_url=openapi_url,
            title=f"{application.title} - Swagger UI",
        )

    @application.get("/docs/", include_in_schema=False)
    async def custom_swagger_ui_html_slash(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "../openapi.json"
        return get_swagger_ui_html(
            openapi_url=openapi_url,
            title=f"{application.title} - Swagger UI",
        )

    @application.get("/redoc", include_in_schema=False)
    async def custom_redoc_html(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
        openapi_url = f"{root_path}/openapi.json" if root_path else "openapi.json"
        return get_redoc_html(
            openapi_url=openapi_url,
            title=f"{application.title} - ReDoc",
        )

    @application.get("/redoc/", include_in_schema=False)
    async def custom_redoc_html_slash(request: Request) -> HTMLResponse:
        root_path = _request_root_path(request)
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
        guide_path = cfg.project_root / "docs" / "api.md"
        if guide_path.is_file():
            return PlainTextResponse(guide_path.read_text(encoding="utf-8"))
        fallback = (
            "# tts-designer API\n\n"
            "- OpenAPI JSON: /openapi.json\n"
            "- Swagger UI: /docs\n"
            "- Key endpoints: GET /v1/voices, POST /v1/audio/speech, "
            "POST /v1/audio/speech-with-timings, POST /v1/unload, GET /v1/status\n"
        )
        return PlainTextResponse(fallback)

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["TTS API"],
        summary="Server health, queue, and memory status",
    )
    @application.get(
        "/v1/status",
        response_model=HealthResponse,
        tags=["TTS API"],
        summary="Server health, queue, and memory status",
    )
    async def health() -> HealthResponse:
        st = mgr.status()
        return HealthResponse(
            status="ok",
            loaded_tts_model=st.loaded_tts_model,
            whisper_loaded=st.whisper_loaded,
            busy=st.busy,
            idle_seconds=st.idle_seconds,
            idle_timeout_seconds=st.idle_timeout_seconds,
            stage=st.stage,
            detail=st.detail,
            active_model_id=st.active_model_id,
            progress=st.progress,
            elapsed_seconds=st.elapsed_seconds,
            queued_requests=st.queued_requests,
            unload_pending=st.unload_pending,
            unload_in_seconds=st.unload_in_seconds,
        )

    @application.get(
        "/admin/activity",
        response_model=ActivityResponse,
        include_in_schema=False,
    )
    async def admin_activity() -> ActivityResponse:
        st = mgr.status()
        logs = [
            ActivityLogItem(time=entry.time, stage=entry.stage, message=entry.message)
            for entry in mgr.get_logs()
        ]
        cached_models = {
            "custom_voice": mgr.is_model_cached(cfg.tts_custom_voice_model),
            "base": mgr.is_model_cached(cfg.tts_base_model),
            "voice_design": mgr.is_model_cached(cfg.tts_voice_design_model),
            "whisper": mgr.is_model_cached(cfg.whisper_model),
        }
        return ActivityResponse(
            status="ok",
            busy=st.busy,
            stage=st.stage,
            detail=st.detail,
            active_model_id=st.active_model_id,
            progress=st.progress,
            elapsed_seconds=st.elapsed_seconds,
            loaded_tts_model=st.loaded_tts_model,
            whisper_loaded=st.whisper_loaded,
            idle_seconds=st.idle_seconds,
            idle_timeout_seconds=st.idle_timeout_seconds,
            logs=logs,
            cached_models=cached_models,
            queued_requests=st.queued_requests,
            unload_pending=st.unload_pending,
            unload_in_seconds=st.unload_in_seconds,
        )

    @application.get(
        "/v1/models",
        response_model=ModelsResponse,
        tags=["TTS API"],
        summary="List available TTS model identifiers",
    )
    async def list_models() -> ModelsResponse:
        return ModelsResponse(
            data=[
                ModelCard(id="qwen3-tts"),
                ModelCard(id="qwen3-tts-custom-voice"),
                ModelCard(id="qwen3-tts-base"),
                ModelCard(id="qwen3-tts-voice-design"),
                ModelCard(id=cfg.tts_custom_voice_model),
                ModelCard(id=cfg.tts_base_model),
                ModelCard(id=cfg.tts_voice_design_model),
            ]
        )

    def _to_voice_info(profile: VoiceProfile, root_path: str = "") -> VoiceInfo:
        ready, error = reg.is_ready(profile)
        has_ref = bool(
            profile.ref_audio and reg.resolve_ref_audio_path(profile.ref_audio, profile.name).is_file()
        )
        return VoiceInfo(
            name=profile.name,
            display_name=profile.display_name,
            mode=profile.mode,
            gender=profile.gender,
            language=profile.language,
            speaker=profile.speaker,
            description=profile.description,
            ready=ready,
            error=error,
            has_ref_audio=has_ref,
            sample_audio_url=_sample_audio_url(profile, has_ref, root_path=root_path),
            avatar_url=_avatar_url(profile, root_path=root_path),
            tags=list(profile.tags),
            favorite=profile.favorite,
            published=profile.published,
            created_at=profile.created_at,
        )

    @application.get(
        "/v1/voices",
        response_model=VoicesResponse,
        tags=["TTS API"],
        summary="List, filter, sort, and paginate voice profiles",
    )
    async def list_voices(
        request: Request,
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        sort: Literal["newest", "oldest", "name_asc", "name_desc"] = Query(default="newest"),
        q: str | None = Query(default=None),
        gender: VoiceGender | None = Query(default=None),
        language: str | None = Query(default=None),
        mode: VoiceMode | None = Query(default=None),
        tag: list[str] | None = Query(default=None),
        favorite: bool | None = Query(default=None),
        published: bool | None = Query(default=None),
        ready: bool | None = Query(default=None),
        all: bool = Query(default=False),
        force_reload: bool = Query(default=False),
    ) -> VoicesResponse:
        if force_reload:
            reg.reload()
        root_path = _request_root_path(request)
        indexed: list[tuple[int, VoiceInfo]] = [
            (idx, _to_voice_info(profile, root_path=root_path))
            for idx, profile in enumerate(reg.list_profiles())
        ]

        # Filtering
        if gender is not None:
            indexed = [(idx, info) for idx, info in indexed if info.gender == gender]
        if language is not None and language.strip():
            lang_key = language.strip().lower()
            indexed = [(idx, info) for idx, info in indexed if info.language.lower() == lang_key]
        if mode is not None:
            indexed = [(idx, info) for idx, info in indexed if info.mode == mode]
        if favorite is not None:
            indexed = [(idx, info) for idx, info in indexed if info.favorite is favorite]
        if published is not None:
            indexed = [(idx, info) for idx, info in indexed if info.published is published]
        if ready is not None:
            indexed = [(idx, info) for idx, info in indexed if info.ready is ready]
        if tag:
            wanted_tags = {
                part.strip().lstrip("#").lower()
                for raw in tag
                for part in raw.split(",")
                if part.strip().lstrip("#")
            }
            if wanted_tags:
                indexed = [
                    (idx, info)
                    for idx, info in indexed
                    if wanted_tags.issubset({t.lower() for t in info.tags})
                ]
        if q is not None and q.strip():
            q_str = q.strip()
            try:
                pattern = re.compile(q_str, re.IGNORECASE)
                matcher = lambda text: bool(pattern.search(text))
            except re.error:
                q_low = q_str.lower()
                matcher = lambda text: q_low in text.lower()
            indexed = [
                (idx, info)
                for idx, info in indexed
                if matcher(
                    " ".join(
                        [
                            info.name,
                            info.display_name,
                            info.description,
                            info.language,
                            info.speaker or "",
                            *info.tags,
                        ]
                    )
                )
            ]

        # Sorting
        if sort in ("name_asc", "name_desc"):
            indexed.sort(
                key=lambda pair: (pair[1].display_name or pair[1].name).lower(),
                reverse=(sort == "name_desc"),
            )
        else:
            indexed.sort(
                key=lambda pair: (pair[1].created_at or "", pair[0]),
                reverse=(sort != "oldest"),
            )

        sorted_items = [info for _, info in indexed]
        total = len(sorted_items)

        if all:
            sliced = sorted_items
            res_limit = total
            res_offset = 0
            has_more = False
        else:
            sliced = sorted_items[offset : offset + limit]
            res_limit = limit
            res_offset = offset
            has_more = (offset + len(sliced)) < total

        return VoicesResponse(
            total=total,
            limit=res_limit,
            offset=res_offset,
            has_more=has_more,
            voices=sliced,
        )

    @application.get(
        "/v1/voices/{name}",
        response_model=VoiceInfo,
        tags=["TTS API"],
        summary="Get a single voice profile by ID",
    )
    async def get_voice_catalog_item(name: str, request: Request) -> VoiceInfo:
        try:
            profile = reg.resolve(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return _to_voice_info(profile, root_path=_request_root_path(request))

    def _record_history(
        request: SpeechRequest,
        *,
        voice: str,
        audio_bytes: bytes,
        audio_format: str,
        duration_sec: float,
        sample_rate: int,
        language: str,
        timings_payload: dict | None = None,
    ) -> str | None:
        if not request.save_history:
            return None
        is_vd = request.voice.strip().lower() in ("voice-design", "__voice_design__")
        resolved_gender = request.gender
        if is_vd:
            voice_label = "VoiceDesign"
        else:
            try:
                p = reg.get_profile(voice)
                voice_label = p.display_name or p.name
                if resolved_gender is None:
                    resolved_gender = p.gender
            except VoiceNotFoundError:
                voice_label = voice
        item = hist_store.add_entry(
            voice=voice,
            voice_label=voice_label,
            is_voice_design=is_vd,
            voice_design_engine=None,
            gender=resolved_gender,
            language=language,
            instructions=request.instructions,
            text=request.input,
            response_format=audio_format,
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            audio_bytes=audio_bytes,
            timings_payload=timings_payload,
        )
        return item.id

    @application.post(
        "/v1/audio/speech",
        tags=["TTS API"],
        summary="Synthesize speech audio (OpenAI-compatible)",
        responses={
            200: {
                "description": "Encoded audio stream",
                "headers": {
                    "X-Audio-Duration": {
                        "description": "Audio duration in seconds",
                        "schema": {"type": "string"},
                    },
                    "X-Audio-Sample-Rate": {
                        "description": "Output sample rate in Hz",
                        "schema": {"type": "string"},
                    },
                    "X-Resolved-Voice": {
                        "description": "Resolved voice profile ID",
                        "schema": {"type": "string"},
                    },
                    "X-History-Id": {
                        "description": "Saved history ID when save_history=true",
                        "schema": {"type": "string"},
                    },
                },
            }
        },
    )
    async def create_speech(request: SpeechRequest) -> Response:
        try:
            result = await eng.synthesize(request)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except AudioProcessingError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
            ) from exc

        hist_id = _record_history(
            request,
            voice=result.voice,
            audio_bytes=result.encoded_bytes,
            audio_format=result.audio_format,
            duration_sec=result.duration_sec,
            sample_rate=result.sample_rate,
            language=request.language or cfg.default_language,
        )
        headers = {
            "X-Audio-Duration": f"{result.duration_sec:.3f}",
            "X-Audio-Sample-Rate": str(result.sample_rate),
            "X-Resolved-Voice": result.voice,
        }
        if hist_id:
            headers["X-History-Id"] = hist_id

        return Response(
            content=result.encoded_bytes,
            media_type=MEDIA_TYPES[result.audio_format],
            headers=headers,
        )

    @application.post(
        "/v1/audio/speech-with-timings",
        response_model=SpeechWithTimingsResponse,
        tags=["TTS API"],
        summary="Synthesize speech with Whisper word-level timestamps",
    )
    async def create_speech_with_timings(
        request: SpeechWithTimingsRequest,
    ) -> SpeechWithTimingsResponse:
        try:
            resp = await eng.synthesize_with_timings(request)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except AudioProcessingError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
            ) from exc

        if request.save_history:
            audio_bytes = base64.b64decode(resp.audio_base64)
            timings_payload = {
                "voice": resp.voice,
                "language": resp.language,
                "duration_sec": resp.duration_sec,
                "sample_rate": resp.sample_rate,
                "text": resp.text,
                "words": [w.model_dump() for w in resp.words],
            }
            hist_id = _record_history(
                request,
                voice=resp.voice,
                audio_bytes=audio_bytes,
                audio_format=resp.format,
                duration_sec=resp.duration_sec,
                sample_rate=resp.sample_rate,
                language=resp.language,
                timings_payload=timings_payload,
            )
            return resp.model_copy(update={"history_id": hist_id})
        return resp

    @application.post(
        "/v1/unload",
        response_model=UnloadResponse,
        tags=["TTS API"],
        summary="Unload models now or schedule deferred unload when idle",
    )
    async def api_unload(
        payload: UnloadRequest | None = None,
        mode: Literal["if_idle", "now"] | None = Query(default=None),
        grace_seconds: float | None = Query(default=None, ge=0.0, le=300.0),
    ) -> UnloadResponse:
        eff_mode = mode if mode is not None else (payload.mode if payload else "if_idle")
        eff_grace = (
            grace_seconds
            if grace_seconds is not None
            else (payload.grace_seconds if payload else 5.0)
        )
        res = await mgr.request_unload(
            mode=eff_mode,
            grace_seconds=eff_grace,
            reason="api_unload",
        )
        return UnloadResponse(**res)

    @application.post(
        "/admin/unload",
        response_model=UnloadResponse,
        include_in_schema=False,
    )
    async def admin_unload() -> UnloadResponse:
        res = await mgr.request_unload(
            mode="now",
            grace_seconds=0.0,
            reason="admin_endpoint",
        )
        return UnloadResponse(**res)

    @application.get(
        "/admin/voices/{name}",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_get_voice(name: str, request: Request) -> VoiceDetail:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return _to_voice_detail(profile, root_path=_request_root_path(request))

    def _clean_tags(raw_tags: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in raw_tags:
            t = item.strip().lstrip("#")
            if t and t not in seen:
                seen.add(t)
                cleaned.append(t)
        return cleaned

    def _ensure_not_published(voice_name: str) -> None:
        try:
            existing = reg.get_profile(voice_name)
        except VoiceNotFoundError:
            return
        if existing.published:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Published profiles cannot be edited or deleted. Unpublish the profile first.",
            )

    def _build_voice_profile(
        payload: VoiceUpsertRequest,
        ref_audio_override: str | None = None,
        avatar_override: str | None = None,
        favorite_override: bool | None = None,
        published_override: bool | None = None,
    ) -> VoiceProfile:
        if payload.mode == "custom_voice" and not (payload.speaker and payload.speaker.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CustomVoice profile requires a non-empty 'speaker'.",
            )
        if payload.mode == "voice_design" and not (payload.instruct and payload.instruct.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="VoiceDesign profile requires a non-empty 'instruct'.",
            )
        raw_ref = ref_audio_override if ref_audio_override is not None else payload.ref_audio
        raw_avatar = avatar_override if avatar_override is not None else payload.avatar
        fav_val = (
            favorite_override
            if favorite_override is not None
            else (payload.favorite if payload.favorite is not None else False)
        )
        pub_val = (
            published_override
            if published_override is not None
            else (payload.published if payload.published is not None else False)
        )
        return VoiceProfile(
            name=payload.name,
            display_name=payload.display_name.strip(),
            mode=payload.mode,
            gender=payload.gender,
            language=payload.language,
            speaker=payload.speaker.strip() if payload.speaker else None,
            instruct=payload.instruct.strip() if payload.instruct and payload.instruct.strip() else None,
            ref_audio=raw_ref.strip() if raw_ref and raw_ref.strip() else None,
            ref_text=payload.ref_text.strip() if payload.ref_text and payload.ref_text.strip() else None,
            avatar=raw_avatar.strip() if raw_avatar and raw_avatar.strip() else None,
            model=payload.model.strip() if payload.model and payload.model.strip() else None,
            description=payload.description.strip(),
            tags=_clean_tags(payload.tags),
            favorite=bool(fav_val),
            published=bool(pub_val),
        )

    @application.post(
        "/admin/voices",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_upsert_voice(
        payload: VoiceUpsertRequest, request: Request
    ) -> VoiceDetail:
        profile = _build_voice_profile(payload)
        try:
            saved = reg.upsert_profile(profile)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return _to_voice_detail(saved, root_path=_request_root_path(request))

    @application.put(
        "/admin/voices/{name}",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_update_voice(
        name: str, payload: VoiceUpsertRequest, request: Request
    ) -> VoiceDetail:
        try:
            existing = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if existing.published:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Published profiles cannot be edited or deleted. Unpublish the profile first.",
            )

        effective_ref = payload.ref_audio
        effective_avatar = payload.avatar
        if name.strip().lower() != payload.name.strip().lower() or name.strip() != payload.name.strip():
            try:
                renamed = reg.rename_profile(name, payload.name)
            except VoiceNotFoundError as exc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
            except VoiceConfigurationError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

            old_prefix = f"voices/{name.strip().lower()}/"
            if effective_ref and (effective_ref.strip().startswith(old_prefix) or effective_ref == existing.ref_audio):
                effective_ref = renamed.ref_audio
            if effective_avatar and (effective_avatar.strip().startswith(old_prefix) or effective_avatar == existing.avatar):
                effective_avatar = renamed.avatar

        fav_override = existing.favorite if payload.favorite is None else payload.favorite
        pub_override = existing.published if payload.published is None else payload.published
        profile = _build_voice_profile(
            payload,
            ref_audio_override=effective_ref,
            avatar_override=effective_avatar,
            favorite_override=fav_override,
            published_override=pub_override,
        )
        try:
            saved = reg.upsert_profile(profile)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return _to_voice_detail(saved, root_path=_request_root_path(request))

    @application.patch(
        "/admin/voices/{name}/favorite",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_toggle_favorite(
        name: str,
        request: Request,
        payload: VoiceFavoriteRequest | None = None,
    ) -> VoiceDetail:
        try:
            updated = reg.set_favorite(
                name, favorite=payload.favorite if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return _to_voice_detail(updated, root_path=_request_root_path(request))

    @application.patch(
        "/admin/voices/{name}/publish",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_toggle_publish(
        name: str,
        request: Request,
        payload: VoicePublishRequest | None = None,
    ) -> VoiceDetail:
        try:
            updated = reg.set_published(
                name, published=payload.published if payload else None
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return _to_voice_detail(updated, root_path=_request_root_path(request))

    @application.post("/admin/voices/{name}/reveal", include_in_schema=False)
    async def admin_reveal_voice(name: str) -> dict[str, object]:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

        voice_dir = reg.get_voice_dir(profile.name)
        if voice_dir.is_dir():
            target = voice_dir
            select_file = False
        else:
            target = reg.config_path
            select_file = True

        revealer = path_revealer or _default_reveal_path
        try:
            revealer(target, select_file)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to reveal path in file manager: {exc}",
            ) from exc
        return {"revealed": True, "path": str(target), "is_dir": not select_file}

    @application.get("/admin/voices/{name}/export", include_in_schema=False)
    async def admin_export_voice(name: str) -> Response:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

        buf = io.BytesIO()
        voice_dir = reg.get_voice_dir(profile.name)

        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            written: set[str] = set()
            if voice_dir.is_dir():
                for file_path in sorted(voice_dir.rglob("*")):
                    if not file_path.is_file() or file_path.name.startswith("."):
                        continue
                    rel = file_path.relative_to(voice_dir).as_posix()
                    if rel == "profile.yaml":
                        continue
                    zf.write(file_path, arcname=rel)
                    written.add(rel)

            export_ref: str | None = None
            if profile.ref_audio:
                ref_path = reg.resolve_ref_audio_path(profile.ref_audio, profile.name)
                if ref_path.is_file():
                    if voice_dir.is_dir() and ref_path.is_relative_to(voice_dir):
                        export_ref = ref_path.relative_to(voice_dir).as_posix()
                    else:
                        arc_ref = f"ref{ref_path.suffix.lower() or '.wav'}"
                        if arc_ref not in written:
                            zf.write(ref_path, arcname=arc_ref)
                            written.add(arc_ref)
                        export_ref = arc_ref

            export_av: str | None = None
            if profile.avatar:
                av_path = reg.resolve_avatar_path(profile.avatar, profile.name)
                if av_path.is_file():
                    if voice_dir.is_dir() and av_path.is_relative_to(voice_dir):
                        export_av = av_path.relative_to(voice_dir).as_posix()
                    else:
                        arc_av = f"avatar{av_path.suffix.lower() or '.png'}"
                        if arc_av not in written:
                            zf.write(av_path, arcname=arc_av)
                            written.add(arc_av)
                        export_av = arc_av

            export_prof = profile.model_copy(
                update={
                    "ref_audio": export_ref,
                    "avatar": export_av,
                }
            )
            entry = export_prof.model_dump(exclude_none=True)
            for opt_k in ("display_name", "description", "tags", "favorite", "published"):
                if not entry.get(opt_k):
                    entry.pop(opt_k, None)
            zf.writestr(
                "profile.yaml",
                yaml.safe_dump(entry, allow_unicode=True, sort_keys=False),
            )

        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{profile.name}.zip"',
            },
        )

    @application.post(
        "/admin/voices/import",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_import_voice(
        request: Request,
        response: Response,
        file: UploadFile = File(...),
        new_name: str | None = Form(None),
        on_conflict: Literal["rename", "error"] = Form("rename"),
    ) -> VoiceDetail:
        raw_bytes = await file.read()
        max_zip_bytes = 50 * 1024 * 1024
        max_uncompressed = 100 * 1024 * 1024
        if len(raw_bytes) > max_zip_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ZIP archive exceeds 50 MB limit.",
            )

        try:
            zf_ctx = zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r")
        except zipfile.BadZipFile as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid ZIP archive.",
            ) from exc

        with zf_ctx as zf:
            total_uncompressed = 0
            raw_entries: dict[str, zipfile.ZipInfo] = {}
            for info in zf.infolist():
                if info.is_dir():
                    continue
                arc = info.filename.replace("\\", "/").lstrip("./")
                parts = [p for p in arc.split("/") if p]
                if not parts or arc.startswith("/") or ".." in parts:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Unsafe path in ZIP archive: {info.filename}",
                    )
                if parts[0] == "__MACOSX" or any(p.startswith(".") for p in parts):
                    continue
                total_uncompressed += info.file_size
                if total_uncompressed > max_uncompressed:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="ZIP contents exceed 100 MB limit.",
                    )
                raw_entries[arc] = info

            entries_by_name = raw_entries
            if raw_entries:
                top_dirs = {k.split("/", 1)[0] for k in raw_entries if "/" in k}
                has_root_files = any("/" not in k for k in raw_entries)
                if not has_root_files and len(top_dirs) == 1:
                    wrapper = next(iter(top_dirs)) + "/"
                    entries_by_name = {
                        k.removeprefix(wrapper): v for k, v in raw_entries.items()
                    }

            if "profile.yaml" in entries_by_name:
                try:
                    manifest = yaml.safe_load(
                        zf.read(entries_by_name["profile.yaml"]).decode("utf-8")
                    )
                except Exception as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Failed to parse profile.yaml: {exc}",
                    ) from exc
            elif "voice.json" in entries_by_name:
                try:
                    manifest = json.loads(
                        zf.read(entries_by_name["voice.json"]).decode("utf-8")
                    )
                except Exception as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Failed to parse voice.json: {exc}",
                    ) from exc
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="ZIP archive must contain 'profile.yaml' (or 'voice.json').",
                )

            if not isinstance(manifest, dict):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Profile metadata must be a mapping/object.",
                )

            raw_mode = manifest.get("mode")
            if raw_mode not in ("clone", "custom_voice", "voice_design"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported voice mode: {raw_mode!r}",
                )

            requested_name = (
                new_name.strip()
                if new_name and new_name.strip()
                else str(manifest.get("name") or "").strip()
            )
            try:
                target_name = validate_voice_name(requested_name)
            except VoiceConfigurationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=str(exc),
                ) from exc

            orig_target_name = target_name
            if reg.voice_exists(target_name):
                if on_conflict == "error":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Voice '{target_name}' already exists.",
                    )
                base = target_name[:40]
                candidate = f"{base}_import"
                idx = 2
                while reg.voice_exists(candidate):
                    suffix = f"_import_{idx}"
                    candidate = f"{target_name[: 48 - len(suffix)]}{suffix}"
                    idx += 1
                target_name = candidate

            ref_rel_saved: str | None = None
            ref_entry_name = manifest.get("ref_audio") or manifest.get("ref_audio_file")
            if not ref_entry_name and "ref.wav" in entries_by_name:
                ref_entry_name = "ref.wav"
            if isinstance(ref_entry_name, str) and ref_entry_name.strip():
                ref_key = ref_entry_name.strip().lstrip("./")
                if ref_key not in entries_by_name and "/" in ref_key:
                    ref_key = Path(ref_key).name
                if ref_key in entries_by_name:
                    ref_raw = zf.read(entries_by_name[ref_key])
                    if Path(ref_key).suffix.lower() == ".wav":
                        wav_bytes = ref_raw
                    else:
                        try:
                            wav_bytes, _dur = await mgr.run_in_worker(
                                convert_to_reference_wav, ref_raw, ref_key
                            )
                        except AudioProcessingError as exc:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail=str(exc),
                            ) from exc
                    ref_rel_saved = reg.save_reference_audio(target_name, wav_bytes)

            avatar_rel_saved: str | None = None
            avatar_entry_name = manifest.get("avatar") or manifest.get("avatar_file")
            if not avatar_entry_name:
                avatar_entry_name = next(
                    (k for k in entries_by_name if k.startswith("avatar.")), None
                )
            if isinstance(avatar_entry_name, str) and avatar_entry_name.strip():
                av_key = avatar_entry_name.strip().lstrip("./")
                if av_key not in entries_by_name and "/" in av_key:
                    av_key = Path(av_key).name
                if av_key in entries_by_name:
                    try:
                        avatar_rel_saved = reg.save_avatar_image(
                            target_name, zf.read(entries_by_name[av_key])
                        )
                    except VoiceConfigurationError as exc:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=str(exc),
                        ) from exc

        speaker_val = manifest.get("speaker")
        instruct_val = manifest.get("instruct")
        if raw_mode == "custom_voice" and not (isinstance(speaker_val, str) and speaker_val.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CustomVoice profile requires a non-empty 'speaker'.",
            )
        if raw_mode == "voice_design" and not (isinstance(instruct_val, str) and instruct_val.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="VoiceDesign profile requires a non-empty 'instruct'.",
            )

        raw_gender = manifest.get("gender")
        gender_val = raw_gender if raw_gender in ("male", "female", "neutral") else None
        raw_tags = manifest.get("tags")
        tags_val = _clean_tags([str(t) for t in raw_tags]) if isinstance(raw_tags, list) else []

        profile = VoiceProfile(
            name=target_name,
            display_name=str(manifest.get("display_name") or "").strip(),
            mode=raw_mode,
            gender=gender_val,
            language=str(manifest.get("language") or "Korean").strip() or "Korean",
            speaker=speaker_val.strip() if isinstance(speaker_val, str) and speaker_val.strip() else None,
            instruct=instruct_val.strip() if isinstance(instruct_val, str) and instruct_val.strip() else None,
            ref_audio=ref_rel_saved,
            ref_text=(
                str(manifest.get("ref_text")).strip()
                if manifest.get("ref_text") and str(manifest.get("ref_text")).strip()
                else None
            ),
            avatar=avatar_rel_saved,
            model=(
                str(manifest.get("model")).strip()
                if manifest.get("model") and str(manifest.get("model")).strip()
                else None
            ),
            description=str(manifest.get("description") or "").strip(),
            tags=tags_val,
            favorite=bool(manifest.get("favorite", False)),
            published=False,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        saved = reg.upsert_profile(profile)
        if target_name != orig_target_name:
            response.headers["X-Original-Voice-Name"] = orig_target_name
        return _to_voice_detail(saved, root_path=_request_root_path(request))

    @application.delete(
        "/admin/voices/{name}",
        include_in_schema=False,
    )
    async def admin_delete_voice(name: str) -> dict[str, object]:
        _ensure_not_published(name)
        try:
            reg.delete_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"deleted": True, "name": name}

    @application.post(
        "/admin/voices/{name}/duplicate",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_duplicate_voice(
        name: str,
        request: Request,
        payload: VoiceDuplicateRequest | None = None,
    ) -> VoiceDetail:
        try:
            src_profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

        requested_new_name = (
            payload.new_name.strip()
            if payload and payload.new_name and payload.new_name.strip()
            else None
        )
        if requested_new_name is not None:
            try:
                if reg.voice_exists(requested_new_name):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Voice '{requested_new_name}' already exists.",
                    )
            except VoiceConfigurationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                ) from exc

        trimmed_wav_bytes: bytes | None = None
        resolved_ref_text: str | None = None
        update_ref_text = False
        instruct_override: str | None = None
        update_instruct = False

        if payload is not None:
            has_start = payload.start_sec is not None
            has_end = payload.end_sec is not None
            if has_start != has_end:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Both start_sec and end_sec are required when trimming.",
                )

            if has_start and has_end:
                if src_profile.mode != "clone":
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Audio trimming is only supported for 'clone' voices.",
                    )
                if not src_profile.ref_audio:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Source voice '{name}' has no reference audio.",
                    )
                src_path = reg.resolve_ref_audio_path(src_profile.ref_audio, src_profile.name)
                if not src_path.is_file():
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Source reference audio file not found.",
                    )
                try:
                    trimmed_wav_bytes, _dur = await mgr.run_in_worker(
                        trim_audio_to_reference_wav,
                        src_path.read_bytes(),
                        "ref.wav",
                        payload.start_sec,
                        payload.end_sec,
                    )
                except AudioProcessingError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                    ) from exc

                if payload.ref_text is not None and payload.ref_text.strip():
                    resolved_ref_text = payload.ref_text.strip()
                    update_ref_text = True
                elif payload.auto_transcribe:
                    resolved_ref_text = await eng.transcribe_wav_bytes(
                        trimmed_wav_bytes, language=src_profile.language
                    )
                    update_ref_text = True
                elif payload.ref_text is not None:
                    resolved_ref_text = None
                    update_ref_text = True
            elif payload.ref_text is not None:
                resolved_ref_text = payload.ref_text
                update_ref_text = True

            if payload.instruct is not None and src_profile.mode == "custom_voice":
                instruct_override = payload.instruct
                update_instruct = True

        try:
            duplicated = reg.duplicate_profile(
                name,
                new_name=requested_new_name,
                ref_audio_bytes=trimmed_wav_bytes,
                ref_text_override=resolved_ref_text,
                update_ref_text=update_ref_text,
                instruct_override=instruct_override,
                update_instruct=update_instruct,
            )
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return _to_voice_detail(duplicated, root_path=_request_root_path(request))

    @application.post(
        "/admin/voices/{name}/ref-audio",
        response_model=RefAudioUploadResponse,
        include_in_schema=False,
    )
    async def admin_upload_ref_audio(
        name: str,
        file: UploadFile = File(...),
        auto_transcribe: bool = Form(False),
        language: str | None = Form(None),
        start_sec: float | None = Form(None),
        end_sec: float | None = Form(None),
    ) -> RefAudioUploadResponse:
        _ensure_not_published(name)
        raw_bytes = await file.read()
        try:
            if start_sec is not None and end_sec is not None:
                wav_bytes, dur = await mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    raw_bytes,
                    file.filename or "upload.webm",
                    start_sec,
                    end_sec,
                )
            else:
                wav_bytes, dur = await mgr.run_in_worker(
                    convert_to_reference_wav, raw_bytes, file.filename or "upload.webm"
                )
            rel_path = reg.save_reference_audio(name, wav_bytes)
        except AudioProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        # If profile already exists, update its ref_audio pointer
        try:
            existing = reg.get_profile(name)
            reg.upsert_profile(existing.model_copy(update={"ref_audio": rel_path}))
        except VoiceNotFoundError:
            pass

        transcript: str | None = None
        if auto_transcribe:
            transcript = await eng.transcribe_wav_bytes(wav_bytes, language=language)

        return RefAudioUploadResponse(
            voice=name,
            ref_audio=rel_path,
            duration_sec=dur,
            transcript=transcript,
        )

    @application.get(
        "/admin/voices/{name}/ref-audio",
        include_in_schema=False,
    )
    async def admin_get_ref_audio(name: str) -> FileResponse:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if not profile.ref_audio:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No reference audio configured.")
        ref_path = reg.resolve_ref_audio_path(profile.ref_audio, profile.name)
        if not ref_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reference audio file not found.")
        return FileResponse(ref_path, media_type="audio/wav")

    @application.get(
        "/voices/{name}/sample",
        tags=["TTS API"],
        summary="Stream reference sample WAV audio for a voice",
    )
    async def get_voice_sample(name: str) -> FileResponse:
        try:
            profile = reg.resolve(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if not profile.ref_audio:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No sample audio configured.")
        ref_path = reg.resolve_ref_audio_path(profile.ref_audio, profile.name)
        if not ref_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sample audio file not found.")
        return FileResponse(ref_path, media_type="audio/wav")

    @application.post(
        "/admin/voices/{name}/avatar",
        response_model=AvatarUploadResponse,
        include_in_schema=False,
    )
    async def admin_upload_avatar(
        name: str,
        request: Request,
        file: UploadFile = File(...),
    ) -> AvatarUploadResponse:
        _ensure_not_published(name)
        raw_bytes = await file.read()
        try:
            rel_path = reg.save_avatar_image(name, raw_bytes)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        resolved_name = name.strip()
        try:
            existing = reg.get_profile(name)
            saved = reg.upsert_profile(existing.model_copy(update={"avatar": rel_path}))
            resolved_name = saved.name
        except VoiceNotFoundError:
            pass

        avatar_path = reg.resolve_avatar_path(rel_path, resolved_name)
        root_path = _request_root_path(request)
        return AvatarUploadResponse(
            voice=resolved_name,
            avatar=rel_path,
            avatar_url=f"{root_path}/voices/{resolved_name}/avatar?v={int(avatar_path.stat().st_mtime)}",
        )

    @application.delete(
        "/admin/voices/{name}/avatar",
        include_in_schema=False,
    )
    async def admin_delete_avatar(name: str) -> dict[str, object]:
        _ensure_not_published(name)
        try:
            reg.delete_avatar_image(name)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"deleted": True, "voice": name}

    @application.get(
        "/voices/{name}/avatar",
        tags=["TTS API"],
        summary="Fetch avatar image for a voice",
    )
    async def get_voice_avatar(name: str) -> FileResponse:
        try:
            profile = reg.get_profile(name)
        except VoiceNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if not profile.avatar:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No avatar configured.")
        avatar_path = reg.resolve_avatar_path(profile.avatar, profile.name)
        if not avatar_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar image file not found.")
        media_type = AVATAR_MEDIA_TYPES.get(avatar_path.suffix.lower(), "application/octet-stream")
        return FileResponse(avatar_path, media_type=media_type, headers={"Cache-Control": "no-cache"})

    @application.post(
        "/admin/voices/{name}/clip",
        response_model=VoiceDetail,
        include_in_schema=False,
    )
    async def admin_clip_voice(
        name: str,
        request: Request,
        file: UploadFile | None = File(None),
        source_voice: str | None = Form(None),
        source_history_id: str | None = Form(None),
        start_sec: float = Form(...),
        end_sec: float = Form(...),
        mode: VoiceMode = Form("clone"),
        display_name: str = Form(""),
        gender: VoiceGender | None = Form(None),
        language: str = Form("Korean"),
        ref_text: str | None = Form(None),
        instruct: str | None = Form(None),
        description: str = Form(""),
        tags: str = Form(""),
        auto_transcribe: bool = Form(False),
    ) -> VoiceDetail:
        if mode != "clone":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Clipped sample can only be saved as 'clone' mode.",
            )
        try:
            cleaned_name = validate_voice_name(name)
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        try:
            reg.get_profile(cleaned_name)
        except VoiceNotFoundError:
            pass
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Voice '{cleaned_name}' already exists. Choose a new profile ID.",
            )

        if file is not None:
            raw_bytes = await file.read()
            src_name = file.filename or "upload.wav"
        elif source_voice:
            try:
                src_profile = reg.get_profile(source_voice)
            except VoiceNotFoundError as exc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
            if not src_profile.ref_audio:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Source voice '{source_voice}' has no reference audio.",
                )
            src_path = reg.resolve_ref_audio_path(src_profile.ref_audio, src_profile.name)
            if not src_path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Source reference audio file not found.",
                )
            raw_bytes = src_path.read_bytes()
            src_name = "ref.wav"
        elif source_history_id:
            hist_path = hist_store.get_audio_path(source_history_id)
            if hist_path is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"History audio '{source_history_id}' not found.",
                )
            raw_bytes = hist_path.read_bytes()
            src_name = hist_path.name
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either 'file', 'source_voice', or 'source_history_id' is required.",
            )

        try:
            wav_bytes, _dur = await mgr.run_in_worker(
                trim_audio_to_reference_wav, raw_bytes, src_name, start_sec, end_sec
            )
            rel_path = reg.save_reference_audio(cleaned_name, wav_bytes)
        except AudioProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except VoiceConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        final_ref_text = ref_text.strip() if ref_text and ref_text.strip() else None
        if auto_transcribe and not final_ref_text:
            final_ref_text = await eng.transcribe_wav_bytes(wav_bytes, language=language)

        profile = VoiceProfile(
            name=cleaned_name,
            display_name=display_name.strip(),
            mode=mode,
            gender=gender,
            language=language,
            ref_audio=rel_path,
            ref_text=final_ref_text,
            instruct=instruct.strip() if instruct and instruct.strip() else None,
            description=description.strip(),
            tags=_clean_tags(tags.split(",")) if tags else [],
        )
        saved = reg.upsert_profile(profile)
        return _to_voice_detail(saved, root_path=_request_root_path(request))

    @application.post(
        "/admin/transcribe",
        response_model=TranscribeResponse,
        include_in_schema=False,
    )
    async def admin_transcribe(
        file: UploadFile = File(...),
        language: str | None = Form(None),
        start_sec: float | None = Form(None),
        end_sec: float | None = Form(None),
    ) -> TranscribeResponse:
        raw_bytes = await file.read()
        try:
            if start_sec is not None and end_sec is not None:
                wav_bytes, dur = await mgr.run_in_worker(
                    trim_audio_to_reference_wav,
                    raw_bytes,
                    file.filename or "upload.wav",
                    start_sec,
                    end_sec,
                )
                text = await eng.transcribe_wav_bytes(wav_bytes, language=language)
            else:
                text, dur = await eng.transcribe_audio(
                    raw_bytes, filename=file.filename or "upload.wav", language=language
                )
        except AudioProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return TranscribeResponse(text=text, duration_sec=dur, language=language)

    @application.get(
        "/admin/presets",
        response_model=PresetsFile,
        include_in_schema=False,
    )
    async def admin_get_presets() -> PresetsFile:
        return presets.get_all()

    @application.post(
        "/admin/presets/scripts",
        response_model=ScriptPreset,
        include_in_schema=False,
    )
    async def admin_upsert_script_preset(req: ScriptPreset) -> ScriptPreset:
        cleaned = ScriptPreset(
            id=validate_voice_name(req.id),
            label=req.label.strip(),
            language=req.language.strip() or "English",
            text=req.text.strip(),
        )
        return presets.upsert_script(cleaned)

    @application.delete(
        "/admin/presets/scripts/{preset_id}",
        include_in_schema=False,
    )
    async def admin_delete_script_preset(preset_id: str) -> dict[str, object]:
        deleted = presets.delete_script(preset_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Script preset '{preset_id}' not found.",
            )
        return {"status": "deleted", "id": preset_id}

    @application.post(
        "/admin/presets/voice-designs",
        response_model=DesignPreset,
        include_in_schema=False,
    )
    async def admin_upsert_design_preset(req: DesignPreset) -> DesignPreset:
        cleaned = DesignPreset(
            id=validate_voice_name(req.id),
            label=req.label.strip(),
            language=req.language.strip() or "English",
            gender=req.gender,
            instruct=req.instruct.strip(),
        )
        return presets.upsert_design(cleaned)

    @application.delete(
        "/admin/presets/voice-designs/{preset_id}",
        include_in_schema=False,
    )
    async def admin_delete_design_preset(preset_id: str) -> dict[str, object]:
        deleted = presets.delete_design(preset_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Design preset '{preset_id}' not found.",
            )
        return {"status": "deleted", "id": preset_id}

    @application.get(
        "/admin/history",
        response_model=HistoryListResponse,
        include_in_schema=False,
    )
    async def admin_list_history(request: Request) -> HistoryListResponse:
        root_path = _request_root_path(request)
        items = hist_store.list_items()
        if root_path:
            items = [
                item.model_copy(update={"audio_url": f"{root_path}{item.audio_url}"})
                for item in items
            ]
        return HistoryListResponse(items=items, max_items=cfg.history_max_items)

    @application.get("/history/{item_id}/audio", include_in_schema=False)
    async def get_history_audio(item_id: str) -> FileResponse:
        item = hist_store.get_item(item_id)
        audio_path = hist_store.get_audio_path(item_id)
        if item is None or audio_path is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History audio not found.")
        return FileResponse(
            audio_path,
            media_type=MEDIA_TYPES[item.response_format],
            headers={"Cache-Control": "no-cache"},
        )

    @application.get(
        "/admin/history/{item_id}/timings",
        include_in_schema=False,
    )
    async def admin_get_history_timings(item_id: str) -> dict:
        timings = hist_store.get_timings(item_id)
        if timings is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History timings not found.")
        return timings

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
    async def admin_clear_history() -> dict[str, object]:
        count = hist_store.clear_all()
        return {"deleted": count}

    def _build_runtime_settings_response() -> RuntimeSettingsResponse:
        env = detect_runtime_environment()
        effective = (
            env["detected_backend"]
            if cfg.tts_backend == "auto"
            else cfg.tts_backend.lower()
        )
        preset_key = "torch" if effective in ("cuda", "torch") else "mlx"
        return RuntimeSettingsResponse(
            tts_backend=cfg.tts_backend,
            tts_custom_voice_model=cfg.tts_custom_voice_model,
            tts_base_model=cfg.tts_base_model,
            tts_voice_design_model=cfg.tts_voice_design_model,
            whisper_model=cfg.whisper_model,
            idle_timeout_seconds=cfg.idle_timeout_seconds,
            history_max_items=cfg.history_max_items,
            default_language=cfg.default_language,
            model_cache_dir=cfg.model_cache_dir,
            environment=env,
            model_presets=MODEL_PRESETS[preset_key],
            storage=StorageInfo(
                **build_storage_info(cfg, recent_data_roots=storage_state.recent_roots())
            ),
        )

    @application.get(
        "/admin/settings",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_get_settings() -> RuntimeSettingsResponse:
        return _build_runtime_settings_response()

    @application.put(
        "/admin/settings",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_update_settings(
        req: RuntimeSettingsUpdateRequest,
    ) -> RuntimeSettingsResponse:
        updates = req.model_dump(exclude_none=True)
        changed_models = rt_store.update(cfg, updates)
        mgr.set_idle_timeout(cfg.idle_timeout_seconds)
        mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())
        hist_store.set_max_items(cfg.history_max_items)
        if changed_models:
            await mgr.unload_all(reason="settings_updated")
        return _build_runtime_settings_response()

    @application.post(
        "/admin/storage/switch",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_switch_storage(
        req: StorageSwitchRequest,
    ) -> RuntimeSettingsResponse:
        if mgr.status().busy:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot switch data folder while synthesis or model operations are in progress.",
            )

        raw_target = (req.data_root or "").strip()
        old_root = cfg.effective_data_root()
        default_data_root = (cfg.project_root / "data").resolve()

        if raw_target:
            target_path = Path(raw_target).expanduser().resolve()
            if target_path.exists() and not target_path.is_dir():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Specified path is not a directory.",
                )
            if target_path == default_data_root:
                new_data_root = None
                new_root = default_data_root
            else:
                new_data_root = target_path
                new_root = target_path
        else:
            new_data_root = None
            new_root = default_data_root

        if req.copy_existing and new_root != old_root:
            if new_root.is_relative_to(old_root) or old_root.is_relative_to(new_root):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot copy into a parent or child directory of the current data folder.",
                )
            if any((new_root / "voices").glob("*/profile.yaml")) or (new_root / "voices" / "profiles.yaml").exists():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Target folder already contains voice profiles. Uncheck 'Copy current data' to open it as-is.",
                )

        new_root.mkdir(parents=True, exist_ok=True)
        if req.copy_existing and new_root != old_root:
            old_voices = old_root / "voices"
            if old_voices.is_dir():
                shutil.copytree(old_voices, new_root / "voices", dirs_exist_ok=True)
            old_history = old_root / "history"
            if old_history.is_dir():
                shutil.copytree(old_history, new_root / "history", dirs_exist_ok=True)

        prev_models = (
            cfg.tts_custom_voice_model,
            cfg.tts_base_model,
            cfg.tts_voice_design_model,
            cfg.whisper_model,
            cfg.resolve_model_cache_dir(),
        )

        cfg.data_root = new_data_root
        _bootstrap_data_root(cfg)

        for field, val in base_runtime_defaults.items():
            setattr(cfg, field, val)
        rt_store.rebind(cfg.runtime_settings_path, new_root)
        rt_store.apply_to(cfg)
        mgr.set_idle_timeout(cfg.idle_timeout_seconds)
        mgr.set_model_cache_dir(cfg.resolve_model_cache_dir())

        reg.rebind(cfg.voices_config_path, new_root)
        presets.rebind(cfg.presets_config_path, new_root)
        hist_store.rebind(cfg.history_dir, new_root, max_items=cfg.history_max_items)

        new_models = (
            cfg.tts_custom_voice_model,
            cfg.tts_base_model,
            cfg.tts_voice_design_model,
            cfg.whisper_model,
            cfg.resolve_model_cache_dir(),
        )
        if new_models != prev_models:
            await mgr.unload_all(reason="data_root_switched")

        storage_state.record_switch(
            new_data_root=new_data_root,
            previous_root=old_root,
            new_resolved_root=new_root,
            overridden_env=initial_env_data_root,
        )
        mgr.log_event(f"Switched data folder and reloaded: {new_root}", stage="idle")
        return _build_runtime_settings_response()

    return application


app = create_app()
