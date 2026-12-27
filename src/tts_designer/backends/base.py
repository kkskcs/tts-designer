"""Pluggable inference backend interface for TTS synthesis and Whisper alignment."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from tts_designer.voices import VoiceProfile


@dataclass(frozen=True)
class BackendModels:
    """Default model identifiers for a specific inference backend."""

    tts_custom_voice_model: str
    tts_base_model: str
    tts_voice_design_model: str
    whisper_model: str


class InferenceBackend(ABC):
    """Contract between shared tts-designer orchestration and a runtime backend.

    To add support for another hardware/runtime stack (for example PyTorch CUDA,
    Linux ROCm, ONNX Runtime, or CPU), subclass ``InferenceBackend`` and implement:

    - Metadata & model defaults: ``is_available()`` and ``default_models()``
      (plus ``model_presets()`` if you want multiple options in Settings).
    - 3 required inference methods: ``load_tts_model()``, ``generate_single()``,
      and ``transcribe()``.
    - 3 optional hooks (safe defaults already provided): ``clear_memory_cache()``,
      ``can_batch()`` / ``generate_batch()``, and ``extract_speaker_embedding()``.
    """

    name: str = "custom"
    display_name: str = "Custom Backend"
    priority: int = 50
    requires_hf_prefetch: bool = True

    @property
    def owned_by(self) -> str:
        """Value returned in ``/v1/models`` ``owned_by`` field."""
        return f"local-{self.name}"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this backend can run in the current OS/hardware environment."""

    @abstractmethod
    def default_models(self) -> BackendModels:
        """Return default TTS and Whisper model IDs for this backend."""

    def model_presets(self) -> dict[str, list[dict[str, str]]]:
        """Return model dropdown presets for the Settings UI.

        Keys must be ``tts_custom_voice_model``, ``tts_base_model``,
        ``tts_voice_design_model``, and ``whisper_model``.
        """
        defaults = self.default_models()
        return {
            "tts_custom_voice_model": [
                {"id": defaults.tts_custom_voice_model, "label": defaults.tts_custom_voice_model}
            ],
            "tts_base_model": [
                {"id": defaults.tts_base_model, "label": defaults.tts_base_model}
            ],
            "tts_voice_design_model": [
                {"id": defaults.tts_voice_design_model, "label": defaults.tts_voice_design_model}
            ],
            "whisper_model": [
                {"id": defaults.whisper_model, "label": defaults.whisper_model}
            ],
        }

    def uses_hf_hub(self, model_id: str) -> bool:
        """Return True when ``model_id`` should be prefetched from Hugging Face Hub."""
        return bool(self.requires_hf_prefetch and "/" in model_id and not Path(model_id).exists())

    # ------------------------------------------------------------------
    # Required inference methods (3)
    # ------------------------------------------------------------------

    @abstractmethod
    def load_tts_model(self, model_id: str) -> Any:
        """Load and return a ready-to-use TTS model instance for ``model_id``."""

    @abstractmethod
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
        """Synthesize a single chunk and return ``(audio_float32_mono_1d, sample_rate)``.

        ``profile.mode`` is one of:
        - ``"custom_voice"``: use ``profile.speaker`` + optional ``instruct``.
        - ``"voice_design"``: use ``instruct`` (never ``None``).
        - ``"clone"``: use ``ref_path`` (24kHz mono WAV) and ``profile.ref_text``.
        """

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        *,
        model_id: str,
        language: str | None,
        word_timestamps: bool,
    ) -> dict[str, Any]:
        """Transcribe ``audio_path`` with Whisper.

        Expected return schema::

            {
                "text": str,
                "segments": [
                    {
                        "compression_ratio": float | None,  # optional
                        "no_speech_prob": float | None,     # optional
                        "avg_logprob": float | None,        # optional
                        "words": [
                            {
                                "word": str,
                                "start": float,
                                "end": float,
                                "probability": float | None,  # optional
                            }
                        ],
                    }
                ],
            }
        """

    # ------------------------------------------------------------------
    # Optional optimization & quality hooks (3)
    # ------------------------------------------------------------------

    def clear_memory_cache(self) -> None:
        """Release backend/GPU memory caches after unloading models."""

    def can_batch(
        self,
        model: Any,
        profile: VoiceProfile,
        *,
        ref_path: Path | None,
        instruct: str | None,
    ) -> bool:
        """Return True if ``generate_batch`` supports this profile & request."""
        return False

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
        """Synthesize multiple chunks in one batch and return ``(list_of_1d_float32, sample_rate)``."""
        raise NotImplementedError(f"Backend '{self.name}' does not implement batch generation.")

    def extract_speaker_embedding(
        self,
        model: Any,
        audio_np: np.ndarray,
        sample_rate: int,
    ) -> np.ndarray | None:
        """Return an L2-normalized 1D float32 speaker embedding, or ``None`` if unsupported."""
        return None
