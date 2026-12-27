"""End-to-end tests for the server-embedded Streamable HTTP MCP (/mcp) and public /v1/jobs/* endpoints."""

from __future__ import annotations

import asyncio
import io
import json
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry

_MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _make_wav_bytes(duration_sec: float = 0.6, sample_rate: int = 24000) -> bytes:
    t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
    samples = (0.25 * np.sin(2.0 * np.pi * 330.0 * t) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


@dataclass
class _FakeGenResult:
    audio: np.ndarray
    sample_rate: int = 24000


class _FakeTTSModel:
    sample_rate = 24000

    def __init__(self, model_id: str) -> None:
        self.model_id = model_id
        self.calls: list[dict[str, Any]] = []

    def generate_custom_voice(self, **kwargs):
        self.calls.append({"mode": "custom_voice", **kwargs})
        t = np.linspace(0.0, 0.8, int(24000 * 0.8), endpoint=False)
        yield _FakeGenResult(audio=(0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    def generate_voice_design(self, **kwargs):
        self.calls.append({"mode": "voice_design", **kwargs})
        t = np.linspace(0.0, 0.8, int(24000 * 0.8), endpoint=False)
        yield _FakeGenResult(audio=(0.2 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32))

    def generate(self, **kwargs):
        self.calls.append({"mode": "clone", **kwargs})
        t = np.linspace(0.0, 0.2, int(24000 * 0.2), endpoint=False)
        yield _FakeGenResult(audio=(0.2 * np.sin(2.0 * np.pi * 330.0 * t)).astype(np.float32))


def _build_app(tmp_path: Path, *, mcp_enabled: bool = False):
    ref_wav = tmp_path / "my_ref.wav"
    ref_wav.write_bytes(_make_wav_bytes())

    settings = Settings(
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
        mcp_enabled=mcp_enabled,
    )
    registry = VoiceRegistry(tmp_path)
    registry.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
            description="Korean preset",
            published=True,
        )
    )
    registry.upsert_profile(
        VoiceProfile(
            name="vivian",
            mode="custom_voice",
            gender="female",
            speaker="Vivian",
            language="English",
            description="English preset",
        )
    )
    registry.upsert_profile(
        VoiceProfile(
            name="my-clone",
            mode="clone",
            gender="male",
            ref_audio="my_ref.wav",
            ref_text="테스트 문장",
            language="Korean",
            description="Clone voice",
        )
    )
    manager = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: _FakeTTSModel(mid),
        cache_clearer=lambda: None,
    )

    def fake_transcriber(_audio_path: str, **_kwargs):
        return {
            "text": "안녕 세상",
            "segments": [
                {
                    "words": [
                        {"word": "안녕", "start": 0.01, "end": 0.09},
                        {"word": "세상", "start": 0.10, "end": 0.19},
                    ]
                }
            ],
        }

    engine = TTSEngine(settings, manager, registry, transcriber=fake_transcriber)
    app = create_app(settings=settings, manager=manager, registry=registry, engine=engine)
    return app, registry


async def _mcp_rpc(
    client: httpx.AsyncClient,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    path: str = "/mcp",
    headers: dict[str, str] | None = None,
    req_id: int = 1,
) -> httpx.Response:
    merged_headers = {**_MCP_HEADERS, **(headers or {})}
    return await client.post(
        path,
        json={
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {},
        },
        headers=merged_headers,
    )


