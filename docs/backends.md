# Inference Backends (`tts_designer.backends`)

[한국어 문서](./backends.ko.md)

`tts-designer` separates **shared voice production orchestration** (Web Studio, OpenAI-compatible HTTP API, MCP server, SQLite DB, chunking, crossfades, `ffmpeg` LUFS post-processing, and `.zip` voice packs) from the **runtime inference backend** (`InferenceBackend`).

Apple Silicon (`MLXBackend`) is built in and selected automatically on Apple Silicon Macs. Any other runtime (NVIDIA CUDA, Linux ROCm, PyTorch CPU, ONNX, remote runner) can be plugged in by implementing `InferenceBackend` without modifying `engine.py`, `manager.py`, or `server.py`.

---

## What a backend owns

Subclass `InferenceBackend` from `tts_designer.backends.base`:

1. **Environment & model defaults**
   - `name` (e.g. `"cuda"`), `display_name`, `priority` (higher wins when `TTS_BACKEND=auto`), `requires_hf_prefetch` (`True` for Hugging Face Hub repo IDs).
   - `is_available() -> bool`: return `True` only when required OS/GPU/runtime packages are present.
   - `default_models() -> BackendModels`: default `tts_custom_voice_model`, `tts_base_model`, `tts_voice_design_model`, and `whisper_model` for this architecture (injected automatically when the user has not overridden them).
   - `model_presets()` *(optional)*: override to expose multiple dropdown choices in Settings.
2. **3 required inference methods**
   - `load_tts_model(model_id: str) -> Any`: load and return the TTS model instance.
   - `generate_single(model, profile, *, text, language, instruct, ref_path, temperature, top_p, repetition_penalty) -> tuple[np.ndarray, int]`: synthesize one chunk for `profile.mode` (`"custom_voice"`, `"voice_design"`, or `"clone"`) and return `(float32_1d_mono_array, sample_rate)`.
   - `transcribe(audio_path, *, model_id, language, word_timestamps) -> dict[str, Any]`: return `{"text": str, "segments": [{"words": [{"word": str, "start": float, "end": float, "probability": float | None}]}]}`.
3. **3 optional optimization/quality hooks** (safe defaults already implemented on `InferenceBackend`)
   - `clear_memory_cache() -> None`: release VRAM/runtime caches on model eviction or unload (e.g. `torch.cuda.empty_cache()`).
   - `can_batch(...) -> bool` & `generate_batch(...) -> tuple[list[np.ndarray], int]`: multi-chunk batching; if omitted (`can_batch` returns `False`), `TTSEngine` automatically falls back to `generate_single()`.
   - `extract_speaker_embedding(model, audio_np, sample_rate) -> np.ndarray | None`: return an L2-normalized 1D float32 vector for `speaker_similarity` scoring, or `None` to skip.

See [`src/tts_designer/backends/mlx.py`](../src/tts_designer/backends/mlx.py) for the complete reference implementation.

---

## Minimal skeleton (e.g. PyTorch CUDA / ROCm)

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

---

## Registering & testing a backend

- **In-repo PR**: add `src/tts_designer/backends/<name>.py` and register it in `_BACKEND_FACTORIES` inside `src/tts_designer/backends/__init__.py` (or call `register_backend("<name>", MyBackend)`).
- **External package plugin**: expose a Python entry point under group `tts_designer.backends` in your `pyproject.toml`:

```toml
[project.entry-points."tts_designer.backends"]
cuda = "my_tts_backend:TorchBackend"
```

- **Select explicitly**: set `TTS_BACKEND=<name>` in `.env` (or leave `TTS_BACKEND=auto` to pick the highest-priority available backend).
- **Run contract tests**:

```bash
uv sync
uv run pytest tests/test_backends.py
```
