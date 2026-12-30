# tts-designer API Guide

[한국어 문서](./api.ko.md)

Machine-readable & companion docs:
- OpenAPI JSON: `GET /openapi.json` (public `TTS API` routes only)
- Swagger UI: `GET /docs`
- MCP Guide (16 tools & audition-to-clone guide): [docs/mcp.md](./mcp.md)
- Combined plain-text LLM guide: `GET /llms.txt` (`docs/api.md` + `docs/mcp.md`)

Default local base URL: `http://127.0.0.1:8880` (from Docker on macOS: set `TTS_HOST=0.0.0.0` in `.env` and connect to `http://host.docker.internal:8880`).

## Recommended workflows

### 1. Consume published voices (external apps)

1. Discover published, ready voices with `GET /v1/voices?published=true&ready=true`.
   Only voices marked `published: true` and `ready: true` are intended for external apps (`deprecated` profiles are hidden by default unless `deprecated=true` or `deprecated=all`). Use `sample_audio_url` (e.g. `/voices/{name}/sample`) or `avatar_url` when building voice pickers.
2. Synthesize speech.
   Use `POST /v1/audio/speech` for OpenAI-compatible audio bytes (returns `X-Audio-Duration`, `X-Audio-Sample-Rate`, `X-Resolved-Voice`, `X-Job-Id`, `X-Chunk-Count`, `X-Generation-Time`, and for clone voices `X-Speaker-Similarity` headers), or `POST /v1/audio/speech-with-timings` for JSON containing `audio_base64`, `job_id`, `duration_sec`, `generation_time_sec`, `chunk_count`, `request_params`, `speaker_similarity` (clone voices), and `words: [{word, start, end}]`.
3. Release RAM cleanly after a batch with `POST /v1/unload` (`{"mode": "if_idle", "grace_seconds": 5}`).
   This schedules unload after active and queued synthesis finishes plus the grace period, and cancels automatically if a new synthesis request arrives. Check queue and unload state anytime via `GET /v1/status` (`queued_requests`, `unload_pending`, `unload_in_seconds`).

### 2. Audition, listen, and save as clone

Because VoiceDesign synthesis is stochastic, audition without polluting your profile library first, listen to verify gender, tone, and clean audio, and then lock the exact winning take as a reusable `clone` profile:

1. Audition: Call `POST /v1/audio/speech` (or MCP `synthesize_speech`) with `voice: "voice-design"`, `save_history: false`, and `instructions` written in English with explicit gender and vocal register first (e.g., `"Young adult Korean male, resonant baritone-tenor, bright upbeat delivery, zero laughter or sighs"`). Aim for a 12-15s (max ~18s) comma-joined single flowing sentence to avoid inter-sentence sighs.
2. Listen and refine: Play or inspect the returned audio (`X-Job-Id` / `job_id` or `audio_url`). Retry with adjusted `instructions` until clean and accurate.
3. Lock exact audio as clone: Save the winning take directly without re-synthesizing via `POST /v1/voices/from-generation` (`{"name": "...", "source_job_id": "<job_id>"}`) or MCP `design_voice(name="...", source_job_id="<job_id>")` (also supports `source_history_id` and optional `start_sec`/`end_sec` trimming; avoid cutting tightly against a final syllable). Leave `sampling_preset`, `pause_preset`, and `target_lufs` unset (`null`) on general-purpose profiles so callers can vary delivery per request; bind presets only for specialized formats (e.g. Shorts or Documentary), then verify with one short synthesis check.
4. Tune and retire safely: Adjust tags, favorites, or presets with `PATCH /v1/voices/{name}` (MCP `update_voice`), create preset-bound variants with `POST /v1/voices/{name}/duplicate` (MCP `duplicate_voice`), or soft-deprecate unused profiles with `PATCH /v1/voices/{name}/deprecate` (MCP `deprecate_voice`) so humans can review and permanently delete them in Voice Studio.

## Public `TTS API` endpoints

