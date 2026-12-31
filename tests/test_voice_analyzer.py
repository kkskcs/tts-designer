"""Unit tests for skills/tts-voice-scout/scripts/analyze_voice.py."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

REPO_ROOT = Path(__file__).resolve().parent.parent
SCOUT_SCRIPT = REPO_ROOT / "skills" / "tts-voice-scout" / "scripts" / "analyze_voice.py"
STREET_SYMLINK = REPO_ROOT / "skills" / "tts-voice-street-casting" / "scripts" / "analyze_voice.py"


def _load_analyzer():
    spec = importlib.util.spec_from_file_location("analyze_voice", SCOUT_SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _synth_voice_wav(
    path: Path,
    f0_hz: float = 150.0,
    sr: int = 24000,
    n_phrases: int = 4,
    phrase_sec: float = 2.6,
    pause_sec: float = 0.4,
    noise_amp: float = 0.0,
) -> Path:
    rng = np.random.default_rng(42)
    chunks = []
    for _ in range(n_phrases):
        n = int(sr * phrase_sec)
        t = np.arange(n) / sr
        # Gentle vibrato/intonation (~ +/- 1 semitone) + slight terminal drop
        freq = f0_hz * (1.0 + 0.04 * np.sin(2.0 * np.pi * 1.2 * t) - 0.03 * (t / phrase_sec))
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        sig = (
            0.55 * np.sin(phase)
            + 0.28 * np.sin(2.0 * phase)
            + 0.14 * np.sin(3.0 * phase)
            + 0.06 * np.sin(4.0 * phase)
        )
        # Amplitude envelope simulating ~5 syllables/sec
        syl_env = 0.65 + 0.35 * np.sin(2.0 * np.pi * 5.0 * t)
        chunks.append(0.35 * sig * syl_env)
        chunks.append(np.zeros(int(sr * pause_sec), dtype=np.float64))
    audio = np.concatenate(chunks)
    if noise_amp > 0:
        audio = audio + rng.normal(0.0, noise_amp, size=len(audio))
    audio = np.clip(audio, -0.95, 0.95)
    sf.write(str(path), audio, sr, subtype="PCM_16")
    return path


def test_analyze_clean_male_and_syllable_count(tmp_path: Path) -> None:
    mod = _load_analyzer()
    wav = _synth_voice_wav(tmp_path / "male_150.wav", f0_hz=150.0, noise_amp=0.0)
    res = mod.analyze_wav(str(wav), gender="auto", text="안녕하세요 오늘 테스트 문장입니다")
    assert res["meta"]["inferred_gender"] == "male"
    assert res["meta"]["bgm_detected"] is False
    assert 145.0 <= res["pitch"]["f0_median_hz"] <= 155.0
    assert res["rhythm"]["syllables"] == 15
    assert res["rhythm"]["auto_articulation_rate_hz"] > 0.0
    assert "register" in res["acoustic_cues"]
    for key in (
        "resonance_placement",
        "phonation_texture",
        "delivery_style",
        "phrasing_rhythm",
        "dynamic_envelope",
        "acoustic_backbone",
    ):
        assert isinstance(res["acoustic_cues"][key], str)
        assert len(res["acoustic_cues"][key]) > 0
    backbone_lower = res["acoustic_cues"]["acoustic_backbone"].lower()
    assert "hz" not in backbone_lower and "db" not in backbone_lower
    assert "modal phonation" not in backbone_lower
    assert len(res["acoustic_cues"]["acoustic_backbone"].split()) <= 45
    assert "cpp_db" in res["phonation"]
    assert "jitter_pct" in res["phonation"]
    assert "shimmer_pct" in res["phonation"]
    assert "onset_f0_boost_st" in res["pitch"]
    assert "phrase_dur_cv" in res["rhythm"]
    assert "formants_hz" in res["spectral"]
    assert "mfcc_c1_c13" in res["spectral"]
    assert len(res["spectral"]["mfcc_c1_c13"]) == 13
    assert "speakers_formant_pct" in res["spectral"]


def test_analyze_detects_bgm_floor(tmp_path: Path) -> None:
    mod = _load_analyzer()
    wav = _synth_voice_wav(tmp_path / "noisy_bgm.wav", f0_hz=160.0, noise_amp=0.025)
    res = mod.analyze_wav(str(wav), gender="male")
    assert res["meta"]["bgm_detected"] is True
    assert res["meta"]["snr_proxy_db"] < 30.0


def test_compare_identical_passes_and_shifted_fails_with_hints(tmp_path: Path) -> None:
    mod = _load_analyzer()
    ref_wav = _synth_voice_wav(tmp_path / "ref_150.wav", f0_hz=150.0, n_phrases=4)
    low_wav = _synth_voice_wav(tmp_path / "cand_110.wav", f0_hz=110.0, n_phrases=4)

    ref_prof = mod.analyze_wav(str(ref_wav), gender="male", syllables=52)

    same_cmp = mod.compare_profiles(ref_prof, str(ref_wav), syllables=52)
    assert same_cmp["gates"]["tier1_pass"] is True
    assert same_cmp["gates"]["tier2_applied"] is True
    assert same_cmp["gates"]["tier2_pass"] is True
    assert abs(same_cmp["deltas"]["delta_f0_st"]) < 0.2
    assert same_cmp["numeric_score_100"] >= 95.0

    low_cmp = mod.compare_profiles(ref_prof, str(low_wav), syllables=52)
    assert low_cmp["gates"]["f0_ok"] is False
    assert low_cmp["gates"]["tier1_pass"] is False
    assert any("F0 is" in h and "too low" in h for h in low_cmp["tuning_hints"])

    # Pitch-shift target (-5.37 st ~ 110 Hz) should bring delta near zero
    shifted_cmp = mod.compare_profiles(ref_prof, str(low_wav), syllables=52, pitch_shift_st=-5.37)
    assert shifted_cmp["gates"]["f0_ok"] is True


def test_cli_and_symlink_invocation(tmp_path: Path) -> None:
    wav = _synth_voice_wav(tmp_path / "cli_ref.wav", f0_hz=155.0, n_phrases=4)
    out_json = tmp_path / "profile.json"

    p1 = subprocess.run(
        [sys.executable, str(SCOUT_SCRIPT), "analyze", str(wav), "--out", str(out_json)],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = json.loads(p1.stdout)
    assert out_json.exists()
    assert parsed["pitch"]["f0_median_hz"] > 140.0

    assert STREET_SYMLINK.is_symlink()
    p2 = subprocess.run(
        [sys.executable, str(STREET_SYMLINK), "compare", str(out_json), str(wav)],
        capture_output=True,
        text=True,
        check=True,
    )
    cmp_parsed = json.loads(p2.stdout)
    assert cmp_parsed["gates"]["tier1_pass"] is True


def test_compare_strict_gate_borderline_and_top_gap_hint(tmp_path: Path) -> None:
    mod = _load_analyzer()
    ref_wav = _synth_voice_wav(tmp_path / "ref_150.wav", f0_hz=150.0, n_phrases=4)
    border_wav = _synth_voice_wav(tmp_path / "cand_133.wav", f0_hz=133.0, n_phrases=4)
    out_json = tmp_path / "ref_profile.json"

    ref_prof = mod.analyze_wav(str(ref_wav), gender="male", syllables=52)
    out_json.write_text(json.dumps(ref_prof), encoding="utf-8")

    exact = mod.compare_profiles(ref_prof, str(ref_wav), syllables=52, min_score=85.0)
    assert exact["gates"]["strict_pass"] is True
    assert exact["gates"]["grade"] == "exact_match"
    assert exact["top_gap_hint"] is None
    assert exact["axis_similarity_pct"]["pitch_f0_pct"] >= 95.0
    assert exact["axis_similarity_pct"]["delivery_cadence_pct"] >= 95.0
    assert exact["axis_similarity_pct"]["voice_identity_pct"] >= 95.0
    assert exact["axis_similarity_pct"]["mfcc_timbre_pct"] >= 95.0
    assert exact["deltas"]["mfcc_cosine"] >= 0.99
    assert set(exact["score_breakdown"].keys()) == {"f0_pen", "iqr_pen", "cadence_pen", "timbre_pen", "rate_pen"}

    # ~2.08 st lower: passes tier1 f0_ok (<= 2.5 st), yet fails strict min_score=92.0
    border = mod.compare_profiles(ref_prof, str(border_wav), syllables=52, min_score=92.0)
    assert border["gates"]["f0_ok"] is True
    assert border["gates"]["tier1_pass"] is True
    assert border["gates"]["score_ok"] is False
    assert border["gates"]["strict_pass"] is False
    assert border["gates"]["grade"] == "borderline_pass"
    assert border["tuning_hints"] == []
    assert border["top_gap_hint"] is not None
    assert "F0" in border["top_gap_hint"]

    p_cli = subprocess.run(
        [
            sys.executable,
            str(SCOUT_SCRIPT),
            "compare",
            str(out_json),
            str(border_wav),
            "--syllables",
            "52",
            "--min-score",
            "92",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    cli_res = json.loads(p_cli.stdout)
    assert cli_res["gates"]["min_score"] == 92.0
    assert cli_res["gates"]["grade"] == "borderline_pass"


def test_voice_identity_timbre_weighting_and_relaxed_rate_tol(tmp_path: Path) -> None:
    mod = _load_analyzer()
    ref_wav = _synth_voice_wav(tmp_path / "ref_150.wav", f0_hz=150.0, n_phrases=4)
    ref_prof = mod.analyze_wav(str(ref_wav), gender="male", syllables=52)

    # 20% faster candidate (62 vs 52 syllables, identical voice) should still pass relaxed 25% rate_tol
    fast_same = mod.compare_profiles(ref_prof, str(ref_wav), syllables=62)
    assert fast_same["gates"]["rate_ok"] is True
    assert fast_same["axis_similarity_pct"]["voice_identity_pct"] >= 90.0

    # Same F0 (150 Hz) but bright buzzy sawtooth-like harmonics -> lower MFCC & voice identity
    sr = 24000
    t = np.arange(int(sr * 2.6)) / sr
    buzzy_sig = sum((1.0 / k) * np.sin(2.0 * np.pi * 150.0 * k * t) for k in range(1, 16))
    buzzy_phrase = 0.25 * buzzy_sig * (0.65 + 0.35 * np.sin(2.0 * np.pi * 5.0 * t))
    buzzy_audio = np.concatenate([np.concatenate([buzzy_phrase, np.zeros(int(sr * 0.4))]) for _ in range(4)])
    buzzy_wav = tmp_path / "buzzy_150.wav"
    sf.write(str(buzzy_wav), np.clip(buzzy_audio, -0.95, 0.95), sr, subtype="PCM_16")

    buzzy_cmp = mod.compare_profiles(ref_prof, str(buzzy_wav), syllables=52)
    assert buzzy_cmp["deltas"]["mfcc_cosine"] < 0.90
    assert buzzy_cmp["axis_similarity_pct"]["voice_identity_pct"] < fast_same["axis_similarity_pct"]["voice_identity_pct"]


def test_bright_tenor_avoids_low_mid_contradiction(tmp_path: Path) -> None:
    mod = _load_analyzer()
    wav = _synth_voice_wav(tmp_path / "tenor_179.wav", f0_hz=179.0, n_phrases=4)
    res = mod.analyze_wav(str(wav), gender="male", syllables=52)
    cues = res["acoustic_cues"]
    assert cues["register"] == "bright clear tenor"
    for forbidden in ("low-mid", "deep", "chest"):
        assert forbidden not in cues["resonance_placement"].lower()
        assert forbidden not in cues["acoustic_backbone"].lower()
