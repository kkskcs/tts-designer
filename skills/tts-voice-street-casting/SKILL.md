---
name: tts-voice-street-casting
description: Self-contained skill to scout vocal style, register, cadence, and mood from a reference video or audio file, run iterative VoiceDesign auditions with A/B listening and prompt refinement, and save a clean studio-grade original clone profile in tts-designer without direct cloning. Use when the user provides a video or audio clip and asks to create a similar-sounding original voice in tts-designer.
---

# `tts-voice-street-casting`

Scout the vocal style of a reference video or audio clip, run an iterative **Extract -> 5-Axis Analyze -> Audition -> A/B Listen -> Refine -> Clone** casting loop, and save a clean, studio-grade **original** voice profile in `tts-designer`.

This skill is self-contained for use in any project workspace.

---

## 1. Non-Negotiable Guardrails

1. **Style casting, never direct cloning**: NEVER upload, extract, or clone the source video/audio directly into `tts-designer` (do NOT use `/v1/voices/from-audio` on reference media). Always generate a brand-new original voice via `VoiceDesign` (`voice="voice-design"`) from acoustic descriptions so the result is studio-clean (zero source BGM, reverb, or mic artifacts) and genuinely original.
2. **No real-person impersonation**: Describe purely **acoustic and stylistic traits** (register, timbre, cadence, energy). Never name or impersonate real individuals.

---

## 2. Mandatory MCP Requirement, Tools & Hard Constraints

1. **`tts-designer` MCP is required**:
   - This skill **requires** the `tts-designer` MCP server (`/mcp`) to be connected in the current session.
   - If `tts-designer` MCP tools (`server_status`, `list_voices`, `get_presets`, `synthesize_speech`, `design_voice`, `update_voice`) are not available or unreachable, **stop immediately** (do not improvise raw HTTP calls) and instruct the user to enable MCP (`MCP_ENABLED=true` or the Settings toggle) and connect:
     ```json
     {
       "mcpServers": {
         "tts-designer": {
           "url": "http://127.0.0.1:8880/mcp"
         }
       }
     }
     ```
   - Read the connected `tts-designer` MCP server's instructions and tool schemas, and call `server_status()` / `get_presets()` at runtime to inspect live model state and server defaults.
2. **Media extraction tools**: Use whatever fits the input source (e.g., `ffprobe`/`ffmpeg` for local files, `yt-dlp` for YouTube/web URLs).
3. **Hard server constraints**:
   - Profile ID regex: `^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$` (put display titles in `display_name`).
   - VoiceDesign **40 weighted-word limit** (`auto_chunk=False`; CJK 5+ char phrases count as `(cjk_len + 3) // 4`).
   - **Single TTS model slot**: batch all `VoiceDesign` auditions back-to-back before switching to `design_voice` + clone verification.
   - `published=True` profiles cannot be overwritten without unpublishing first (`update_voice(name=..., published=False)`).
   - Leave `sampling_preset`, `pause_preset`, and `target_lufs` **unset (`null`)** on general-purpose profiles.

---

## 3. Guided Interview & Confirmation Gate (Default)

Always run **one concise confirmation/interview turn** before extracting/auditioning — **skip this turn ONLY if the user explicitly asks to run without asking** (e.g., *"just run"*, *"바로 해줘"*, *"알아서 해줘"*):

- **When media + brief were given**: Present your proposed defaults in a compact summary (inferred target language, optional start/end window if any, proposed `name`, `display_name`, `tags`, presets=`null`, avatar=`no`) and ask whether to proceed as-is or adjust.
- **When empty or vague**: Ask one grouped turn covering required fields (reference path/URL + optional window, target language) and optional defaults (`name`/`display_name`, auto-fill `description`/`tags`, presets, square avatar thumbnail if image tool is available).

---

## 4. Step-by-Step Workflow

### Step 1 — Inspect Media & Extract Clean Solo-Speech Clip

- **Goal**: Using the best available tool for the source (local video/audio, YouTube/web URL, etc.), extract **only a clean 10–20s solo-speech segment** with minimal BGM/overlap to `/tmp/street_cast_ref.wav` (mono 24kHz WAV) — **never download full long videos** and never modify source files.
- **Hints**:
  - Local file: inspect with `ffprobe`, then `ffmpeg -y -ss <start_sec> -t 16 -i "<source_media>" -vn -ac 1 -ar 24000 -c:a pcm_s16le "/tmp/street_cast_ref.wav"`
  - YouTube / web URL: `yt-dlp -x --audio-format wav --download-sections "*00:00:30-00:00:50" -o "/tmp/street_cast_ref.%(ext)s" "<url>"`
  - If a needed media tool is missing, ask the user to install it or provide a local audio clip.

### Step 2 — 5-Axis Acoustic Analysis

