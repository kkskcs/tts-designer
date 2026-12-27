"""Tests for audio normalization, speed adjustment, and format encoding."""

from __future__ import annotations

import numpy as np
import pytest

from tts_designer.audio import (
    AudioProcessingError,
    apply_postprocess,
    apply_speed,
    convert_to_reference_wav,
    duration_seconds,
    encode_audio,
    normalize_audio,
    probe_encoded_duration,
    trim_audio_to_reference_wav,
)


def _sine_wave(duration_sec: float = 0.5, sample_rate: int = 24000) -> np.ndarray:
    t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
    return (0.25 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)


def test_normalize_and_duration() -> None:
    arr = np.array([[2.0, -2.0, np.nan, 0.5]], dtype=np.float32)
    norm = normalize_audio(arr)
    assert norm.ndim == 1
    assert norm.tolist() == pytest.approx([1.0, -1.0, 0.0, 0.5])
    assert duration_seconds(np.zeros(24000), 24000) == 1.0


def test_empty_audio_raises() -> None:
    with pytest.raises(AudioProcessingError):
        normalize_audio(np.array([], dtype=np.float32))


@pytest.mark.parametrize("fmt", ["wav", "flac", "pcm", "mp3", "opus", "aac"])
def test_encode_all_formats(fmt: str) -> None:
    wav = _sine_wave(0.25, 24000)
    out = encode_audio(wav, 24000, fmt)  # type: ignore[arg-type]
    assert len(out) > 100
    if fmt == "wav":
        assert out[:4] == b"RIFF"
    elif fmt == "flac":
        assert out[:4] == b"fLaC"


@pytest.mark.parametrize("speed", [0.4, 2.5])
def test_apply_speed_with_atempo_chaining(speed: float) -> None:
    sr = 24000
    wav = _sine_wave(1.0, sr)
    adjusted = apply_speed(wav, sr, speed)
    expected_duration = 1.0 / speed
    actual_duration = duration_seconds(adjusted, sr)
    assert actual_duration == pytest.approx(expected_duration, abs=0.12)


def test_apply_postprocess_noop() -> None:
    wav = _sine_wave(0.4, 24000)
    out = apply_postprocess(wav, 24000, trim_silence=False, normalize_loudness=False)
    assert out is wav


def test_apply_postprocess_trim_silence() -> None:
    sr = 24000
    silence = np.zeros(int(sr * 0.6), dtype=np.float32)
    tone = _sine_wave(0.5, sr)
    padded = np.concatenate([silence, tone, silence])
    trimmed = apply_postprocess(padded, sr, trim_silence=True)
    dur = duration_seconds(trimmed, sr)
    # 0.5s tone + 0.08s lead margin + 0.15s tail margin (~0.73s), much shorter than 1.7s
    assert 0.65 <= dur <= 0.85


def test_apply_postprocess_trim_preserves_soft_tail() -> None:
    sr = 24000
    body = _sine_wave(0.4, sr)
    # Soft 200ms tail decaying down to -40 dB (0.01 amplitude), followed by 0.6s dead air
    t_tail = np.linspace(0.0, 0.2, int(sr * 0.2), endpoint=False)
    env = np.linspace(0.25, 0.01, t_tail.size, dtype=np.float32)
    soft_tail = (env * np.sin(2.0 * np.pi * 440.0 * t_tail)).astype(np.float32)
    dead_air = np.zeros(int(sr * 0.6), dtype=np.float32)
    clip = np.concatenate([body, soft_tail, dead_air])

    trimmed = apply_postprocess(clip, sr, trim_silence=True)
    dur = duration_seconds(trimmed, sr)
    # Must preserve the full 0.6s speech + 0.15s tail margin (~0.75s), never cutting the -40dB tail
    assert 0.68 <= dur <= 0.85


def test_apply_postprocess_trim_all_silence_does_not_crash() -> None:
    sr = 24000
    silent = np.zeros(int(sr * 0.5), dtype=np.float32)
    out = apply_postprocess(silent, sr, trim_silence=True, normalize_loudness=True)
    assert out.size > 0
    assert np.all(np.isfinite(out))