async def _mcp_call(
    client: httpx.AsyncClient,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    path: str = "/mcp",
    headers: dict[str, str] | None = None,
    expect_error: bool = False,
) -> dict[str, Any]:
    resp = await _mcp_rpc(
        client,
        "tools/call",
        {"name": tool_name, "arguments": arguments},
        path=path,
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    rpc = resp.json()
    result = rpc["result"]
    if expect_error:
        assert result.get("isError") is True
        return {"error": result["content"][0]["text"]}
    assert not result.get("isError"), result
    if result.get("structuredContent") is not None:
        return result["structuredContent"]
    return json.loads(result["content"][0]["text"])


@pytest.mark.asyncio
async def test_mcp_toggle_initialize_and_tools_list(tmp_path: Path) -> None:
    app, registry = _build_app(tmp_path, mcp_enabled=False)
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                # Disabled by default -> 404
                disabled = await _mcp_rpc(client, "tools/list")
                assert disabled.status_code == 404

                # Enable live via Settings API (no restart needed)
                upd = await client.put("/admin/settings", json={"mcp_enabled": True})
                assert upd.status_code == 200
                assert upd.json()["mcp_enabled"] is True

                init_resp = await _mcp_rpc(
                    client,
                    "initialize",
                    {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "1.0"},
                    },
                )
                assert init_resp.status_code == 200
                assert "capabilities" in init_resp.json()["result"]

                # Both /mcp and /mcp/ work without 307 redirect
                for mcp_path in ("/mcp", "/mcp/"):
                    tools_resp = await _mcp_rpc(client, "tools/list", path=mcp_path)
                    assert tools_resp.status_code == 200
                    tools = tools_resp.json()["result"]["tools"]
                    names = {t["name"] for t in tools}
                    assert names == {
                        "list_voices",
                        "get_voice",
                        "get_presets",
                        "design_voice",
                        "update_voice",
                        "deprecate_voice",
                        "duplicate_voice",
                        "clip_voice",
                        "list_history",
                        "synthesize_speech",
                        "start_speech_job",
                        "get_speech_job",
                        "list_speech_jobs",
                        "cancel_speech_job",
                        "server_status",
                        "unload_models",
                    }
                    synth_tool = next(t for t in tools if t["name"] == "synthesize_speech")
                    synth_props = synth_tool["inputSchema"]["properties"]
                    assert "1.15" in synth_props["sampling_preset"]["description"]
                    assert "1000/2000" in synth_props["pause_preset"]["description"]
                    assert "-16" in synth_props["target_lufs"]["description"]

                # Disable live -> 404 again
                upd_off = await client.put("/admin/settings", json={"mcp_enabled": False})
                assert upd_off.status_code == 200
                assert upd_off.json()["mcp_enabled"] is False
                disabled_again = await _mcp_rpc(client, "tools/list")
                assert disabled_again.status_code == 404
    finally:
        registry.close()


@pytest.mark.asyncio
async def test_mcp_voices_synthesize_and_download_urls(tmp_path: Path) -> None:
    app, registry = _build_app(tmp_path, mcp_enabled=True)
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                all_res = await _mcp_call(client, "list_voices", {})
                assert all_res["total"] == 3
                assert {v["name"] for v in all_res["voices"]} == {
                    "sohee",
                    "vivian",
                    "my-clone",
                }

                ko_clone = await _mcp_call(
                    client, "list_voices", {"language": "Korean", "mode": "clone"}
                )
                assert ko_clone["total"] == 1
                assert ko_clone["voices"][0]["name"] == "my-clone"
                assert (
                    ko_clone["voices"][0]["sample_audio_url"]
                    == "http://testserver/voices/my-clone/sample"
                )

                detail = await _mcp_call(client, "get_voice", {"name": "my-clone"})
                assert detail["ref_text"] == "테스트 문장"

                missing = await _mcp_call(
                    client, "get_voice", {"name": "no-such-voice"}, expect_error=True
                )
                assert "no-such-voice" in missing["error"]

                # Sync synthesis without timings -> audio_url works
                s1 = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {"text": "안녕하세요 테스트입니다.", "voice": "sohee"},
                )
                assert s1["audio_url"] == f"http://testserver/history/{s1['history_id']}/audio"
                assert s1["timings_url"] is None
                assert "audio_base64" not in s1
                dl1 = await client.get(f"/history/{s1['history_id']}/audio")
                assert dl1.status_code == 200
                assert len(dl1.content) == s1["bytes_size"]

                # Sync synthesis with timings & include_words=False
                s2 = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {
                        "text": "안녕 세상",
                        "voice": "sohee",
                        "with_timings": True,
                        "include_words": False,
                    },
                )
                assert s2["word_count"] == 2
                assert "words" not in s2
                assert (
                    s2["timings_url"]
                    == f"http://testserver/admin/history/{s2['history_id']}/timings"
                )
                t_resp = await client.get(f"/admin/history/{s2['history_id']}/timings")
                assert t_resp.status_code == 200
                assert len(t_resp.json()["words"]) == 2

                # Verify source="mcp" recorded in history with generation_time_sec and request_params
                hist_mcp = (await client.get("/admin/history?source=mcp")).json()
                assert hist_mcp["counts"]["mcp"] == 2
                assert isinstance(s1["generation_time_sec"], float)
                assert isinstance(s2["generation_time_sec"], float)
                assert isinstance(hist_mcp["items"][0]["generation_time_sec"], float)
                assert hist_mcp["items"][0]["chunk_count"] >= 1
                assert isinstance(hist_mcp["items"][0]["request_params"], dict)

                # Disable record_external_history -> MCP falls back to temp /v1/jobs/* URLs without adding DB rows
                assert (
                    await client.put(
                        "/admin/settings", json={"record_external_history": False}
                    )
                ).status_code == 200
                s3 = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {"text": "안녕 세상", "voice": "sohee", "with_timings": True},
                )
                assert s3["history_id"] is None
                assert s3["audio_url"].startswith("http://testserver/v1/jobs/")
                assert s3["timings_url"].startswith("http://testserver/v1/jobs/")
                assert (
                    await client.get(s3["audio_url"].replace("http://testserver", ""))
                ).status_code == 200
                assert (
                    await client.get(s3["timings_url"].replace("http://testserver", ""))
                ).status_code == 200
                assert (await client.get("/admin/history?source=mcp")).json()["counts"]["mcp"] == 2
    finally:
        registry.close()