Listen directly to `/tmp/street_cast_ref.wav` and score/describe these 5 axes:
1. **Register & Pitch**: Gender, apparent age, pitch band (e.g. deep baritone, warm tenor, bright alto, high anime soprano).
2. **Timbre & Resonance**: Smooth, crisp, chesty, slightly husky, nasal, bright, intimate close-mic.
3. **Articulation & Diction**: Sharp consonants vs. relaxed conversational phrasing, standard broadcast vs. casual dubbing.
4. **Pacing & Cadence**: Brisk/punchy vs. unhurried/deliberate, rising vs. settled phrase endings.
5. **Energy & Mood + Exclusions**: Calm authoritative, warm storytelling, upbeat creator, etc., plus explicit ban on source BGM/reverb/sighs/laughter (`clean studio recording, zero laughter, zero sighs, no dramatic pauses`).

Convert the 5 axes into English `instructions` (age/nationality/gender/register first) and write a **single comma-joined flowing sentence** targeting **12–15s optimal (acceptable 10–18s, `<= 40` weighted words)** in the target language:
- Safe audition lengths: EN 28–36 words, KO 22–32 어절, ZH 50–65 chars, JA 55–75 chars (use hiragana for rare kanji).
- **Clone-friendly delivery**: Avoid weak-energy cues (`"intimate"`, `"soft"`, `"whispery"`, `"breathy"`) that cause Base clone regression toward an average voice; prefer clear projected studio presence and continuous smooth flow without choppy internal pauses. For female voices, avoid `"deep"`, `"low"`, or `"chesty"` (which can flip VoiceDesign to male) and use explicit `"female voice"` / `"feminine mid-range"` cues instead.

### Step 3 — Iterative Audition & A/B Listening Loop (Up to 3 Rounds)

1. **Round 1**: Generate **2–3 candidates** back-to-back via `synthesize_speech`:
   - `voice="voice-design"`, `save_history=False`, `response_format="wav"`, `auto_chunk=False`, `trim_silence=False` (leave `normalize_loudness` unset to inherit server defaults).
   - Slightly vary secondary timbre/pacing cues across candidates to bracket the target style.
2. **A/B Listen & 1–5 Rubric**: Download candidates to `/tmp/street_cand_<round>_<i>.wav` and listen side-by-side against `/tmp/street_cast_ref.wav`:
   - Rate each axis `1–5` + **Cleanliness** (`5` = zero sighs, zero giggles, zero clipping, **12–15s optimal / 10–18s acceptable** duration; reject `< 10s` or `> 18s`).
   - **Never rely on automated speaker-embedding similarity** against noisy/BGM-heavy reference audio — rely on direct A/B listening.
   - *Text-only agent fallback*: If this runtime cannot directly listen to audio, present the candidate `audio_url` links to the user for feedback before refining the next round.
3. **Stop or Refine**:
   - **Accept** as soon as a candidate scores **Cleanliness = 5** and **>= 4 on all 5 acoustic axes**.
   - Otherwise, run **Rounds 2–3** adjusting only the lagging axes (e.g., too bright -> `"deeper warm baritone"`; too slow -> `"brisker punchier pacing"`; sigh present -> remove periods/breathy words).
   - **Escalation**: If after 3 rounds no single take clearly dominates, present the **top 2 candidates** (audio paths/URLs + axis strengths/trade-offs) so the user can pick before locking.

### Step 4 — Lock Original Profile (`design_voice`), Verify & Clean Up

1. Lock the winning candidate's `source_job_id` via `design_voice` (`sampling_preset=null`, `pause_preset=null`, `target_lufs=null` for general-purpose profiles; avoid tight end-of-word trims).
2. **Optional avatar thumbnail**: If requested (and an image-generation tool is available), generate a square portrait/icon matching the cast persona and upload it via `POST <base_url>/admin/voices/{name}/avatar` (deriving `<base_url>` from `sample_audio_url`), or save locally for Web Studio drag-and-drop.
3. Run a **15–25s (3–4 sentences, multi-chunk)** `synthesize_speech` verification on the saved clone profile (`save_history=True`, `response_format="mp3"`) — never a tiny 5–8s clip — then listen to confirm multi-chunk stitching, per-chunk tone/pitch consistency, character reproduction, ending stability, and healthy `speaker_similarity` (`>= 0.70` expressive / `>= 0.80` calm).
4. Remove temporary files in `/tmp/street_*`.

Report concisely:
- **Reference & analysis**: extracted media clip window (e.g., `00:35–00:53`) and 5-axis acoustic profile.
- **Generation conditions**: exact verbatim winning `instructions`, audition `text`, rounds run + key prompt refinements across rounds (if >1 round), and any trim window (`start_sec`/`end_sec`).
- **Profile**: `name`, `display_name`, `language`, `gender`, `tags`, reference `duration_sec`, and bound presets (`sampling_preset`, `pause_preset`, `target_lufs` or `null`).
- **Verification**: effective synthesis settings, `chunk_count`, `duration_sec`, `speaker_similarity`, `history_id`, and a brief listening summary (including per-chunk tone consistency).
