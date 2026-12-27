"""Tests for optional ffmpeg post-processing integration (settings, API, Whisper timing)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


class _FakeGenResult:
    def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
        self.audio = audio
        self.sample_rate = sample_rate


class _FakePaddedTTSModel:
    sample_rate = 24000

    def generate_custom_voice(self, **_kwargs):
        sr = 24000
        silence = np.zeros(int(sr * 0.6), dtype=np.float32)
        t = np.linspace(0.0, 0.5, int(sr * 0.5), endpoint=False)
        quiet_tone = (0.03 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
        yield _FakeGenResult(np.concatenate([silence, quiet_tone, silence]), sample_rate=sr)


def _build_postprocess_client(
    tmp_path: Path,
    *,
    transcriber=None,
    settings_override: Settings | None = None,
) -> TestClient:
    cfg = settings_override or Settings(
        _env_file=None,
        data_root=tmp_path,
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee-test",
            mode="custom_voice",
            gender="female",
            language="Korean",
            speaker="Sohee",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _FakePaddedTTSModel(),
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(cfg, mgr, reg, transcriber=transcriber)
    app = create_app(settings=cfg, manager=mgr, registry=reg, engine=eng)
    return TestClient(app)


def test_postprocess_settings_persistence(tmp_path: Path) -> None:
    cfg = Settings(data_root=tmp_path, project_root=tmp_path, idle_timeout_seconds=0.0)
    mgr1 = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=cfg, manager=mgr1)) as client:
        upd = client.put(
            "/admin/settings",
            json={
                "trim_silence": True,
                "normalize_loudness": True,
                "target_lufs": -14.0,
            },
        )
        assert upd.status_code == 200
        body = upd.json()
        assert body["trim_silence"] is True
        assert body["normalize_loudness"] is True
        assert body["target_lufs"] == -14.0

    mgr2 = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=cfg, manager=mgr2)) as client:
        persisted = client.get("/admin/settings").json()
        assert persisted["trim_silence"] is True
        assert persisted["normalize_loudness"] is True
        assert persisted["target_lufs"] == -14.0


def test_speech_postprocess_per_request_and_global(tmp_path: Path) -> None:
    with _build_postprocess_client(tmp_path) as client:
        # 1. Default off -> full 1.7s padded audio
        r_raw = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-test",
                "input": "테스트",
                "response_format": "wav",
            },
        )
        assert r_raw.status_code == 200
        assert float(r_raw.headers["X-Audio-Duration"]) == 1.7

        # 2. Per-request trim_silence + normalize_loudness -> trimmed (~0.73s)
        r_pp = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-test",
                "input": "테스트",
                "response_format": "wav",
                "trim_silence": True,
                "normalize_loudness": True,
                "target_lufs": -16.0,
            },
        )
        assert r_pp.status_code == 200
        dur_pp = float(r_pp.headers["X-Audio-Duration"])
        assert 0.65 <= dur_pp <= 0.85

        # 3. Enable globally in settings, then override off per-request
        assert (
            client.put(
                "/admin/settings",
                json={"trim_silence": True, "normalize_loudness": True},
            ).status_code
            == 200
        )
        r_global = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-test",
                "input": "테스트",
                "response_format": "wav",
            },
        )
        assert 0.65 <= float(r_global.headers["X-Audio-Duration"]) <= 0.85

        r_override_off = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-test",
                "input": "테스트",
                "response_format": "wav",
                "trim_silence": False,
            },
        )
        assert float(r_override_off.headers["X-Audio-Duration"]) == 1.7


def test_speech_with_timings_aligns_on_postprocessed_audio(tmp_path: Path) -> None:
    observed_durations: list[float] = []

    def _fake_transcribe(wav_path: str, **_kwargs):
        data, sr = sf.read(wav_path, dtype="float32")
        dur = len(data) / float(sr)
        observed_durations.append(dur)
        return {
            "text": "테스트",
            "segments": [
                {"words": [{"word": "테스트", "start": 0.02, "end": round(dur - 0.02, 3)}]}
            ],
        }

    with _build_postprocess_client(tmp_path, transcriber=_fake_transcribe) as client:
        resp = client.post(
            "/v1/audio/speech-with-timings",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-test",
                "input": "테스트",
                "response_format": "wav",
                "trim_silence": True,
                "normalize_loudness": True,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert 0.65 <= body["duration_sec"] <= 0.85
        assert len(observed_durations) == 1
        assert abs(observed_durations[0] - body["duration_sec"]) < 0.02
        assert body["words"][0]["end"] < body["duration_sec"]


def test_profile_target_lufs_cascade_export_import_and_db_migration(tmp_path: Path) -> None:
    import io
    import sqlite3

    # 1. Legacy voices table missing target_lufs auto-migrates
    db_path = tmp_path / "tts_designer.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE voices ("
        "id TEXT PRIMARY KEY, name TEXT NOT NULL, display_name TEXT NOT NULL DEFAULT '', "
        "mode TEXT NOT NULL, gender TEXT, language TEXT NOT NULL DEFAULT 'Korean', "
        "speaker TEXT, instruct TEXT, ref_audio TEXT, ref_text TEXT, avatar TEXT, model TEXT, "
        "sampling_preset TEXT, description TEXT NOT NULL DEFAULT '', "
        "tags_json TEXT NOT NULL DEFAULT '[]', tags_text TEXT NOT NULL DEFAULT '', "
        "search_text TEXT NOT NULL DEFAULT '', favorite INTEGER NOT NULL DEFAULT 0, "
        "published INTEGER NOT NULL DEFAULT 0, created_at TEXT, sort_order INTEGER NOT NULL DEFAULT 0)"
    )
    conn.commit()
    conn.close()

    with _build_postprocess_client(tmp_path) as client:
        up = client.post(
            "/admin/voices",
            json={
                "name": "sohee-loud",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
                "target_lufs": -14.0,
            },
        )
        assert up.status_code == 200
        assert up.json()["target_lufs"] == -14.0

        # Export & Import ZIP preserves target_lufs
        exp = client.get("/admin/voices/sohee-loud/export")
        assert exp.status_code == 200
        imp = client.post(
            "/admin/voices/import",
            files={"file": ("sohee-loud.zip", exp.content, "application/zip")},
            data={"new_name": "sohee-loud-copy"},
        )
        assert imp.status_code == 200
        assert imp.json()["target_lufs"] == -14.0

        # Global normalize_loudness=False preserves profile target_lufs without applying loudnorm
        assert (
            client.put("/admin/settings", json={"normalize_loudness": False}).status_code == 200
        )
        r_global_off = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-loud",
                "input": "전역 꺼짐",
                "response_format": "wav",
            },
        )
        assert r_global_off.status_code == 200
        arr_global_off, _ = sf.read(io.BytesIO(r_global_off.content), dtype="float32")
        rms_global_off = float(np.sqrt(np.mean(arr_global_off**2)))

        # Enable global normalize_loudness -> stored profile target_lufs=-14.0 now applies
        assert (
            client.put("/admin/settings", json={"normalize_loudness": True}).status_code == 200
        )
        r_prof = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-loud",
                "input": "프로필 음량",
                "response_format": "wav",
            },
        )
        assert r_prof.status_code == 200
        arr_prof, _ = sf.read(io.BytesIO(r_prof.content), dtype="float32")
        rms_prof = float(np.sqrt(np.mean(arr_prof**2)))
        assert rms_prof > rms_global_off * 3.0

        # Request target_lufs=-23.0 overrides profile -14.0 -> quieter output
        r_req = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-loud",
                "input": "요청 음량",
                "target_lufs": -23.0,
                "response_format": "wav",
            },
        )
        assert r_req.status_code == 200
        arr_req, _ = sf.read(io.BytesIO(r_req.content), dtype="float32")
        rms_req = float(np.sqrt(np.mean(arr_req**2)))
        assert rms_prof > rms_req * 1.8

        # Explicit normalize_loudness=False turns it off even if profile has target_lufs
        r_off = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-loud",
                "input": "끄기",
                "normalize_loudness": False,
                "response_format": "wav",
            },
        )
        assert r_off.status_code == 200
        arr_off, _ = sf.read(io.BytesIO(r_off.content), dtype="float32")
        rms_off = float(np.sqrt(np.mean(arr_off**2)))
        assert rms_prof > rms_off * 3.0


def test_whisper_align_filters_trailing_hallucinations_and_sets_safe_options(
    tmp_path: Path,
) -> None:
    observed_kwargs: list[dict] = []

    def _fake_transcribe(_wav_path: str, **kwargs):
        observed_kwargs.append(dict(kwargs))
        return {
            "text": "정상 발화 감사합니다 감사합니다",
            "segments": [
                {
                    "compression_ratio": 1.1,
                    "no_speech_prob": 0.05,
                    "avg_logprob": -0.2,
                    "words": [
                        {"word": "정상", "start": 0.65, "end": 0.85, "probability": 0.95},
                        {"word": "발화", "start": 0.86, "end": 1.05, "probability": 0.92},
                        {"word": "무음환각", "start": 1.35, "end": 1.65, "probability": 0.4},
                        {"word": "범위초과", "start": 2.1, "end": 2.3, "probability": 0.9},
                    ],
                },
                {
                    "compression_ratio": 3.2,
                    "no_speech_prob": 0.1,
                    "avg_logprob": -0.4,
                    "words": [
                        {"word": "반복환각", "start": 0.9, "end": 1.0, "probability": 0.8},
                    ],
                },
                {
                    "compression_ratio": 1.0,
                    "no_speech_prob": 0.92,
                    "avg_logprob": -1.3,
                    "words": [
                        {"word": "무음세그먼트", "start": 0.95, "end": 1.05, "probability": 0.7},
                    ],
                },
            ],
        }

    with _build_postprocess_client(tmp_path, transcriber=_fake_transcribe) as client:
        resp = client.post(
            "/v1/audio/speech-with-timings",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-test",
                "input": "정상 발화",
                "response_format": "wav",
                "trim_silence": False,
                "normalize_loudness": False,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(observed_kwargs) == 1
        assert observed_kwargs[0]["condition_on_previous_text"] is False
        assert observed_kwargs[0]["hallucination_silence_threshold"] == 1.5
        assert [w["word"] for w in body["words"]] == ["정상", "발화"]
        assert all(0.0 <= w["start"] <= w["end"] <= body["duration_sec"] for w in body["words"])
