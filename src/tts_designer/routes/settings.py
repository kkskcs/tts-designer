"""Presets, runtime settings, and storage folder switching routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, status

from tts_designer.presets import DesignPreset, PresetsFile, ScriptPreset
from tts_designer.routes import AppContext
from tts_designer.schemas import (
    RuntimeSettingsResponse,
    RuntimeSettingsUpdateRequest,
    StorageSwitchRequest,
)
from tts_designer.voices import validate_voice_name


def register_settings_routes(application: FastAPI, ctx: AppContext) -> None:
    @application.get(
        "/admin/presets",
        response_model=PresetsFile,
        include_in_schema=False,
    )
    async def admin_get_presets() -> PresetsFile:
        return ctx.presets.get_all()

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
        return ctx.presets.upsert_script(cleaned)

    @application.delete(
        "/admin/presets/scripts/{preset_id}",
        include_in_schema=False,
    )
    async def admin_delete_script_preset(preset_id: str) -> dict[str, object]:
        deleted = ctx.presets.delete_script(preset_id)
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
        return ctx.presets.upsert_design(cleaned)

    @application.delete(
        "/admin/presets/voice-designs/{preset_id}",
        include_in_schema=False,
    )
    async def admin_delete_design_preset(preset_id: str) -> dict[str, object]:
        deleted = ctx.presets.delete_design(preset_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Design preset '{preset_id}' not found.",
            )
        return {"status": "deleted", "id": preset_id}

    @application.get(
        "/admin/settings",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_get_settings() -> RuntimeSettingsResponse:
        return await ctx.build_runtime_settings_response()

    @application.put(
        "/admin/settings",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_update_settings(
        req: RuntimeSettingsUpdateRequest,
    ) -> RuntimeSettingsResponse:
        updates = req.model_dump(exclude_none=True)
        if "chunk_max_batch_size" in req.model_fields_set and (
            req.chunk_max_batch_size is None or req.chunk_max_batch_size == 0
        ):
            updates["chunk_max_batch_size"] = None
        changed_models = ctx.rt_store.update(ctx.cfg, updates)
        ctx.mgr.set_idle_timeout(ctx.cfg.idle_timeout_seconds)
        ctx.mgr.set_model_cache_dir(ctx.cfg.resolve_model_cache_dir())
        ctx.hist_store.set_max_items(ctx.cfg.history_max_items)
        if changed_models:
            await ctx.mgr.unload_all(reason="settings_updated")
        return await ctx.build_runtime_settings_response()

    @application.post(
        "/admin/storage/switch",
        response_model=RuntimeSettingsResponse,
        include_in_schema=False,
    )
    async def admin_switch_storage(
        req: StorageSwitchRequest,
    ) -> RuntimeSettingsResponse:
        if ctx.mgr.status().busy:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot switch data folder while synthesis or model operations are in progress.",
            )

        raw_target = (req.data_root or "").strip()
        default_data_root = (ctx.cfg.project_root / "data").resolve()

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

        new_root.mkdir(parents=True, exist_ok=True)

        prev_models = (
            ctx.cfg.tts_custom_voice_model,
            ctx.cfg.tts_base_model,
            ctx.cfg.tts_voice_design_model,
            ctx.cfg.whisper_model,
            ctx.cfg.resolve_model_cache_dir(),
        )

        ctx.cfg.data_root = new_data_root
        ctx.db.rebind(ctx.cfg.resolve_data_path(ctx.cfg.database_path))

        for field, val in ctx.base_runtime_defaults.items():
            setattr(ctx.cfg, field, val)
        ctx.rt_store.rebind(new_root, db=ctx.db)
        ctx.rt_store.apply_to(ctx.cfg)
        ctx.mgr.set_idle_timeout(ctx.cfg.idle_timeout_seconds)
        ctx.mgr.set_model_cache_dir(ctx.cfg.resolve_model_cache_dir())

        ctx.reg.rebind(new_root, db=ctx.db)
        ctx.presets.rebind(new_root, db=ctx.db)
        ctx.hist_store.rebind(
            ctx.cfg.history_dir,
            new_root,
            max_items=ctx.cfg.history_max_items,
            db=ctx.db,
        )
        ctx.bootstrap_data_root_fn(ctx.cfg, ctx.reg, ctx.presets)

        new_models = (
            ctx.cfg.tts_custom_voice_model,
            ctx.cfg.tts_base_model,
            ctx.cfg.tts_voice_design_model,
            ctx.cfg.whisper_model,
            ctx.cfg.resolve_model_cache_dir(),
        )
        if new_models != prev_models:
            await ctx.mgr.unload_all(reason="data_root_switched")

        ctx.storage_state.record_switch(
            new_data_root=new_data_root,
            overridden_env=ctx.initial_env_data_root,
        )
        ctx.mgr.log_event(f"Switched data folder and reloaded: {new_root}", stage="idle")
        return await ctx.build_runtime_settings_response()
