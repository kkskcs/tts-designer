"""TTS synthesis and Whisper word-timestamp alignment engine."""

from __future__ import annotations

import asyncio
import base64
import tempfile
import threading
import time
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
    stitch_audio_chunks,
)
from tts_designer.chunking import TextChunk, chunk_text, count_words
from tts_designer.config import Settings
from tts_designer.manager import ModelManager
from tts_designer.runtime_settings import recommended_max_batch_size
from tts_designer.schemas import (
    SpeechRequest,
    SpeechWithTimingsRequest,
    SpeechWithTimingsResponse,
    WordTiming,
)
from tts_designer.text_norm import normalize_tts_text
from tts_designer.voices import (
    PAUSE_PRESET_VALUES,
    SAMPLING_PRESET_VALUES,
    VoiceConfigurationError,
    VoiceProfile,
    VoiceRegistry,
)

VOICE_DESIGN_MAX_WORDS = 40


class SynthesisCancelledError(RuntimeError):
    """Raised when a synthesis job is cooperatively cancelled."""


@dataclass
class ChunkProgressCallbacks:
    """Optional hooks invoked from the synthesis worker thread for multi-chunk jobs."""

    on_planned: Callable[[list[str]], None] | None = None
    on_batch_started: Callable[[list[int]], None] | None = None
    on_chunk_done: Callable[[int, np.ndarray, int, float | None], None] | None = None


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise SynthesisCancelledError("Speech synthesis cancelled.")


def _find_last_audible_sec(
    audio_np: np.ndarray,
    sample_rate: int,
    *,
    threshold_db: float = -45.0,
    frame_ms: float = 20.0,
) -> float | None:
    """Return the end timestamp (sec) of the last non-silent frame in audio_np."""
    if sample_rate <= 0:
        return None
    mono = np.asarray(audio_np, dtype=np.float32).reshape(-1)
    if mono.size == 0:
        return None
    peak = float(np.max(np.abs(mono)))
    if peak <= 1e-6:
        return None
    amp_thresh = max(1e-4, peak * (10.0 ** (threshold_db / 20.0)))
    frame_len = max(1, int(round(sample_rate * frame_ms / 1000.0)))
    total_dur = mono.size / float(sample_rate)
    num_frames = (mono.size + frame_len - 1) // frame_len
    for idx in range(num_frames - 1, -1, -1):
        start_i = idx * frame_len
        end_i = min(mono.size, start_i + frame_len)
        if float(np.max(np.abs(mono[start_i:end_i]))) >= amp_thresh:
            return min(total_dur, end_i / float(sample_rate))
    return None


def _slice_peak_ratio(
    mono: np.ndarray,
    sample_rate: int,
    start_sec: float,
    end_sec: float,
    overall_peak: float,
) -> float:
    """Return local peak amplitude relative to overall_peak over [start_sec, end_sec]."""
    if mono.size == 0 or sample_rate <= 0 or overall_peak <= 1e-6:
        return 0.0
    s_idx = max(0, min(mono.size, int(round(start_sec * sample_rate))))
    e_idx = max(s_idx + 1, min(mono.size, int(round(end_sec * sample_rate))))
    if s_idx >= mono.size:
        return 0.0
    return float(np.max(np.abs(mono[s_idx:e_idx]))) / overall_peak


