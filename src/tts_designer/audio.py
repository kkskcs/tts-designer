"""Audio normalization, speed adjustment, and format encoding."""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import numpy as np
import soundfile as sf

AudioFormat = Literal["wav", "mp3", "opus", "aac", "flac", "pcm"]

MEDIA_TYPES: dict[AudioFormat, str] = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "opus": "audio/ogg",
    "aac": "audio/mp4",
    "flac": "audio/flac",
    "pcm": "audio/pcm",
}


class AudioProcessingError(RuntimeError):
    """Raised when audio encoding or speed adjustment fails."""


def normalize_audio(audio: np.ndarray) -> np.ndarray:
    """Convert audio array to contiguous 1D float32 clipped to [-1.0, 1.0]."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        raise AudioProcessingError("Generated audio is empty.")
    if not np.all(np.isfinite(arr)):
        arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
    return np.clip(arr, -1.0, 1.0)


def duration_seconds(audio: np.ndarray, sample_rate: int) -> float:
    """Return duration in seconds rounded to 3 decimal places."""
    if sample_rate <= 0:
        raise AudioProcessingError(f"Invalid sample_rate: {sample_rate}")
    return round(float(len(audio)) / float(sample_rate), 3)


def _build_atempo_filter(speed: float) -> str:
    """Build an ffmpeg atempo filter chain supporting 0.25..4.0."""
    factors: list[float] = []
    remaining = float(speed)
    while remaining > 2.0:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={f:.6f}" for f in factors)


def _run_ffmpeg(wav_bytes: bytes, output_args: list[str]) -> bytes:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise AudioProcessingError("ffmpeg is required for speed adjustment and compressed formats.")

    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "wav",
        "-i",
        "pipe:0",
        *output_args,
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=wav_bytes, capture_output=True, check=False)
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise AudioProcessingError(f"ffmpeg failed ({proc.returncode}): {stderr}")
    return proc.stdout


def _run_ffmpeg_to_file(wav_bytes: bytes, output_args: list[str], suffix: str) -> bytes:
    """Run ffmpeg writing to a seekable temp file so container/LAME headers are populated."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise AudioProcessingError("ffmpeg is required for speed adjustment and compressed formats.")

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"out{suffix}"
        cmd = [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "wav",
            "-i",
            "pipe:0",
            *output_args,
            "-y",
            str(out_path),
        ]
        proc = subprocess.run(cmd, input=wav_bytes, capture_output=True, check=False)
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise AudioProcessingError(f"ffmpeg failed ({proc.returncode}): {stderr}")
        return out_path.read_bytes()


def _to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def apply_speed(audio: np.ndarray, sample_rate: int, speed: float) -> np.ndarray:
    """Adjust speech speed without altering pitch using ffmpeg atempo."""
    if abs(speed - 1.0) <= 1e-3:
        return audio

    wav_in = _to_wav_bytes(audio, sample_rate)
    filter_expr = _build_atempo_filter(speed)
    wav_out = _run_ffmpeg(wav_in, ["-filter:a", filter_expr, "-f", "wav"])
    adjusted, _ = sf.read(io.BytesIO(wav_out), dtype="float32")
    return normalize_audio(adjusted)


def _trim_edge_silence(
    audio: np.ndarray,
    sample_rate: int,
    *,
    threshold_db: float = -50.0,
    lead_sec: float = 0.08,
    tail_sec: float = 0.15,
) -> np.ndarray:
    """Trim dead air at start/end while preserving soft tails, internal pauses, and fade margins."""
    threshold = 10.0 ** (threshold_db / 20.0)
    active = np.flatnonzero(np.abs(audio) >= threshold)
    if active.size == 0:
        return audio

    start = max(0, int(active[0]) - int(sample_rate * lead_sec))
    end = min(len(audio), int(active[-1]) + 1 + int(sample_rate * tail_sec))
    out = audio[start:end].copy()
    if out.size < 10:
        return audio

    if start > 0:
        fade_in = min(int(sample_rate * 0.01), len(out) // 4)
        if fade_in > 1:
            out[:fade_in] *= 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_in, dtype=np.float32)))
    if end < len(audio):
        fade_out = min(int(sample_rate * 0.015), len(out) // 4)
        if fade_out > 1:
            out[-fade_out:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, fade_out, dtype=np.float32)))
    return out


