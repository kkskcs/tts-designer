"""Tests for async speech job endpoints (/admin/jobs/speech) used by Web Studio."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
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