@pytest.mark.asyncio
async def test_mcp_async_jobs_and_public_v1_jobs_api(tmp_path: Path) -> None:
    app, registry = _build_app(tmp_path, mcp_enabled=True)
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                # 1. MCP start_speech_job + get_speech_job
                started = await _mcp_call(
                    client,
                    "start_speech_job",
                    {"text": "안녕 세상", "voice": "sohee", "with_timings": True},
                )
                job_id = started["job_id"]

                job_data = None
                for _ in range(40):
                    job_data = await _mcp_call(
                        client,
                        "get_speech_job",
                        {"job_id": job_id, "include_words": True},
                    )
                    if job_data["status"] == "done":
                        break
                    await asyncio.sleep(0.05)

                assert job_data is not None and job_data["status"] == "done"
                res = job_data["result"]
                assert res["audio_url"] == f"http://testserver/v1/jobs/{job_id}/audio"
                assert res["timings_url"] == f"http://testserver/v1/jobs/{job_id}/timings"
                assert res["word_count"] == 2
                assert len(res["words"]) == 2

                audio_dl = await client.get(f"/v1/jobs/{job_id}/audio")
                assert audio_dl.status_code == 200 and len(audio_dl.content) > 0
                timings_dl = await client.get(f"/v1/jobs/{job_id}/timings")
                assert timings_dl.status_code == 200 and len(timings_dl.json()["words"]) == 2

                # 2. Public HTTP API POST /v1/jobs/speech
                http_start = await client.post(
                    "/v1/jobs/speech",
                    json={"input": "Hello world", "voice": "vivian", "with_timings": False},
                )
                assert http_start.status_code == 202
                http_job_id = http_start.json()["job_id"]

                http_poll = None
                for _ in range(40):
                    r = await client.get(f"/v1/jobs/{http_job_id}")
                    assert r.status_code == 200
                    http_poll = r.json()
                    if http_poll["status"] == "done":
                        break
                    await asyncio.sleep(0.05)

                assert http_poll is not None and http_poll["status"] == "done"
                assert http_poll["result"]["audio_url"] == f"/v1/jobs/{http_job_id}/audio"
                assert (await client.get(f"/v1/jobs/{http_job_id}/audio")).status_code == 200
    finally:
        registry.close()


@pytest.mark.asyncio
async def test_mcp_design_voice_status_unload_and_proxy_prefix(tmp_path: Path) -> None:
    app, registry = _build_app(tmp_path, mcp_enabled=True)
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                created = await _mcp_call(
                    client,
                    "design_voice",
                    {
                        "name": "docu_narrator",
                        "instructions": "차분하고 신뢰감 있는 40대 남성 다큐멘터리 내레이터",
                        "sample_text": "오늘 밤, 오래된 거리의 이야기를 들려드립니다.",
                        "language": "Korean",
                        "gender": "male",
                        "tags": ["narration"],
                    },
                )
                assert created["name"] == "docu_narrator"
                assert created["mode"] == "clone"
                assert created["ready"] is True
                assert (
                    created["sample_audio_url"]
                    == "http://testserver/voices/docu_narrator/sample"
                )
                assert (await client.get("/voices/docu_narrator/sample")).status_code == 200

                # New voice can immediately synthesize speech
                synth = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {"text": "첫 번째 에피소드입니다.", "voice": "docu_narrator"},
                )
                assert synth["voice"] == "docu_narrator"

                # Duplicate rejected when overwrite=False; published rejected even with overwrite=True
                dup_err = await _mcp_call(
                    client,
                    "design_voice",
                    {
                        "name": "docu_narrator",
                        "instructions": "다른 지시문",
                        "sample_text": "테스트",
                    },
                    expect_error=True,
                )
                assert "already exists" in dup_err["error"]

                pub_err = await _mcp_call(
                    client,
                    "design_voice",
                    {
                        "name": "sohee",
                        "instructions": "덮어쓰기 불가",
                        "sample_text": "테스트",
                        "overwrite": True,
                    },
                    expect_error=True,
                )
                assert "published" in pub_err["error"]

                # Status & Presets & Unload & Jobs
                st = await _mcp_call(client, "server_status", {})
                assert st["status"] == "ok"
                presets_res = await _mcp_call(client, "get_presets", {})
                assert len(presets_res["sampling_presets"]) == 5
                assert len(presets_res["pause_presets"]) == 11
                assert len(presets_res["loudness_presets"]) == 4
                jobs_res = await _mcp_call(client, "list_speech_jobs", {})
                assert jobs_res["running_count"] == 0
                assert jobs_res["queued_count"] == 0
                missing_cancel = await _mcp_call(
                    client,
                    "cancel_speech_job",
                    {"job_id": "no-such-job"},
                    expect_error=True,
                )
                assert "not found" in missing_cancel["error"]
                ul = await _mcp_call(
                    client, "unload_models", {"mode": "if_idle", "grace_seconds": 3.0}
                )
                assert ul["status"] in ("already_unloaded", "scheduled")

                # Reverse-proxy subpath + HTTPS forwarded headers
                proxied = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {"text": "Proxy test", "voice": "vivian"},
                    path="/tts/mcp",
                    headers={
                        "Host": "voice.example.com",
                        "X-Forwarded-Proto": "https",
                        "X-Forwarded-Prefix": "/tts",
                    },
                )
                assert proxied["audio_url"].startswith("https://voice.example.com/tts/history/")
    finally:
        registry.close()


