# 추론 백엔드 가이드 (`tts_designer.backends`)

[English](./backends.md)

`tts-designer`는 공통 오케스트레이션(웹 스튜디오, HTTP API, MCP 서버, SQLite DB, 문장 분할, 크로스페이드, `ffmpeg` 후처리, `.zip` 보이스 팩)과 런타임 추론 백엔드(`InferenceBackend`)를 분리했습니다. Apple Silicon(`MLXBackend`)이 기본 내장되어 있으며, `engine.py`, `manager.py`, `server.py`를 고치지 않고 `InferenceBackend`만 구현해 CUDA, ROCm, PyTorch CPU, ONNX, 원격 백엔드를 붙일 수 있습니다.

레퍼런스 구현: [`src/tts_designer/backends/mlx.py`](../src/tts_designer/backends/mlx.py).

## 인터페이스 계약

`tts_designer.backends.base`의 `InferenceBackend`를 상속합니다:

| 멤버 | 필수 | 계약 |
|---|---|---|
| `name`, `display_name`, `priority`, `requires_hf_prefetch` | 예 | 백엔드 ID (예: `"cuda"`), UI 표시명, `TTS_BACKEND=auto` 우선순위, Hugging Face Hub 프리페치 여부. |
| `is_available() -> bool` | 예 | OS·GPU·런타임 패키지가 모두 준비된 경우에만 `True` 반환. |
| `default_models() -> BackendModels` | 예 | 기본 `tts_custom_voice_model`, `tts_base_model`, `tts_voice_design_model`, `whisper_model` 반환. |
| `model_presets()` | 선택 | 설정 탭 드롭다운에 모델 선택지 여러 개를 노출할 때 오버라이드. |
| `load_tts_model(model_id: str) -> Any` | 예 | TTS 모델 인스턴스를 로드해 반환. |
| `generate_single(model, profile, *, text, language, instruct, ref_path, temperature, top_p, repetition_penalty)` | 예 | `profile.mode` (`"custom_voice"`, `"voice_design"`, `"clone"`)에 따라 한 청크를 합성해 `(float32_1d_mono_array, sample_rate)` 반환. |
| `transcribe(audio_path, *, model_id, language, word_timestamps)` | 예 | `{"text": str, "segments": [{"words": [{"word": str, "start": float, "end": float, "probability": float \| None}]}]}` 형식 반환. |
| `clear_memory_cache() -> None` | 선택 | 모델 교체·언로드 시 VRAM 또는 런타임 캐시 해제 (예: `torch.cuda.empty_cache()`). |
| `can_batch(...)`, `generate_batch(...)` | 선택 | 다중 청크 배치 합성 (`can_batch`가 `False`이면 `TTSEngine`이 `generate_single()`로 자동 폴백). |
| `extract_speaker_embedding(model, audio_np, sample_rate)` | 선택 | `speaker_similarity`용 L2 정규화 1D float32 벡터 반환 (생략 시 `None`). |

## 최소 구현 예시 (PyTorch CUDA / ROCm)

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
        # cuda/bf16 환경에 Qwen3-TTS 로드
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
        # profile.mode in ("custom_voice", "voice_design", "clone") 처리
        # (audio_np_float32_1d, sample_rate) 반환
        ...

    def transcribe(
        self,
        audio_path: str,
        *,
        model_id: str,
        language: str | None,
        word_timestamps: bool,
    ) -> dict[str, Any]:
        # faster-whisper 실행 후 {"text": ..., "segments": [{"words": [...]}]} 반환
        ...

    def clear_memory_cache(self) -> None:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
```

## 등록 및 테스트

- 레포 내 PR: `src/tts_designer/backends/<name>.py` 추가 후 `src/tts_designer/backends/__init__.py`의 `_BACKEND_FACTORIES`에 등록 (또는 `register_backend("<name>", MyBackend)` 호출).
- 외부 패키지 플러그인: `pyproject.toml`에 `tts_designer.backends` 엔트리 포인트 등록:

```toml
[project.entry-points."tts_designer.backends"]
cuda = "my_tts_backend:TorchBackend"
```

- 선택: `.env`에 `TTS_BACKEND=<name>` 지정 (또는 `TTS_BACKEND=auto`).
- 계약 테스트 실행:

```bash
uv sync
uv run pytest tests/test_backends.py
```
