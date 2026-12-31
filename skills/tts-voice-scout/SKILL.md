---
name: tts-voice-scout
description: Standalone skill (no MCP required) to extract quantitative acoustic/prosodic metrics (F0 pitch, semitone span, terminal cadence, speaking rate, spectral balance, BGM detection) and a ready-to-use Qwen3 VoiceDesign prompt + reference profile JSON from any video or audio clip. Use when the user asks to analyze a speaker's voice, extract a voice prompt/nuance, or build a target acoustic profile for casting.
---

# `tts-voice-scout`

Extract **objective acoustic measurements** (`ref_profile.json`) and a **clone-friendly Qwen3 `VoiceDesign` prompt** from a reference video or audio clip — **without** `tts-designer` MCP and **without** direct audio cloning.

This skill is self-contained for use in any project workspace.

---

## 1. Non-Negotiable Guardrails

1. **Acoustic profiling, never direct cloning**: Never feed source media into `/v1/voices/from-audio`. Output a reusable `ref_profile.json` + English `VoiceDesign` prompt describing pure acoustic and stylistic traits.
2. **No real-person impersonation**: Never name or impersonate real individuals in prompts.
3. **Translate numbers into plain voice-directing English**: Do **NOT** stuff raw `Hz`, `dB`, or `syllables/sec` numbers or textbook DSP jargon into Qwen3 `VoiceDesign` `instructions`. Empirical testing shows raw numbers do not track literally and increase sigh/breath artifacts. Use the measured numbers to select clear **voice-directing descriptors** (`bright clear tenor`, `warm low-mid tone with smooth highs`, `brisk steady pace`, `calm falling sentence endings`).

---

## 2. Tools & Runtime

- **Media extraction**: `yt-dlp` (YouTube/web URLs) or `ffmpeg`/`ffprobe` (local files).
- **Bundled analyzer**: `scripts/analyze_voice.py` (uses `numpy`, `scipy`, `soundfile`).
  - Inside `tts-designer` repo: `.venv/bin/python <skill_dir>/scripts/analyze_voice.py ...`
  - Portable fallback: `uv run --with numpy --with scipy --with soundfile python3 <skill_dir>/scripts/analyze_voice.py ...`

---

## 3. Step-by-Step Workflow

### Step 1 — Extract Clean 20–40s Solo-Speech Clip

Extract **only** a 20–40s solo-speech segment (enough for multiple phrases and cadence sampling; never download whole long videos) to `/tmp/voice_scout_ref.wav` (mono 24kHz WAV):

- **Local file**:
  ```bash
  ffmpeg -y -ss <start_sec> -t 35 -i "<source_media>" -vn -ac 1 -ar 24000 -c:a pcm_s16le "/tmp/voice_scout_ref.wav"
  ```
- **YouTube / web URL**:
  ```bash
  yt-dlp -x --audio-format wav --postprocessor-args "ffmpeg:-ac 1 -ar 24000" --download-sections "*00:00:15-00:00:55" --force-overwrites -o "/tmp/voice_scout_ref.%(ext)s" "<url>"
  ```
  *(If YouTube returns 403 on a dubbed/visionos stream, inspect `yt-dlp -F <url>` and pass `-f <hls_original_audio_id>`.)*

### Step 2 — Run Quantitative Acoustic Analysis (`analyze`)

Run `analyze_voice.py analyze` (pass `--text "<spoken_words>"` or `--syllables N` if known; otherwise it automatically uses 300–3000 Hz vocalic envelope-peak rate):

```bash
.venv/bin/python <skill_dir>/scripts/analyze_voice.py analyze /tmp/voice_scout_ref.wav \
  --gender auto \
  --out /tmp/voice_scout_profile.json
```

