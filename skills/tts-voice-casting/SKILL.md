---
name: tts-voice-casting
description: Self-contained skill to cast, audition, verify, and lock reusable tts-designer clone voice profiles from natural-language vocal nuances, character briefs, or target languages (Audition -> Listen -> Clone -> Verify). Use when the user asks to create, cast, or design a new voice profile in tts-designer.
---

# `tts-voice-casting`

Design, audition, listen-verify, and lock reusable `clone` voice profiles in `tts-designer` using the **Audition -> Listen -> Clone -> Verify** pipeline.

---

## 1. Mandatory MCP Requirement & Runtime Inspection

1. **`tts-designer` MCP is required**:
   - This skill **requires** the `tts-designer` MCP server (`/mcp`) to be connected (`server_status`, `list_voices`, `get_presets`, `synthesize_speech`, `design_voice`, `update_voice`, `clip_voice`, `deprecate_voice`, `list_history`).
   - If `tts-designer` MCP tools are unavailable or unreachable, **stop immediately** (do not improvise raw HTTP calls) and instruct the user to enable MCP (`MCP_ENABLED=true` or the Settings toggle) and connect:
     ```json
     {
       "mcpServers": {
         "tts-designer": {
           "url": "http://127.0.0.1:8880/mcp"
         }
       }
     }
     ```
2. **Read live schemas & state**: Inspect the connected MCP tool schemas, call `server_status()` to verify reachability/loaded model, `list_voices(deprecated="all", ready=null, limit=200)` to avoid ID collisions, and `get_presets()` for exact preset values and server defaults.

---

## 2. Hard Server Constraints

- **Profile ID format**: `^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$` (put Korean/friendly titles in `display_name`).
- **VoiceDesign 40 weighted-word limit**: `voice="voice-design"` enforces `auto_chunk=False` and rejects inputs over **40 weighted words** (CJK 5+ char phrases count as `(cjk_len + 3) // 4`).
- **Single TTS model slot**: Batch all `VoiceDesign` auditions back-to-back before switching to `design_voice` + clone verification to avoid model-eviction reloads.
- **Published lock rule**: `published=True` profiles cannot be overwritten, edited, clipped, or deprecated without unpublishing first (`update_voice(name=..., published=False)`).
- **`instructions` by mode**: `custom_voice` accepts runtime `instructions`; `clone` profiles **ignore** `instructions`.
- **Presets are optional**: Leave `sampling_preset`, `pause_preset`, and `target_lufs` **unset (`null`)** on general-purpose profiles; bind them only for role-locked voices (precedence: `request > profile > global Settings`).

---

## 3. Guided Interview & Confirmation Gate (Default)

Always run **one concise confirmation/interview turn** before generating audio — **skip this turn ONLY if the user explicitly asks to run without asking** (e.g., *"just run"*, *"no questions"*, *"바로 해줘"*, *"알아서 뽑아줘"*):

- **When the user gave a brief** (e.g., *"Korean anime heroine voice"*): Do not re-ask what they already stated as blank questions. Instead, **present your concrete defaults in a compact summary** and ask whether to run as-is or adjust:
  - Target language, gender/age & detailed vocal tone
  - Proposed profile `name` (ID), `display_name`, `description`, `tags`
  - Role/presets (`null` for general-purpose vs. Shorts/Documentary/Audiobook)
  - Optional square avatar thumbnail (default: no; offer if an image-generation tool is available)
- **When the user gave an empty or vague prompt**: Ask the required fields (language, gender/age/nuance, role) + optional defaults (ID, metadata auto-fill, presets, avatar) in one grouped turn.

---

## 4. Step-by-Step Casting Workflow

### Step 1 — Craft `instructions` & Audition Script

1. **`instructions` (always English, acoustic traits first)**:
   - Order: **Age & nationality/accent + Gender + Vocal register -> Articulation -> Pacing & delivery -> Clean-studio exclusions**.
   - Documentary example: `"Mid-30s American male documentary narrator, warm resonant baritone, crisp articulation, calm authoritative steady pacing, clean studio recording, zero laughter, zero sighs, no dramatic pauses"`
   - Anime example: `"Young Korean female animation voice actress, bright high-pitched sweet sparkling tone, crisp clear Seoul Korean dubbing articulation, cheerful energetic delivery, clean studio recording, zero giggles, zero laughter, zero sighs, no awkward pauses"`
   - Avoid `"smile"`, `"playful chuckle"`, `"intimate"`, `"soft"`, `"whispery"`, or `"breathy"` unless you specifically want laughs or weak/airy delivery — weak vocal-cord closure causes Base clone regression toward an average voice. Prefer **clear projected voice, firm vocal presence, and continuous smooth flow without choppy internal pauses**.