| Method & Path | Purpose |
|---|---|
| `GET /v1/status` (alias `GET /health`) | Server health, loaded model, queue depth, and pending unload countdown |
| `GET /v1/models` | List available model identifiers (`qwen3-tts`, HF repo IDs) |
| `GET /v1/presets` | List built-in sampling, pause, and loudness presets with numeric values and server defaults |
| `GET /v1/voices` | List, filter, sort, and paginate voice profiles (`{total, limit, offset, has_more, voices}`) |
| `GET /v1/voices/{name}` | Fetch a single `VoiceInfo` profile by ID |
| `POST /v1/voices/from-generation` | Save a generated job or history item directly as a `clone` voice profile (optional trim + auto-transcribe) |
| `POST /v1/voices/from-audio` | Upload an audio file (`multipart/form-data`) to create a `clone` voice profile (optional trim + auto-transcribe) |
| `PATCH /v1/voices/{name}` | Update voice metadata, `tags`, presets, `favorite`, `published`, or `deprecated` |
| `PATCH /v1/voices/{name}/publish` | Publish or unpublish a ready voice profile |
| `PATCH /v1/voices/{name}/deprecate` | Soft-deprecate or restore a voice profile (published voices must be unpublished first) |
| `POST /v1/voices/{name}/duplicate` | Duplicate a voice profile with optional reference trimming and preset overrides |
| `POST /v1/voices/{name}/clip` | Clip a `clone` voice's reference audio to `[start_sec, end_sec]` in-place or into a new profile |
| `GET /voices/{name}/sample` | Stream the voice's reference sample WAV audio (if available) |
| `GET /voices/{name}/avatar` | Fetch the voice's avatar image (if available) |
| `GET /v1/history` | List and search generation history across Studio, API, and MCP (read-only; filters: `q`, `voice`, `source`, `status` `done`\|`error`\|`cancelled`, `response_format`, `has_timings`) |
| `GET /v1/history/{item_id}` | Fetch a single generation history item |
| `GET /v1/history/{item_id}/audio` | Download audio for a generation history item |
| `GET /v1/history/{item_id}/timings` | Get word timestamps JSON (plus `speaker_similarity` for clone voices) for a generation history item |
| `POST /v1/audio/speech` | Synthesize speech audio (returns binary audio stream) |
| `POST /v1/audio/speech-with-timings` | Synthesize speech + `mlx-whisper` word-level timestamps |
| `GET /v1/jobs` | List active (`running`, `cancelling`, `queued`) and optional recent jobs across Studio, API, and MCP (`include_recent`, `limit` `1..500`, `ids` comma-separated/repeatable) |
| `POST /v1/jobs/speech` | Start an async speech synthesis job (`202`, returns `job_id`) |
| `GET /v1/jobs/{job_id}` | Poll async job status, live `stage`/`progress`, and download URLs |
| `POST /v1/jobs/{job_id}/cancel` | Cooperatively cancel a queued or running speech job (`DELETE /v1/jobs/{job_id}` alias) |
| `GET /v1/jobs/{job_id}/audio` | Download completed async job audio |
| `GET /v1/jobs/{job_id}/timings` | Download completed async job word timestamps JSON (plus `speaker_similarity` for clone voices) |
| `POST /v1/unload` | Unload models (`mode: "if_idle" \| "now"`, `grace_seconds: 0..300`) |
| `POST /mcp` | Server-embedded Streamable HTTP MCP endpoint; see [docs/mcp.md](./mcp.md) for all 16 tools (`MCP_ENABLED=true` or Settings toggle) |

### `GET /v1/voices` query parameters

- `limit` (`1..200`, default `20`), `offset` (`>= 0`, default `0`), `all` (`bool`, default `false`)
- `sort`: `newest` | `oldest` | `name_asc` | `name_desc`
- `q`: case-insensitive regex or substring search across `name`, `display_name`, `description`, `language`, `speaker`, `tags`
- `gender`: `male` | `female` | `neutral`
- `language`: e.g. `Korean`, `English`, `Japanese`, `Chinese`
- `mode`: `custom_voice` | `clone` | `voice_design`
- `tag`: repeatable or comma-separated tags (AND match)
- `favorite`, `published`, `ready`: `true` | `false`
- `deprecated`: `false` (default, active only) | `true` (deprecated only) | `all`
- `force_reload`: `true` to refresh the voice registry from SQLite DB

### Speech synthesis options (`POST /v1/audio/speech` & `/v1/audio/speech-with-timings`)

