# tts-designer MCP Guide

For HTTP endpoints, query parameters, and OpenAI SDK examples, see the [HTTP API Guide](./api.md). Both guides are served combined at `GET /llms.txt`.

## Setup and connection

`tts-designer` embeds a Streamable HTTP MCP server at `/mcp` (disabled by default).

1. Enable **Enable MCP server (`/mcp`)** in the Settings tab, or set `MCP_ENABLED=true` in `.env` (toggling in Settings applies immediately with no restart).
2. Add the server URL to any MCP-compatible client:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

- From Docker on macOS: set `TTS_HOST=0.0.0.0` in `.env` and use `http://host.docker.internal:8880/mcp`.
- Behind a subpath reverse proxy: set `TTS_ROOT_PATH=/tts` or forward `X-Forwarded-Prefix: /tts` so returned `audio_url` / `timings_url` / `sample_audio_url` links include the subpath.

## Recommended workflows

### 1. Audition → Listen → Save as Clone (primary voice-casting flow)

VoiceDesign synthesis is stochastic. Audition candidates without creating profiles first, listen to verify gender, tone, and clean audio, and then lock the exact winning take as a reusable `clone` profile:

1. **Audition**: Call `synthesize_speech` with `voice="voice-design"`, `save_history=False`, and `instructions` written in **English with explicit gender and vocal register first** (e.g. `"Young adult Korean male, resonant baritone-tenor, bright upbeat delivery, zero laughter or sighs"`). Avoid cues like `"smile"` or breathy phrasing that can trigger chuckles or sighs.
   - **Optimal reference length & script**: Aim for **12–15s** (at most **~18s**). Use a **comma-joined single flowing sentence** rather than multiple period-separated sentences, because VoiceDesign frequently inserts audible sighs or inhales at sentence boundaries.
2. **Listen & refine**: Download/play the returned `audio_url`. Retry with adjusted `instructions` until the voice matches your target with clean onset and ending.
3. **Save exact audio as Clone**: Lock the winning take directly without re-synthesizing via `design_voice(name="...", source_job_id="<job_id>")` (or `source_history_id` found via `list_history`).
   - If trimming with `start_sec`/`end_sec` (with `auto_transcribe=True` if needed), avoid cutting tightly against a final syllable — leave a natural tail margin or keep a clean full take so the trailing syllable does not bleed into the start of generated chunks.
4. **Verify**: Run one short `synthesize_speech` check on the saved clone profile and listen to confirm clean reproduction and strong `speaker_similarity` (typically `>= 0.80`).

### 2. Long-form synthesis and queue management

- Short/medium scripts: call `synthesize_speech` (returns `job_id`, `history_id`, `audio_url`, optional `timings_url` / `words`, `chunk_count`, and `speaker_similarity` for clone voices).
- Long scripts: call `start_speech_job` (returns `job_id` immediately) and poll `get_speech_job` for live `stage`, `progress`, and `elapsed_seconds`.
- Inspect or cancel active/queued jobs across Studio, API, and MCP with `list_speech_jobs` and `cancel_speech_job`.

### 3. Tuning, variants, and safe retirement

- Update metadata, `tags`, `favorite`, `published`, or preset bindings (`sampling_preset`, `pause_preset`, `target_lufs`) with `update_voice`.
- Create preset-bound variants (for example Shorts vs. Audiobook pacing) with `duplicate_voice`, or trim noise from a clone reference clip with `clip_voice`.
- Retire unused voices safely with `deprecate_voice(name, deprecated=True)` (published voices must be unpublished first). Deprecated profiles are hidden from default listings and reviewed/permanently deleted by humans in Web Studio.

## MCP tools (`POST /mcp`)

| Tool | Key parameters | Purpose |
|---|---|---|
| `list_voices` | `q`, `language`, `gender`, `mode`, `tags`, `favorite`, `published`, `deprecated` (`false`\|`true`\|`all`), `ready`, `sort`, `limit`, `offset` | List, filter, sort, and paginate voice profiles |
| `get_voice` | `name` | Fetch full details, `sample_audio_url`, and preset bindings for one voice |
| `get_presets` | — | List built-in `sampling_preset`, `pause_preset`, and `target_lufs` values and server defaults |
| `design_voice` | `name`, `source_job_id` / `source_history_id` (or `instructions` + `sample_text`), `start_sec`, `end_sec`, `auto_transcribe`, presets, `overwrite` | Save an audition/generation directly as a `clone` profile, or synthesize a new voice from instructions |
| `update_voice` | `name`, `display_name`, `description`, `gender`, `language`, `tags`, `favorite`, `published`, `deprecated`, presets | Update metadata, tags, presets, or flags (published profiles reject metadata/preset edits and deprecation) |
| `deprecate_voice` | `name`, `deprecated` (`true`/`false`) | Soft-deprecate or restore a voice profile |
| `duplicate_voice` | `source_name`, `new_name`, `display_name`, `tags`, presets, `start_sec`, `end_sec`, `auto_transcribe` | Duplicate a profile with optional reference trimming and preset overrides |
| `clip_voice` | `source_name`, `start_sec`, `end_sec`, `new_name`, `ref_text`, `auto_transcribe`, presets, `overwrite` | Trim a `clone` voice's reference audio in-place or into a new profile |
| `list_history` | `limit`, `offset`, `q`, `voice`, `source`, `status`, `response_format`, `has_timings` | Search and browse Generation History (read-only) across Studio, API, and MCP |
| `synthesize_speech` | `text`, `voice` (or `'voice-design'`), `response_format`, `speed`, `language`, `instructions`, `gender`, `with_timings`, presets, `save_history` | Synchronously synthesize speech and return `job_id`, `history_id`, `audio_url`, and optional `timings_url`/`words` |
| `start_speech_job` | Same synthesis options as `synthesize_speech` | Start an async speech synthesis job for long scripts (returns `job_id`) |
| `get_speech_job` | `job_id` | Poll async job status, live `stage`/`progress`, and download URLs |
| `list_speech_jobs` | `include_recent` | List active (`running`, `cancelling`, `queued`) and optional recent jobs across all channels |
| `cancel_speech_job` | `job_id` | Cooperatively cancel a queued or running speech job |
| `server_status` | — | Check loaded TTS/Whisper models, queue depth, and pending unload countdown |
| `unload_models` | `mode` (`now`\|`if_idle`), `grace_seconds` | Unload cached models from RAM immediately or after an idle grace period |

## Preset-first synthesis design

MCP synthesis tools expose the same preset controls as Web Studio (`sampling_preset`, `pause_preset`, `target_lufs`). Call `get_presets` to inspect exact numeric values and current global server defaults; precedence is `request preset > profile preset > global Settings`.

- **Presets are optional**: Leave `sampling_preset`, `pause_preset`, and `target_lufs` unset (`null`) on **general-purpose** profiles so callers can apply different effects per request (inheriting global Settings unless overridden).
- **Bind presets only for specialized roles**: Attach presets only when a profile is intentionally tuned for a specific format (e.g., Shorts `3xs` pause + `-14 LUFS`, or Documentary `stable` sampling + `m` pause + `-16 LUFS`).
