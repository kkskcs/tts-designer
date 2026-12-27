"""Tests for clone stabilization, speaker similarity verification, retry, and settings."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from tts_designer.config import Settings
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


class _FakeGenResult:
    def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
        self.audio = audio
        self.sample_rate = sample_rate


class _FakeCloneModel:
    sample_rate = 24000

    def __init__(self) -> None:
        self.generate_calls: list[dict] = []
        self.embed_calls = 0
        self.scripted_takes: list[np.ndarray] = []

    def extract_speaker_embedding(self, audio: np.ndarray, sr: int = 24000) -> np.ndarray:
        assert sr == 24000
        self.embed_calls += 1
        arr = np.asarray(audio, dtype=np.float32).reshape(-1)
        mean_val = float(arr.mean()) if arr.size else 0.0
        # Reference audio is positive (+0.2 DC offset); drifted take is negative (-0.2 DC offset)
        if mean_val >= 0.0:
            return np.array([1.0, 0.0, 0.0], dtype=np.float32)
        return np.array([0.2, 0.98, 0.0], dtype=np.float32)

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        idx = len(self.generate_calls) - 1
        if idx < len(self.scripted_takes):
            audio = self.scripted_takes[idx]
        else:
            audio = np.full(12000, 0.2, dtype=np.float32)
        yield _FakeGenResult(audio, sample_rate=24000)


def _build_clone_test_app(tmp_path: Path, model: _FakeCloneModel) -> TestClient:
    ref_wav = tmp_path / "ref.wav"
    sf.write(ref_wav, np.full(24000, 0.2, dtype=np.float32), 24000, subtype="PCM_16")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
        record_external_history=False,
    )
    reg = VoiceRegistry(tmp_path)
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
        model_loader=lambda _mid: model,
        cache_clearer=lambda: None,
    )
    app = create_app(
        settings=settings,
        manager=mgr,
        registry=reg,
    )
    return TestClient(app)


def test_clone_normalization_sampling_and_similarity_headers(tmp_path: Path) -> None:
    model = _FakeCloneModel()
    with _build_clone_test_app(tmp_path, model) as client:
        # 1. Default settings use native model defaults (no tuning) and return similarity
        r1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": "안녕하세요~~~ 😊 5~10분!!",
                "response_format": "wav",
            },
        )
        assert r1.status_code == 200
        assert float(r1.headers["X-Speaker-Similarity"]) == 1.0
        assert "X-Clone-Attempts" not in r1.headers
        assert model.generate_calls[0]["text"] == "안녕하세요, 5에서 10분!"
        assert model.generate_calls[0]["temperature"] == 0.9
        assert model.generate_calls[0]["top_p"] == 1.0
        assert model.generate_calls[0]["repetition_penalty"] == 1.05

        # 2. Second call uses cached reference embedding and applies per-request overrides
        embeds_after_first = model.embed_calls
        r2 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": "안녕하세요~~~ 5~10분!!",
                "normalize_text": False,
                "temperature": 0.55,
                "response_format": "wav",
            },
        )
        assert r2.status_code == 200
        assert model.embed_calls == embeds_after_first + 1
        assert model.generate_calls[1]["text"] == "안녕하세요~~~ 5~10분!!"
        assert model.generate_calls[1]["temperature"] == 0.55


def test_clone_returns_low_similarity_without_auto_retry(tmp_path: Path) -> None:
    model = _FakeCloneModel()
    # Drifted take returns low similarity on a single pass (caller decides whether to re-request)
    model.scripted_takes = [
        np.full(12000, -0.2, dtype=np.float32),
    ]
    with _build_clone_test_app(tmp_path, model) as client:
        r_low = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": "유사도 측정 테스트",
                "response_format": "wav",
            },
        )
        assert r_low.status_code == 200
        assert float(r_low.headers["X-Speaker-Similarity"]) < 0.3
        assert "X-Clone-Attempts" not in r_low.headers
        assert len(model.generate_calls) == 1


def test_clone_stability_settings_persistence(tmp_path: Path) -> None:
    cfg = Settings(
        data_root=tmp_path,
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
    )
    mgr1 = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=cfg, manager=mgr1)) as client:
        upd = client.put(
            "/admin/settings",
            json={
                "normalize_text": False,
                "temperature": 0.6,
                "top_p": 0.85,
                "repetition_penalty": 1.25,
            },
        )
        assert upd.status_code == 200
        body = upd.json()
        assert body["normalize_text"] is False
        assert body["temperature"] == 0.6
        assert body["top_p"] == 0.85
        assert body["repetition_penalty"] == 1.25

    mgr2 = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=cfg, manager=mgr2)) as client:
        persisted = client.get("/admin/settings").json()
        assert persisted["normalize_text"] is False
        assert persisted["temperature"] == 0.6
        assert persisted["top_p"] == 0.85
        assert persisted["repetition_penalty"] == 1.25


def test_profile_sampling_preset_precedence_export_import_and_db_migration(tmp_path: Path) -> None:
    import sqlite3

    # 1. Existing DB missing sampling_preset column (and legacy tone_preset/clone_preset) migrates automatically
    db_path = tmp_path / "tts_designer.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE voices ("
        "id TEXT PRIMARY KEY, name TEXT NOT NULL, display_name TEXT NOT NULL DEFAULT '', "
        "mode TEXT NOT NULL, gender TEXT, language TEXT NOT NULL DEFAULT 'Korean', "
        "speaker TEXT, instruct TEXT, ref_audio TEXT, ref_text TEXT, avatar TEXT, model TEXT, "
        "description TEXT NOT NULL DEFAULT '', tags_json TEXT NOT NULL DEFAULT '[]', "
        "tags_text TEXT NOT NULL DEFAULT '', search_text TEXT NOT NULL DEFAULT '', "
        "favorite INTEGER NOT NULL DEFAULT 0, published INTEGER NOT NULL DEFAULT 0, "
        "created_at TEXT, sort_order INTEGER NOT NULL DEFAULT 0)"
    )
    conn.commit()
    conn.close()

    model = _FakeCloneModel()
    model.scripted_takes = [
        np.full(12000, -0.2, dtype=np.float32),
        np.full(12000, 0.2, dtype=np.float32),
    ]
    ref_wav = tmp_path / "ref.wav"
    sf.write(ref_wav, np.full(24000, 0.2, dtype=np.float32), 24000, subtype="PCM_16")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
        record_external_history=False,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="preset-clone",
            mode="clone",
            gender="female",
            language="Korean",
            ref_audio="ref.wav",
            ref_text="안녕하세요",
            sampling_preset="stable",
        )
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: model,
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=settings, manager=mgr, registry=reg)) as client:
        # Profile sampling_preset="stable" overrides global Settings (temp=0.7, top_p=0.9, rep=1.15)
        r1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "preset-clone",
                "input": "프리셋 테스트",
                "response_format": "wav",
            },
        )
        assert r1.status_code == 200
        assert model.generate_calls[0]["temperature"] == 0.7
        assert model.generate_calls[0]["top_p"] == 0.9
        assert model.generate_calls[0]["repetition_penalty"] == 1.15
        assert "X-Clone-Attempts" not in r1.headers

        # Request sampling_preset overrides profile sampling_preset ("expressive" > "stable")
        r_req_preset = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "preset-clone",
                "input": "요청 프리셋 오버라이드",
                "sampling_preset": "expressive",
                "response_format": "wav",
            },
        )
        assert r_req_preset.status_code == 200
        assert model.generate_calls[-1]["temperature"] == 1.15
        assert model.generate_calls[-1]["top_p"] == 1.0
        assert model.generate_calls[-1]["repetition_penalty"] == 1.05

        # Explicit API numeric parameter overrides both request sampling_preset and profile sampling_preset
        r2 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "preset-clone",
                "input": "API 오버라이드",
                "sampling_preset": "expressive",
                "temperature": 0.5,
                "response_format": "wav",
            },
        )
        assert r2.status_code == 200
        assert model.generate_calls[-1]["temperature"] == 0.5
        assert model.generate_calls[-1]["top_p"] == 1.0
        assert model.generate_calls[-1]["repetition_penalty"] == 1.05

        # Export & Import ZIP preserves sampling_preset
        exp = client.get("/admin/voices/preset-clone/export")
        assert exp.status_code == 200
        imp = client.post(
            "/admin/voices/import",
            files={"file": ("preset-clone.zip", exp.content, "application/zip")},
            data={"new_name": "preset-clone-reimported"},
        )
        assert imp.status_code == 200
        assert imp.json()["sampling_preset"] == "stable"

        # Expressive (1.15), Balanced (0.8), Strict (0.4), and Native (0.9) presets (normalize_text stays decoupled at default True)
        for preset_name, raw_text, exp_text, exp_temp, exp_top_p, exp_rep, save_hist in (
            ("expressive", "표현형 테스트~~~", "표현형 테스트", 1.15, 1.0, 1.05, False),
            ("balanced", "균형형 테스트~~~", "균형형 테스트", 0.8, 0.95, 1.1, False),
            ("strict", "기계적 테스트~~~", "기계적 테스트", 0.4, 0.8, 1.22, True),
            ("native", "원본 테스트~~~", "원본 테스트", 0.9, 1.0, 1.05, False),
        ):
            assert (
                client.put(
                    "/admin/voices/preset-clone",
                    json={
                        "name": "preset-clone",
                        "mode": "clone",
                        "gender": "female",
                        "language": "Korean",
                        "ref_audio": "ref.wav",
                        "ref_text": "안녕하세요",
                        "sampling_preset": preset_name,
                    },
                ).status_code
                == 200
            )
            rx = client.post(
                "/v1/audio/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "preset-clone",
                    "input": raw_text,
                    "response_format": "wav",
                    "save_history": save_hist,
                },
            )
            assert rx.status_code == 200
            assert "X-Clone-Attempts" not in rx.headers
            assert model.generate_calls[-1]["text"] == exp_text
            assert model.generate_calls[-1]["temperature"] == exp_temp
            assert model.generate_calls[-1]["top_p"] == exp_top_p
            assert model.generate_calls[-1]["repetition_penalty"] == exp_rep

        # History stores speaker_similarity
        hist_items = client.get("/admin/history").json()["items"]
        assert len(hist_items) == 1
        assert hist_items[0]["speaker_similarity"] == 1.0


def test_calibrated_similarity_and_history_column_migration(tmp_path: Path) -> None:
    import sqlite3

    # Legacy history table without speaker_similarity auto-migrates
    db_path = tmp_path / "tts_designer.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE history ("
        "id TEXT PRIMARY KEY, created_at TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0, "
        "voice TEXT NOT NULL, voice_label TEXT NOT NULL, is_voice_design INTEGER NOT NULL DEFAULT 0, "
        "voice_design_engine TEXT, gender TEXT, language TEXT NOT NULL DEFAULT 'Korean', "
        "instructions TEXT, text TEXT NOT NULL, response_format TEXT NOT NULL DEFAULT 'mp3', "
        "duration_sec REAL NOT NULL DEFAULT 0.0, sample_rate INTEGER NOT NULL DEFAULT 24000, "
        "has_timings INTEGER NOT NULL DEFAULT 0, timings_json TEXT, audio_url TEXT NOT NULL, "
        "search_text TEXT NOT NULL DEFAULT '')"
    )
    conn.commit()
    conn.close()

    class _AnisotropicModel(_FakeCloneModel):
        def extract_speaker_embedding(self, audio: np.ndarray, sr: int = 24000) -> np.ndarray:
            arr = np.asarray(audio, dtype=np.float32).reshape(-1)
            if float(arr.mean()) >= 0.0:
                return np.array([1.0, 0.0, 0.0], dtype=np.float32)
            # Raw cosine ~0.89 (typical drifted voice in Qwen3-TTS)
            return np.array([0.89, 0.45596, 0.0], dtype=np.float32)

    model = _AnisotropicModel()
    model.scripted_takes = [
        np.full(12000, -0.2, dtype=np.float32),
    ]
    with _build_clone_test_app(tmp_path, model) as client:
        r = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": "보정 유사도 테스트",
                "response_format": "wav",
                "save_history": True,
            },
        )
        assert r.status_code == 200
        # Raw 0.89 calibrated down to ~0.0972 on a single pass (no server-side retry)
        assert len(model.generate_calls) == 1
        assert "X-Clone-Attempts" not in r.headers
        assert abs(float(r.headers["X-Speaker-Similarity"]) - (0.89**20)) < 1e-3
        hist_items = client.get("/admin/history").json()["items"]
        assert abs(hist_items[0]["speaker_similarity"] - (0.89**20)) < 1e-3


def test_sampling_preset_and_sampling_apply_to_custom_voice_and_voice_design(tmp_path: Path) -> None:
    class _MultiModeModel(_FakeCloneModel):
        def __init__(self) -> None:
            super().__init__()
            self.custom_calls: list[dict] = []
            self.design_calls: list[dict] = []

        def generate_custom_voice(self, **kwargs):
            self.custom_calls.append(kwargs)
            yield _FakeGenResult(np.full(12000, 0.2, dtype=np.float32), sample_rate=24000)

        def generate_voice_design(self, **kwargs):
            self.design_calls.append(kwargs)
            yield _FakeGenResult(np.full(12000, 0.2, dtype=np.float32), sample_rate=24000)

    model = _MultiModeModel()
    with _build_clone_test_app(tmp_path, model) as client:
        # 1. CustomVoice profile saves sampling_preset="balanced" and inherits it
        up = client.post(
            "/admin/voices",
            json={
                "name": "sohee-balanced",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
                "sampling_preset": "balanced",
            },
        )
        assert up.status_code == 200
        assert up.json()["sampling_preset"] == "balanced"

        r_cv1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-balanced",
                "input": "커스텀 보이스 프리셋",
                "response_format": "wav",
            },
        )
        assert r_cv1.status_code == 200
        assert "X-Speaker-Similarity" not in r_cv1.headers
        assert model.custom_calls[-1]["temperature"] == 0.8
        assert model.custom_calls[-1]["top_p"] == 0.95
        assert model.custom_calls[-1]["repetition_penalty"] == 1.1

        # Request sampling_preset overrides custom_voice profile preset
        r_cv2 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee-balanced",
                "input": "커스텀 보이스 오버라이드",
                "sampling_preset": "expressive",
                "response_format": "wav",
            },
        )
        assert r_cv2.status_code == 200
        assert model.custom_calls[-1]["temperature"] == 1.15
        assert model.custom_calls[-1]["top_p"] == 1.0
        assert model.custom_calls[-1]["repetition_penalty"] == 1.05

        # 2. VoiceDesign inherits global defaults, then request preset & explicit temp override
        r_vd1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "voice-design",
                "gender": "female",
                "instructions": "차분한 아나운서",
                "input": "보이스 디자인 기본",
                "response_format": "wav",
            },
        )
        assert r_vd1.status_code == 200
        assert "X-Speaker-Similarity" not in r_vd1.headers
        assert model.design_calls[-1]["temperature"] == 0.9
        assert model.design_calls[-1]["top_p"] == 1.0
        assert model.design_calls[-1]["repetition_penalty"] == 1.05

        r_vd2 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "voice-design",
                "gender": "female",
                "instructions": "차분한 아나운서",
                "input": "보이스 디자인 프리셋",
                "sampling_preset": "stable",
                "temperature": 1.2,
                "response_format": "wav",
            },
        )
        assert r_vd2.status_code == 200
        assert model.design_calls[-1]["temperature"] == 1.2
        assert model.design_calls[-1]["top_p"] == 0.9
        assert model.design_calls[-1]["repetition_penalty"] == 1.15

