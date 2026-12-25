"""Tests for audio normalization, speed adjustment, and format encoding."""

from __future__ import annotations

import numpy as np
import pytest

from tts_designer.audio import (
    AudioProcessingError,
    apply_speed,
    duration_seconds,
    encode_audio,
    normalize_audio,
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
