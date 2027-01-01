---
name: tts-voice-street-casting
description: Self-contained skill to scout quantitative acoustic metrics and vocal style from a reference video or audio clip, run closed-loop VoiceDesign auditions gated by both objective acoustic deltas and direct listening, and save a clean studio-grade original clone profile in tts-designer without direct cloning. Use when the user provides a video/audio clip (or a tts-voice-scout profile) and asks to create a matching or shifted original voice in tts-designer.
---

# `tts-voice-street-casting`

Scout the vocal style and objective acoustic profile of a reference video or audio clip, run a fixed-prompt casting loop (extract and analyze, loop attempts, measure deltas and listen, then clone), and save a clean, studio-grade original voice profile in `tts-designer`.

This skill is self-contained for use in any project workspace.

## 1. Non-negotiable guardrails

1. Style casting, never direct cloning: Never upload, extract, or clone source video or audio directly into `tts-designer` (do not use `/v1/voices/from-audio` on reference media). Always generate a brand-new original voice via `VoiceDesign` (`voice="voice-design"`) from acoustic descriptions so the result is studio-clean and original.
2. No real-person impersonation: Describe purely acoustic and stylistic traits (register, timbre, cadence, energy). Never name or impersonate real individuals.
3. Translate numbers into plain voice-directing English (25-45 words): Never put raw `Hz` or `dB` numbers or textbook DSP jargon into `VoiceDesign` `instructions`. Use `scripts/analyze_voice.py` outside the prompt as your cue extractor and objective audition filter.
4. Fixed-prompt resampling (never auto-rewrite per attempt): Qwen3 `VoiceDesign` has stochastic seed variance across takes. Once the prompt is drafted and printed, resample that exact same prompt across attempts (`k = 1 .. max_attempts`) to find the best-matching take. Never mutate or rewrite the prompt automatically between attempts on seed noise; only edit the prompt if the user explicitly asks to adjust a trait.
5. Visible step-by-step progress (never run silently): Always emit visible assistant text at every stage: Step 1 extraction and analysis summary, Step 2 prompt and script reveal before `Try 1`, a 1-line progress update after every Step 3 attempt (`Try k/N`), and Step 4 final verification report. Never chain multiple steps or attempts in silent tool loops without visible updates.

## 2. Mandatory MCP requirement, tools, and hard constraints

1. `tts-designer` MCP is required:
   - Require `tts-designer` MCP (`/mcp`) to be connected (`server_status`, `list_voices`, `get_presets`, `synthesize_speech`, `design_voice`, `update_voice`). If unavailable, stop immediately and instruct the user to enable MCP (`MCP_ENABLED=true`).
2. Media and analyzer tools:
   - Media extraction: `yt-dlp` (YouTube/web URLs) or `ffmpeg`/`ffprobe` (local files).
   - Bundled analyzer: `scripts/analyze_voice.py` (`.venv/bin/python <skill_dir>/scripts/analyze_voice.py` or `uv run --with numpy --with scipy --with soundfile python3 <skill_dir>/scripts/analyze_voice.py`).
3. Hard server constraints:
   - Profile ID regex: `^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$` (put display titles in `display_name`).
   - VoiceDesign 40 weighted-word limit (`auto_chunk=False`; CJK 5+ char phrases count as `(cjk_len + 3) // 4`).
   - Single TTS model slot: batch all `VoiceDesign` auditions back-to-back before switching to `design_voice` and clone verification.
   - `published=True` profiles cannot be overwritten without unpublishing first (`update_voice(name=..., published=False)`).
   - Leave `sampling_preset`, `pause_preset`, and `target_lufs` unset (`null`) on general-purpose profiles.

## 3. Guided interview and confirmation gate (3-line check)

Always run one 3-line confirmation before starting, skipping only if the user explicitly says "just run", "바로 해줘", or "알아서 해줘":

