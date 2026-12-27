"""API integration tests using FastAPI TestClient and mocked MLX models."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


@dataclass
class _FakeGenResult:
    audio: np.ndarray
    sample_rate: int = 24000


class _FakeTTSModel:
    sample_rate = 24000

    def __init__(self, model_id: str) -> None:
        self.model_id = model_id
        self.calls: list[dict] = []

    def generate_custom_voice(self, **kwargs):
        self.calls.append({"mode": "custom_voice", **kwargs})
        t = np.linspace(0.0, 0.2, int(24000 * 0.2), endpoint=False)
        yield _FakeGenResult(audio=(0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    def generate_voice_design(self, **kwargs):
        self.calls.append({"mode": "voice_design", **kwargs})
        t = np.linspace(0.0, 0.2, int(24000 * 0.2), endpoint=False)
        yield _FakeGenResult(audio=(0.2 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32))

    def generate(self, **kwargs):
        self.calls.append({"mode": "clone", **kwargs})
        t = np.linspace(0.0, 0.2, int(24000 * 0.2), endpoint=False)
        yield _FakeGenResult(audio=(0.2 * np.sin(2.0 * np.pi * 330.0 * t)).astype(np.float32))


def _build_test_client(tmp_path: Path) -> tuple[TestClient, ModelManager]:
    ref_wav = tmp_path / "my_ref.wav"
    ref_wav.write_bytes(b"RIFF....")

    settings = Settings(
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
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
        )
    )
    registry.upsert_profile(
        VoiceProfile(
            name="anchor-male",
            mode="voice_design",
            gender="male",
            instruct="차분한 한국어 남성 아나운서",
            language="Korean",
            description="Virtual Korean male",
        )
    )
    registry.upsert_profile(
        VoiceProfile(
            name="my-voice",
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
    return TestClient(app), manager


def test_health_models_and_voices(tmp_path: Path) -> None:
    client, _ = _build_test_client(tmp_path)
    with client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"
        assert "default_voice" not in h.json()

        m = client.get("/v1/models")
        assert m.status_code == 200
        assert any(card["id"] == "qwen3-tts" for card in m.json()["data"])

        v = client.get("/v1/voices")
        assert v.status_code == 200
        names = {item["name"]: item for item in v.json()["voices"]}
        assert names["sohee"]["ready"] is True
        assert names["sohee"]["gender"] == "female"
        assert names["anchor-male"]["ready"] is True
        assert names["anchor-male"]["gender"] == "male"
        assert names["my-voice"]["ready"] is True


def test_speech_and_speech_with_timings_and_unload(tmp_path: Path) -> None:
    client, _ = _build_test_client(tmp_path)
    with client:
        # CustomVoice profile 'sohee'
        r1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "input": "안녕하세요",
                "voice": "sohee",
                "response_format": "wav",
            },
        )
        assert r1.status_code == 200
        assert r1.headers["content-type"] == "audio/wav"
        assert r1.headers["x-resolved-voice"] == "sohee"
        assert r1.content[:4] == b"RIFF"

        # VoiceDesign synthesis
        r_vd = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "input": "안녕하세요",
                "voice": "anchor-male",
                "response_format": "wav",
            },
        )
        assert r_vd.status_code == 200
        assert r_vd.headers["x-resolved-voice"] == "anchor-male"

        # Ad-hoc VoiceDesign without saving a profile
        r_adhoc_q = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "input": "안녕하세요",
                "voice": "voice-design",
                "gender": "male",
                "language": "Korean",
                "instructions": "차분한 30대 아나운서",
                "response_format": "wav",
            },
        )
        assert r_adhoc_q.status_code == 200
        assert r_adhoc_q.headers["x-resolved-voice"] == "voice-design"

        r_adhoc_bad = client.post(
            "/v1/audio/speech",
            json={
                "input": "안녕하세요",
                "voice": "voice-design",
                "instructions": "",
            },
        )
        assert r_adhoc_bad.status_code == 400

        # Clone voice + timings
        r2 = client.post(
            "/v1/audio/speech-with-timings",
            json={
                "model": "qwen3-tts",
                "input": "안녕 세상",
                "voice": "my-voice",
                "response_format": "mp3",
            },
        )
        assert r2.status_code == 200
        body = r2.json()
        assert body["format"] == "mp3"
        assert body["voice"] == "my-voice"
        assert len(base64.b64decode(body["audio_base64"])) > 100
        assert [w["word"] for w in body["words"]] == ["안녕", "세상"]

        # Manual unload
        u = client.post("/admin/unload")
        assert u.status_code == 200
        assert u.json()["unloaded"] is True
        assert u.json()["whisper_was_loaded"] is True


def test_error_codes(tmp_path: Path) -> None:
    client, _ = _build_test_client(tmp_path)
    with client:
        assert client.get("/health").status_code == 200
        assert client.get("/v1/voices").status_code == 200

        # Unknown voice -> 404
        r = client.post(
            "/v1/audio/speech",
            json={"input": "hello", "voice": "does-not-exist"},
        )
        assert r.status_code == 404


def test_voices_catalog_paging_filtering_sorting_and_detail(tmp_path: Path) -> None:
    client, _ = _build_test_client(tmp_path)
    with client:
        # Paging: 3 voices total, limit=2, offset=0 -> 2 items, has_more=True
        p0 = client.get("/v1/voices?limit=2&offset=0").json()
        assert p0["total"] == 3
        assert p0["limit"] == 2
        assert p0["offset"] == 0
        assert p0["has_more"] is True
        assert "openai_aliases" not in p0
        assert len(p0["voices"]) == 2

        p1 = client.get("/v1/voices?limit=2&offset=2").json()
        assert p1["total"] == 3
        assert p1["limit"] == 2
        assert p1["offset"] == 2
        assert p1["has_more"] is False
        assert len(p1["voices"]) == 1

        p5 = client.get("/v1/voices?limit=2&offset=10").json()
        assert p5["total"] == 3
        assert p5["has_more"] is False
        assert p5["voices"] == []

        # Sorting: name_asc / name_desc / oldest / newest
        asc = client.get("/v1/voices?sort=name_asc").json()
        assert [v["name"] for v in asc["voices"]] == ["anchor-male", "my-voice", "sohee"]
        desc = client.get("/v1/voices?sort=name_desc").json()
        assert [v["name"] for v in desc["voices"]] == ["sohee", "my-voice", "anchor-male"]
        oldest = client.get("/v1/voices?sort=oldest").json()
        assert [v["name"] for v in oldest["voices"]] == ["sohee", "anchor-male", "my-voice"]

        # Filtering: gender, mode, q (regex), all=true
        males = client.get("/v1/voices?gender=male&sort=name_asc").json()
        assert [v["name"] for v in males["voices"]] == ["anchor-male", "my-voice"]
        assert males["total"] == 2

        clones = client.get("/v1/voices?mode=clone").json()
        assert [v["name"] for v in clones["voices"]] == ["my-voice"]

        regex_hits = client.get("/v1/voices?q=anchor|sohee&sort=name_asc").json()
        assert [v["name"] for v in regex_hits["voices"]] == ["anchor-male", "sohee"]

        all_resp = client.get("/v1/voices?all=true").json()
        assert len(all_resp["voices"]) == 3
        assert all_resp["limit"] == 3
        assert all_resp["offset"] == 0
        assert all_resp["has_more"] is False

        # Detail endpoint
        d1 = client.get("/v1/voices/sohee")
        assert d1.status_code == 200
        assert d1.json()["name"] == "sohee"
        assert client.get("/v1/voices/missing-voice").status_code == 404


def test_status_deferred_unload_sample_audio_and_cors(tmp_path: Path) -> None:
    client, _ = _build_test_client(tmp_path)
    with client:
        # 1. /v1/status & CORS headers
        st0 = client.get("/v1/status", headers={"Origin": "http://localhost:3000"})
        assert st0.status_code == 200
        assert st0.headers.get("access-control-allow-origin") == "*"
        st0_json = st0.json()
        assert st0_json["queued_requests"] == 0
        assert st0_json["unload_pending"] is False

        # 2. Sample audio endpoint for clone voice vs missing for custom_voice
        v_clone = client.get("/v1/voices/my-voice").json()
        assert v_clone["sample_audio_url"] == "/voices/my-voice/sample"
        samp = client.get(v_clone["sample_audio_url"])
        assert samp.status_code == 200
        assert samp.content == b"RIFF...."
        assert client.get("/voices/sohee/sample").status_code == 404

        # 3. Publish + published/ready catalog filtering
        pub_resp = client.patch("/admin/voices/sohee/publish", json={"published": True})
        assert pub_resp.status_code == 200
        assert pub_resp.json()["published"] is True

        only_pub = client.get("/v1/voices?published=true&ready=true").json()
        assert [v["name"] for v in only_pub["voices"]] == ["sohee"]

        # 4. Synthesize -> /v1/unload?mode=if_idle schedules -> /v1/unload?mode=now unloads
        r = client.post(
            "/v1/audio/speech",
            json={"model": "qwen3-tts", "input": "테스트", "voice": "sohee", "response_format": "wav"},
        )
        assert r.status_code == 200

        u_sched = client.post("/v1/unload", json={"mode": "if_idle", "grace_seconds": 5.0})
        assert u_sched.status_code == 200
        assert u_sched.json()["status"] == "scheduled"
        assert u_sched.json()["scheduled"] is True
        assert client.get("/v1/status").json()["unload_pending"] is True

        u_now = client.post("/v1/unload?mode=now")
        assert u_now.status_code == 200
        assert u_now.json()["status"] == "unloaded"
        assert u_now.json()["unloaded"] is True
        assert client.get("/v1/status").json()["unload_pending"] is False


def test_openapi_tags_and_llms_txt(tmp_path: Path) -> None:
    client, _ = _build_test_client(tmp_path)
    with client:
        spec = client.get("/openapi.json")
        assert spec.status_code == 200
        doc = spec.json()

        tag_names = [t["name"] for t in doc.get("tags", [])]
        assert tag_names == ["TTS API"]

        paths = doc["paths"]
        assert paths["/v1/audio/speech"]["post"]["tags"] == ["TTS API"]
        assert paths["/v1/audio/speech-with-timings"]["post"]["tags"] == ["TTS API"]
        assert paths["/v1/voices"]["get"]["tags"] == ["TTS API"]
        assert paths["/v1/presets"]["get"]["tags"] == ["TTS API"]
        assert paths["/v1/voices/{name}"]["get"]["tags"] == ["TTS API"]
        assert paths["/voices/{name}/sample"]["get"]["tags"] == ["TTS API"]
        assert paths["/voices/{name}/avatar"]["get"]["tags"] == ["TTS API"]
        assert paths["/v1/unload"]["post"]["tags"] == ["TTS API"]
        assert paths["/v1/status"]["get"]["tags"] == ["TTS API"]
        assert not any(p.startswith("/admin/") for p in paths)
        assert "/admin/voices" not in paths
        assert "/admin/settings" not in paths

        speech_props = doc["components"]["schemas"]["SpeechRequest"]["properties"]
        assert "1.15" in speech_props["sampling_preset"]["description"]
        assert "1000/2000" in speech_props["pause_preset"]["description"]
        assert "-16" in speech_props["target_lufs"]["description"]

        presets_r = client.get("/v1/presets")
        assert presets_r.status_code == 200
        presets_body = presets_r.json()
        assert len(presets_body["sampling_presets"]) == 5
        assert len(presets_body["pause_presets"]) == 11
        assert len(presets_body["loudness_presets"]) == 4
        assert presets_body["sampling_presets"][0]["name"] == "expressive"
        assert presets_body["sampling_presets"][0]["temperature"] == 1.15
        assert presets_body["defaults"]["target_lufs"] == -16.0

        llms = client.get("/llms.txt")
        assert llms.status_code == 200
        assert llms.headers["content-type"].startswith("text/plain")
        assert "/v1/voices" in llms.text
        assert "/v1/presets" in llms.text
        assert "/v1/audio/speech" in llms.text
        assert "/v1/unload" in llms.text
        assert "voice-design" not in llms.text

        guide_path = Path(__file__).resolve().parent.parent / "docs" / "api.md"
        guide_text = guide_path.read_text(encoding="utf-8")
        assert "Voice Studio" in guide_text
        assert "voice-design" not in guide_text
