"""Tests for async speech job endpoints (/admin/jobs/speech) used by Web Studio."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


class _FakeJobResult:
    def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
        self.audio = audio
        self.sample_rate = sample_rate


class _FakeJobModel:
    sample_rate = 24000

    def extract_speaker_embedding(self, audio: np.ndarray, sr: int = 24000) -> np.ndarray:
        assert sr == 24000
        return np.array([1.0, 0.0, 0.0], dtype=np.float32)

    def generate_custom_voice(self, **_kwargs):
        t = np.linspace(0.0, 0.15, int(24000 * 0.15), endpoint=False)
        yield _FakeJobResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    def generate(self, **_kwargs):
        yield _FakeJobResult(np.full(int(24000 * 0.15), 0.2, dtype=np.float32))


def _poll_job(client: TestClient, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r = client.get(f"/admin/jobs/{job_id}")
        assert r.status_code == 200
        data = r.json()
        if data["status"] in ("done", "error"):
            return data
        time.sleep(0.02)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


def test_async_speech_jobs_and_error_handling(tmp_path: Path) -> None:
    ref_wav = tmp_path / "ref.wav"
    sf.write(ref_wav, np.full(24000, 0.2, dtype=np.float32), 24000, subtype="PCM_16")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="my-clone",
            mode="clone",
            gender="female",
            language="Korean",
            ref_audio="ref.wav",
            ref_text="안녕하세요",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _FakeJobModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(
        settings,
        mgr,
        reg,
        transcriber=lambda _path, **_kw: {
            "text": "비동기 잡 테스트",
            "segments": [{"words": [{"word": "비동기", "start": 0.0, "end": 0.15}]}],
        },
    )

    with TestClient(create_app(settings=settings, manager=mgr, registry=reg, engine=eng)) as client:
        # 1. Async speech without timings (save_history=True)
        r1 = client.post(
            "/admin/jobs/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": "안녕하세요. 테스트입니다.",
                "response_format": "wav",
                "save_history": True,
                "with_timings": False,
            },
        )
        assert r1.status_code == 202
        job1 = _poll_job(client, r1.json()["job_id"])
        assert job1["status"] == "done"
        assert job1["result"]["history_id"] is not None
        assert job1["result"]["words"] is None
        audio1 = client.get(f"/admin/jobs/{job1['job_id']}/audio")
        assert audio1.status_code == 200
        assert audio1.content[:4] == b"RIFF"

        # 2. Async speech with timings + multi-chunk clone (save_history=False)
        long_text = (
            "첫 번째 문단입니다. 이 문단은 충분히 길어서 여러 청크로 나뉘어야 합니다.\n\n"
            "두 번째 문단입니다. 장문 합성에서도 끊김 없이 자연스럽게 이어져야 합니다."
        )
        r2 = client.post(
            "/admin/jobs/speech",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": long_text,
                "chunk_max_words": 8,
                "response_format": "wav",
                "save_history": False,
                "with_timings": True,
            },
        )
        assert r2.status_code == 202
        job2 = _poll_job(client, r2.json()["job_id"])
        assert job2["status"] == "done"
        assert job2["result"]["history_id"] is None
        assert job2["result"]["chunk_count"] >= 2
        assert job2["result"]["speaker_similarity"] == 1.0
        assert len(job2["result"]["words"]) == 1
        audio2 = client.get(f"/admin/jobs/{job2['job_id']}/audio")
        assert audio2.status_code == 200
        assert audio2.content[:4] == b"RIFF"

        # 3. Missing voice transitions job to error with 404 status
        r3 = client.post(
            "/admin/jobs/speech",
            json={
                "model": "qwen3-tts",
                "voice": "does-not-exist",
                "input": "hello",
                "response_format": "wav",
            },
        )
        assert r3.status_code == 202
        job3 = _poll_job(client, r3.json()["job_id"])
        assert job3["status"] == "error"
        assert job3["error_status"] == 404

        # 4. Unknown job ID returns 404
        assert client.get("/admin/jobs/unknown-job-id").status_code == 404
        assert client.get("/admin/jobs/unknown-job-id/audio").status_code == 404


@pytest.mark.asyncio
async def test_job_queue_listing_and_cancel_queued_and_running(tmp_path: Path) -> None:
    first_chunk_started = threading.Event()
    release_chunk = threading.Event()
    call_count = 0

    class _SlowModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                first_chunk_started.set()
                release_chunk.wait(timeout=3.0)
            t = np.linspace(0.0, 0.1, 2400, endpoint=False)
            yield _FakeJobResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _SlowModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(settings, mgr, reg)
    app = create_app(settings=settings, manager=mgr, registry=reg, engine=eng)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            # Start Job A (multi-chunk) from studio
            ra = await client.post(
                "/admin/jobs/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": (
                        "첫 번째 문장입니다. 이 문장은 다섯 단어 이상으로 길게 작성된 첫 번째 청크입니다.\n\n"
                        "두 번째 문장입니다. 이 문장도 다섯 단어 이상으로 길게 작성된 두 번째 청크입니다."
                    ),
                    "chunk_max_words": 5,
                    "chunk_batch_size": 1,
                    "response_format": "wav",
                    "save_history": True,
                },
            )
            assert ra.status_code == 202
            job_a = ra.json()["job_id"]

            for _ in range(100):
                if first_chunk_started.is_set():
                    break
                await asyncio.sleep(0.01)
            assert first_chunk_started.is_set()

            # Queue Job B from /v1/jobs/speech
            rb = await client.post(
                "/v1/jobs/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": "대기 중 취소될 작업입니다.",
                    "response_format": "wav",
                    "save_history": True,
                },
            )
            assert rb.status_code == 202
            job_b = rb.json()["job_id"]

            listed = (await client.get("/v1/jobs")).json()
            assert listed["running_count"] == 1
            assert listed["queued_count"] == 1
            assert [j["job_id"] for j in listed["active"]] == [job_a, job_b]
            assert listed["active"][0]["source"] == "studio"
            assert listed["active"][1]["source"] == "api"
            assert listed["active"][1]["queue_position"] == 1

            # Cancel queued Job B -> immediately cancelled
            cb = await client.post(f"/v1/jobs/{job_b}/cancel")
            assert cb.status_code == 200
            assert cb.json()["status"] == "cancelled"

            # Queue Job C behind Job A
            rc = await client.post(
                "/admin/jobs/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": "정상 완료될 작업",
                    "response_format": "wav",
                    "save_history": True,
                },
            )
            assert rc.status_code == 202
            job_c = rc.json()["job_id"]

            # Cancel running Job A -> transitions to cancelling, then cancelled after chunk 1
            ca = await client.post(f"/admin/jobs/{job_a}/cancel")
            assert ca.status_code == 200
            assert ca.json()["status"] == "cancelling"

            release_chunk.set()

            for _ in range(150):
                ja = (await client.get(f"/admin/jobs/{job_a}")).json()
                jc = (await client.get(f"/admin/jobs/{job_c}")).json()
                if ja["status"] == "cancelled" and jc["status"] == "done":
                    break
                await asyncio.sleep(0.02)

            assert ja["status"] == "cancelled"
            assert jc["status"] == "done"

            hist = (await client.get("/admin/history")).json()["items"]
            assert len(hist) == 3
            done_items = [h for h in hist if h["status"] == "done"]
            cancelled_items = [h for h in hist if h["status"] == "cancelled"]
            assert len(done_items) == 1
            assert done_items[0]["id"] == jc["result"]["history_id"]
            assert len(cancelled_items) == 2
            assert all(h["audio_url"] is None and h["error"] == "Cancelled by user." for h in cancelled_items)


@pytest.mark.asyncio
async def test_cancel_sync_api_speech_returns_499(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    class _SlowModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            started.set()
            release.wait(timeout=3.0)
            t = np.linspace(0.0, 0.1, 2400, endpoint=False)
            yield _FakeJobResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _SlowModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(settings, mgr, reg)
    app = create_app(settings=settings, manager=mgr, registry=reg, engine=eng)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            speech_task = asyncio.create_task(
                client.post(
                    "/v1/audio/speech",
                    json={
                        "model": "qwen3-tts",
                        "voice": "sohee",
                        "input": "동기 요청 취소 테스트",
                        "response_format": "wav",
                        "save_history": True,
                    },
                )
            )
            for _ in range(100):
                if started.is_set():
                    break
                await asyncio.sleep(0.01)
            assert started.is_set()

            jobs = (await client.get("/v1/jobs")).json()
            assert jobs["running_count"] == 1
            sync_job_id = jobs["active"][0]["job_id"]
            assert jobs["active"][0]["source"] == "api"

            cancel_resp = await client.post(f"/v1/jobs/{sync_job_id}/cancel")
            assert cancel_resp.status_code == 200
            assert cancel_resp.json()["status"] == "cancelling"

            release.set()
            speech_resp = await speech_task
            assert speech_resp.status_code == 499
            hist_items = (await client.get("/admin/history")).json()["items"]
            assert len(hist_items) == 1
            assert hist_items[0]["source"] == "api"
            assert hist_items[0]["status"] == "cancelled"
            assert hist_items[0]["audio_url"] is None
            assert hist_items[0]["error"] == "Cancelled by user."


@pytest.mark.asyncio
async def test_multichunk_job_intermediate_chunk_previews_and_cleanup(tmp_path: Path) -> None:
    chunk1_done = threading.Event()
    release_chunk2 = threading.Event()
    call_count = 0

    class _ChunkPreviewModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                chunk1_done.set()
                release_chunk2.wait(timeout=3.0)
            t = np.linspace(0.0, 0.12, int(24000 * 0.12), endpoint=False)
            yield _FakeJobResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _ChunkPreviewModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(settings, mgr, reg)
    app = create_app(settings=settings, manager=mgr, registry=reg, engine=eng)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            r = await client.post(
                "/admin/jobs/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": (
                        "첫 번째 문장입니다. 이 문장은 다섯 단어 이상으로 길게 작성된 첫 번째 청크입니다.\n\n"
                        "두 번째 문장입니다. 이 문장도 다섯 단어 이상으로 길게 작성된 두 번째 청크입니다."
                    ),
                    "chunk_max_words": 5,
                    "chunk_batch_size": 1,
                    "response_format": "wav",
                    "save_history": False,
                },
            )
            assert r.status_code == 202
            job_id = r.json()["job_id"]

            for _ in range(100):
                if chunk1_done.is_set():
                    break
                await asyncio.sleep(0.01)
            assert chunk1_done.is_set()

            admin_status = (await client.get(f"/admin/jobs/{job_id}")).json()
            assert admin_status["status"] == "running"
            chunks = admin_status["chunks"]
            assert isinstance(chunks, list) and len(chunks) >= 2
            assert [c["index"] for c in chunks] == list(range(len(chunks)))

            done_chunks = [c for c in chunks if c["status"] == "done"]
            pending_chunks = [c for c in chunks if c["status"] != "done"]
            assert len(done_chunks) == 1
            assert len(pending_chunks) == len(chunks) - 1
            done_idx = done_chunks[0]["index"]
            not_done_idx = pending_chunks[0]["index"]

            assert done_chunks[0]["duration_sec"] > 0
            assert done_chunks[0]["audio_url"] == f"/admin/jobs/{job_id}/chunks/{done_idx}"
            assert pending_chunks[0]["audio_url"] is None

            wav_resp = await client.get(f"/admin/jobs/{job_id}/chunks/{done_idx}")
            assert wav_resp.status_code == 200
            assert wav_resp.headers["content-type"].startswith("audio/wav")
            assert wav_resp.content[:4] == b"RIFF"

            missing_resp = await client.get(f"/admin/jobs/{job_id}/chunks/{not_done_idx}")
            assert missing_resp.status_code == 404

            v1_status = (await client.get(f"/v1/jobs/{job_id}")).json()
            assert isinstance(v1_status["chunks"], list) and len(v1_status["chunks"]) == len(chunks)
            assert all(c["audio_url"] is None for c in v1_status["chunks"])

            release_chunk2.set()
            for _ in range(100):
                fin = (await client.get(f"/admin/jobs/{job_id}")).json()
                if fin["status"] == "done":
                    break
                await asyncio.sleep(0.02)
            assert fin["status"] == "done"
            assert fin["chunks"] is None
            assert (await client.get(f"/admin/jobs/{job_id}/chunks/{done_idx}")).status_code == 404


def test_speech_job_store_prunes_audio_bytes_under_ram_cap(tmp_path: Path) -> None:
    from tts_designer.history import HistoryStore
    from tts_designer.jobs import SpeechJobStore

    cfg = Settings(_env_file=None, data_root=tmp_path, storage_state_path=tmp_path / "storage.yaml")
    reg = VoiceRegistry(tmp_path)
    hist = HistoryStore(tmp_path / "history", tmp_path)
    mgr = ModelManager(idle_timeout_seconds=0.0, model_loader=lambda _m: None, cache_clearer=lambda: None)
    eng = TTSEngine(cfg, mgr, reg)
    store = SpeechJobStore(
        cfg=cfg,
        mgr=mgr,
        reg=reg,
        eng=eng,
        hist_store=hist,
        max_finished_jobs=10,
        max_finished_audio_bytes=1024,
    )
    j1 = store.register_temp_audio(
        voice="vivian",
        language="English",
        audio_format="wav",
        sample_rate=24000,
        duration_sec=1.0,
        text="first",
        audio_bytes=b"a" * 600,
    )
    j2 = store.register_temp_audio(
        voice="vivian",
        language="English",
        audio_format="wav",
        sample_rate=24000,
        duration_sec=1.0,
        text="second",
        audio_bytes=b"b" * 600,
    )
    j3 = store.register_temp_audio(
        voice="vivian",
        language="English",
        audio_format="wav",
        sample_rate=24000,
        duration_sec=1.0,
        text="third",
        audio_bytes=b"c" * 600,
    )
    assert store.get(j1).audio_bytes is None
    assert store.get(j1).result is not None
    assert store.get(j2).audio_bytes is None
    assert store.get(j3).audio_bytes == b"c" * 600


@pytest.mark.asyncio
async def test_failed_async_and_sync_jobs_recorded_in_history(tmp_path: Path) -> None:
    class _FailingModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            raise RuntimeError("TTS model omitted a sequence in batch output.")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _FailingModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(settings, mgr, reg)
    app = create_app(settings=settings, manager=mgr, registry=reg, engine=eng)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            # 1. Async studio job failure with save_history=True -> recorded with status="error"
            r_async = await client.post(
                "/admin/jobs/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": "실패 기록 테스트 문장입니다.",
                    "response_format": "mp3",
                    "save_history": True,
                },
            )
            assert r_async.status_code == 202
            job_id = r_async.json()["job_id"]

            for _ in range(100):
                job = (await client.get(f"/admin/jobs/{job_id}")).json()
                if job["status"] == "error":
                    break
                await asyncio.sleep(0.01)
            assert job["status"] == "error"

            # 2. Async studio job failure with save_history=False -> NOT recorded
            r_skip = await client.post(
                "/admin/jobs/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": "저장 안 함 테스트",
                    "response_format": "mp3",
                    "save_history": False,
                },
            )
            skip_id = r_skip.json()["job_id"]
            for _ in range(100):
                j_skip = (await client.get(f"/admin/jobs/{skip_id}")).json()
                if j_skip["status"] == "error":
                    break
                await asyncio.sleep(0.01)

            # 3. Sync API failure with save_history=True -> recorded with source="api", status="error"
            r_sync = await client.post(
                "/v1/audio/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "sohee",
                    "input": "API 실패 기록 테스트",
                    "response_format": "wav",
                    "save_history": True,
                },
            )
            assert r_sync.status_code == 500

            err_hist = (await client.get("/admin/history?status=error")).json()
            assert err_hist["total"] == 2
            items = err_hist["items"]
            assert items[0]["source"] == "api"
            assert items[0]["status"] == "error"
            assert items[0]["audio_url"] is None
            assert "omitted a sequence" in (items[0]["error"] or "")
            assert items[1]["source"] == "studio"
            assert items[1]["status"] == "error"
            assert items[1]["audio_url"] is None
            assert (await client.get(f"/v1/history/{items[0]['id']}/audio")).status_code == 404


@pytest.mark.asyncio
async def test_list_jobs_supports_ids_filter_and_limit(tmp_path: Path) -> None:
    class _FastModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            t = np.linspace(0.0, 0.08, 1920, endpoint=False)
            yield _FakeJobResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="vivian",
            mode="custom_voice",
            gender="female",
            speaker="Vivian",
            language="English",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _FastModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(settings, mgr, reg)
    app = create_app(settings=settings, manager=mgr, registry=reg, engine=eng)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            created_ids: list[str] = []
            for idx in range(15):
                resp = await client.post(
                    "/v1/jobs/speech",
                    json={
                        "model": "qwen3-tts",
                        "voice": "vivian",
                        "input": f"Job {idx}",
                        "response_format": "wav",
                        "save_history": False,
                    },
                )
                assert resp.status_code == 202
                created_ids.append(resp.json()["job_id"])

            for _ in range(150):
                all_done = (
                    await client.get("/v1/jobs?include_recent=true&limit=200")
                ).json()
                if len(all_done["recent"]) == 15 and all_done["active"] == []:
                    break
                await asyncio.sleep(0.02)

            r_lim5 = (await client.get("/v1/jobs?include_recent=true&limit=5")).json()
            assert len(r_lim5["recent"]) == 5
            assert [j["job_id"] for j in r_lim5["recent"]] == list(reversed(created_ids[-5:]))

            r_lim200 = (await client.get("/v1/jobs?include_recent=true&limit=200")).json()
            assert len(r_lim200["recent"]) == 15

            pick = [created_ids[2], created_ids[11]]
            r_csv = (await client.get(f"/v1/jobs?ids={pick[0]},{pick[1]}")).json()
            assert [j["job_id"] for j in r_csv["recent"]] == [pick[1], pick[0]]

            r_rep = (await client.get(f"/v1/jobs?ids={pick[0]}&ids={pick[1]}")).json()
            assert [j["job_id"] for j in r_rep["recent"]] == [pick[1], pick[0]]