1. Source & profile: `<url/path>` (`window`) -> `<name>` / `<display_name>` (`language`, `match` vs `shift`, presets=`null`)
2. Loop contract: `min_score=85`, `max_attempts=10` (1 take per attempt, exact same prompt), `stop_logic=AND` (`AND` vs `OR`), `on_max_attempts=escalate_top3`
3. Confirm: Ask whether to start as-is or change any number or name.

## 4. Step-by-step workflow

### Step 1: Extract reference clip and build `ref_profile.json`

(Skip Step 1 and Step 2 if the user already supplied a `tts-voice-scout` `ref_profile.json` and prompt; jump straight to Step 3.)

Extract only a clean 20-40s solo-speech segment with minimal BGM or overlap to `/tmp/street_cast_ref.wav` (mono 24kHz WAV), and never download full long videos:
- Local file: `ffmpeg -y -ss <start_sec> -t 35 -i "<source_media>" -vn -ac 1 -ar 24000 -c:a pcm_s16le "/tmp/street_cast_ref.wav"`
- YouTube / web URL: `yt-dlp -x --audio-format wav --postprocessor-args "ffmpeg:-ac 1 -ar 24000" --download-sections "*00:00:15-00:00:55" --force-overwrites -o "/tmp/street_cast_ref.%(ext)s" "<url>"` (if YouTube returns 403 on a dubbed/visionos stream, inspect `yt-dlp -F <url>` and pass `-f <hls_original_audio_id>`).

Run `analyze` to produce `/tmp/street_ref_profile.json`:
```bash
.venv/bin/python <skill_dir>/scripts/analyze_voice.py analyze /tmp/street_cast_ref.wav \
  --gender auto \
  --out /tmp/street_ref_profile.json
```
- Visible Step 1 update: Right after `analyze` completes, emit a 1-line visible assistant text update (extracted window, `F0`, `IQR`, `rate`, `bgm_detected`) alongside the next tool call (`read_file` to listen).

### Step 2: Listen, draft a 25-45 word prompt, and print it

Listen directly to `/tmp/street_cast_ref.wav` alongside `/tmp/street_ref_profile.json` (`acoustic_cues`, `pitch`, `rhythm`, `spectral`, `meta.bgm_detected`).
- Fuse `acoustic_cues` (`register`, `resonance_placement`, `phonation_texture`, `delivery_style`, `inflection`, `pacing`, `terminal_cadence`, `dynamic_envelope`) with listening nuances (specific persona/context, consonant attack, emotional temperature, and deliberate `shift` adjustments if requested) into a single comma-joined plain voice-directing English sentence of 25-45 words (`age/nationality/gender/register` first; end with `clean studio recording, zero sighs, zero laughter`). Avoid textbook DSP jargon so Qwen3 follows every cue reliably.
- Clone-friendly delivery: Avoid extreme vocal-fold collapse cues (`"whispery"`, `"breathy"`), while allowing natural `"warm"`, `"gentle"`, `"soft-spoken"` cues when they match the reference voice. Never contradict `acoustic_cues.register`: preserve `"bright clear tenor"` or `"light tenor"` (`F0 >= 156 Hz`) and female registers verbatim without injecting pitch-lowering words like `"low-mid"`, `"deep"`, `"chesty"`, or `"baritone"`; for female voices, use explicit `"female voice"` or `"feminine mid-range"` cues.
- Write a 12-15s optimal (10-18s acceptable, `<= 40` weighted words) audition script in the target language matching the intended style and prosody (for calm or controlled targets with `IQR <= 4.5 st`, avoid rising hooks like Korean `~는데요,` and use balanced declarative comma clauses):
  - Safe lengths: EN 28-36 words, KO 22-32 어절, ZH 50-65 chars, JA 55-75 chars.
- Mandatory prompt reveal (visible text): Immediately before or alongside the `Try 1` tool call, always emit as visible assistant text (never withhold until the loop finishes):
  1. The target acoustic summary and metric-to-phrase rationale,
  2. The extracted `VoiceDesign` prompt verbatim in a fenced code block (this exact prompt will be resampled across attempts), and
  3. The audition `text`.