def apply_postprocess(
    audio: np.ndarray,
    sample_rate: int,
    *,
    trim_silence: bool = False,
    normalize_loudness: bool = False,
    target_lufs: float = -16.0,
) -> np.ndarray:
    """Optionally trim leading/trailing silence and apply EBU R128 loudness normalization."""
    if not trim_silence and not normalize_loudness:
        return audio

    out = normalize_audio(audio)
    if trim_silence:
        out = _trim_edge_silence(out, sample_rate)

    if normalize_loudness:
        lufs = float(target_lufs) if np.isfinite(target_lufs) else -16.0
        lufs = max(-36.0, min(-6.0, lufs))
        wav_in = _to_wav_bytes(out, sample_rate)
        wav_out = _run_ffmpeg(
            wav_in,
            [
                "-filter:a",
                f"loudnorm=I={lufs:.1f}:TP=-1.5:LRA=11",
                "-ar",
                str(int(sample_rate)),
                "-ac",
                "1",
                "-f",
                "wav",
            ],
        )
        processed, _ = sf.read(io.BytesIO(wav_out), dtype="float32")
        processed_arr = np.asarray(processed, dtype=np.float32).reshape(-1)
        if processed_arr.size >= 10:
            out = processed_arr

    return normalize_audio(out)


def _trim_internal_boundary(
    audio: np.ndarray,
    sample_rate: int,
    *,
    trim_start: bool,
    trim_end: bool,
    threshold_db: float = -50.0,
    lead_sec: float = 0.03,
    tail_sec: float = 0.05,
) -> np.ndarray:
    """Trim excessive dead air on joined internal edges while keeping outer edges intact."""
    if not trim_start and not trim_end:
        return audio

    threshold = 10.0 ** (threshold_db / 20.0)
    active = np.flatnonzero(np.abs(audio) >= threshold)
    if active.size == 0:
        return audio

    start = max(0, int(active[0]) - int(sample_rate * lead_sec)) if trim_start else 0
    end = min(len(audio), int(active[-1]) + 1 + int(sample_rate * tail_sec)) if trim_end else len(audio)
    if end <= start or (end - start) < 10:
        return audio

    out = audio[start:end].copy()
    if trim_start and start > 0:
        fade_in = min(int(sample_rate * 0.008), len(out) // 4)
        if fade_in > 1:
            out[:fade_in] *= 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_in, dtype=np.float32)))
    if trim_end and end < len(audio):
        fade_out = min(int(sample_rate * 0.008), len(out) // 4)
        if fade_out > 1:
            out[-fade_out:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, fade_out, dtype=np.float32)))
    return out


