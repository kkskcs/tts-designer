"""Tests for pluggable InferenceBackend interface, registry, model defaults, and wiring."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tts_designer.backends import (
    BackendModels,
    InferenceBackend,
    MLXBackend,
    apply_backend_model_defaults,
    list_backends,
    register_backend,
    resolve_backend,
    unregister_backend,
)
from tts_designer.config import Settings
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


class _MinimalDummyBackend(InferenceBackend):
    """Minimal 3-method backend (no batching, no speaker embeddings)."""

    name = "dummy"
    display_name = "Dummy Test Backend"
    priority = 40
    requires_hf_prefetch = False

    def __init__(self, *, available: bool = True) -> None:
        self._available = available
        self.loaded_models: list[str] = []
        self.cache_clears = 0
        self.generate_calls = 0

    def is_available(self) -> bool:
        return self._available

    def default_models(self) -> BackendModels:
        return BackendModels(
            tts_custom_voice_model="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
            tts_base_model="Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            tts_voice_design_model="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            whisper_model="large-v3-turbo",
        )

    def load_tts_model(self, model_id: str) -> Any:
        self.loaded_models.append(model_id)
        return {"model_id": model_id}

    def clear_memory_cache(self) -> None:
        self.cache_clears += 1

    def generate_single(
        self,
        model: Any,
        profile: VoiceProfile,
        *,
        text: str,
        language: str,
        instruct: str | None,
        ref_path: Path | None,
        temperature: float,
        top_p: float,
        repetition_penalty: float,
    ) -> tuple[np.ndarray, int]:
        self.generate_calls += 1
        sr = 24000
        t = np.linspace(0.0, 0.35, int(sr * 0.35), endpoint=False)
        audio = (0.25 * np.sin(2.0 * np.pi * 260.0 * t)).astype(np.float32)
        return audio, sr

    def transcribe(
        self,
        audio_path: str,
        *,
        model_id: str,
        language: str | None,
        word_timestamps: bool,
    ) -> dict[str, Any]:
        return {
            "text": "Hello world",
            "segments": [
                {
                    "words": [
                        {"word": "Hello", "start": 0.02, "end": 0.14, "probability": 0.99},
                        {"word": "world", "start": 0.15, "end": 0.28, "probability": 0.98},
                    ]
                }
            ],
        }


class _BatchedDummyBackend(_MinimalDummyBackend):
    """Full optional-hook backend supporting batching and speaker embeddings."""

    name = "dummy-batch"
    display_name = "Batched Dummy Backend"
    priority = 45

    def __init__(self) -> None:
        super().__init__(available=True)
        self.batch_calls = 0

    def can_batch(
        self,
        model: Any,
        profile: VoiceProfile,
        *,
        ref_path: Path | None,
        instruct: str | None,
    ) -> bool:
        return profile.mode in ("clone", "custom_voice")

    def generate_batch(
        self,
        model: Any,
        profile: VoiceProfile,
        *,
        texts: list[str],
        language: str,
        instruct: str | None,
        ref_path: Path | None,
        temperature: float,
        top_p: float,
        repetition_penalty: float,
    ) -> tuple[list[np.ndarray], int]:
        self.batch_calls += 1
        sr = 24000
        t = np.linspace(0.0, 0.3, int(sr * 0.3), endpoint=False)
        wav = (0.2 * np.sin(2.0 * np.pi * 300.0 * t)).astype(np.float32)
        return [wav.copy() for _ in texts], sr

    def extract_speaker_embedding(
        self,
        model: Any,
        audio_np: np.ndarray,
        sample_rate: int,
    ) -> np.ndarray | None:
        if sample_rate != 24000:
            return None
        vec = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        return vec


def test_mlx_backend_metadata_and_presets() -> None:
    backend = MLXBackend()
    assert backend.name == "mlx"
    assert backend.owned_by == "local-mlx"
    defaults = backend.default_models()
    assert "mlx-community/" in defaults.tts_custom_voice_model
    assert "mlx-community/" in defaults.whisper_model
    presets = backend.model_presets()
    assert set(presets.keys()) == {
        "tts_custom_voice_model",
        "tts_base_model",
        "tts_voice_design_model",
        "whisper_model",
    }
    assert backend.uses_hf_hub("mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit") is True
    assert backend.uses_hf_hub("large-v3-turbo") is False


def test_backend_registry_and_resolution() -> None:
    register_backend("dummy-reg", lambda: _MinimalDummyBackend(available=True))
    try:
        backends = list_backends()
        assert "mlx" in backends
        assert "dummy-reg" in backends

        resolved = resolve_backend("dummy-reg")
        assert isinstance(resolved, _MinimalDummyBackend)

        with pytest.raises(RuntimeError, match="docs/backends.md"):
            resolve_backend("nonexistent-backend")
    finally:
        unregister_backend("dummy-reg")


def test_apply_backend_model_defaults_preserves_explicit_overrides() -> None:
    backend = _MinimalDummyBackend()
    cfg_default = Settings(_env_file=None)
    apply_backend_model_defaults(cfg_default, backend)
    assert cfg_default.tts_custom_voice_model == "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
    assert cfg_default.tts_base_model == "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    assert cfg_default.tts_voice_design_model == "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    assert cfg_default.whisper_model == "large-v3-turbo"

    cfg_override = Settings(_env_file=None, tts_base_model="custom/My-Base-Model")
    apply_backend_model_defaults(cfg_override, backend)
    assert cfg_override.tts_base_model == "custom/My-Base-Model"
    assert cfg_override.tts_custom_voice_model == "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"


def test_minimal_three_method_backend_end_to_end(tmp_path: Path) -> None:
    backend = _MinimalDummyBackend()
    register_backend("dummy", lambda: backend)
    try:
        cfg = Settings(
            _env_file=None,
            tts_backend="dummy",
            data_root=tmp_path,
            storage_state_path=tmp_path / "storage.yaml",
            auto_chunk=True,
            chunk_max_words=4,
            normalize_loudness=False,
        )
        reg = VoiceRegistry(tmp_path)
        reg.upsert_profile(
            VoiceProfile(
                name="vivian",
                display_name="Vivian",
                mode="custom_voice",
                speaker="Vivian",
                language="English",
                published=True,
            )
        )
        app = create_app(settings=cfg, registry=reg)
        with TestClient(app) as client:
            models_resp = client.get("/v1/models")
            assert models_resp.status_code == 200
            models_data = models_resp.json()["data"]
            assert any(m["owned_by"] == "local-dummy" for m in models_data)
            assert any(m["id"] == "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice" for m in models_data)

            settings_resp = client.get("/admin/settings")
            assert settings_resp.status_code == 200
            settings_body = settings_resp.json()
            assert settings_body["tts_backend"] == "dummy"
            assert settings_body["tts_custom_voice_model"] == "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
            assert settings_body["model_presets"]["whisper_model"][0]["id"] == "large-v3-turbo"

            speech_resp = client.post(
                "/v1/audio/speech",
                json={
                    "voice": "vivian",
                    "input": "One two three four five six seven eight.",
                    "response_format": "wav",
                },
            )
            assert speech_resp.status_code == 200
            assert backend.generate_calls >= 2
            assert backend.loaded_models == ["Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"]

            timings_resp = client.post(
                "/v1/audio/speech-with-timings",
                json={
                    "voice": "vivian",
                    "input": "Hello world.",
                    "response_format": "wav",
                },
            )
            assert timings_resp.status_code == 200
            words = timings_resp.json()["words"]
            assert [w["word"] for w in words] == ["Hello", "world"]

            unload_resp = client.post("/v1/unload", json={"mode": "now"})
            assert unload_resp.status_code == 200
            assert backend.cache_clears >= 1
    finally:
        unregister_backend("dummy")


def test_batched_backend_hooks_used_for_clone_similarity(tmp_path: Path) -> None:
    backend = _BatchedDummyBackend()
    cfg = Settings(
        _env_file=None,
        data_root=tmp_path,
        storage_state_path=tmp_path / "storage.yaml",
        auto_chunk=True,
        chunk_max_words=4,
        normalize_loudness=False,
    )
    reg = VoiceRegistry(tmp_path)
    sr = 24000
    t = np.linspace(0.0, 0.8, int(sr * 0.8), endpoint=False)
    ref_wav = (0.25 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32)
    import io
    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, ref_wav, sr, format="WAV", subtype="PCM_16")
    rel_ref = reg.save_reference_audio("clone-test", buf.getvalue())
    reg.upsert_profile(
        VoiceProfile(
            name="clone-test",
            display_name="Clone Test",
            mode="clone",
            language="English",
            ref_audio=rel_ref,
            ref_text="Reference text",
            published=True,
        )
    )
    mgr = ModelManager(idle_timeout_seconds=0.0, backend=backend)
    app = create_app(settings=cfg, manager=mgr, registry=reg)
    with TestClient(app) as client:
        resp = client.post(
            "/v1/audio/speech-with-timings",
            json={
                "voice": "clone-test",
                "input": "First chunk here. Second chunk here.",
                "response_format": "wav",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert backend.batch_calls >= 1
        assert body["speaker_similarity"] == 1.0


def test_importing_server_has_no_eager_app_creation_side_effect() -> None:
    import tts_designer.server as server_mod

    assert server_mod._default_app is None