2. **Audition `text` (target 12–15s, max ~18s, `<= 40` weighted words)**:
   - Write a **single comma-joined flowing sentence** (no internal `.` / `。` / `!` / `?`), because VoiceDesign often inserts sighs at sentence boundaries.
   - Safe targets: **EN** 28–36 words · **KO** 22–32 어절 · **ZH** 50–65 chars · **JA** 55–75 chars (use hiragana for rare kanji).

### Step 2 — Run Auditions (`save_history=False`)

Call `synthesize_speech` with `voice="voice-design"`, explicit `language` and `gender`, `response_format="wav"`, `save_history=False`, `auto_chunk=False`, `trim_silence=False`, `instructions`, and `text` (leave `normalize_loudness` unset to inherit server defaults so audition volume matches Studio). Run multiple candidates back-to-back before locking any profile.

### Step 3 — Mandatory Listen Gate & Troubleshooting

Download `audio_url` to `/tmp/audition_<name>.wav` (`curl -sS`) and **listen directly**. Never lock a profile without listening. (If this agent runtime cannot directly listen to audio, share `audio_url` with the user for confirmation before locking.)

| Symptom Heard | Cause & Fix |
|---|---|
| Audible sigh / inhale mid-take | Use commas instead of periods, drop breathy words, add `"zero sighs, no dramatic pauses"` |
| Audible chuckle / giggle | Remove `"smile"` / `"playful"`, add `"zero laughter, zero giggles"` |
| Wrong gender, age, or register | Move explicit `"Mid-30s Korean male, deep baritone"` to the start of `instructions` |
| Duration `< 10s` or `> 18s` | Optimal clone reference is **12–15s** (acceptable **10–18s**); adjust audition script length by ~20% and re-audition |
| Trailing syllable clipped / noisy tail | Re-audition OR trim with `start_sec`/`end_sec` leaving tail margin — never cut tightly against the final syllable |
| Low clone similarity (`< 0.70`) / tone drifts toward average voice | Reference was too soft/breathy or had choppy internal pauses; re-audition with clear projected voice, firm steady delivery, and continuous flow |

Retry up to **3 rounds** adjusting only the failing cue until clean.

### Step 4 — Lock Winning Take (`design_voice`) & Verify

1. Lock the exact winning audio via `design_voice(name=..., display_name=..., language=..., gender=..., source_job_id=..., description=..., tags=..., overwrite=...)` (or `source_history_id` found via `list_history`), leaving presets `null` for general-purpose profiles. Use `clip_voice` later if you need to trim a reference, or `deprecate_voice` to retire superseded attempts.
2. **Optional avatar thumbnail**: If requested (and an image-generation tool is available), generate a clean square portrait/icon matching the voice persona and upload it via `POST <base_url>/admin/voices/{name}/avatar` (deriving `<base_url>` from `sample_audio_url` returned by `design_voice`), or save locally for Web Studio drag-and-drop.
3. Run a **15–25s (3–4 sentences, multi-chunk)** `synthesize_speech` verification on the saved profile (`save_history=True`, `response_format="mp3"`) — never a tiny 5–8s clip — then download and listen to verify multi-chunk stitching, per-chunk tone/pitch consistency, sentence pauses, accent, ending stability, and healthy `speaker_similarity` (`>= 0.80` calm / `>= 0.70` expressive). Clean up `/tmp/audition_*.wav`.

Report concisely:
- **Profile**: `name`, `display_name`, `language`, `gender`, `tags`, reference `duration_sec` (plus `start_sec`/`end_sec` if trimmed), and bound presets (`sampling_preset`, `pause_preset`, `target_lufs` or `null`).
- **Generation conditions**: exact verbatim winning `instructions`, audition `text`, and audition rounds run.
- **Verification**: effective synthesis settings (format, presets/speed if overridden), `chunk_count`, `duration_sec`, `speaker_similarity`, `history_id`, and a brief listening summary (including per-chunk tone consistency).
