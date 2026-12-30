# tts-designer MCP Guide

[한국어 문서](./mcp.ko.md)

Streamable HTTP MCP endpoint at `/mcp` (disabled by default). For HTTP routes and SDK examples, see [docs/api.md](./api.md). Both guides are served combined at `GET /llms.txt`.

## Setup

1. Enable **Enable MCP server (`/mcp`)** in Settings (applies immediately) or set `MCP_ENABLED=true` in `.env`.
2. Register the endpoint in your MCP client:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

| Environment | Setting |
|---|---|
| Docker on macOS | Set `TTS_HOST=0.0.0.0` in `.env` and connect to `http://host.docker.internal:8880/mcp`. |
| Subpath reverse proxy | Set `TTS_ROOT_PATH=/tts` or forward `X-Forwarded-Prefix: /tts` so returned URLs include the prefix. |

## Tools (`POST /mcp`)

### Voices

| Tool | Key arguments | Behavior |
|---|---|---|
| `list_voices` | `q`, `language`, `gender`, `mode`, `tags`, `favorite`, `published`, `deprecated` (`false`\|`true`\|`all`), `ready`, `sort`, `limit`, `offset` | List, filter, sort, and paginate voice profiles. |
| `get_voice` | `name` | Fetch profile details, `sample_audio_url`, and bound presets. |
| `get_presets` | (none) | List numeric `sampling_preset`, `pause_preset`, and `target_lufs` values and server defaults. |
| `design_voice` | `name`, `source_job_id` / `source_history_id` (or `instructions` + `sample_text`), `start_sec`, `end_sec`, `auto_transcribe`, presets, `overwrite` | Lock an audition/generation as a `clone` profile, or synthesize a new voice from `instructions`. |
| `update_voice` | `name`, `display_name`, `description`, `gender`, `language`, `tags`, `favorite`, `published`, `deprecated`, presets | Update metadata, tags, presets, or flags (published profiles reject edits and deprecation). |
| `deprecate_voice` | `name`, `deprecated` (`true`/`false`) | Soft-deprecate or restore a profile (unpublish first if published). |
| `duplicate_voice` | `source_name`, `new_name`, `display_name`, `tags`, presets, `start_sec`, `end_sec`, `auto_transcribe` | Duplicate a profile with optional trimming and preset overrides. |
| `clip_voice` | `source_name`, `start_sec`, `end_sec`, `new_name`, `ref_text`, `auto_transcribe`, presets, `overwrite` | Trim a `clone` reference clip in-place or into a new profile. |

### Synthesis, jobs, history, and memory

| Tool | Key arguments | Behavior |
|---|---|---|
| `synthesize_speech` | `text`, `voice` (or `'voice-design'`), `response_format`, `speed`, `language`, `instructions`, `gender`, `with_timings`, presets, `save_history` | Synchronous synthesis returning `job_id`, `history_id`, `audio_url`, optional `timings_url`/`words`, `chunk_count`, and `speaker_similarity`. |
| `start_speech_job` | Same as `synthesize_speech` | Start an async job for long scripts (returns `job_id` immediately). |
| `get_speech_job` | `job_id` | Poll status, `stage`/`progress`, `elapsed_seconds`, and download URLs. |
| `list_speech_jobs` | `include_recent`, `limit`, `ids` | List active (`running`, `cancelling`, `queued`) and recent jobs (`limit` `1..500`, `ids` filter) across all channels. |
| `cancel_speech_job` | `job_id` | Cancel a queued or running job. |
| `list_history` | `limit`, `offset`, `q`, `voice`, `source`, `status`, `response_format`, `has_timings` | Search Generation History (read-only) across Studio, API, and MCP. |
| `server_status` | (none) | Inspect loaded TTS/Whisper models, queue depth, and pending unload countdown. |
| `unload_models` | `mode` (`now`\|`if_idle`), `grace_seconds` | Unload cached models from RAM immediately or after an idle grace period. |

## Standard workflows

### Audition, listen, and lock clone

1. Call `synthesize_speech` with `voice="voice-design"`, `save_history=False`, English `instructions` (gender and vocal register first, avoiding `"smile"` or breathy cues), and a 12-15s comma-joined single sentence.
2. Download and listen to `audio_url`; adjust `instructions` and retry until onset, tone, and ending are clean.
3. Lock the winning take via `design_voice(name="...", source_job_id="<job_id>")` (or `source_history_id` from `list_history`). Leave tail margin when trimming with `start_sec`/`end_sec`.
4. Verify with one `synthesize_speech` check on the saved clone (`speaker_similarity` typically `>= 0.80`).

### Long scripts and lifecycle

- Use `start_speech_job` + `get_speech_job` for long scripts; manage active queues with `list_speech_jobs` and `cancel_speech_job`.
- Use `duplicate_voice` for format variants, `clip_voice` to trim noise, and `deprecate_voice` to retire unused profiles for review in Web Studio.

## Preset precedence

Precedence: `request preset > profile preset > global Settings` (inspect defaults via `get_presets`). Leave `sampling_preset`, `pause_preset`, and `target_lufs` as `null` on general-purpose profiles; bind them only on format-locked profiles (for example Shorts `3xs` pause + `-14` LUFS, or Documentary `stable` sampling + `m` pause + `-16` LUFS).
