# Inference backends (`tts_designer.backends`)

[한국어 문서](./backends.ko.md)

`tts-designer` separates orchestration (Web Studio, HTTP API, MCP server, SQLite DB, chunking, crossfades, `ffmpeg` post-processing, `.zip` voice packs) from the runtime inference backend (`InferenceBackend`). Apple Silicon (`MLXBackend`) is built in; implement `InferenceBackend` to add CUDA, ROCm, PyTorch CPU, ONNX, or remote runners without modifying `engine.py`, `manager.py`, or `server.py`.

Reference implementation: [`src/tts_designer/backends/mlx.py`](../src/tts_designer/backends/mlx.py).

## Interface contract

Subclass `InferenceBackend` from `tts_designer.backends.base`:

| Member | Required | Contract |
|---|---|---|
| `name`, `display_name`, `priority`, `requires_hf_prefetch` | Yes | Backend ID (e.g. `"cuda"`), UI label, `TTS_BACKEND=auto` priority, and Hugging Face Hub prefetch flag. |
| `is_available() -> bool` | Yes | Return `True` only when OS, GPU, and runtime packages are present. |
| `default_models() -> BackendModels` | Yes | Return default `tts_custom_voice_model`, `tts_base_model`, `tts_voice_design_model`, and `whisper_model`. |
| `model_presets()` | Optional | Override to expose multiple model choices in Settings dropdowns. |
| `load_tts_model(model_id: str) -> Any` | Yes | Load and return a TTS model instance. |
| `generate_single(model, profile, *, text, language, instruct, ref_path, temperature, top_p, repetition_penalty)` | Yes | Synthesize one chunk for `profile.mode` (`"custom_voice"`, `"voice_design"`, `"clone"`) and return `(float32_1d_mono_array, sample_rate)`. |
| `transcribe(audio_path, *, model_id, language, word_timestamps)` | Yes | Return `{"text": str, "segments": [{"words": [{"word": str, "start": float, "end": float, "probability": float \| None}]}]}`. |
| `clear_memory_cache() -> None` | Optional | Release VRAM or runtime caches on model eviction or unload (e.g. `torch.cuda.empty_cache()`). |
| `can_batch(...)`, `generate_batch(...)` | Optional | Multi-chunk batching; if `can_batch` returns `False`, `TTSEngine` falls back to `generate_single()`. |
| `extract_speaker_embedding(model, audio_np, sample_rate)` | Optional | Return an L2-normalized 1D float32 vector for `speaker_similarity`, or `None` to skip. |

## Minimal skeleton (PyTorch CUDA / ROCm)

```python
from pathlib import Path
from typing import Any
import importlib.util
import numpy as np

from tts_designer.backends import BackendModels, InferenceBackend


class TorchBackend(InferenceBackend):
    name = "cuda"
    display_name = "PyTorch CUDA / ROCm"
    priority = 80
    requires_hf_prefetch = True

    def is_available(self) -> bool:
        if importlib.util.find_spec("torch") is None:
            return False
        import torch
        return bool(torch.cuda.is_available())

    def default_models(self) -> BackendModels:
        return BackendModels(
            tts_custom_voice_model="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
            tts_base_model="Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            tts_voice_design_model="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            whisper_model="large-v3-turbo",
        )

    def load_tts_model(self, model_id: str) -> Any:
        # Load Qwen3-TTS with qwen-tts onto cuda/bf16
        ...

    def generate_single(
        self,
        model: Any,
        profile: Any,
        *,
        text: str,
        language: str,
        instruct: str | None,
        ref_path: Path | None,
        temperature: float,
        top_p: float,
        repetition_penalty: float,
    ) -> tuple[np.ndarray, int]:
        # Handle profile.mode in ("custom_voice", "voice_design", "clone")
        # Return (audio_np_float32_1d, sample_rate)
        ...

    def transcribe(
        self,
        audio_path: str,
        *,
        model_id: str,
        language: str | None,
        word_timestamps: bool,
    ) -> dict[str, Any]:
        # Run faster-whisper and return {"text": ..., "segments": [{"words": [...]}]}
        ...

    def clear_memory_cache(self) -> None:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
```

## Registration and testing

- In-repo PR: add `src/tts_designer/backends/<name>.py` and register it in `_BACKEND_FACTORIES` inside `src/tts_designer/backends/__init__.py` (or call `register_backend("<name>", MyBackend)`).
- External package plugin: expose an entry point under `tts_designer.backends` in `pyproject.toml`:

```toml
[project.entry-points."tts_designer.backends"]
cuda = "my_tts_backend:TorchBackend"
```

- Selection: set `TTS_BACKEND=<name>` in `.env` (or leave `TTS_BACKEND=auto`).
- Contract tests:

```bash
uv sync
uv run pytest tests/test_backends.py
```