def stitch_audio_chunks(
    chunks: Sequence[np.ndarray],
    sample_rate: int,
    *,
    break_kinds: Sequence[str] | None = None,
    crossfade_sec: float = 0.05,
    sentence_pause_sec: float = 1.0,
    paragraph_pause_sec: float = 2.0,
    trim_internal_silence: bool = True,
) -> np.ndarray:
    """Stitch synthesized audio chunks using equal-power crossfade or natural pauses."""
    if not chunks:
        raise AudioProcessingError("No audio chunks to stitch.")
    if len(chunks) == 1:
        return normalize_audio(chunks[0])

    n_chunks = len(chunks)
    prepared: list[np.ndarray] = []
    for idx, raw in enumerate(chunks):
        norm = normalize_audio(raw)
        if trim_internal_silence:
            norm = _trim_internal_boundary(
                norm,
                sample_rate,
                trim_start=idx > 0,
                trim_end=idx < n_chunks - 1,
            )
        prepared.append(norm)

    xfade = max(0, int(round(sample_rate * max(0.0, float(crossfade_sec)))))
    out = prepared[0]
    for idx in range(n_chunks - 1):
        nxt = prepared[idx + 1]
        brk = break_kinds[idx] if break_kinds is not None and idx < len(break_kinds) else "sentence"
        if brk == "paragraph":
            pause_sec = max(0.0, float(paragraph_pause_sec))
        elif brk == "sentence":
            pause_sec = max(0.0, float(sentence_pause_sec))
        else:
            pause_sec = 0.0

        if pause_sec <= 0.0:
            n_xf = min(xfade, len(out) // 3, len(nxt) // 3)
            if n_xf > 1:
                t = np.linspace(0.0, np.pi * 0.5, n_xf, dtype=np.float32)
                blended = (out[-n_xf:] * np.cos(t)) + (nxt[:n_xf] * np.sin(t))
                out = np.concatenate([out[:-n_xf], blended, nxt[n_xf:]])
            else:
                out = np.concatenate([out, nxt])
        else:
            left = out
            right = nxt
            fade_out = min(xfade, len(left) // 4)
            if fade_out > 1:
                left = left.copy()
                left[-fade_out:] *= 0.5 * (
                    1.0 + np.cos(np.linspace(0.0, np.pi, fade_out, dtype=np.float32))
                )
            fade_in = min(xfade, len(right) // 4)
            if fade_in > 1:
                right = right.copy()
                right[:fade_in] *= 0.5 * (
                    1.0 - np.cos(np.linspace(0.0, np.pi, fade_in, dtype=np.float32))
                )
            gap = np.zeros(int(round(sample_rate * pause_sec)), dtype=np.float32)
            out = np.concatenate([left, gap, right])

    return normalize_audio(out)


def encode_audio(audio: np.ndarray, sample_rate: int, fmt: AudioFormat) -> bytes:
    """Encode normalized 1D float32 audio into the requested format."""
    norm = normalize_audio(audio)

    if fmt == "wav":
        return _to_wav_bytes(norm, sample_rate)

    if fmt == "flac":
        buf = io.BytesIO()
        sf.write(buf, norm, sample_rate, format="FLAC")
        return buf.getvalue()

    if fmt == "pcm":
        pcm_int16 = (norm * 32767.0).astype("<i2")
        return pcm_int16.tobytes()

    wav_bytes = _to_wav_bytes(norm, sample_rate)
    if fmt == "mp3":
        return _run_ffmpeg_to_file(
            wav_bytes,
            ["-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3"],
            suffix=".mp3",
        )
    if fmt == "opus":
        return _run_ffmpeg(wav_bytes, ["-c:a", "libopus", "-b:a", "48k", "-f", "ogg"])
    if fmt == "aac":
        return _run_ffmpeg_to_file(
            wav_bytes,
            ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-f", "mp4"],
            suffix=".m4a",
        )

    raise AudioProcessingError(f"Unsupported audio format: {fmt}")


def probe_encoded_duration(encoded_bytes: bytes, fmt: AudioFormat) -> float | None:
    """Measure encoded container duration via ffprobe for lossy formats (mp3/opus/aac)."""
    if not encoded_bytes or fmt not in ("mp3", "opus", "aac"):
        return None
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None

    suffix = {"mp3": ".mp3", "opus": ".ogg", "aac": ".m4a"}[fmt]
    with tempfile.TemporaryDirectory() as tmpdir:
        media_path = Path(tmpdir) / f"out{suffix}"
        media_path.write_bytes(encoded_bytes)
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    if proc.returncode != 0:
        return None
    try:
        dur = float(proc.stdout.strip())
    except (TypeError, ValueError):
        return None
    if not np.isfinite(dur) or dur <= 0.0:
        return None
    return round(dur, 3)


def _prepare_reference_audio(
    audio: np.ndarray,
    sample_rate: int,
    *,
    trim_edges: bool = True,
    target_rms_db: float = -18.0,
    max_peak_db: float = -1.5,
    max_gain_db: float = 18.0,
) -> np.ndarray:
    """Optionally trim outer dead air and apply linear RMS leveling with peak protection."""
    norm = normalize_audio(audio)
    out = norm
    if trim_edges:
        trimmed = _trim_edge_silence(
            norm, sample_rate, threshold_db=-50.0, lead_sec=0.05, tail_sec=0.15
        )
        if duration_seconds(trimmed, sample_rate) >= 0.5 or duration_seconds(norm, sample_rate) < 0.5:
            out = trimmed

    peak = float(np.max(np.abs(out)))
    if peak < 1e-4:
        return out

    active_thresh = min(10.0 ** (-45.0 / 20.0), peak * 0.1)
    active = out[np.abs(out) >= active_thresh]
    if active.size == 0:
        return out

    active_rms = float(np.sqrt(np.mean(active**2)))
    if active_rms <= 1e-6:
        return out

    target_rms = 10.0 ** (target_rms_db / 20.0)
    max_peak = 10.0 ** (max_peak_db / 20.0)
    max_gain = 10.0 ** (max_gain_db / 20.0)
    gain = min(target_rms / active_rms, max_peak / peak, max_gain)
    return normalize_audio(out * gain)


def convert_to_reference_wav(
    raw_bytes: bytes, filename: str = "upload.webm", max_duration_sec: float = 60.0
) -> tuple[bytes, float]:
    """Convert uploaded/recorded audio into mono 24kHz 16-bit PCM WAV for voice cloning."""
    if not raw_bytes:
        raise AudioProcessingError("Uploaded audio file is empty.")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise AudioProcessingError("ffmpeg is required to process reference audio.")

    suffix = Path(filename).suffix.lower()
    if not suffix or len(suffix) > 10 or not suffix[1:].isalnum():
        suffix = ".bin"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw_bytes)
        tmp_path = Path(tmp.name)

    try:
        cmd = [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(tmp_path),
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            "-f",
            "wav",
            "pipe:1",
        ]
        proc = subprocess.run(cmd, capture_output=True, check=False)
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise AudioProcessingError(f"Failed to decode reference audio ({proc.returncode}): {stderr}")
        wav_bytes = proc.stdout
    finally:
        tmp_path.unlink(missing_ok=True)

    try:
        audio, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
    except Exception as exc:
        raise AudioProcessingError(f"Converted WAV could not be read: {exc}") from exc

    prepared = _prepare_reference_audio(audio, sr, trim_edges=True)
    dur = duration_seconds(prepared, sr)
    if dur < 0.5 or dur > max_duration_sec:
        raise AudioProcessingError(
            f"Reference audio duration must be between 0.5s and {max_duration_sec:.0f}s (got {dur:.2f}s)."
        )
    return _to_wav_bytes(prepared, sr), dur


def trim_audio_to_reference_wav(
    raw_bytes: bytes,
    filename: str,
    start_sec: float,
    end_sec: float,
) -> tuple[bytes, float]:
    """Trim a segment [start_sec, end_sec] into a 24kHz mono 16-bit PCM WAV."""
    if not raw_bytes:
        raise AudioProcessingError("Source audio is empty.")
    if start_sec < 0.0 or end_sec <= start_sec:
        raise AudioProcessingError(f"Invalid clip range: start={start_sec:.2f}s, end={end_sec:.2f}s.")
    span = end_sec - start_sec
    if span < 0.5 or span > 60.0:
        raise AudioProcessingError(f"Clip length must be between 0.5s and 60.0s (got {span:.2f}s).")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise AudioProcessingError("ffmpeg is required to trim reference audio.")

    suffix = Path(filename).suffix.lower()
    if not suffix or len(suffix) > 10 or not suffix[1:].isalnum():
        suffix = ".bin"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw_bytes)
        tmp_path = Path(tmp.name)

    try:
        cmd = [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-to",
            f"{end_sec:.3f}",
            "-i",
            str(tmp_path),
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            "-af",
            "afade=t=in:st=0:d=0.01",
            "-f",
            "wav",
            "pipe:1",
        ]
        proc = subprocess.run(cmd, capture_output=True, check=False)
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise AudioProcessingError(f"Failed to trim audio ({proc.returncode}): {stderr}")
        wav_bytes = proc.stdout
    finally:
        tmp_path.unlink(missing_ok=True)

    try:
        audio, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
    except Exception as exc:
        raise AudioProcessingError(f"Trimmed WAV could not be read: {exc}") from exc

    prepared = _prepare_reference_audio(audio, sr, trim_edges=False)
    dur = duration_seconds(prepared, sr)
    if dur < 0.5 or dur > 60.0:
        raise AudioProcessingError(
            f"Trimmed audio duration must be between 0.5s and 60.0s (got {dur:.2f}s)."
        )
    return _to_wav_bytes(prepared, sr), dur