@pytest.mark.asyncio
async def test_mcp_audition_clone_lifecycle_and_history(tmp_path: Path) -> None:
    app, registry = _build_app(tmp_path, mcp_enabled=True)
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                # 1. Audition via synthesize_speech(voice="voice-design", save_history=False)
                aud = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {
                        "text": "유튜브 오디션 테스트 문장입니다.",
                        "voice": "voice-design",
                        "instructions": "Young adult Korean male, resonant baritone",
                        "gender": "male",
                        "language": "Korean",
                        "response_format": "wav",
                        "save_history": False,
                    },
                )
                assert aud["job_id"]
                assert aud["history_id"] is None

                # 2. Save exact audition audio as clone profile via design_voice(source_job_id=...)
                saved = await _mcp_call(
                    client,
                    "design_voice",
                    {
                        "name": "mcp_audition_clone",
                        "source_job_id": aud["job_id"],
                        "display_name": "MCP Audition Clone",
                        "tags": ["youtube", "upbeat"],
                        "sampling_preset": "balanced",
                        "pause_preset": "2xs",
                        "target_lufs": -14.0,
                    },
                )
                assert saved["name"] == "mcp_audition_clone"
                assert saved["mode"] == "clone"
                assert saved["gender"] == "male"
                assert saved["deprecated"] is False

                # 3. update_voice + deprecate_voice + list_voices(deprecated=...)
                upd = await _mcp_call(
                    client,
                    "update_voice",
                    {
                        "name": "mcp_audition_clone",
                        "favorite": True,
                        "tags": ["youtube", "verified"],
                    },
                )
                assert upd["favorite"] is True
                assert upd["tags"] == ["youtube", "verified"]

                dep = await _mcp_call(
                    client,
                    "deprecate_voice",
                    {"name": "mcp_audition_clone", "deprecated": True},
                )
                assert dep["deprecated"] is True

                active_list = await _mcp_call(client, "list_voices", {})
                assert "mcp_audition_clone" not in {v["name"] for v in active_list["voices"]}
                dep_list = await _mcp_call(
                    client, "list_voices", {"deprecated": "true"}
                )
                assert [v["name"] for v in dep_list["voices"]] == ["mcp_audition_clone"]

                await _mcp_call(
                    client,
                    "deprecate_voice",
                    {"name": "mcp_audition_clone", "deprecated": False},
                )

                # 4. duplicate_voice & clip_voice
                dup = await _mcp_call(
                    client,
                    "duplicate_voice",
                    {
                        "source_name": "mcp_audition_clone",
                        "new_name": "mcp_audition_shorts",
                        "pause_preset": "3xs",
                    },
                )
                assert dup["name"] == "mcp_audition_shorts"
                assert dup["pause_preset"] == "3xs"

                clipped = await _mcp_call(
                    client,
                    "clip_voice",
                    {
                        "source_name": "mcp_audition_shorts",
                        "start_sec": 0.0,
                        "end_sec": 0.55,
                        "new_name": "mcp_audition_clipped",
                    },
                )
                assert clipped["name"] == "mcp_audition_clipped"

                # 5. Synthesize to history -> list_history -> design_voice(source_history_id=...)
                syn = await _mcp_call(
                    client,
                    "synthesize_speech",
                    {
                        "text": "히스토리에서 클론 생성 테스트",
                        "voice": "sohee",
                        "response_format": "wav",
                        "save_history": True,
                    },
                )
                assert syn["history_id"]

                hist = await _mcp_call(client, "list_history", {"limit": 10})
                assert hist["total"] >= 1
                assert any(item["id"] == syn["history_id"] for item in hist["items"])

                from_hist = await _mcp_call(
                    client,
                    "design_voice",
                    {
                        "name": "mcp_from_history",
                        "source_history_id": syn["history_id"],
                    },
                )
                assert from_hist["name"] == "mcp_from_history"
    finally:
        registry.close()
