"""TTS synthesis and Whisper word-timestamp alignment engine."""

from __future__ import annotations

import base64
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from tts_designer.audio import (
    AudioFormat,
    apply_postprocess,
    apply_speed,
    convert_to_reference_wav,
    duration_seconds,
    encode_audio,
    normalize_audio,
)
from tts_designer.config import Settings
from tts_designer.manager import ModelManager
from tts_designer.schemas import (
    SpeechRequest,
    SpeechWithTimingsRequest,
    SpeechWithTimingsResponse,
    WordTiming,
)
from tts_designer.text_norm import normalize_tts_text
from tts_designer.voices import (
    SAMPLING_PRESET_VALUES,
    VoiceConfigurationError,
    VoiceProfile,
    VoiceRegistry,
)

LANGUAGE_TO_WHISPER: dict[str, str | None] = {
    "korean": "ko",
    "ko": "ko",
    "english": "en",
    "en": "en",
    "japanese": "ja",
    "ja": "ja",
    "chinese": "zh",
    "zh": "zh",
    "french": "fr",
    "fr": "fr",
    "german": "de",
    "de": "de",
    "spanish": "es",
    "es": "es",
    "auto": None,
}


def _default_transcriber(audio_path: str, **kwargs: Any) -> dict[str, Any]:
    import mlx_whisper

    return mlx_whisper.transcribe(audio_path, **kwargs)


@dataclass(frozen=True)
class SynthesisResult:
    """In-memory synthesized audio plus metadata."""

    audio_np: np.ndarray
    encoded_bytes: bytes
    audio_format: AudioFormat
    sample_rate: int
    duration_sec: float
    voice: str
    language: str
    speaker_similarity: float | None = None


