"""Tests for ModelManager single-slot eviction, locking, and idle unload."""

from __future__ import annotations

import asyncio

import pytest

from tts_designer.manager import ModelManager


@pytest.mark.asyncio
async def test_single_slot_eviction_and_manual_unload() -> None:
    loaded: list[str] = []
    cache_clears = 0

    def fake_loader(model_id: str):
        loaded.append(model_id)
        return {"id": model_id}

    def fake_clear() -> None:
        nonlocal cache_clears
        cache_clears += 1

    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=fake_loader,
        cache_clearer=fake_clear,
    )

    try:
        async with mgr.inference_session():
            m1 = await mgr.run_in_worker(mgr.get_tts_model, "model-a")
            assert m1 == {"id": "model-a"}
            # Same model reuses cached instance
            m1_again = await mgr.run_in_worker(mgr.get_tts_model, "model-a")
            assert m1_again is m1
            assert loaded == ["model-a"]

            # Switching model evicts previous and clears cache
            m2 = await mgr.run_in_worker(mgr.get_tts_model, "model-b")
            assert m2 == {"id": "model-b"}
            assert mgr.status().loaded_tts_model == "model-b"
            assert cache_clears == 1

            mgr.mark_whisper_used()
            assert mgr.status().whisper_loaded is True

        prev_tts, prev_whisper = await mgr.unload_all("test")
        assert prev_tts == "model-b"
        assert prev_whisper is True
        assert mgr.status().loaded_tts_model is None
        assert mgr.status().whisper_loaded is False
        assert cache_clears == 2
    finally:
        await mgr.shutdown()


@pytest.mark.asyncio
async def test_automatic_idle_unload() -> None:
    mgr = ModelManager(
        idle_timeout_seconds=0.15,
        idle_check_interval_seconds=0.05,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    mgr.start_idle_reaper()

    try:
        async with mgr.inference_session():
            await mgr.run_in_worker(mgr.get_tts_model, "model-a")
            assert mgr.status().loaded_tts_model == "model-a"

        await asyncio.sleep(0.35)
        assert mgr.status().loaded_tts_model is None
    finally:
        await mgr.shutdown()


@pytest.mark.asyncio
async def test_deferred_unload_cancels_on_new_request_and_executes_when_idle() -> None:
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    try:
        async with mgr.inference_session():
            await mgr.run_in_worker(mgr.get_tts_model, "model-a")

        # Schedule deferred unload with grace period
        res = await mgr.request_unload(mode="if_idle", grace_seconds=0.12)
        assert res["status"] == "scheduled"
        assert res["scheduled"] is True
        assert mgr.status().unload_pending is True

        # New inference request before grace expires cancels the pending unload
        await asyncio.sleep(0.03)
        async with mgr.inference_session():
            assert mgr.status().unload_pending is False
            assert mgr.status().loaded_tts_model == "model-a"

        await asyncio.sleep(0.15)
        assert mgr.status().loaded_tts_model == "model-a"

        # Now schedule again and let it finish cleanly
        res2 = await mgr.request_unload(mode="if_idle", grace_seconds=0.06)
        assert res2["scheduled"] is True
        await asyncio.sleep(0.15)
        assert mgr.status().loaded_tts_model is None
        assert mgr.status().unload_pending is False
    finally:
        await mgr.shutdown()
