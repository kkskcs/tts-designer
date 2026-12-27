"""Apple Silicon MLX inference backend (mlx-audio + mlx-whisper)."""

from __future__ import annotations

import importlib.util
import logging
import platform
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from tts_designer.audio import normalize_audio
from tts_designer.backends.base import BackendModels, InferenceBackend

if TYPE_CHECKING:
    from tts_designer.voices import VoiceProfile

logger = logging.getLogger(__name__)


class MLXBackend(InferenceBackend):
    """Reference Apple Silicon backend using ``mlx-audio`` and ``mlx-whisper``."""

    name = "mlx"
    display_name = "macOS Apple Silicon · MLX"
    priority = 100
    requires_hf_prefetch = True

    def is_available(self) -> bool:
        return (
            platform.system() == "Darwin"
            and platform.machine() == "arm64"
            and importlib.util.find_spec("mlx") is not None
            and importlib.util.find_spec("mlx_audio") is not None
        )

    def default_models(self) -> BackendModels:
        return BackendModels(
            tts_custom_voice_model="mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit",
            tts_base_model="mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit",
            tts_voice_design_model="mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit",
            whisper_model="mlx-community/whisper-large-v3-turbo-q4",
        )

    def model_presets(self) -> dict[str, list[dict[str, str]]]:
        return {
            "tts_custom_voice_model": [
                {
                    "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit",
                    "label": "Qwen3-TTS 1.7B CustomVoice (8-bit, Recommended)",
                },
                {
                    "id": "mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit",
                    "label": "Qwen3-TTS 0.6B CustomVoice (8-bit, Fast)",
                },
            ],
            "tts_base_model": [
                {
                    "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit",
                    "label": "Qwen3-TTS 1.7B Base (8-bit, Recommended)",
                },
                {
                    "id": "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit",
                    "label": "Qwen3-TTS 0.6B Base (8-bit, Fast)",
                },
            ],
            "tts_voice_design_model": [
                {
                    "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit",
                    "label": "Qwen3-TTS 1.7B VoiceDesign (8-bit, Recommended)",
                },
            ],
            "whisper_model": [
                {
                    "id": "mlx-community/whisper-large-v3-turbo-q4",
                    "label": "Whisper large-v3-turbo (q4, Recommended)",
                },
                {
                    "id": "mlx-community/whisper-small-mlx",
                    "label": "Whisper small (Light)",
                },
            ],
        }

    def load_tts_model(self, model_id: str) -> Any:
        from mlx_audio.tts.utils import load_model

        return load_model(model_id)

    def clear_memory_cache(self) -> None:
        mod = sys.modules.get("mlx_whisper.transcribe")
        if mod is not None:
            holder = getattr(mod, "ModelHolder", None)
            if holder is not None:
                holder.model = None
                holder.model_path = None
        try:
            import mlx.core as mx

            if hasattr(mx, "clear_cache"):
                mx.clear_cache()
            elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
                mx.metal.clear_cache()
        except Exception:
            logger.debug("MLX cache clear skipped", exc_info=True)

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
        if profile.mode == "custom_voice":
            results = list(
                model.generate_custom_voice(
                    text=text,
                    speaker=profile.speaker,
                    language=language,
                    instruct=instruct,
                    temperature=temperature,
                    top_p=top_p,
                    repetition_penalty=repetition_penalty,
                    verbose=False,
                )
            )
        elif profile.mode == "voice_design":
            results = list(
                model.generate_voice_design(
                    text=text,
                    instruct=instruct or "",
                    language=language,
                    temperature=temperature,
                    top_p=top_p,
                    repetition_penalty=repetition_penalty,
                    verbose=False,
                )
            )
        else:
            results = list(
                model.generate(
                    text=text,
                    ref_audio=str(ref_path),
                    ref_text=profile.ref_text,
                    lang_code=language,
                    temperature=temperature,
                    top_p=top_p,
                    repetition_penalty=repetition_penalty,
                    verbose=False,
                )
            )
        if not results:
            raise RuntimeError("TTS model returned no audio segments.")
        chunks = [np.asarray(r.audio, dtype=np.float32).reshape(-1) for r in results]
        audio_np = normalize_audio(np.concatenate(chunks) if len(chunks) > 1 else chunks[0])
        sample_rate = int(
            getattr(results[0], "sample_rate", None) or getattr(model, "sample_rate", 24000)
        )
        return audio_np, sample_rate

    def can_batch(
        self,
        model: Any,
        profile: VoiceProfile,
        *,
        ref_path: Path | None,
        instruct: str | None,
    ) -> bool:
        if profile.mode not in ("clone", "custom_voice"):
            return False
        if not callable(getattr(model, "batch_generate", None)):
            return False
        checker = getattr(model, "supports_tts_batch", None)
        if callable(checker):
            try:
                if profile.mode == "clone":
                    return bool(
                        checker(
                            stream=False,
                            ref_audio=str(ref_path) if ref_path else None,
                            ref_text=profile.ref_text,
                        )
                    )
                return bool(
                    checker(
                        stream=False,
                        voice=profile.speaker,
                        instruct=instruct,
                    )
                )
            except Exception:
                return False
        return True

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
        if profile.mode == "clone":
            results = list(
                model.batch_generate(
                    texts=texts,
                    ref_audio=str(ref_path),
                    ref_text=profile.ref_text,
                    lang_code=language,
                    temperature=temperature,
                    top_p=top_p,
                    repetition_penalty=repetition_penalty,
                    verbose=False,
                )
            )
        else:
            results = list(
                model.batch_generate(
                    texts=texts,
                    voices=[profile.speaker] * len(texts),
                    instructs=[instruct] * len(texts),
                    lang_code=language,
                    temperature=temperature,
                    top_p=top_p,
                    repetition_penalty=repetition_penalty,
                    verbose=False,
                )
            )
        if not results:
            raise RuntimeError("TTS model returned no batched audio segments.")

        per_seq: list[list[np.ndarray]] = [[] for _ in range(len(texts))]
        sample_rate = int(getattr(model, "sample_rate", 24000))
        for fallback_idx, r in enumerate(results):
            seq_idx = int(getattr(r, "sequence_idx", fallback_idx))
            if 0 <= seq_idx < len(texts):
                per_seq[seq_idx].append(np.asarray(r.audio, dtype=np.float32).reshape(-1))
            sr_val = getattr(r, "sample_rate", None)
            if sr_val:
                sample_rate = int(sr_val)

        audios: list[np.ndarray] = []
        for parts in per_seq:
            if not parts:
                raise RuntimeError("TTS model omitted a sequence in batch output.")
            audios.append(normalize_audio(np.concatenate(parts) if len(parts) > 1 else parts[0]))
        return audios, sample_rate

    def extract_speaker_embedding(
        self,
        model: Any,
        audio_np: np.ndarray,
        sample_rate: int,
    ) -> np.ndarray | None:
        if sample_rate != 24000:
            return None
        extractor = getattr(model, "extract_speaker_embedding", None)
        if not callable(extractor):
            return None
        if hasattr(model, "speaker_encoder") and getattr(model, "speaker_encoder") is None:
            return None
        try:
            wav = np.asarray(audio_np, dtype=np.float32).reshape(-1)
            if wav.size == 0:
                return None
            inp: Any = wav
            if type(model).__module__.startswith("mlx_audio"):
                import mlx.core as mx

                inp = mx.array(wav)
            emb = extractor(inp, sr=24000)
            if type(model).__module__.startswith("mlx_audio") and hasattr(emb, "astype"):
                import mlx.core as mx

                emb = emb.astype(mx.float32)
            vec = np.asarray(emb, dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(vec))
            if norm <= 1e-8 or not np.isfinite(norm):
                return None
            return vec / norm
        except Exception:
            return None

    def transcribe(
        self,
        audio_path: str,
        *,
        model_id: str,
        language: str | None,
        word_timestamps: bool,
    ) -> dict[str, Any]:
        import mlx_whisper

        kwargs: dict[str, Any] = {
            "path_or_hf_repo": model_id,
            "word_timestamps": word_timestamps,
        }
        if word_timestamps:
            kwargs["condition_on_previous_text"] = False
            kwargs["hallucination_silence_threshold"] = 1.5
        if language:
            kwargs["language"] = language
        return mlx_whisper.transcribe(audio_path, **kwargs)