def _build_chunk_batches(
    text_chunks: list[TextChunk],
    *,
    batch_size: int,
    max_words: int,
    dynamic_batch: bool,
    max_batch_size: int | None = None,
) -> list[list[tuple[int, TextChunk]]]:
    """Group length-sorted chunks into fixed or word-budgeted dynamic batches."""
    ordered = sorted(
        enumerate(text_chunks),
        key=lambda pair: (count_words(pair[1].text), pair[0]),
    )
    if not dynamic_batch or batch_size <= 1:
        return [ordered[i : i + batch_size] for i in range(0, len(ordered), batch_size)]

    resolved_max = (
        int(max_batch_size)
        if max_batch_size is not None
        else recommended_max_batch_size()
    )
    cap = max(batch_size, resolved_max)
    word_budget = max(1, batch_size) * max(1, max_words)
    batches: list[list[tuple[int, TextChunk]]] = []
    cur: list[tuple[int, TextChunk]] = []
    cur_max_w = 0
    for idx, tc in ordered:
        w = max(1, count_words(tc.text))
        next_count = len(cur) + 1
        next_max_w = max(cur_max_w, w)
        fits = (next_count <= batch_size) or (
            next_count <= cap and next_count * next_max_w <= word_budget
        )
        if cur and not fits:
            batches.append(cur)
            cur = [(idx, tc)]
            cur_max_w = w
        else:
            cur.append((idx, tc))
            cur_max_w = next_max_w
    if cur:
        batches.append(cur)
    return batches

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
    chunk_count: int = 1
    generation_time_sec: float | None = None
    request_params: dict[str, Any] | None = None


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

    def _generate_single_chunk(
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

    def _can_batch_generate(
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

    def _generate_chunk_batch(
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

    def _synthesize_sync(
        self,
        request: SpeechRequest,
        profile: VoiceProfile,
        cancel_event: threading.Event | None = None,
        chunk_callbacks: ChunkProgressCallbacks | None = None,
    ) -> SynthesisResult:
        started_at = time.monotonic()
        _check_cancelled(cancel_event)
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

        if profile.mode == "voice_design":
            vd_words = count_words(synth_text)
            if vd_words > VOICE_DESIGN_MAX_WORDS:
                raise VoiceConfigurationError(
                    f"Voice Design is limited to {VOICE_DESIGN_MAX_WORDS} words for auditioning (got {vd_words}). "
                    "For long scripts, save the voice as a Clone profile first."
                )

        model = self._manager.get_tts_model(model_id)
        _check_cancelled(cancel_event)

        eff_auto_chunk = bool(
            request.auto_chunk if request.auto_chunk is not None else self._settings.auto_chunk
        )
        eff_dynamic_batch = bool(
            request.dynamic_batch
            if request.dynamic_batch is not None
            else self._settings.dynamic_batch
        )
        eff_max_words = int(
            request.chunk_max_words
            if request.chunk_max_words is not None
            else self._settings.chunk_max_words
        )
        eff_batch_size = max(
            1,
            int(
                request.chunk_batch_size
                if request.chunk_batch_size is not None
                else self._settings.chunk_batch_size
            ),
        )
        raw_max_batch = (
            request.chunk_max_batch_size
            if request.chunk_max_batch_size is not None
            else self._settings.chunk_max_batch_size
        )
        eff_max_batch_size = max(
            eff_batch_size,
            int(raw_max_batch)
            if raw_max_batch is not None
            else recommended_max_batch_size(),
        )
        eff_crossfade_sec = float(
            request.crossfade_ms
            if request.crossfade_ms is not None
            else self._settings.crossfade_ms
        ) / 1000.0
        request_pause_cfg = PAUSE_PRESET_VALUES.get(request.pause_preset or "")
        profile_pause_cfg = PAUSE_PRESET_VALUES.get(profile.pause_preset or "")

        def _resolve_pause_ms(request_val: int | None, key: str) -> int:
            if request_val is not None:
                return int(request_val)
            if request_pause_cfg is not None and key in request_pause_cfg:
                return int(request_pause_cfg[key])
            if profile_pause_cfg is not None and key in profile_pause_cfg:
                return int(profile_pause_cfg[key])
            return int(getattr(self._settings, key))

        eff_sent_ms = _resolve_pause_ms(request.sentence_pause_ms, "sentence_pause_ms")
        eff_para_ms = _resolve_pause_ms(request.paragraph_pause_ms, "paragraph_pause_ms")
        eff_sentence_pause_sec = float(eff_sent_ms) / 1000.0
        eff_paragraph_pause_sec = float(eff_para_ms) / 1000.0

        text_chunks = (
            chunk_text(
                synth_text,
                max_words=eff_max_words,
            )
            if (eff_auto_chunk and profile.mode != "voice_design")
            else [TextChunk(text=synth_text, break_after="none")]
        )
        if not text_chunks:
            text_chunks = [TextChunk(text=synth_text, break_after="none")]

        speaker_similarity: float | None = None
        temperature = float(_resolve_opt(request.temperature, "temperature"))
        top_p = float(_resolve_opt(request.top_p, "top_p"))
        repetition_penalty = float(
            _resolve_opt(request.repetition_penalty, "repetition_penalty")
        )

        instruct: str | None = None
        ref_path: Path | None = None
        if profile.mode == "custom_voice":
            instruct = request.instructions if request.instructions is not None else profile.instruct
        elif profile.mode == "voice_design":
            instruct = (
                request.instructions.strip()
                if request.instructions is not None and request.instructions.strip()
                else (profile.instruct or "")
            )
        else:
            ref_path = self._registry.resolve_ref_audio_path(profile.ref_audio or "", profile.name)

        total_chunks = len(text_chunks)
        if total_chunks == 1:
            self._manager.set_activity(
                "synthesizing",
                f"Synthesizing speech ({profile.name} · {profile.mode})",
                model_id=model_id,
                log=True,
            )
            audio_np, sample_rate = self._generate_single_chunk(
                model,
                profile,
                text=text_chunks[0].text,
                language=language,
                instruct=instruct,
                ref_path=ref_path,
                temperature=temperature,
                top_p=top_p,
                repetition_penalty=repetition_penalty,
            )
            _check_cancelled(cancel_event)
            if profile.mode == "clone" and ref_path is not None:
                speaker_similarity = self._compute_clone_similarity(
                    model, model_id, ref_path, audio_np, sample_rate
                )
                if speaker_similarity is not None:
                    self._manager.log_event(
                        f"Clone speaker similarity: {speaker_similarity * 100:.1f}%",
                        stage="synthesizing",
                    )
        else:
            use_batch = eff_batch_size > 1 and self._can_batch_generate(
                model, profile, ref_path=ref_path, instruct=instruct
            )
            batches = (
                _build_chunk_batches(
                    text_chunks,
                    batch_size=eff_batch_size,
                    max_words=eff_max_words,
                    dynamic_batch=eff_dynamic_batch,
                    max_batch_size=eff_max_batch_size,
                )
                if use_batch
                else []
            )
            batch_note = (
                f" · {'dynamic batch ≤' + str(eff_max_batch_size) if eff_dynamic_batch else 'fixed batch ' + str(eff_batch_size)} ({len(batches)} runs)"
                if use_batch
                else ""
            )
            self._manager.log_event(
                f"Splitting text into {total_chunks} chunks (max {eff_max_words} words, pause {eff_sent_ms}/{eff_para_ms}ms{batch_note})",
                stage="synthesizing",
            )
            if chunk_callbacks is not None and chunk_callbacks.on_planned is not None:
                chunk_callbacks.on_planned([tc.text for tc in text_chunks])
            audio_parts: list[np.ndarray] = []
            chunk_sims: list[tuple[float, int]] = []
            sample_rate = int(getattr(model, "sample_rate", 24000))

            if use_batch:
                audio_parts_slots: list[np.ndarray | None] = [None] * total_chunks
                done_chunks = 0
                for batch_slice in batches:
                    _check_cancelled(cancel_event)
                    batch_end = done_chunks + len(batch_slice)
                    label = (
                        f"Synthesizing chunk {done_chunks + 1}/{total_chunks}"
                        if len(batch_slice) == 1
                        else f"Synthesizing chunks {done_chunks + 1}-{batch_end}/{total_chunks}"
                    )
                    self._manager.set_activity(
                        "synthesizing",
                        f"{label} ({profile.name} · {profile.mode})",
                        model_id=model_id,
                        progress=(done_chunks / total_chunks) * 100.0,
                    )
                    if chunk_callbacks is not None and chunk_callbacks.on_batch_started is not None:
                        chunk_callbacks.on_batch_started([orig_idx for orig_idx, _ in batch_slice])
                    if len(batch_slice) == 1:
                        part_audio, part_sr = self._generate_single_chunk(
                            model,
                            profile,
                            text=batch_slice[0][1].text,
                            language=language,
                            instruct=instruct,
                            ref_path=ref_path,
                            temperature=temperature,
                            top_p=top_p,
                            repetition_penalty=repetition_penalty,
                        )
                        batch_audios = [part_audio]
                    else:
                        batch_audios, part_sr = self._generate_chunk_batch(
                            model,
                            profile,
                            texts=[tc.text for _, tc in batch_slice],
                            language=language,
                            instruct=instruct,
                            ref_path=ref_path,
                            temperature=temperature,
                            top_p=top_p,
                            repetition_penalty=repetition_penalty,
                        )
                    sample_rate = part_sr
                    _check_cancelled(cancel_event)
                    for (orig_idx, _tc), part_audio in zip(batch_slice, batch_audios, strict=True):
                        audio_parts_slots[orig_idx] = part_audio
                        sim: float | None = None
                        if profile.mode == "clone" and ref_path is not None:
                            sim = self._compute_clone_similarity(
                                model, model_id, ref_path, part_audio, part_sr
                            )
                            if sim is not None:
                                chunk_sims.append((sim, len(part_audio)))
                        if chunk_callbacks is not None and chunk_callbacks.on_chunk_done is not None:
                            chunk_callbacks.on_chunk_done(orig_idx, part_audio, part_sr, sim)
                    done_chunks = batch_end
                audio_parts = [p for p in audio_parts_slots if p is not None]
            else:
                for idx, tc in enumerate(text_chunks, 1):
                    _check_cancelled(cancel_event)
                    self._manager.set_activity(
                        "synthesizing",
                        f"Synthesizing chunk {idx}/{total_chunks} ({profile.name} · {profile.mode})",
                        model_id=model_id,
                        progress=((idx - 1) / total_chunks) * 100.0,
                    )
                    if chunk_callbacks is not None and chunk_callbacks.on_batch_started is not None:
                        chunk_callbacks.on_batch_started([idx - 1])
                    part_audio, part_sr = self._generate_single_chunk(
                        model,
                        profile,
                        text=tc.text,
                        language=language,
                        instruct=instruct,
                        ref_path=ref_path,
                        temperature=temperature,
                        top_p=top_p,
                        repetition_penalty=repetition_penalty,
                    )
                    sample_rate = part_sr
                    _check_cancelled(cancel_event)
                    audio_parts.append(part_audio)
                    sim = None
                    if profile.mode == "clone" and ref_path is not None:
                        sim = self._compute_clone_similarity(
                            model, model_id, ref_path, part_audio, part_sr
                        )
                        if sim is not None:
                            chunk_sims.append((sim, len(part_audio)))
                    if chunk_callbacks is not None and chunk_callbacks.on_chunk_done is not None:
                        chunk_callbacks.on_chunk_done(idx - 1, part_audio, part_sr, sim)

            if chunk_sims:
                total_weight = sum(w for _, w in chunk_sims)
                if total_weight > 0:
                    weighted_avg = sum(s * w for s, w in chunk_sims) / float(total_weight)
                    speaker_similarity = round(weighted_avg, 4)
                    min_sim = min(s for s, _ in chunk_sims)
                    self._manager.log_event(
                        f"Clone speaker similarity: {speaker_similarity * 100:.1f}% (min {min_sim * 100:.1f}% across {len(chunk_sims)} chunks)",
                        stage="synthesizing",
                    )

            _check_cancelled(cancel_event)
            self._manager.set_activity(
                "synthesizing",
                f"Stitching {total_chunks} audio chunks...",
                model_id=model_id,
                progress=100.0,
                log=True,
            )
            audio_np = stitch_audio_chunks(
                audio_parts,
                sample_rate,
                break_kinds=[tc.break_after for tc in text_chunks],
                crossfade_sec=eff_crossfade_sec,
                sentence_pause_sec=eff_sentence_pause_sec,
                paragraph_pause_sec=eff_paragraph_pause_sec,
            )

        _check_cancelled(cancel_event)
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
        elif request.target_lufs is not None:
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

        _check_cancelled(cancel_event)
        self._manager.set_activity(
            "encoding",
            f"Encoding audio ({request.response_format.upper()})",
            model_id=model_id,
        )
        encoded_bytes = encode_audio(audio_np, sample_rate, request.response_format)
        _check_cancelled(cancel_event)
        dur = duration_seconds(audio_np, sample_rate)
        self._manager.log_event(
            f"Speech generated ({dur:.2f}s · {request.response_format.upper()})",
            stage="encoding",
        )

        generation_time_sec = round(time.monotonic() - started_at, 3)
        request_params: dict[str, Any] = {
            "model_id": model_id,
            "voice_mode": profile.mode,
            "language": language,
            "speed": float(request.speed),
            "response_format": request.response_format,
            "sampling_preset": request.sampling_preset or profile.sampling_preset,
            "temperature": temperature,
            "top_p": top_p,
            "repetition_penalty": repetition_penalty,
            "pause_preset": request.pause_preset or profile.pause_preset,
            "sentence_pause_ms": eff_sent_ms,
            "paragraph_pause_ms": eff_para_ms,
            "normalize_text": eff_normalize,
            "trim_silence": eff_trim,
            "normalize_loudness": eff_loudnorm,
            "target_lufs": eff_lufs if eff_loudnorm else None,
            "auto_chunk": eff_auto_chunk,
            "dynamic_batch": eff_dynamic_batch,
            "chunk_max_words": eff_max_words,
            "chunk_batch_size": eff_batch_size,
            "chunk_max_batch_size": eff_max_batch_size,
            "crossfade_ms": int(round(eff_crossfade_sec * 1000)),
            "chunk_count": total_chunks,
        }
        return SynthesisResult(
            audio_np=audio_np,
            encoded_bytes=encoded_bytes,
            audio_format=request.response_format,
            sample_rate=sample_rate,
            duration_sec=dur,
            voice=profile.name,
            language=language,
            speaker_similarity=speaker_similarity,
            chunk_count=total_chunks,
            generation_time_sec=generation_time_sec,
            request_params=request_params,
        )

    def _align_words_sync(
        self,
        audio_np: np.ndarray,
        sample_rate: int,
        whisper_language: str | None,
        cancel_event: threading.Event | None = None,
    ) -> list[WordTiming]:
        _check_cancelled(cancel_event)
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
                "condition_on_previous_text": False,
                "hallucination_silence_threshold": 1.5,
            }
            if whisper_language:
                kwargs["language"] = whisper_language

            raw = self._transcriber(str(tmp_path), **kwargs)
            self._manager.mark_whisper_used()
            _check_cancelled(cancel_event)
        finally:
            tmp_path.unlink(missing_ok=True)

        mono = np.asarray(audio_np, dtype=np.float32).reshape(-1)
        total_dur = duration_seconds(audio_np, sample_rate)
        overall_peak = float(np.max(np.abs(mono))) if mono.size > 0 else 0.0
        last_audible_sec = _find_last_audible_sec(audio_np, sample_rate)
        tail_cutoff = (
            min(total_dur, last_audible_sec + 0.15)
            if last_audible_sec is not None
            else total_dur
        )

        kept: list[tuple[WordTiming, float | None]] = []
        filtered_count = 0
        for segment in raw.get("segments", []):
            comp_ratio = segment.get("compression_ratio")
            no_speech_prob = segment.get("no_speech_prob")
            avg_logprob = segment.get("avg_logprob")
            seg_words = segment.get("words", []) or []

            is_hallucinated_seg = False
            if comp_ratio is not None and float(comp_ratio) > 2.4:
                is_hallucinated_seg = True
            elif no_speech_prob is not None and float(no_speech_prob) >= 0.85:
                is_hallucinated_seg = True
            elif (
                no_speech_prob is not None
                and float(no_speech_prob) >= 0.6
                and avg_logprob is not None
                and float(avg_logprob) < -1.0
            ):
                is_hallucinated_seg = True

            if is_hallucinated_seg:
                filtered_count += sum(
                    1 for item in seg_words if str(item.get("word", "")).strip()
                )
                continue

            for item in seg_words:
                word = str(item.get("word", "")).strip()
                if not word:
                    continue
                raw_start = float(item.get("start", 0.0))
                raw_end = float(item.get("end", raw_start))
                if raw_start >= total_dur or (
                    last_audible_sec is not None and raw_start >= tail_cutoff
                ):
                    filtered_count += 1
                    continue
                clamped_start = round(max(0.0, min(raw_start, total_dur)), 3)
                clamped_end = round(max(clamped_start, min(raw_end, total_dur)), 3)
                prob_raw = item.get("probability")
                prob = float(prob_raw) if prob_raw is not None else None
                kept.append(
                    (
                        WordTiming(
                            word=word,
                            start=clamped_start,
                            end=clamped_end,
                        ),
                        prob,
                    )
                )

        while kept:
            wt, prob = kept[-1]
            if (
                prob is not None
                and prob < 0.15
                and _slice_peak_ratio(mono, sample_rate, wt.start, wt.end, overall_peak) < 0.02
            ):
                kept.pop()
                filtered_count += 1
            else:
                break

        words = [wt for wt, _prob in kept]
        if filtered_count > 0:
            self._manager.log_event(
                f"Extracted timestamps ({len(words)} words, filtered {filtered_count} trailing/noise)",
                stage="aligning_whisper",
            )
        else:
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

    async def synthesize(
        self,
        request: SpeechRequest,
        *,
        cancel_event: threading.Event | None = None,
        cancel_waiter: asyncio.Event | None = None,
        on_acquire: Callable[[], None] | None = None,
        chunk_callbacks: ChunkProgressCallbacks | None = None,
    ) -> SynthesisResult:
        """Synthesize speech audio bytes."""
        _check_cancelled(cancel_event)
        profile = self._resolve_request_profile(request)
        try:
            async with self._manager.inference_session(
                cancel_waiter=cancel_waiter,
                on_acquire=on_acquire,
            ):
                return await self._manager.run_in_worker(
                    self._synthesize_sync,
                    request,
                    profile,
                    cancel_event,
                    chunk_callbacks,
                )
        except asyncio.CancelledError as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise SynthesisCancelledError("Speech synthesis cancelled.") from exc
            raise

    async def synthesize_with_timings(
        self,
        request: SpeechWithTimingsRequest,
        *,
        cancel_event: threading.Event | None = None,
        cancel_waiter: asyncio.Event | None = None,
        on_acquire: Callable[[], None] | None = None,
        chunk_callbacks: ChunkProgressCallbacks | None = None,
    ) -> SpeechWithTimingsResponse:
        """Synthesize speech and extract Whisper word-level timestamps."""
        started_at = time.monotonic()
        _check_cancelled(cancel_event)
        profile = self._resolve_request_profile(request)
        try:
            async with self._manager.inference_session(
                cancel_waiter=cancel_waiter,
                on_acquire=on_acquire,
            ):
                synth: SynthesisResult = await self._manager.run_in_worker(
                    self._synthesize_sync,
                    request,
                    profile,
                    cancel_event,
                    chunk_callbacks,
                )
                _check_cancelled(cancel_event)
                whisper_lang = request.whisper_language
                if whisper_lang is None:
                    whisper_lang = LANGUAGE_TO_WHISPER.get(synth.language.strip().lower())
                words: list[WordTiming] = await self._manager.run_in_worker(
                    self._align_words_sync,
                    synth.audio_np,
                    synth.sample_rate,
                    whisper_lang,
                    cancel_event,
                )
        except asyncio.CancelledError as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise SynthesisCancelledError("Speech synthesis cancelled.") from exc
            raise

        total_gen_time = round(time.monotonic() - started_at, 3)
        req_params = dict(synth.request_params) if synth.request_params else {}
        if whisper_lang:
            req_params["whisper_language"] = whisper_lang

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
            chunk_count=synth.chunk_count,
            generation_time_sec=total_gen_time,
            request_params=req_params,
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