class TTSEngine:
    """Coordinates voice resolution, Qwen3-TTS synthesis, and Whisper alignment."""

    def __init__(
        self,
        settings: Settings,
        manager: ModelManager,
        registry: VoiceRegistry,
        transcriber: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self._settings = settings
        self._manager = manager
        self._registry = registry
        self._use_hf_prefetch = transcriber is None
        self._transcriber = transcriber or _default_transcriber
        self._ref_emb_cache: dict[tuple[str, float, str], np.ndarray] = {}

    def _select_model_id(self, profile: VoiceProfile, requested_model: str) -> str:
        if profile.model:
            return profile.model
        if "/" in requested_model:
            return requested_model
        if profile.mode == "clone":
            return self._settings.tts_base_model
        if profile.mode == "voice_design":
            return self._settings.tts_voice_design_model
        return self._settings.tts_custom_voice_model

    def _extract_speaker_embedding(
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

    def _get_ref_speaker_embedding(
        self,
        model: Any,
        model_id: str,
        ref_path: Path,
    ) -> np.ndarray | None:
        try:
            mtime = ref_path.stat().st_mtime
        except OSError:
            return None
        cache_key = (str(ref_path), mtime, model_id)
        cached = self._ref_emb_cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            ref_audio, ref_sr = sf.read(str(ref_path), dtype="float32")
        except Exception:
            return None
        if getattr(ref_audio, "ndim", 1) > 1:
            ref_audio = ref_audio.mean(axis=1)
        vec = self._extract_speaker_embedding(model, ref_audio, int(ref_sr))
        if vec is not None:
            if len(self._ref_emb_cache) >= 64:
                self._ref_emb_cache.pop(next(iter(self._ref_emb_cache)))
            self._ref_emb_cache[cache_key] = vec
        return vec

    def _compute_clone_similarity(
        self,
        model: Any,
        model_id: str,
        ref_path: Path,
        gen_audio: np.ndarray,
        sample_rate: int,
    ) -> float | None:
        ref_emb = self._get_ref_speaker_embedding(model, model_id, ref_path)
        if ref_emb is None:
            return None
        gen_emb = self._extract_speaker_embedding(model, gen_audio, sample_rate)
        if gen_emb is None or gen_emb.shape != ref_emb.shape:
            return None
        raw_cos = float(np.clip(np.dot(ref_emb, gen_emb), -1.0, 1.0))
        if not np.isfinite(raw_cos):
            return None
        sim = float(max(0.0, raw_cos) ** 20)
        return round(sim, 4)

    def _synthesize_sync(self, request: SpeechRequest, profile: VoiceProfile) -> SynthesisResult:
        model_id = self._select_model_id(profile, request.model)
        language = request.language or profile.language or self._settings.default_language
        request_preset_cfg = SAMPLING_PRESET_VALUES.get(request.sampling_preset or "")
        profile_preset_cfg = SAMPLING_PRESET_VALUES.get(profile.sampling_preset or "")

        def _resolve_opt(request_val: Any, key: str) -> Any:
            if request_val is not None:
                return request_val
            if request_preset_cfg is not None and key in request_preset_cfg:
                return request_preset_cfg[key]
            if profile_preset_cfg is not None and key in profile_preset_cfg:
                return profile_preset_cfg[key]
            return getattr(self._settings, key)

        eff_normalize = bool(_resolve_opt(request.normalize_text, "normalize_text"))
        synth_text = (
            normalize_tts_text(request.input, language) if eff_normalize else request.input
        )

        ready, reason = self._registry.is_ready(profile)
        if not ready:
            raise VoiceConfigurationError(reason or f"Voice '{profile.name}' is not ready.")

        model = self._manager.get_tts_model(model_id)
        self._manager.set_activity(
            "synthesizing",
            f"Synthesizing speech ({profile.name} · {profile.mode})",
            model_id=model_id,
            log=True,
        )

        speaker_similarity: float | None = None
        temperature = float(_resolve_opt(request.temperature, "temperature"))
        top_p = float(_resolve_opt(request.top_p, "top_p"))
        repetition_penalty = float(
            _resolve_opt(request.repetition_penalty, "repetition_penalty")
        )

        if profile.mode == "custom_voice":
            instruct = request.instructions if request.instructions is not None else profile.instruct
            results = list(
                model.generate_custom_voice(
                    text=synth_text,
                    speaker=profile.speaker,
                    language=language,
                    instruct=instruct,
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
        elif profile.mode == "voice_design":
            instruct = (
                request.instructions.strip()
                if request.instructions is not None and request.instructions.strip()
                else (profile.instruct or "")
            )
            results = list(
                model.generate_voice_design(
                    text=synth_text,
                    instruct=instruct,
                    language=language,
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
        else:
            ref_path = self._registry.resolve_ref_audio_path(profile.ref_audio or "", profile.name)

            results = list(
                model.generate(
                    text=synth_text,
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
            audio_np = normalize_audio(
                np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
            )
            sample_rate = int(
                getattr(results[0], "sample_rate", None) or getattr(model, "sample_rate", 24000)
            )
            speaker_similarity = self._compute_clone_similarity(
                model, model_id, ref_path, audio_np, sample_rate
            )
            if speaker_similarity is not None:
                self._manager.log_event(
                    f"Clone speaker similarity: {speaker_similarity * 100:.1f}%",
                    stage="synthesizing",
                )

        if abs(request.speed - 1.0) > 1e-3:
            audio_np = apply_speed(audio_np, sample_rate, request.speed)

        eff_trim = bool(
            request.trim_silence
            if request.trim_silence is not None
            else self._settings.trim_silence
        )
        eff_lufs = float(
            request.target_lufs
            if request.target_lufs is not None
            else (
                profile.target_lufs
                if profile.target_lufs is not None
                else self._settings.target_lufs
            )
        )
        if request.normalize_loudness is not None:
            eff_loudnorm = bool(request.normalize_loudness)
        elif request.target_lufs is not None or profile.target_lufs is not None:
            eff_loudnorm = True
        else:
            eff_loudnorm = bool(self._settings.normalize_loudness)
        if eff_trim or eff_loudnorm:
            ops: list[str] = []
            if eff_trim:
                ops.append("trim")
            if eff_loudnorm:
                ops.append(f"loudnorm {eff_lufs:.1f} LUFS")
            self._manager.set_activity(
                "encoding",
                f"Post-processing audio ({', '.join(ops)})",
                model_id=model_id,
                log=True,
            )
            audio_np = apply_postprocess(
                audio_np,
                sample_rate,
                trim_silence=eff_trim,
                normalize_loudness=eff_loudnorm,
                target_lufs=eff_lufs,
            )

        self._manager.set_activity(
            "encoding",
            f"Encoding audio ({request.response_format.upper()})",
            model_id=model_id,
        )
        encoded_bytes = encode_audio(audio_np, sample_rate, request.response_format)
        dur = duration_seconds(audio_np, sample_rate)
        self._manager.log_event(
            f"Speech generated ({dur:.2f}s · {request.response_format.upper()})",
            stage="encoding",
        )

        return SynthesisResult(
            audio_np=audio_np,
            encoded_bytes=encoded_bytes,
            audio_format=request.response_format,
            sample_rate=sample_rate,
            duration_sec=dur,
            voice=profile.name,
            language=language,
            speaker_similarity=speaker_similarity,
        )

    def _align_words_sync(
        self,
        audio_np: np.ndarray,
        sample_rate: int,
        whisper_language: str | None,
    ) -> list[WordTiming]:
        whisper_target = self._settings.whisper_model
        if self._use_hf_prefetch and not Path(whisper_target).exists():
            whisper_target = self._manager.ensure_model_downloaded(
                whisper_target,
                stage="downloading_whisper",
                label="Whisper model",
            )

        self._manager.set_activity(
            "aligning_whisper",
            "Extracting Whisper word timestamps...",
            model_id=self._settings.whisper_model,
            log=True,
        )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = Path(tmp.name)

        try:
            sf.write(tmp_path, audio_np, sample_rate, format="WAV", subtype="PCM_16")
            kwargs: dict[str, Any] = {
                "path_or_hf_repo": whisper_target,
                "word_timestamps": True,
            }
            if whisper_language:
                kwargs["language"] = whisper_language

            raw = self._transcriber(str(tmp_path), **kwargs)
            self._manager.mark_whisper_used()
        finally:
            tmp_path.unlink(missing_ok=True)

        words: list[WordTiming] = []
        for segment in raw.get("segments", []):
            for item in segment.get("words", []):
                word = str(item.get("word", "")).strip()
                if not word:
                    continue
                words.append(
                    WordTiming(
                        word=word,
                        start=round(float(item.get("start", 0.0)), 3),
                        end=round(float(item.get("end", 0.0)), 3),
                    )
                )
        self._manager.log_event(
            f"Extracted timestamps ({len(words)} words)",
            stage="aligning_whisper",
        )
        return words

    def _resolve_ad_hoc_voice_design(self, request: SpeechRequest) -> VoiceProfile:
        if not request.instructions or not request.instructions.strip():
            raise VoiceConfigurationError("VoiceDesign requires non-empty 'instructions'.")

        language = request.language or self._settings.default_language
        instruct = request.instructions.strip()
        lang_key = language.strip().lower()
        gender_prefixes = {
            "korean": ("한국인 남성 목소리, ", "한국인 여성 목소리, "),
            "japanese": ("日本人男性の声、", "日本人女性の声、"),
            "chinese": ("中国男性声音，", "中国女性声音，"),
        }
        male_prefix, female_prefix = gender_prefixes.get(lang_key, ("Male voice, ", "Female voice, "))

        lowered = instruct.lower()
        if request.gender == "male":
            if not any(tok in lowered or tok in instruct for tok in ("male", "남성", "남자", "男性", "男")):
                instruct = male_prefix + instruct
        elif request.gender == "female":
            if not any(tok in lowered or tok in instruct for tok in ("female", "여성", "여자", "女性", "女")):
                instruct = female_prefix + instruct

        return VoiceProfile(
            name="voice-design",
            mode="voice_design",
            gender=request.gender,
            language=language,
            instruct=instruct,
        )

    def _resolve_request_profile(self, request: SpeechRequest) -> VoiceProfile:
        if request.voice.strip().lower() in ("voice-design", "__voice_design__"):
            return self._resolve_ad_hoc_voice_design(request)
        return self._registry.resolve(request.voice)

    async def synthesize(self, request: SpeechRequest) -> SynthesisResult:
        """Synthesize speech audio bytes."""
        profile = self._resolve_request_profile(request)
        async with self._manager.inference_session():
            return await self._manager.run_in_worker(self._synthesize_sync, request, profile)

    async def synthesize_with_timings(
        self, request: SpeechWithTimingsRequest
    ) -> SpeechWithTimingsResponse:
        """Synthesize speech and extract Whisper word-level timestamps."""
        profile = self._resolve_request_profile(request)
        async with self._manager.inference_session():
            synth: SynthesisResult = await self._manager.run_in_worker(
                self._synthesize_sync, request, profile
            )
            whisper_lang = request.whisper_language
            if whisper_lang is None:
                whisper_lang = LANGUAGE_TO_WHISPER.get(synth.language.strip().lower())
            words: list[WordTiming] = await self._manager.run_in_worker(
                self._align_words_sync,
                synth.audio_np,
                synth.sample_rate,
                whisper_lang,
            )

        return SpeechWithTimingsResponse(
            audio_base64=base64.b64encode(synth.encoded_bytes).decode("ascii"),
            format=synth.audio_format,
            sample_rate=synth.sample_rate,
            duration_sec=synth.duration_sec,
            text=request.input,
            language=synth.language,
            voice=synth.voice,
            words=words,
            speaker_similarity=synth.speaker_similarity,
        )

    def _transcribe_wav_sync(self, wav_bytes: bytes, whisper_language: str | None) -> str:
        whisper_target = self._settings.whisper_model
        if self._use_hf_prefetch and not Path(whisper_target).exists():
            whisper_target = self._manager.ensure_model_downloaded(
                whisper_target,
                stage="downloading_whisper",
                label="Whisper model",
            )

        self._manager.set_activity(
            "transcribing",
            "Transcribing with Whisper...",
            model_id=self._settings.whisper_model,
            log=True,
        )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(wav_bytes)
            tmp_path = Path(tmp.name)

        try:
            kwargs: dict[str, Any] = {
                "path_or_hf_repo": whisper_target,
                "word_timestamps": False,
            }
            if whisper_language:
                kwargs["language"] = whisper_language
            raw = self._transcriber(str(tmp_path), **kwargs)
            self._manager.mark_whisper_used()
            text = str(raw.get("text", "")).strip()
            self._manager.log_event(
                f"Whisper transcription complete ({len(text)} chars)",
                stage="transcribing",
            )
            return text
        finally:
            tmp_path.unlink(missing_ok=True)

    async def transcribe_wav_bytes(
        self, wav_bytes: bytes, language: str | None = None
    ) -> str:
        """Transcribe already-normalized WAV bytes using mlx-whisper."""
        whisper_lang = LANGUAGE_TO_WHISPER.get(language.strip().lower()) if language else None
        async with self._manager.inference_session():
            return await self._manager.run_in_worker(
                self._transcribe_wav_sync, wav_bytes, whisper_lang
            )

    async def transcribe_audio(
        self,
        raw_bytes: bytes,
        filename: str = "upload.wav",
        language: str | None = None,
    ) -> tuple[str, float]:
        """Convert uploaded audio to 24kHz mono WAV and transcribe via mlx-whisper."""
        wav_bytes, dur = await self._manager.run_in_worker(
            convert_to_reference_wav, raw_bytes, filename
        )
        text = await self.transcribe_wav_bytes(wav_bytes, language=language)
        return text, dur