Inspect the returned JSON:
- `meta.bgm_detected`, `meta.p10_floor_db`, `meta.non_speech_floor_db`, & `meta.snr_proxy_db`: Indicates whether background music is present (when `true`, spectral/formant tails include BGM bleed; rely on `pitch` + `rhythm` + `lowmid` cues).
- `pitch`: `f0_median_hz`, `f0_p10_hz`–`f0_p90_hz`, `f0_iqr_st` (inflection span), `onset_f0_boost_st` (phrase-entry attack vs newsroom punch), `final_f0_drop_st` (phrase-ending direction).
- `rhythm`: `articulation_syl_per_sec` (or `auto_articulation_rate_hz`), `speech_ratio_pct`, `mean_pause_ms`, `mean_phrase_sec`, `phrase_dur_cv` (uniform broadcast cadence vs organic conversational pacing).
- `phonation`: `cpp_db` (Cepstral Peak Prominence), `jitter_pct`, `shimmer_pct`, `hnr_proxy_db`, `rms_dynamic_range_db`.
- `spectral`: `formants_hz` (`f1_hz`, `f2_hz`, `f3_hz` via LPC), `speakers_formant_pct` (2.5–3.5 kHz ring), `dominant_band`, `bands_pct`, `spectral_tilt_db_per_oct`.
- `acoustic_cues`: Pre-mapped vocal-engineering cues including `delivery_style` and a compact `acoustic_backbone`.

### Step 3 — Listen Directly & Fuse the 8-Dimension Vivid Prompt Blueprint

Listen directly to `/tmp/voice_scout_ref.wav` to capture nuances numbers miss, and fuse `acoustic_cues` with qualitative traits into a **crisp 25–45 word plain voice-directing English prompt** (single comma-joined sentence, `age/nationality/gender/register` first, zero raw `Hz`/`dB` numbers, zero textbook DSP jargon like `"modal phonation"` or `"flat-arch"`, zero clone-breaking weak cues like `"soft"` / `"whispery"` / `"breathy"` / `"intimate"`):

1. **Age, Nationality, Gender & Register**: Use `acoustic_cues.register` verbatim (e.g., `Mid-30s Korean male bright clear tenor`). Never contradict it with pitch-lowering words (`"low-mid"`, `"deep"`, `"chesty"`, `"baritone"`) on bright tenors (`F0 >= 156 Hz`) or female voices.
2. **Persona & Speaking Context**: Name the exact communicative role/setting (e.g., `calm YouTube market explainer` or `late-night tech podcast host` — never generic `"narrator"`).
3. **Resonance Placement & Formants**: Use `acoustic_cues.resonance_placement` (e.g., `warm low-mid tone with smooth highs`).
4. **Phonation & Vocal Fold Texture**: Use `acoustic_cues.phonation_texture` (`clean clear voice` / `smooth natural voice` / `slightly textured close-mic voice`).
5. **Articulation & Delivery Style**: Fuse `acoustic_cues.delivery_style` with consonant attack heard by ear (e.g., `calm matter-of-fact delivery without stiff newsroom punching`).
6. **Inflection, Pacing & Terminal Cadence**: Fuse `acoustic_cues.inflection`, `pacing`, and `terminal_cadence`.
7. **Dynamic Envelope & Emotional Temperature**: Fuse `acoustic_cues.dynamic_envelope` + attitude.
8. **Mic Proximity, Room Dryness & Exclusions**: End with `clean studio recording, zero sighs, zero laughter`.

- **Audition Script Syntax Note**: Match the audition text syntax to `f0_iqr_st` — for calm/controlled targets (`IQR <= 4.5 st`), avoid rising conversational hooks like Korean `~는데요,` or exclamations and use balanced declarative comma clauses instead.

### Step 4 — Deliver Profile + Explicit Extracted Prompt & Clean Up

Always output all three blocks clearly so the user can inspect or pass them straight into `tts-voice-street-casting`:
1. **Acoustic Summary Table + `ref_profile.json` path** (noting `bgm_detected` honestly if `true`).
2. **Metric & Listening -> Prompt Phrase Mapping**: Concise bullet list showing why each specific phrase in the prompt was chosen (measured metric or listening observation).
3. **Extracted VoiceDesign Prompt** (labeled verbatim fenced code block for faithful match + optional shifted variant if requested).
4. Remove `/tmp/voice_scout_ref.wav` (keep `ref_profile.json` if chaining into `tts-voice-street-casting`).
