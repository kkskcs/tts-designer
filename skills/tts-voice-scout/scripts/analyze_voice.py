#!/usr/bin/env python3
"""Self-contained acoustic & prosodic analyzer for voice scouting and casting."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy.fft import dct
from scipy.linalg import solve_toeplitz
from scipy.signal import butter, find_peaks, resample_poly, sosfiltfilt


def _bandpass(x: np.ndarray, sr: int, low: float, high: float) -> np.ndarray:
    nyq = 0.5 * sr
    hi = min(high, nyq * 0.95)
    lo = max(20.0, min(low, hi * 0.8))
    sos = butter(4, [lo, hi], btype="bandpass", fs=sr, output="sos")
    return sosfiltfilt(sos, x)


def _build_mel_filterbank(
    freqs: np.ndarray, n_mels: int = 26, fmin: float = 80.0, fmax: float = 7600.0
) -> np.ndarray:
    """Build an HTK triangular Mel filterbank over FFT frequency bins."""
    hi_hz = min(fmax, float(freqs[-1]) * 0.98)
    lo_mel = 2595.0 * math.log10(1.0 + fmin / 700.0)
    hi_mel = 2595.0 * math.log10(1.0 + max(hi_hz, fmin + 100.0) / 700.0)
    mel_pts = np.linspace(lo_mel, hi_mel, n_mels + 2)
    hz_pts = 700.0 * (10.0 ** (mel_pts / 2595.0) - 1.0)
    fb = np.zeros((n_mels, len(freqs)), dtype=np.float64)
    for m in range(1, n_mels + 1):
        f_left, f_center, f_right = hz_pts[m - 1], hz_pts[m], hz_pts[m + 1]
        up = (freqs - f_left) / max(f_center - f_left, 1e-6)
        down = (f_right - freqs) / max(f_right - f_center, 1e-6)
        fb[m - 1] = np.maximum(0.0, np.minimum(up, down))
    return fb


def count_text_syllables(text: str) -> int:
    """Estimate spoken syllable count from Korean/CJK/English text."""
    cjk_count = len(re.findall(r"[\uac00-\ud7a3\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]", text))
    latin_tokens = re.findall(r"[A-Za-z]+", text)
    en_syl = 0
    for tok in latin_tokens:
        groups = re.findall(r"[aeiouyAEIOUY]+", tok)
        cnt = max(1, len(groups))
        if tok.lower().endswith("e") and cnt > 1 and not tok.lower().endswith("le"):
            cnt -= 1
        en_syl += cnt
    digit_groups = len(re.findall(r"\d+", text))
    return max(1, cjk_count + en_syl + digit_groups)


def _acf_f0_track(
    x_bp: np.ndarray,
    x_raw: np.ndarray,
    sr: int,
    fmin: float,
    fmax: float,
    frame_ms: float = 40.0,
    hop_ms: float = 10.0,
    r_thresh: float = 0.65,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float]:
    frame_len = int(sr * frame_ms / 1000.0)
    hop_len = int(sr * hop_ms / 1000.0)
    min_lag = max(1, int(sr / fmax))
    max_lag = min(frame_len // 2 - 1, int(sr / fmin))

    win = np.hanning(frame_len)
    n_frames = max(0, (len(x_bp) - frame_len) // hop_len + 1)

    rms_all = np.zeros(n_frames, dtype=np.float64)
    for i in range(n_frames):
        s = i * hop_len
        seg_raw = x_raw[s : s + frame_len]
        rms_all[i] = float(np.sqrt(np.mean(seg_raw ** 2) + 1e-12))

    noise_floor = float(np.percentile(rms_all, 15)) if n_frames > 0 else 1e-4
    peak_rms = float(np.percentile(rms_all, 95)) if n_frames > 0 else 1e-2
    rms_gate = max(noise_floor * 2.2, peak_rms * 0.08, 1e-4)

    f0 = np.full(n_frames, np.nan, dtype=np.float64)
    r_vals = np.full(n_frames, np.nan, dtype=np.float64)
    nfft = 1 << int(math.ceil(math.log2(max(2, 2 * frame_len))))

    for i in range(n_frames):
        if rms_all[i] < rms_gate:
            continue
        s = i * hop_len
        seg = x_bp[s : s + frame_len]
        seg = seg - np.mean(seg)
        seg_w = seg * win
        energy = float(np.sum(seg_w ** 2))
        if energy <= 1e-10:
            continue

        spec = np.fft.rfft(seg_w, n=nfft)
        acf = np.fft.irfft(spec * np.conj(spec), n=nfft)[:frame_len]
        if acf[0] <= 1e-10:
            continue
        acf_norm = acf / acf[0]

        sub = acf_norm[min_lag : max_lag + 1]
        if len(sub) < 3:
            continue

        max_r = float(np.max(sub))
        if max_r < r_thresh:
            continue

        peaks, _ = find_peaks(sub, height=max(r_thresh, 0.90 * max_r))
        best_idx = int(peaks[0]) if len(peaks) > 0 else int(np.argmax(sub))
        best_r = float(sub[best_idx])
        lag = float(min_lag + best_idx)

        if 0 < best_idx < len(sub) - 1:
            y0, y1, y2 = sub[best_idx - 1], sub[best_idx], sub[best_idx + 1]
            denom = 2.0 * (y0 - 2.0 * y1 + y2)
            if abs(denom) > 1e-12:
                lag += float(np.clip((y0 - y2) / denom, -0.5, 0.5))

        f0[i] = sr / lag
        r_vals[i] = best_r

    return f0, r_vals, rms_all, rms_gate, hop_ms / 1000.0


def _segment_phrases(
    rms_all: np.ndarray,
    rms_gate: float,
    hop_sec: float,
    min_pause_sec: float = 0.18,
    min_phrase_sec: float = 0.60,
) -> tuple[list[tuple[int, int]], list[float], np.ndarray]:
    speech_mask = rms_all >= rms_gate
    min_pause_frames = max(1, int(round(min_pause_sec / hop_sec)))
    filled = speech_mask.copy()
    n = len(filled)
    i = 0
    while i < n:
        if not filled[i]:
            j = i
            while j < n and not filled[j]:
                j += 1
            if i > 0 and j < n and (j - i) < min_pause_frames:
                filled[i:j] = True
            i = j
        else:
            i += 1

    phrases: list[tuple[int, int]] = []
    i = 0
    while i < n:
        if filled[i]:
            j = i
            while j < n and filled[j]:
                j += 1
            if (j - i) * hop_sec >= min_phrase_sec:
                phrases.append((i, j))
            i = j
        else:
            i += 1

    pauses_sec: list[float] = []
    for k in range(len(phrases) - 1):
        p_dur = (phrases[k + 1][0] - phrases[k][1]) * hop_sec
        if p_dur >= min_pause_sec:
            pauses_sec.append(p_dur)

    return phrases, pauses_sec, filled


def _estimate_envelope_rate(
    x: np.ndarray,
    sr: int,
    filled_mask: np.ndarray,
    hop_sec: float,
    active_span_sec: float,
    net_speech_sec: float,
) -> tuple[float, float, int]:
    """Count syllable-like vocalic energy peaks in 300-3000 Hz speech envelope."""
    x_mid = _bandpass(x, sr, 300.0, 3000.0)
    win_len = max(1, int(round(0.025 * sr)))
    env = np.sqrt(np.convolve(x_mid ** 2, np.ones(win_len) / win_len, mode="same") + 1e-12)
    step = max(1, int(round(hop_sec * sr)))
    env_ds = env[::step][: len(filled_mask)]
    if len(env_ds) < 5:
        return 0.0, 0.0, 0
    sm = np.convolve(env_ds, np.ones(5) / 5.0, mode="same")
    speech_vals = sm[filled_mask] if np.any(filled_mask) else sm
    min_h = max(float(np.percentile(speech_vals, 25)) * 0.6, float(np.max(speech_vals)) * 0.12)
    min_dist = max(1, int(round(0.090 / hop_sec)))
    peaks, _ = find_peaks(sm, height=min_h, distance=min_dist, prominence=min_h * 0.35)
    valid_peaks = [p for p in peaks if p < len(filled_mask) and filled_mask[p]]
    n_peaks = len(valid_peaks)
    overall_hz = n_peaks / max(active_span_sec, 1e-6)
    artic_hz = n_peaks / max(net_speech_sec, 1e-6)
    return float(overall_hz), float(artic_hz), n_peaks


def _estimate_formants_lpc(
    x: np.ndarray,
    sr: int,
    voiced_idx: np.ndarray,
    hop_sec: float,
    order: int = 12,
) -> dict[str, float | None]:
    """Estimate median F1/F2/F3 formants via 10 kHz resampled LPC root extraction."""
    target_sr = 10000
    g = math.gcd(int(sr), target_sr)
    x_10k = resample_poly(x, target_sr // g, int(sr) // g)
    # Pre-emphasis
    x_pe = np.append(x_10k[0], x_10k[1:] - 0.97 * x_10k[:-1])

    frame_len = int(0.030 * target_sr)
    win = np.hanning(frame_len)
    if len(voiced_idx) == 0:
        return {"f1_hz": None, "f2_hz": None, "f3_hz": None}

    sample_step = max(1, len(voiced_idx) // 180)
    picked = voiced_idx[::sample_step][:180]
    f1s, f2s, f3s = [], [], []

    for idx in picked:
        start = int(round(int(idx) * hop_sec * target_sr))
        if start + frame_len > len(x_pe):
            continue
        seg = (x_pe[start : start + frame_len] - np.mean(x_pe[start : start + frame_len])) * win
        if np.sum(seg ** 2) <= 1e-10:
            continue

        # Biased autocorrelation for Toeplitz Yule-Walker
        r = np.correlate(seg, seg, mode="full")[frame_len - 1 : frame_len + order]
        if r[0] <= 1e-10:
            continue
        c = r[:order].copy()
        c[0] += 1e-8 * r[0]
        try:
            a_tail = solve_toeplitz(c, -r[1 : order + 1])
        except Exception:
            continue

        poly = np.concatenate([[1.0], a_tail])
        roots = np.roots(poly)
        roots = roots[np.imag(roots) > 0.01]
        if len(roots) == 0:
            continue

        freqs = np.arctan2(np.imag(roots), np.real(roots)) * (target_sr / (2.0 * math.pi))
        bws = -0.5 * (target_sr / (2.0 * math.pi)) * np.log(np.maximum(np.abs(roots), 1e-8))
        valid = (freqs >= 150.0) & (freqs <= 4200.0) & (bws > 0.0) & (bws <= 550.0)
        cand_f = np.sort(freqs[valid])
        if len(cand_f) < 3:
            continue

        f1_c = cand_f[(cand_f >= 200.0) & (cand_f <= 950.0)]
        if len(f1_c) == 0:
            continue
        f1 = float(f1_c[0])
        f2_c = cand_f[(cand_f > max(f1 + 150.0, 750.0)) & (cand_f <= 2600.0)]
        if len(f2_c) == 0:
            continue
        f2 = float(f2_c[0])
        f3_c = cand_f[(cand_f > max(f2 + 200.0, 1800.0)) & (cand_f <= 3800.0)]
        if len(f3_c) == 0:
            continue
        f3 = float(f3_c[0])

        f1s.append(f1)
        f2s.append(f2)
        f3s.append(f3)

    if len(f1s) < 5:
        return {"f1_hz": None, "f2_hz": None, "f3_hz": None}

    return {
        "f1_hz": round(float(np.median(f1s)), 0),
        "f2_hz": round(float(np.median(f2s)), 0),
        "f3_hz": round(float(np.median(f3s)), 0),
    }


def _estimate_cpp_db(
    x: np.ndarray,
    sr: int,
    voiced_idx: np.ndarray,
    hop_sec: float,
    fmin: float,
    fmax: float,
) -> float:
    """Estimate Cepstral Peak Prominence (dB) over voiced frames."""
    frame_len = int(0.040 * sr)
    win = np.hanning(frame_len)
    nfft = 1 << int(math.ceil(math.log2(max(2, frame_len))))
    q_min = max(2, int(sr / fmax))
    q_max = min(nfft // 2 - 1, int(sr / fmin))
    if q_max <= q_min + 2 or len(voiced_idx) == 0:
        return 0.0

    step = max(1, len(voiced_idx) // 200)
    picked = voiced_idx[::step][:200]
    q_axis = np.arange(q_min, q_max + 1, dtype=np.float64)
    cpp_vals = []

    for idx in picked:
        s = int(round(int(idx) * hop_sec * sr))
        if s + frame_len > len(x):
            continue
        seg = (x[s : s + frame_len] - np.mean(x[s : s + frame_len])) * win
        if np.sum(seg ** 2) <= 1e-10:
            continue
        log_mag = 20.0 * np.log10(np.abs(np.fft.rfft(seg, n=nfft)) + 1e-12)
        cep = np.fft.irfft(log_mag, n=nfft)
        sub = cep[q_min : q_max + 1]
        slope, intercept = np.polyfit(q_axis, sub, 1)
        trend = slope * q_axis + intercept
        peak_idx = int(np.argmax(sub))
        cpp_vals.append(float(sub[peak_idx] - trend[peak_idx]))

    return round(float(np.median(cpp_vals)), 2) if cpp_vals else 0.0


def _compute_jitter_shimmer(
    f0: np.ndarray,
    rms_all: np.ndarray,
    voiced_idx: np.ndarray,
) -> tuple[float, float]:
    """Compute local relative jitter (%) and shimmer (%) across adjacent voiced frames."""
    if len(voiced_idx) < 4:
        return 0.0, 0.0
    jitters = []
    shimmers = []
    for k in range(len(voiced_idx) - 1):
        i0, i1 = int(voiced_idx[k]), int(voiced_idx[k + 1])
        if i1 - i0 != 1:
            continue
        t0, t1 = 1.0 / f0[i0], 1.0 / f0[i1]
        mean_t = 0.5 * (t0 + t1)
        rel_t = abs(t1 - t0) / max(mean_t, 1e-9)
        if rel_t < 0.15:  # exclude octave/consonant boundary jumps
            jitters.append(rel_t * 100.0)
        a0, a1 = rms_all[i0], rms_all[i1]
        mean_a = 0.5 * (a0 + a1)
        if mean_a > 1e-6:
            shimmers.append(abs(a1 - a0) / mean_a * 100.0)

    jitter_pct = round(float(np.median(jitters)), 2) if jitters else 0.0
    shimmer_pct = round(float(np.median(shimmers)), 2) if shimmers else 0.0
    return jitter_pct, shimmer_pct


def _build_acoustic_cues(metrics: dict[str, Any]) -> dict[str, str]:
    p = metrics["pitch"]
    r = metrics["rhythm"]
    s = metrics["spectral"]
    ph = metrics["phonation"]
    meta = metrics["meta"]
    gender = meta["inferred_gender"]
    f0_med = p["f0_median_hz"]

    if gender == "female":
        if f0_med < 168:
            reg = "warm contralto"
        elif f0_med < 195:
            reg = "smooth alto"
        elif f0_med < 235:
            reg = "clear mid-range female"
        else:
            reg = "bright female"
    else:
        if f0_med < 105:
            reg = "deep warm baritone"
        elif f0_med < 132:
            reg = "warm mid-range baritone"
        elif f0_med < 156:
            reg = "clear upper-baritone"
        elif f0_med < 182:
            reg = "bright clear tenor"
        else:
            reg = "light tenor"

    tilt = s["spectral_tilt_db_per_oct"]
    dom = s["dominant_band"]
    bands = s["bands_pct"]
    f2_hz = s.get("formants_hz", {}).get("f2_hz")
    spk_fmt = s.get("speakers_formant_pct", 0.0)
    chest_low = bands["chest_80_250"] + bands["lowmid_250_600"]
    presence_hi = bands["presence_600_2000"] + bands["uppermid_2000_4000"]

    is_low_male = (gender == "male" and f0_med < 156.0)

    if is_low_male and dom == "chest_80_250" and tilt <= -7.5:
        res_base = "deep warm chest resonance"
    elif is_low_male and (chest_low >= 75.0 or tilt <= -7.0):
        res_base = "warm low-mid tone with smooth highs"
    elif presence_hi >= 25.0 or tilt >= -5.5:
        res_base = "bright forward clarity"
    elif chest_low >= 75.0 or tilt <= -7.0:
        res_base = "smooth balanced tone"
    else:
        res_base = "balanced clear tone"

    if f2_hz is not None and f2_hz >= 1520 and spk_fmt >= 3.0:
        resonance_placement = f"{res_base} and crisp presence"
    elif f2_hz is not None and f2_hz < 1300:
        resonance_placement = f"{res_base} with {'rounded depth' if is_low_male else 'smooth fullness'}"
    else:
        resonance_placement = res_base

    cpp = ph["cpp_db"]
    jitter = ph["jitter_pct"]
    shimmer = ph["shimmer_pct"]
    if meta.get("bgm_detected", False):
        phonation_texture = "clean clear voice"
    elif cpp >= 0.45 and jitter < 1.2 and shimmer < 8.0:
        phonation_texture = "clean clear voice"
    elif jitter >= 1.8 or shimmer >= 11.0 or cpp < 0.25:
        phonation_texture = "slightly textured close-mic voice"
    else:
        phonation_texture = "smooth natural voice"

    iqr = p["f0_iqr_st"]
    span = p["f0_p10_p90_st"]
    if iqr < 2.8:
        inflection = "steady even intonation"
    elif iqr < 4.8 and span < 9.5:
        inflection = "controlled natural intonation"
    else:
        inflection = "lively expressive intonation"

    drop = p["final_f0_drop_st"]
    if drop <= -0.5:
        ending = "calm falling sentence endings"
    elif drop >= 0.5:
        ending = "warm lifted endings"
    else:
        ending = "level sentence endings"

    onset = p["onset_f0_boost_st"]
    p_cv = r["phrase_dur_cv"]
    if onset >= 0.9 and p_cv < 0.35:
        delivery_style = "crisp authoritative delivery"
    elif onset <= 0.3 and p_cv >= 0.35:
        delivery_style = "relaxed conversational style"
    else:
        delivery_style = "calm matter-of-fact delivery"

    rate = r.get("articulation_syl_per_sec") or r["auto_articulation_rate_hz"]
    if rate < 5.0:
        pacing = "unhurried steady pace"
    elif rate < 6.4:
        pacing = "natural medium pace"
    else:
        pacing = "brisk steady pace"

    speech_ratio = r["speech_ratio_pct"]
    mean_pause = r["mean_pause_ms"]
    if speech_ratio >= 80.0 or mean_pause < 450:
        phrasing_rhythm = "smooth continuous flow"
    elif mean_pause >= 700:
        phrasing_rhythm = "cleanly paused phrasing"
    else:
        phrasing_rhythm = "natural connected phrasing"

    dyn = ph["rms_dynamic_range_db"]
    if dyn < 8.0:
        dynamic_envelope = "even steady volume"
    elif dyn <= 12.0:
        dynamic_envelope = "balanced close-mic presence"
    else:
        dynamic_envelope = "expressive volume contrast"

    # Compact <= 45 word Qwen3-friendly voice-directing backbone (zero raw Hz/dB or DSP jargon)
    acoustic_backbone = ", ".join([
        reg,
        resonance_placement,
        phonation_texture,
        delivery_style,
        inflection,
        f"{pacing} with {ending}",
        dynamic_envelope,
    ])

    return {
        "register": reg,
        "resonance_placement": resonance_placement,
        "timbre": resonance_placement,
        "phonation_texture": phonation_texture,
        "delivery_style": delivery_style,
        "inflection": inflection,
        "terminal_cadence": ending,
        "pacing": pacing,
        "phrasing_rhythm": phrasing_rhythm,
        "dynamic_envelope": dynamic_envelope,
        "acoustic_backbone": acoustic_backbone,
    }


def analyze_wav(
    wav_path: str,
    gender: str = "auto",
    text: str | None = None,
    syllables: int | None = None,
) -> dict[str, Any]:
    x, sr = sf.read(wav_path, dtype="float64")
    if x.ndim > 1:
        x = np.mean(x, axis=1)
    duration_sec = len(x) / sr
    if duration_sec <= 0.1:
        raise ValueError(f"Audio too short: {duration_sec:.2f}s")

    x_bp = _bandpass(x, sr, 70.0, 1000.0)

    if gender == "male":
        fmin, fmax, inferred_gender = 70.0, 260.0, "male"
        f0, r_vals, rms_all, rms_gate, hop_sec = _acf_f0_track(x_bp, x, sr, fmin, fmax)
    elif gender == "female":
        fmin, fmax, inferred_gender = 130.0, 420.0, "female"
        f0, r_vals, rms_all, rms_gate, hop_sec = _acf_f0_track(x_bp, x, sr, fmin, fmax)
    else:
        f0_wide, _, _, _, _ = _acf_f0_track(x_bp, x, sr, 70.0, 420.0)
        valid_wide = f0_wide[~np.isnan(f0_wide)]
        med_wide = float(np.median(valid_wide)) if len(valid_wide) > 0 else 140.0
        if med_wide < 185.0:
            fmin, fmax, inferred_gender = 70.0, 260.0, "male"
        else:
            fmin, fmax, inferred_gender = 130.0, 420.0, "female"
        f0, r_vals, rms_all, rms_gate, hop_sec = _acf_f0_track(x_bp, x, sr, fmin, fmax)

    raw_valid = f0[~np.isnan(f0)]
    if len(raw_valid) < 3:
        raise ValueError("Insufficient voiced frames detected in audio.")
    raw_med = float(np.median(raw_valid))
    lo_clip = raw_med * (2.0 ** (-10.0 / 12.0))
    hi_clip = raw_med * (2.0 ** (10.0 / 12.0))
    keep_mask = (~np.isnan(f0)) & (f0 >= lo_clip) & (f0 <= hi_clip)
    voiced_idx = np.where(keep_mask)[0]
    if len(voiced_idx) < 3:
        voiced_idx = np.where(~np.isnan(f0))[0]

    voiced_f0 = f0[voiced_idx]
    voiced_r = r_vals[voiced_idx]
    voiced_rms = rms_all[voiced_idx]

    f0_median = float(np.median(voiced_f0))
    f0_mean = float(np.mean(voiced_f0))
    f0_p10 = float(np.percentile(voiced_f0, 10))
    f0_p25 = float(np.percentile(voiced_f0, 25))
    f0_p75 = float(np.percentile(voiced_f0, 75))
    f0_p90 = float(np.percentile(voiced_f0, 90))
    f0_iqr_st = float(12.0 * np.log2(max(f0_p75, 1e-6) / max(f0_p25, 1e-6)))
    f0_p10_p90_st = float(12.0 * np.log2(max(f0_p90, 1e-6) / max(f0_p10, 1e-6)))

    phrases, pauses_sec, filled_mask = _segment_phrases(rms_all, rms_gate, hop_sec)
    net_speech_sec = float(np.sum(filled_mask) * hop_sec)
    active_span_sec = float((phrases[-1][1] - phrases[0][0]) * hop_sec) if phrases else duration_sec
    speech_ratio_pct = float(100.0 * net_speech_sec / max(duration_sec, 1e-6))
    mean_pause_ms = float(1000.0 * np.mean(pauses_sec)) if pauses_sec else 0.0
    phrase_durs = [(b - a) * hop_sec for a, b in phrases]
    mean_phrase_sec = float(np.mean(phrase_durs)) if phrase_durs else 0.0
    phrase_dur_cv = float(np.std(phrase_durs) / max(mean_phrase_sec, 1e-6)) if len(phrase_durs) >= 3 else 0.0

    # Phrase onset boost & final pitch drop (first/last 250ms voiced vs phrase median)
    edge_frames = int(round(0.250 / hop_sec))
    onsets_st = []
    drops_st = []
    for a, b in phrases:
        seg_f0 = f0[a:b]
        valid = seg_f0[~np.isnan(seg_f0)]
        if len(valid) >= max(8, edge_frames + 3):
            p_med = float(np.median(valid))
            head_med = float(np.median(valid[:edge_frames]))
            tail_med = float(np.median(valid[-edge_frames:]))
            onsets_st.append(12.0 * math.log2(head_med / p_med))
            drops_st.append(12.0 * math.log2(tail_med / p_med))
    onset_f0_boost_st = float(np.median(onsets_st)) if onsets_st else 0.0
    final_f0_drop_st = float(np.median(drops_st)) if drops_st else 0.0

    # BGM / SNR estimation using both p10 floor and non-speech gap floor
    rms_db_all = 20.0 * np.log10(np.maximum(rms_all, 1e-7))
    p10_db = float(np.percentile(rms_db_all, 10))
    p85_db = float(np.percentile(rms_db_all, 85))
    snr_proxy_db = float(p85_db - p10_db)
    non_speech_vals = rms_db_all[~filled_mask]
    non_speech_db = float(np.median(non_speech_vals)) if len(non_speech_vals) >= 5 else p10_db
    bgm_detected = bool(
        (p10_db > -44.0 and snr_proxy_db < 30.0)
        or (non_speech_db > -42.0 and snr_proxy_db < 28.0)
    )

    # Phonation quality (CPP, Jitter, Shimmer, HNR proxy, dynamic range)
    clipped_r = np.clip(voiced_r, 1e-4, 0.9999)
    hnr_proxy_db = float(np.median(10.0 * np.log10(clipped_r / (1.0 - clipped_r))))
    voiced_db = 20.0 * np.log10(np.maximum(voiced_rms, 1e-7))
    rms_dynamic_range_db = float(np.percentile(voiced_db, 90) - np.percentile(voiced_db, 10))
    cpp_db = _estimate_cpp_db(x, sr, voiced_idx, hop_sec, fmin, fmax)
    jitter_pct, shimmer_pct = _compute_jitter_shimmer(f0, rms_all, voiced_idx)

    # Spectral profile + Voiced MFCC (C1..C13) + LPC formants across voiced frames
    frame_len = int(sr * 0.040)
    hop_len = int(sr * 0.010)
    win = np.hanning(frame_len)
    nfft = 4096
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    mel_fb = _build_mel_filterbank(freqs, n_mels=26, fmin=80.0, fmax=7600.0)
    psd_acc = np.zeros_like(freqs)
    log_mel_acc = np.zeros(mel_fb.shape[0], dtype=np.float64)
    count_spec = 0
    for idx in voiced_idx:
        s = int(idx) * hop_len
        if s + frame_len > len(x):
            continue
        seg = (x[s : s + frame_len] - np.mean(x[s : s + frame_len])) * win
        frame_psd = np.abs(np.fft.rfft(seg, n=nfft)) ** 2
        psd_acc += frame_psd
        log_mel_acc += np.log(np.maximum(mel_fb @ frame_psd, 1e-12))
        count_spec += 1
    psd_mean = psd_acc / max(1, count_spec)
    mean_log_mel = log_mel_acc / max(1, count_spec)
    ceps = dct(mean_log_mel, type=2, norm="ortho")
    mfcc_c1_c13 = [round(float(v), 4) for v in ceps[1:14]]

    band_80_8000 = (freqs >= 80.0) & (freqs <= 8000.0)
    total_pow = float(np.sum(psd_mean[band_80_8000]) + 1e-18)

    def _band_pct(lo: float, hi: float) -> float:
        m = (freqs >= lo) & (freqs < hi)
        return round(float(100.0 * np.sum(psd_mean[m]) / total_pow), 1)

    bands_pct = {
        "chest_80_250": _band_pct(80.0, 250.0),
        "lowmid_250_600": _band_pct(250.0, 600.0),
        "presence_600_2000": _band_pct(600.0, 2000.0),
        "uppermid_2000_4000": _band_pct(2000.0, 4000.0),
        "air_4000_8000": _band_pct(4000.0, 8000.0),
    }
    dominant_band = max(bands_pct.items(), key=lambda kv: kv[1])[0]
    speakers_formant_pct = _band_pct(2500.0, 3500.0)
    centroid_hz = float(np.sum(freqs[band_80_8000] * psd_mean[band_80_8000]) / total_pow)

    tilt_mask = (freqs >= 200.0) & (freqs <= 4000.0)
    log2_f = np.log2(freqs[tilt_mask])
    mag_db = 10.0 * np.log10(np.maximum(psd_mean[tilt_mask], 1e-18))
    slope_oct = float(np.polyfit(log2_f, mag_db, 1)[0])

    formants_hz = _estimate_formants_lpc(x, sr, voiced_idx, hop_sec)

    # Speaking rate
    auto_ov, auto_art, auto_peaks = _estimate_envelope_rate(
        x, sr, filled_mask, hop_sec, active_span_sec, net_speech_sec
    )
    syl_count = syllables if syllables is not None else (count_text_syllables(text) if text else None)
    rate_source = "syllables" if syllables is not None else ("text" if text else "envelope_peaks")

    rhythm: dict[str, Any] = {
        "speech_ratio_pct": round(speech_ratio_pct, 1),
        "pause_count": len(pauses_sec),
        "mean_pause_ms": round(mean_pause_ms, 0),
        "mean_phrase_sec": round(mean_phrase_sec, 2),
        "phrase_dur_cv": round(phrase_dur_cv, 2),
        "auto_overall_rate_hz": round(auto_ov, 2),
        "auto_articulation_rate_hz": round(auto_art, 2),
        "auto_envelope_peaks": auto_peaks,
        "rate_source": rate_source,
    }
    if syl_count is not None:
        rhythm["syllables"] = int(syl_count)
        rhythm["overall_syl_per_sec"] = round(syl_count / max(active_span_sec, 1e-6), 2)
        rhythm["articulation_syl_per_sec"] = round(syl_count / max(net_speech_sec, 1e-6), 2)

    profile: dict[str, Any] = {
        "meta": {
            "file": str(wav_path),
            "sample_rate": int(sr),
            "duration_sec": round(duration_sec, 2),
            "voiced_frames": int(len(voiced_idx)),
            "inferred_gender": inferred_gender,
            "f0_search_hz": [fmin, fmax],
            "p10_floor_db": round(p10_db, 1),
            "non_speech_floor_db": round(non_speech_db, 1),
            "snr_proxy_db": round(snr_proxy_db, 1),
            "bgm_detected": bgm_detected,
        },
        "pitch": {
            "f0_median_hz": round(f0_median, 1),
            "f0_mean_hz": round(f0_mean, 1),
            "f0_p10_hz": round(f0_p10, 1),
            "f0_p90_hz": round(f0_p90, 1),
            "f0_iqr_st": round(f0_iqr_st, 2),
            "f0_p10_p90_st": round(f0_p10_p90_st, 2),
            "onset_f0_boost_st": round(onset_f0_boost_st, 2),
            "final_f0_drop_st": round(final_f0_drop_st, 2),
        },
        "rhythm": rhythm,
        "phonation": {
            "cpp_db": cpp_db,
            "jitter_pct": jitter_pct,
            "shimmer_pct": shimmer_pct,
            "hnr_proxy_db": round(hnr_proxy_db, 1),
            "rms_dynamic_range_db": round(rms_dynamic_range_db, 1),
        },
        "spectral": {
            "spectral_centroid_hz": round(centroid_hz, 0),
            "dominant_band": dominant_band,
            "bands_pct": bands_pct,
            "speakers_formant_pct": speakers_formant_pct,
            "formants_hz": formants_hz,
            "mfcc_c1_c13": mfcc_c1_c13,
            "spectral_tilt_db_per_oct": round(slope_oct, 2),
            "hnr_proxy_db": round(hnr_proxy_db, 1),
            "rms_dynamic_range_db": round(rms_dynamic_range_db, 1),
        },
    }
    profile["acoustic_cues"] = _build_acoustic_cues(profile)
    return profile


def compare_profiles(
    ref: dict[str, Any],
    cand_wav: str,
    gender: str = "auto",
    text: str | None = None,
    syllables: int | None = None,
    pitch_shift_st: float = 0.0,
    rate_shift_pct: float = 0.0,
    f0_tol_st: float = 2.5,
    iqr_tol_st: float = 1.5,
    rate_tol_pct: float = 25.0,
    tilt_tol_db: float = 2.0,
    min_score: float = 85.0,
) -> dict[str, Any]:
    effective_gender = ref["meta"].get("inferred_gender", "auto") if gender == "auto" else gender
    cand = analyze_wav(cand_wav, gender=effective_gender, text=text, syllables=syllables)

    ref_f0 = ref["pitch"]["f0_median_hz"]
    target_f0 = ref_f0 * (2.0 ** (pitch_shift_st / 12.0))
    cand_f0 = cand["pitch"]["f0_median_hz"]
    delta_f0_st = 12.0 * math.log2(max(cand_f0, 1e-6) / max(target_f0, 1e-6))

    delta_iqr_st = cand["pitch"]["f0_iqr_st"] - ref["pitch"]["f0_iqr_st"]
    delta_drop_st = cand["pitch"]["final_f0_drop_st"] - ref["pitch"]["final_f0_drop_st"]
    delta_onset_st = cand["pitch"].get("onset_f0_boost_st", 0.0) - ref["pitch"].get("onset_f0_boost_st", 0.0)
    delta_cpp_db = cand.get("phonation", {}).get("cpp_db", 0.0) - ref.get("phonation", {}).get("cpp_db", 0.0)

    ref_r = ref["rhythm"]
    cand_r = cand["rhythm"]
    if "articulation_syl_per_sec" in ref_r and "articulation_syl_per_sec" in cand_r:
        ref_rate = ref_r["articulation_syl_per_sec"]
        cand_rate = cand_r["articulation_syl_per_sec"]
        rate_basis = "articulation_syl_per_sec"
    else:
        ref_rate = ref_r["auto_articulation_rate_hz"]
        cand_rate = cand_r["auto_articulation_rate_hz"]
        rate_basis = "auto_articulation_rate_hz"

    target_rate = ref_rate * (1.0 + rate_shift_pct / 100.0)
    delta_rate_pct = 100.0 * (cand_rate - target_rate) / max(target_rate, 1e-6)

    cand_dur = cand["meta"]["duration_sec"]
    duration_ok = 10.0 <= cand_dur <= 18.0
    f0_ok = abs(delta_f0_st) <= f0_tol_st
    iqr_ok = abs(delta_iqr_st) <= iqr_tol_st
    rate_ok = abs(delta_rate_pct) <= rate_tol_pct
    tier1_pass = bool(duration_ok and f0_ok and iqr_ok and rate_ok)

    # Tier 2 spectral + formant checks (enforced only when reference has no BGM)
    tier2_applied = not bool(ref["meta"].get("bgm_detected", False))
    delta_tilt_db = cand["spectral"]["spectral_tilt_db_per_oct"] - ref["spectral"]["spectral_tilt_db_per_oct"]
    dom_match = cand["spectral"]["dominant_band"] == ref["spectral"]["dominant_band"]
    ref_low_body = ref["spectral"]["bands_pct"]["chest_80_250"] + ref["spectral"]["bands_pct"]["lowmid_250_600"]
    cand_low_body = cand["spectral"]["bands_pct"]["chest_80_250"] + cand["spectral"]["bands_pct"]["lowmid_250_600"]
    delta_low_body_pct = cand_low_body - ref_low_body

    ref_formants = ref["spectral"].get("formants_hz", {})
    cand_formants = cand["spectral"].get("formants_hz", {})
    ref_f2 = ref_formants.get("f2_hz")
    cand_f2 = cand_formants.get("f2_hz")
    delta_formant_f2_pct: float | None = None
    if ref_f2 and cand_f2:
        delta_formant_f2_pct = round(100.0 * (cand_f2 - ref_f2) / ref_f2, 1)

    formant_err_terms: list[tuple[float, float]] = []
    for fname, w in (("f1_hz", 0.25), ("f2_hz", 0.50), ("f3_hz", 0.25)):
        rf, cf = ref_formants.get(fname), cand_formants.get(fname)
        if rf and cf:
            formant_err_terms.append((w, abs(100.0 * (cf - rf) / rf)))
    delta_formants_abs_pct: float | None = (
        sum(w * e for w, e in formant_err_terms) / sum(w for w, _ in formant_err_terms)
        if formant_err_terms
        else None
    )

    ref_mfcc = ref["spectral"].get("mfcc_c1_c13")
    cand_mfcc = cand["spectral"].get("mfcc_c1_c13")
    mfcc_cosine: float | None = None
    if ref_mfcc and cand_mfcc and len(ref_mfcc) == len(cand_mfcc):
        v1 = np.asarray(ref_mfcc, dtype=np.float64)
        v2 = np.asarray(cand_mfcc, dtype=np.float64)
        denom = float(np.linalg.norm(v1) * np.linalg.norm(v2))
        if denom > 1e-12:
            mfcc_cosine = float(np.clip(np.dot(v1, v2) / denom, -1.0, 1.0))

    tilt_ok = abs(delta_tilt_db) <= tilt_tol_db
    band_ok = bool(dom_match or abs(delta_low_body_pct) <= 15.0)
    formant_f2_ok: bool | None = (
        abs(delta_formant_f2_pct) <= 15.0 if (tier2_applied and delta_formant_f2_pct is not None) else None
    )
    tier2_pass = (
        bool(tilt_ok and band_ok and (True if formant_f2_ok is None else formant_f2_ok))
        if tier2_applied
        else None
    )

    # Voice-Identity-First 100-pt scoring (70% Identity : 30% Prosody/Rate):
    # Timbre/MFCC/Formants (45) + F0 (25) + Inflection IQR (12) + Cadence (8) + Rate (10)
    f0_pen = min(25.0, ((abs(delta_f0_st) / max(f0_tol_st, 0.1)) ** 1.3) * 12.5)
    iqr_pen = min(12.0, (abs(delta_iqr_st) / max(iqr_tol_st, 0.1)) * 6.0)
    cadence_err = 0.6 * abs(delta_onset_st) + 0.4 * abs(delta_drop_st)
    cadence_pen = min(8.0, (cadence_err / 2.0) * 4.0)
    if tier2_applied:
        if mfcc_cosine is not None:
            mfcc_pen = min(25.0, (max(0.0, 0.98 - mfcc_cosine) / 0.23) * 25.0)
            formant_pen = min(12.0, (delta_formants_abs_pct / 15.0) * 6.0) if delta_formants_abs_pct is not None else 0.0
            texture_pen = (
                min(5.0, (abs(delta_tilt_db) / max(tilt_tol_db, 0.5)) * 2.5)
                + min(3.0, (abs(delta_cpp_db) / 2.5) * 1.5)
            )
            timbre_pen = min(45.0, mfcc_pen + formant_pen + texture_pen)
        else:
            formant_pen = min(27.0, (delta_formants_abs_pct / 15.0) * 13.5) if delta_formants_abs_pct is not None else 0.0
            texture_pen = min(18.0, (abs(delta_tilt_db) / max(tilt_tol_db, 0.5)) * 9.0)
            timbre_pen = min(45.0, formant_pen + texture_pen)
    else:
        if mfcc_cosine is not None:
            mfcc_pen = min(20.0, (max(0.0, 0.94 - mfcc_cosine) / 0.28) * 20.0)
            formant_pen = min(15.0, (delta_formants_abs_pct / 15.0) * 7.5) if delta_formants_abs_pct is not None else 0.0
            body_pen = (
                min(6.0, (abs(delta_low_body_pct) / 20.0) * 3.0)
                + min(4.0, (abs(delta_cpp_db) / 2.5) * 2.0)
            )
            timbre_pen = min(45.0, mfcc_pen + formant_pen + body_pen)
        else:
            formant_pen = min(30.0, (delta_formants_abs_pct / 15.0) * 15.0) if delta_formants_abs_pct is not None else 0.0
            body_pen = min(15.0, (abs(delta_low_body_pct) / 20.0) * 7.5)
            timbre_pen = min(45.0, formant_pen + body_pen)
    rate_pen = min(10.0, (abs(delta_rate_pct) / max(rate_tol_pct, 1.0)) * 5.0)
    score = max(0.0, round(100.0 - f0_pen - iqr_pen - cadence_pen - timbre_pen - rate_pen, 1))
    score_ok = bool(score >= min_score)
    strict_pass = bool(tier1_pass and (True if tier2_pass is None else tier2_pass) and score_ok)
    if strict_pass:
        grade = "exact_match"
    elif tier1_pass and score >= 70.0:
        grade = "borderline_pass"
    else:
        grade = "retry"

    mfcc_ceil = 0.98 if tier2_applied else 0.94
    mfcc_span = 0.23 if tier2_applied else 0.28
    axis_similarity_pct = {
        "overall_pct": score,
        "voice_identity_pct": round(max(0.0, 100.0 * (70.0 - f0_pen - timbre_pen) / 70.0), 1),
        "mfcc_timbre_pct": (
            round(max(0.0, min(100.0, 100.0 * (1.0 - max(0.0, mfcc_ceil - mfcc_cosine) / mfcc_span))), 1)
            if mfcc_cosine is not None
            else None
        ),
        "pitch_f0_pct": round(max(0.0, 100.0 * (1.0 - abs(delta_f0_st) / 6.0)), 1),
        "inflection_iqr_pct": round(max(0.0, 100.0 * (1.0 - abs(delta_iqr_st) / 4.0)), 1),
        "delivery_cadence_pct": round(max(0.0, 100.0 * (1.0 - cadence_err / 4.0)), 1),
        "speaking_rate_pct": round(max(0.0, 100.0 * (1.0 - abs(delta_rate_pct) / 40.0)), 1),
        "formant_f2_pct": (
            round(max(0.0, 100.0 * (1.0 - abs(delta_formant_f2_pct) / 30.0)), 1)
            if delta_formant_f2_pct is not None
            else None
        ),
        "spectral_tilt_pct": (
            round(max(0.0, 100.0 * (1.0 - abs(delta_tilt_db) / 6.0)), 1) if tier2_applied else None
        ),
    }

    hints: list[str] = []
    if not duration_ok:
        if cand_dur < 10.0:
            hints.append(f"Duration {cand_dur}s < 10s: lengthen audition text or remove brisk/fast cues.")
        else:
            hints.append(f"Duration {cand_dur}s > 18s: shorten audition text slightly or tighten pacing.")
    if not f0_ok:
        if delta_f0_st < 0:
            hints.append(
                f"F0 is {abs(delta_f0_st):.1f} st too low ({cand_f0} vs {target_f0:.1f} Hz): "
                "raise register cue (e.g. 'upper-baritone' / 'brighter tenor-baritone' or 'mid-range female')."
            )
        else:
            hints.append(
                f"F0 is {abs(delta_f0_st):.1f} st too high ({cand_f0} vs {target_f0:.1f} Hz): "
                "lower register cue (e.g. 'deeper warm baritone' or 'warmer alto')."
            )
    if not iqr_ok:
        if delta_iqr_st < 0:
            hints.append(
                f"Pitch IQR is {abs(delta_iqr_st):.2f} st too flat: add 'livelier conversational pitch inflection'."
            )
        else:
            hints.append(
                f"Pitch IQR is {abs(delta_iqr_st):.2f} st too wide: add 'controlled even pitch contour, calm settled delivery'."
            )
    if not rate_ok:
        if delta_rate_pct < 0:
            hints.append(
                f"Speaking rate is {abs(delta_rate_pct):.1f}% too slow: add 'brisker forward-moving pacing'."
            )
        else:
            hints.append(
                f"Speaking rate is {abs(delta_rate_pct):.1f}% too fast: add 'steadier unhurried pacing'."
            )
    if tier2_applied and not tilt_ok:
        if delta_tilt_db < 0:
            hints.append("Spectral tilt is too dark/muffled: add 'clear crisp upper-mid presence'.")
        else:
            hints.append("Spectral tilt is too bright/thin: add 'warm low-mid chest body, smooth rolled-off highs'.")
    if tier2_applied and formant_f2_ok is False and delta_formant_f2_pct is not None:
        if delta_formant_f2_pct < 0:
            hints.append(
                f"Oral resonance (F2) is {abs(delta_formant_f2_pct):.1f}% too dark/back: add 'forward oral placement'."
            )
        else:
            hints.append(
                f"Oral resonance (F2) is {abs(delta_formant_f2_pct):.1f}% too bright/forward: add 'rounded pharyngeal depth'."
            )

    top_gap_hint: str | None = None
    if not strict_pass:
        gap_candidates: list[tuple[float, str]] = [
            (
                abs(delta_f0_st) / max(f0_tol_st, 0.1),
                (
                    f"Largest remaining gap: F0 is {abs(delta_f0_st):.1f} st "
                    f"{'lower' if delta_f0_st < 0 else 'higher'} than target ({cand_f0} vs {target_f0:.1f} Hz) "
                    f"-> {'raise register cue slightly' if delta_f0_st < 0 else 'lower register cue slightly'}."
                ),
            ),
            (
                abs(delta_iqr_st) / max(iqr_tol_st, 0.1),
                (
                    f"Largest remaining gap: Pitch IQR is {abs(delta_iqr_st):.2f} st "
                    f"{'flatter' if delta_iqr_st < 0 else 'wider'} than target ({cand['pitch']['f0_iqr_st']} vs {ref['pitch']['f0_iqr_st']} st) "
                    f"-> {'add livelier inflection' if delta_iqr_st < 0 else 'tighten pitch contour'}."
                ),
            ),
            (
                abs(delta_rate_pct) / max(rate_tol_pct, 1.0),
                (
                    f"Largest remaining gap: Speaking rate is {abs(delta_rate_pct):.1f}% "
                    f"{'slower' if delta_rate_pct < 0 else 'faster'} than target "
                    f"-> {'nudge pacing brisker' if delta_rate_pct < 0 else 'nudge pacing steadier'}."
                ),
            ),
        ]
        if mfcc_cosine is not None and mfcc_cosine < (0.90 if tier2_applied else 0.86):
            gap_candidates.append((
                max(0.0, (0.94 if tier2_applied else 0.90) - mfcc_cosine) / 0.10,
                f"Largest remaining gap: Vocal tract timbre (MFCC cosine={mfcc_cosine:.3f}) differs from target -> adjust resonance/tone placement.",
            ))
        if tier2_applied:
            gap_candidates.append((
                abs(delta_tilt_db) / max(tilt_tol_db, 0.5),
                (
                    f"Largest remaining gap: Spectral tilt differs by {delta_tilt_db:+.2f} dB/oct "
                    f"-> {'brighten upper-mid presence' if delta_tilt_db < 0 else 'warm low-mid chest body'}."
                ),
            ))
            if delta_formant_f2_pct is not None:
                gap_candidates.append((
                    abs(delta_formant_f2_pct) / 15.0,
                    (
                        f"Largest remaining gap: Oral resonance (F2) differs by {delta_formant_f2_pct:+.1f}% "
                        f"-> {'add forward oral placement' if delta_formant_f2_pct < 0 else 'add rounded pharyngeal depth'}."
                    ),
                ))
        _, top_gap_hint = max(gap_candidates, key=lambda item: item[0])

    return {
        "candidate": cand,
        "targets": {
            "target_f0_hz": round(target_f0, 1),
            "target_iqr_st": ref["pitch"]["f0_iqr_st"],
            "target_rate": round(target_rate, 2),
            "rate_basis": rate_basis,
            "pitch_shift_st": pitch_shift_st,
            "rate_shift_pct": rate_shift_pct,
        },
        "deltas": {
            "delta_f0_st": round(delta_f0_st, 2),
            "delta_iqr_st": round(delta_iqr_st, 2),
            "delta_rate_pct": round(delta_rate_pct, 1),
            "delta_onset_boost_st": round(delta_onset_st, 2),
            "delta_final_drop_st": round(delta_drop_st, 2),
            "delta_cpp_db": round(delta_cpp_db, 2),
            "delta_tilt_db_per_oct": round(delta_tilt_db, 2),
            "delta_low_body_pct": round(delta_low_body_pct, 1),
            "delta_formant_f2_pct": delta_formant_f2_pct,
            "mfcc_cosine": round(mfcc_cosine, 4) if mfcc_cosine is not None else None,
            "dominant_band_match": dom_match,
        },
        "gates": {
            "duration_ok": duration_ok,
            "f0_ok": f0_ok,
            "iqr_ok": iqr_ok,
            "rate_ok": rate_ok,
            "tier1_pass": tier1_pass,
            "tier2_applied": tier2_applied,
            "tilt_ok": tilt_ok if tier2_applied else None,
            "band_ok": band_ok if tier2_applied else None,
            "formant_f2_ok": formant_f2_ok,
            "tier2_pass": tier2_pass,
            "min_score": min_score,
            "score_ok": score_ok,
            "strict_pass": strict_pass,
            "grade": grade,
        },
        "numeric_score_100": score,
        "score_breakdown": {
            "f0_pen": round(f0_pen, 1),
            "iqr_pen": round(iqr_pen, 1),
            "cadence_pen": round(cadence_pen, 1),
            "timbre_pen": round(timbre_pen, 1),
            "rate_pen": round(rate_pen, 1),
        },
        "axis_similarity_pct": axis_similarity_pct,
        "top_gap_hint": top_gap_hint,
        "tuning_hints": hints,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze and compare vocal acoustics for tts-designer.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_an = sub.add_parser("analyze", help="Extract acoustic metrics from a WAV file.")
    p_an.add_argument("wav", help="Path to WAV file")
    p_an.add_argument("--gender", choices=["auto", "male", "female"], default="auto")
    p_an.add_argument("--text", default=None, help="Spoken transcript for syllable rate calculation")
    p_an.add_argument("--syllables", type=int, default=None, help="Exact spoken syllable count")
    p_an.add_argument("--out", default=None, help="Optional path to write JSON profile")

    p_cmp = sub.add_parser("compare", help="Compare a candidate WAV against a reference JSON profile.")
    p_cmp.add_argument("ref_json", help="Path to reference profile JSON from 'analyze'")
    p_cmp.add_argument("cand_wav", help="Path to candidate WAV file")
    p_cmp.add_argument("--gender", choices=["auto", "male", "female"], default="auto")
    p_cmp.add_argument("--text", default=None, help="Candidate audition transcript")
    p_cmp.add_argument("--syllables", type=int, default=None, help="Candidate exact syllable count")
    p_cmp.add_argument("--pitch-shift-st", type=float, default=0.0)
    p_cmp.add_argument("--rate-shift-pct", type=float, default=0.0)
    p_cmp.add_argument("--f0-tol-st", type=float, default=2.5)
    p_cmp.add_argument("--iqr-tol-st", type=float, default=1.5)
    p_cmp.add_argument("--rate-tol-pct", type=float, default=25.0)
    p_cmp.add_argument("--tilt-tol-db", type=float, default=2.0)
    p_cmp.add_argument("--min-score", type=float, default=85.0)

    args = parser.parse_args(argv)

    if args.cmd == "analyze":
        result = analyze_wav(args.wav, gender=args.gender, text=args.text, syllables=args.syllables)
        payload = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(payload + "\n", encoding="utf-8")
        print(payload)
        return 0

    if args.cmd == "compare":
        ref_data = json.loads(Path(args.ref_json).read_text(encoding="utf-8"))
        result = compare_profiles(
            ref_data,
            args.cand_wav,
            gender=args.gender,
            text=args.text,
            syllables=args.syllables,
            pitch_shift_st=args.pitch_shift_st,
            rate_shift_pct=args.rate_shift_pct,
            f0_tol_st=args.f0_tol_st,
            iqr_tol_st=args.iqr_tol_st,
            rate_tol_pct=args.rate_tol_pct,
            tilt_tol_db=args.tilt_tol_db,
            min_score=args.min_score,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
