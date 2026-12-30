# 추론 백엔드 가이드 (`tts_designer.backends`)

[English](./backends.md)

`tts-designer`는 **공통 음성 제작 파이프라인**(웹 스튜디오, OpenAI 호환 HTTP API, MCP 서버, SQLite DB, 문장 분할, 크로스페이드, `ffmpeg` LUFS 후처리, `.zip` 보이스 팩)과 **런타임 추론 백엔드**(`InferenceBackend`)를 분리해 설계했습니다.

Apple Silicon 환경에서는 내장 `MLXBackend`가 자동으로 선택됩니다. NVIDIA CUDA, Linux ROCm, PyTorch CPU, ONNX, 원격 추론 서버 등 다른 환경에서도 `engine.py`, `manager.py`, `server.py`를 수정하지 않고 `InferenceBackend`만 구현해 연결할 수 있습니다.

---

## 백엔드가 구현해야 하는 항목

`tts_designer.backends.base`의 `InferenceBackend`를 상속합니다:

1. **환경 및 모델 기본값**
   - `name` (예: `"cuda"`), `display_name`, `priority` (`TTS_BACKEND=auto`일 때 높은 값 우선), `requires_hf_prefetch` (Hugging Face Hub 리포지토리 ID 사용 시 `True`).
   - `is_available() -> bool`: 필요한 OS·GPU·런타임 패키지가 갖춰졌을 때만 `True`를 반환합니다.
   - `default_models() -> BackendModels`: 이 아키텍처의 기본 `tts_custom_voice_model`, `tts_base_model`, `tts_voice_design_model`, `whisper_model`을 반환합니다(사용자가 별도 지정하지 않았을 때 자동 주입).
   - `model_presets()` *(선택)*: 웹 UI 설정 탭 드롭다운에 여러 프리셋을 노출하려면 오버라이드합니다.
2. **필수 추론 메서드 3개**
   - `load_tts_model(model_id: str) -> Any`: TTS 모델 인스턴스를 로드해 반환합니다.
   - `generate_single(model, profile, *, text, language, instruct, ref_path, temperature, top_p, repetition_penalty) -> tuple[np.ndarray, int]`: `profile.mode` (`"custom_voice"`, `"voice_design"`, `"clone"`)에 따라 한 청크를 합성해 `(float32_1d_mono_array, sample_rate)`를 반환합니다.
   - `transcribe(audio_path, *, model_id, language, word_timestamps) -> dict[str, Any]`: `{"text": str, "segments": [{"words": [{"word": str, "start": float, "end": float, "probability": float | None}]}]}` 형식을 반환합니다.
3. **선택적 최적화·품질 훅 3개** (`InferenceBackend`에 기본 구현 포함)
   - `clear_memory_cache() -> None`: 모델 교체·언로드 시 VRAM/런타임 캐시를 해제합니다(예: `torch.cuda.empty_cache()`).
   - `can_batch(...) -> bool` & `generate_batch(...) -> tuple[list[np.ndarray], int]`: 다중 청크 배치 합성. 생략하거나 `False`를 반환하면 `TTSEngine`이 자동으로 `generate_single()`로 폴백합니다.
   - `extract_speaker_embedding(model, audio_np, sample_rate) -> np.ndarray | None`: `speaker_similarity` 계산용 L2 정규화 1D float32 임베딩 벡터를 반환하거나, 건너뛰려면 `None`을 반환합니다.

전체 레퍼런스 구현은 [`src/tts_designer/backends/mlx.py`](../src/tts_designer/backends/mlx.py)에서 확인할 수 있습니다.

---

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

---

## 백엔드 등록 및 테스트

- **레포 내 PR**: `src/tts_designer/backends/<name>.py`를 추가하고 `src/tts_designer/backends/__init__.py`의 `_BACKEND_FACTORIES`에 등록합니다(또는 `register_backend("<name>", MyBackend)` 호출).
- **외부 패키지 플러그인**: `pyproject.toml`에 `tts_designer.backends` 엔트리 포인트를 노출합니다:

```toml
[project.entry-points."tts_designer.backends"]
cuda = "my_tts_backend:TorchBackend"
```

- **명시적 선택**: `.env`에 `TTS_BACKEND=<name>`을 지정하거나, `TTS_BACKEND=auto`로 두어 사용 가능한 최고 우선순위 백엔드가 선택되게 합니다.
- **계약 테스트 실행**:

```bash
uv sync
uv run pytest tests/test_backends.py
```
