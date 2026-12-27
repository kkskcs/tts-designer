---
name: tts-run
description: Self-contained skill to turn a text script plus either an existing tts-designer voice profile ID or a voice/character description directly into finished audio (MP3, WAV, FLAC, etc.) and optional Whisper word timestamps via tts-designer MCP. Use when the user asks to synthesize, narrate, or dub a script into audio.
---

# `tts-run`

Turn any script + (existing voice profile ID or natural-language vocal description) into finished audio and optional word-level timestamps using `tts-designer`.

This skill is self-contained for use in any project workspace.

---

## 1. Mandatory MCP Requirement & Runtime Inspection

1. **`tts-designer` MCP is required**:
   - This skill **requires** the `tts-designer` MCP server (`/mcp`) to be connected in the current session (`server_status`, `list_voices`, `get_voice`, `get_presets`, `synthesize_speech`, `start_speech_job`, `get_speech_job`, `cancel_speech_job`, `design_voice`, `deprecate_voice`).
   - If `tts-designer` MCP tools are not available or unreachable, **stop immediately** (do not improvise raw HTTP calls or guess endpoints) and instruct the user to enable MCP (`MCP_ENABLED=true` or the Settings toggle) and connect:
     ```json
     {
       "mcpServers": {
         "tts-designer": {
           "url": "http://127.0.0.1:8880/mcp"
         }
       }
     }
     ```
2. **Read live MCP schemas & server state**:
   - Read the connected `tts-designer` MCP server's instructions and tool schemas for exact parameter signatures.
   - Call `server_status()` to confirm reachability and `get_presets()` when inspecting exact preset values or current server defaults.

---

## 2. Guided Interview & Confirmation Gate (Default)

Always run **one concise confirmation/interview turn** before synthesizing — **skip this turn ONLY if the user explicitly asks to run without asking** (e.g., *"just run"*, *"바로 해줘"*, *"알아서 해줘"*):

- **When script + voice/mood were given**: Present your proposed run plan in a compact summary (resolved/proposed voice, language, format=`mp3`, speed=`1.0`, `with_timings=false`, presets=inherit/proposed, output path) and ask whether to run as-is or adjust.
- **When empty or vague**: First call `list_voices(deprecated="false", ready=True, limit=30)` so you can show available profiles, then ask one grouped turn covering required fields (script text/path, voice choice or description) and optional defaults (format, speed, `with_timings`, role preset override, output file path).

---

## 3. Step 1 — Resolve the Voice

1. **Explicit profile ID provided** (e.g., `en-docu-narrator`):
   - Call `get_voice(name=...)` and confirm `ready=True` (and note `mode`, `language`, and bound presets).
2. **Voice/character description provided** (e.g., *"calm Korean male documentary narrator"*):
   - Search ready active profiles first: `list_voices(q=..., language=..., gender=..., deprecated="false", ready=True, limit=50)`.
   - Reuse the best matching profile if one fits.
3. **No matching profile exists**:
   - **Short script (`<= 40` weighted words)**: Synthesize directly in one shot with `voice="voice-design"`, English acoustic `instructions` (age/gender/register first, `clean studio recording, zero laughter, zero sighs`), and explicit `language`/`gender`.
   - **Long script (`> 40` weighted words)**: `voice="voice-design"` is capped at 40 weighted words (`auto_chunk=False`). Instead:
     1. Run a **12–15s** (acceptable **10–18s**, never `< 10s`) `voice="voice-design"` audition (`save_history=False`, `response_format="wav"`), download and listen to verify it's clean.
     2. Lock it via `design_voice(name=..., source_job_id=...)` (ID matching `^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$`).
     3. Synthesize the full script using that clone profile.
     4. If the user explicitly asked for a throwaway/one-off voice, call `deprecate_voice(name=..., deprecated=True)` afterward.
4. **Mode caveat for `instructions`**:
   - `custom_voice` profiles accept runtime `instructions`; `clone` profiles **ignore** `instructions`.

---

## 4. Step 2 — Choose Sync vs. Async, Parameters & Presets

1. **Sync vs. Async**:
   - **Short/medium scripts** (roughly <= 4–5 sentences): call `synthesize_speech`.
   - **Long/multi-paragraph scripts**: call `start_speech_job` (returns `job_id` immediately) and poll `get_speech_job(job_id=..., include_words=...)` until `status == "done"` (or `"failed"`). Avoid running heavy local CPU/GPU tasks concurrently during long clone jobs. Use `cancel_speech_job(job_id=...)` if the user aborts.
2. **Core synthesis parameters**:
   - `text`, `voice`, `language` (defaults to server setting if omitted), `response_format` (`"mp3"` default; `"wav"`, `"flac"`, `"opus"`, `"aac"`, `"pcm"` supported), `speed` (`1.0` default; `0.5–2.0`), `auto_chunk` (default `true` for clone/custom_voice), `save_history` (default inherits server `record_external_history`), `normalize_text`, `trim_silence`, `normalize_loudness`.
   - **Timestamps**: set `with_timings=True` (and `whisper_language` if auto-detect is unreliable; `include_words=True` by default) to receive `timings_url` and `words[]`.
3. **Presets (`get_presets()` for exact server values)**:
   - Precedence: **request preset > profile preset > global Settings**. Leave `sampling_preset`, `pause_preset`, and `target_lufs` unset (`null`) unless the task calls for an override:
     - **YouTube Shorts / Reels**: `sampling_preset="native"`, `pause_preset="3xs"`, `target_lufs=-14.0`
     - **YouTube Explainer**: `sampling_preset="balanced"`, `pause_preset="s"`, `target_lufs=-14.0`
     - **Documentary / Narration**: `sampling_preset="stable"` or `"balanced"`, `pause_preset="s"` or `"m"`, `target_lufs=-16.0`
     - **Audiobook**: `sampling_preset="stable"`, `pause_preset="m"`, `target_lufs=-19.0`
4. **Script hygiene**:
   - Ensure sentences end with punctuation (`.` / `。` / `!` / `?`) so chunking breaks cleanly at sentences/clauses rather than wrapping across bare line breaks.
   - For Japanese scripts with rare/technical kanji, prefer hiragana for unusual readings to avoid mispronunciation.

---

## 5. Step 3 — Download, Listen & Report

1. Download `audio_url` (to the user's requested output file path, or a scratch path if none was given; also download `timings_url` JSON if requested).
2. Listen to the generated audio (at least spot-checking start, chunk transitions, and ending; if this runtime cannot directly listen to audio, share `audio_url` with the user) and inspect metrics:
   - Confirm clean pronunciation, intact ending, and healthy `speaker_similarity` for clone voices (flag if `< 0.65` or if a chunk drifts).
3. Report concisely:
   - **Outputs**: output file path & `audio_url` (plus `timings_url` / `word_count` if `with_timings=True`).
   - **Generation conditions**: resolved `voice` (+ mode), exact verbatim `instructions` (whenever `voice="voice-design"`, `custom_voice`, or an ad-hoc clone voice was synthesized), and effective parameters (`language`, `response_format`, `speed`, `auto_chunk`, `sampling_preset` / `pause_preset` / `target_lufs` noting inherited vs. overridden, `with_timings`).
   - **Metrics & listening check**: `duration_sec`, `chunk_count`, `generation_time_sec`, `speaker_similarity`, `history_id`, and brief listening notes (pronunciation, per-chunk consistency, ending).