### Step 3: Simple fixed-prompt loop (`k = 1 .. max_attempts`)

Maintain a cumulative `attempts_log` across `k = 1 .. max_attempts` using the exact same printed prompt verbatim on every attempt (never rewrite between attempts):

1. Generate 1 take (`k`) via `synthesize_speech`:
   - `voice="voice-design"`, `save_history=False`, `response_format="wav"`, `auto_chunk=False`, `trim_silence=False`.
2. Download, measure (`compare`), and listen:
   - Save to `<scratch_dir>/street_try_<k>.wav` (or `/tmp/street_try_<k>.wav`).
   - Run `compare` against `/tmp/street_ref_profile.json` with `--min-score <min_score>` (Voice-Identity-First scoring: `Voice Identity 70%` [`Timbre/MFCC/Formants 45%` + `F0 25%`] + `Prosody/Pacing 30%` [`Inflection/Cadence 20%` + `Rate 10%`, `rate_tol=25%`]):
     ```bash
     .venv/bin/python <skill_dir>/scripts/analyze_voice.py compare /tmp/street_ref_profile.json <cand_wav> \
       --text "<audition_text>" --min-score 85
     ```
     (Add `--pitch-shift-st <N>` or `--rate-shift-pct <P>` if casting in `shift` mode.)
   - Listen directly (`read_file`) to score Voice Identity / Timbre Match (1-5) first, plus Cleanliness (1-5) (`Cleanliness == 5` means zero sighs, zero giggles, zero clipping, `10.0-18.0s`). Treat minor pacing differences lightly since runtime `speed` and `pause_preset` adjust pacing.
   - Emit a 1-line visible text progress update (`Try k/N`, `score`, `voice_id% / mfcc%`, `deltas`, `Cleanliness`, `~/` path) to the user alongside the next tool call. Never loop silently across attempts without visible output.
3. Evaluate stopping contract (`AND` vs `OR`):
   - `AND` mode (default): Stop immediately if `Cleanliness == 5` AND subjective 5 axes `>= 4/5` AND `gates.strict_pass == True` (`score >= min_score`, `tier1_pass`, `tier2_pass` if non-BGM).
   - `OR` mode: Stop immediately if `Cleanliness == 5` AND (`score >= min_score` OR (`tier1_pass == True` AND listening `>= 4.5/5`)).
   - Otherwise repeat (`k + 1`) with the exact same prompt until `max_attempts`.
   - Budget exhausted (`k == max_attempts`): Present the Top N clean takes (or all top takes if fewer than N were clean) with `~/` paths and the full attempt table so the user can listen and pick.

### Step 4: Lock original profile (`design_voice`), verify, and clean up

1. Lock the winning candidate's `source_job_id` via `design_voice` (`sampling_preset=null`, `pause_preset=null`, `target_lufs=null` for general-purpose profiles).
2. Optional avatar thumbnail: If requested and an image tool is available, generate a square portrait or icon and upload via `POST <base_url>/admin/voices/{name}/avatar`.
3. Run a 15-25s (3-4 sentences, multi-chunk) `synthesize_speech` verification on the saved clone profile (`save_history=True`, `response_format="mp3"`), listen to confirm multi-chunk tone and pitch consistency and ending stability, and check `speaker_similarity` (`>= 0.70` expressive / `>= 0.80` calm).
4. Remove temporary files in `/tmp/street_*`.

Report concisely:
- Loop summary & attempt table (`Try 1` to `Try X`): `attempts_run / max_attempts`, `min_score`, `stop_logic`, exit reason, and per-attempt `job_id`, `score`, `grade`, `ΔF0`, `ΔIQR`, `Δrate`, `Cleanliness`, `~/` path.
- Winner similarity breakdown: `numeric_score_100 / 100` (`grade`), `axis_similarity_pct`, plus listening summary.
- Profile & verification: extracted `instructions`, audition `text`, `name`/`display_name`/presets=`null`, and verification `chunk_count`, `duration_sec`, `speaker_similarity`, `history_id`.