- `save_history` (`bool`, optional, default inherits Settings `record_external_history`, which is `true`): records external HTTP API / MCP synthesis into unified Generation History (`/history`, `HISTORY_MAX_ITEMS=100`). Pass `false` to skip disk persistence on a request.
- `normalize_text` (`bool`, optional, default `true`): cleans markdown wrappers, emojis, control chars, tildes (`5~10` -> `5 to 10` / `5에서 10`), and repeated punctuation before synthesis.
- `sampling_preset` (`expressive` | `native` | `balanced` | `stable` | `strict`, optional): applies a sampling preset across all synthesis modes (`custom_voice`, `clone`, etc.). Exact values (`temperature` / `top_p` / `repetition_penalty`): `expressive` (`1.15/1.0/1.05`), `native` (`0.9/1.0/1.05`), `balanced` (`0.8/0.95/1.1`), `stable` (`0.7/0.9/1.15`), `strict` (`0.4/0.8/1.22`). Also queryable via `GET /v1/presets`.
- `temperature` (`0.05..2.0`), `top_p` (`0.1..1.0`), `repetition_penalty` (`1.0..2.0`): optional per-request sampling overrides.
- `trim_silence` (`bool`, optional, default `false`), `normalize_loudness` (`bool`, optional, default `true`), `target_lufs` (`-36.0..-6.0`, optional, default `-16.0`; common presets: `-14` YouTube/Shorts, `-16` Podcast, `-19` Audiobook, `-23` Broadcast): optional `ffmpeg` post-processing applied before Whisper word-timestamp alignment (`request target_lufs > profile target_lufs > global Settings`; profile `target_lufs` applies when global `normalize_loudness` is enabled, while explicit per-request `target_lufs` enables loudness normalization unless `normalize_loudness: false`).
- `auto_chunk` (`bool`, optional, default `true`), `dynamic_batch` (`bool`, optional, default `true`), `chunk_max_words` (`5..200`, optional, default `25` words/어절), `chunk_batch_size` (`1..16`, optional, default `4`), `chunk_max_batch_size` (`1..32` | `null`, optional, default `null` = RAM-based auto cap: `8` on `<=18GB`, `12` on `<=36GB`, `16` on `>36GB`), `crossfade_ms` (`0..500`, optional, default `50`), `pause_preset` (`4xs` 100/200 | `3xs` 200/400 | `2xs` 400/800 | `xs` 600/1200 | `s` 800/1600 | `m` 1000/2000 | `l` 1200/2400 | `xl` 1500/3000 | `2xl` 1800/3600 | `3xl` 2100/4200 | `4xl` 2400/4800, optional), `sentence_pause_ms` (`0..5000`, optional, default `1000`), `paragraph_pause_ms` (`0..8000`, optional, default `2000`): automatically splits inputs per sentence/paragraph (merging 1-word fragments for voice stability, keeping non-sentence-ending line wraps in the same sentence, and splitting oversized sentences at clause or balanced word boundaries with `0ms` crossfade instead of sentence pauses) so inter-sentence/paragraph pauses apply consistently. Pause precedence: `explicit sentence_pause_ms/paragraph_pause_ms > request pause_preset > profile pause_preset > global Settings`. For `clone` and `custom_voice`, multi-chunk synthesis runs in length-bucketed batches (`dynamic_batch: true` packs shorter sentences up to `max(chunk_batch_size, chunk_max_batch_size or ram_cap)` chunks within `chunk_batch_size * chunk_max_words`; `false` uses fixed `chunk_batch_size`) via `batch_generate` and reassembles in original order. `voice_design` auditions are capped at `40` words (save as a `clone` profile for long scripts). `X-Chunk-Count` (HTTP header) and `chunk_count` (JSON field) report the synthesized chunk count.
- Precedence: `explicit numeric param > request sampling_preset > profile sampling_preset > global Settings`.
- For `clone` voices, `X-Speaker-Similarity` (HTTP header) and `speaker_similarity` (JSON field, also included in `/v1/jobs/{job_id}/timings` and `/v1/history/{item_id}/timings`) return a calibrated `0.0..1.0` speaker similarity score against the reference audio so callers can decide whether to re-request.
- Reported `duration_sec` and `X-Audio-Duration` probe the actual encoded container length via `ffprobe` for `mp3`, `opus`, and `aac` (falling back to PCM duration on `wav`/`flac` or when `ffprobe` is unavailable).
- Unified queue and cancellation: Synchronous (`/v1/audio/speech`, `/v1/audio/speech-with-timings`, MCP `synthesize_speech`) and async (`/v1/jobs/speech`, Studio, MCP `start_speech_job`) requests share one job registry (`GET /v1/jobs`). Queued jobs cancel immediately; running jobs stop cooperatively after the active chunk or alignment step (sync requests return HTTP `499`). Failed and cancelled jobs are also recorded in Generation History with `status="error"` / `"cancelled"` (without audio files).
- Whisper alignment filtering: `/v1/audio/speech-with-timings` and `with_timings: true` jobs run `mlx-whisper` with `condition_on_previous_text=False` and `hallucination_silence_threshold=1.5`, drop low-confidence or high-`compression_ratio`/`no_speech_prob` segments, and trim words past the last audible waveform frame so trailing silence does not produce ghost timestamps.

## Examples

### 1. List published voices (`curl`)

```bash
curl -s "http://127.0.0.1:8880/v1/voices?published=true&ready=true"
```

### 2. OpenAI Python SDK (`POST /v1/audio/speech`)

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8880/v1", api_key="local-unused")

with client.audio.speech.with_streaming_response.create(
    model="qwen3-tts",
    voice="vivian",
    input="Hello, this is a local TTS test.",
    response_format="mp3",
) as response:
    response.stream_to_file("output.mp3")
```

### 3. Speech with word timestamps and deferred unload (`httpx`)

```python
import base64
import httpx

base = "http://127.0.0.1:8880"
res = httpx.post(
    f"{base}/v1/audio/speech-with-timings",
    json={
        "model": "qwen3-tts",
        "voice": "vivian",
        "input": "Markets closed higher today led by semiconductor stocks.",
        "response_format": "mp3",
    },
    timeout=120.0,
)
res.raise_for_status()
data = res.json()
open("output.mp3", "wb").write(base64.b64decode(data["audio_base64"]))
print(data["words"])  # [{"word": "...", "start": 0.12, "end": 0.45}, ...]

httpx.post(f"{base}/v1/unload", json={"mode": "if_idle", "grace_seconds": 5.0})
```