def test_apply_postprocess_loudness_normalization() -> None:
    sr = 24000
    t = np.linspace(0.0, 1.5, int(sr * 1.5), endpoint=False)
    quiet = (0.02 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    normed = apply_postprocess(quiet, sr, normalize_loudness=True, target_lufs=-16.0)
    assert duration_seconds(normed, sr) == pytest.approx(1.5, abs=0.05)
    quiet_rms = float(np.sqrt(np.mean(quiet**2)))
    normed_rms = float(np.sqrt(np.mean(normed**2)))
    assert normed_rms > quiet_rms * 3.0
    assert float(np.max(np.abs(normed))) <= 1.0


def test_apply_postprocess_combined_trim_and_loudnorm() -> None:
    sr = 24000
    silence = np.zeros(int(sr * 0.5), dtype=np.float32)
    t = np.linspace(0.0, 0.8, int(sr * 0.8), endpoint=False)
    quiet_tone = (0.03 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    padded = np.concatenate([silence, quiet_tone, silence])
    out = apply_postprocess(
        padded,
        sr,
        trim_silence=True,
        normalize_loudness=True,
        target_lufs=-16.0,
    )
    dur = duration_seconds(out, sr)
    assert 0.95 <= dur <= 1.15
    assert float(np.sqrt(np.mean(out**2))) > float(np.sqrt(np.mean(quiet_tone**2))) * 2.0


def test_encode_mp3_cbr_header_and_accurate_duration(tmp_path) -> None:
    import json
    import subprocess

    sr = 24000
    tone = _sine_wave(1.0, sr)
    silence = np.zeros(int(sr * 2.0), dtype=np.float32)
    clip = np.concatenate([tone, silence, tone, silence])

    out = encode_audio(clip, sr, "mp3")
    assert b"Info" in out[:4096] or b"Xing" in out[:4096]

    mp3_path = tmp_path / "out.mp3"
    mp3_path.write_bytes(out)
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate",
            "-of",
            "json",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    fmt_info = json.loads(proc.stdout)["format"]
    assert float(fmt_info["duration"]) == pytest.approx(6.0, abs=0.15)
    assert 120000 <= int(fmt_info["bit_rate"]) <= 136000


@pytest.mark.parametrize("fmt", ["wav", "flac", "mp3", "opus", "aac"])
def test_encode_all_browser_formats_accurate_duration(tmp_path, fmt: str) -> None:
    import json
    import subprocess

    sr = 24000
    tone = _sine_wave(1.0, sr)
    silence = np.zeros(int(sr * 2.0), dtype=np.float32)
    clip = np.concatenate([tone, silence, tone, silence])

    out = encode_audio(clip, sr, fmt)  # type: ignore[arg-type]
    if fmt == "aac":
        assert b"ftyp" in out[:32]

    ext = "m4a" if fmt == "aac" else fmt
    media_path = tmp_path / f"out.{ext}"
    media_path.write_bytes(out)
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_name",
            "-of",
            "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    probe = json.loads(proc.stdout)
    assert float(probe["format"]["duration"]) == pytest.approx(6.0, abs=0.15)
    if fmt == "aac":
        assert probe["streams"][0]["codec_name"] == "aac"


def test_convert_to_reference_wav_levels_quiet_audio_and_trims_edges() -> None:
    import io
    import soundfile as sf

    sr = 24000
    silence = np.zeros(int(sr * 0.6), dtype=np.float32)
    t = np.linspace(0.0, 1.0, sr, endpoint=False)
    quiet = (0.02 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    padded = np.concatenate([silence, quiet, silence])

    buf = io.BytesIO()
    sf.write(buf, padded, sr, format="WAV", subtype="PCM_16")
    out_bytes, dur = convert_to_reference_wav(buf.getvalue(), "quiet.wav")
    assert 1.10 <= dur <= 1.35

    out_audio, out_sr = sf.read(io.BytesIO(out_bytes), dtype="float32")
    assert out_sr == sr
    quiet_rms = float(np.sqrt(np.mean(quiet**2)))
    out_rms = float(np.sqrt(np.mean(out_audio**2)))
    assert out_rms > quiet_rms * 5.0
    assert float(np.max(np.abs(out_audio))) <= 0.86


def test_probe_encoded_duration_matches_mp3_ffprobe() -> None:
    sr = 24000
    wav = _sine_wave(1.0, sr)
    wav_bytes = encode_audio(wav, sr, "wav")
    mp3_bytes = encode_audio(wav, sr, "mp3")

    assert probe_encoded_duration(wav_bytes, "wav") is None
    probed = probe_encoded_duration(mp3_bytes, "mp3")
    assert probed is not None
    assert probed >= 1.0
    assert probed <= 1.15


def test_trim_audio_to_reference_wav_levels_without_changing_span() -> None:
    import io
    import soundfile as sf

    sr = 24000
    t = np.linspace(0.0, 3.0, sr * 3, endpoint=False)
    quiet = (0.02 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)

    buf = io.BytesIO()
    sf.write(buf, quiet, sr, format="WAV", subtype="PCM_16")
    out_bytes, dur = trim_audio_to_reference_wav(buf.getvalue(), "quiet.wav", 0.5, 2.0)
    assert dur == pytest.approx(1.5, abs=0.02)

    out_audio, out_sr = sf.read(io.BytesIO(out_bytes), dtype="float32")
    assert out_sr == sr
    quiet_rms = float(np.sqrt(np.mean(quiet**2)))
    out_rms = float(np.sqrt(np.mean(out_audio**2)))
    assert out_rms > quiet_rms * 5.0
    assert float(np.max(np.abs(out_audio))) <= 0.86


def test_probe_encoded_duration_matches_mp3_ffprobe() -> None:
    sr = 24000
    wav = _sine_wave(1.0, sr)
    wav_bytes = encode_audio(wav, sr, "wav")
    mp3_bytes = encode_audio(wav, sr, "mp3")

    assert probe_encoded_duration(wav_bytes, "wav") is None
    probed = probe_encoded_duration(mp3_bytes, "mp3")
    assert probed is not None
    assert probed >= 1.0
    assert probed <= 1.15
