# tts-designer API Guide

[한국어 문서](./api.ko.md)

- Base URL: `http://127.0.0.1:8880` (macOS Docker: set `TTS_HOST=0.0.0.0` in `.env` and call `http://host.docker.internal:8880`)
- OpenAPI JSON: `GET /openapi.json` (public `TTS API` routes)
- Swagger UI: `GET /docs`
- Combined LLM guide: `GET /llms.txt` (`docs/api.md` + `docs/mcp.md`)
- MCP guide: [docs/mcp.md](./mcp.md)

## Endpoints

### Status and presets

| Method & path | Purpose |
|---|---|
| `GET /v1/status` (`GET /health`) | Server health, loaded model, queue depth, pending unload countdown |
| `GET /v1/models` | Available model identifiers (`qwen3-tts`, HF repo IDs) |
| `GET /v1/presets` | Built-in sampling, pause, and loudness presets with numeric values and server defaults |
| `POST /v1/unload` | Unload models (`mode`: `"if_idle"` \| `"now"`, `grace_seconds`: `0..300`) |

### Voices

| Method & path | Purpose |
|---|---|
| `GET /v1/voices` | List, filter, sort, and paginate profiles (`{total, limit, offset, has_more, voices}`) |
| `GET /v1/voices/{name}` | Fetch a single `VoiceInfo` profile |
| `POST /v1/voices/from-generation` | Save a generated job or history item as a `clone` profile (optional trim + Whisper STT) |
| `POST /v1/voices/from-audio` | Upload audio (`multipart/form-data`) to create a `clone` profile (optional trim + Whisper STT) |
| `PATCH /v1/voices/{name}` | Update metadata, `tags`, presets, `favorite`, `published`, or `deprecated` |
| `PATCH /v1/voices/{name}/publish` | Publish or unpublish a ready profile |
| `PATCH /v1/voices/{name}/deprecate` | Soft-deprecate or restore a profile (published voices must be unpublished first) |
| `POST /v1/voices/{name}/duplicate` | Duplicate a profile with optional reference trimming and preset overrides |
| `POST /v1/voices/{name}/clip` | Clip a `clone` reference to `[start_sec, end_sec]` in-place or into a new profile |
| `GET /voices/{name}/sample` | Stream reference sample WAV audio |
| `GET /voices/{name}/avatar` | Fetch profile avatar image |

### Synthesis and jobs

| Method & path | Purpose |
|---|---|
| `POST /v1/audio/speech` | Synthesize speech audio (OpenAI-compatible binary stream) |
| `POST /v1/audio/speech-with-timings` | Synthesize speech + `mlx-whisper` word-level timestamps JSON |
| `GET /v1/jobs` | List active (`running`, `cancelling`, `queued`) and recent jobs across Studio, API, and MCP (`include_recent`, `limit` `1..500`, `ids`) |
| `POST /v1/jobs/speech` | Start an async speech job (`202`, returns `job_id`) |
| `GET /v1/jobs/{job_id}` | Poll async job status, live `stage`/`progress`, and download URLs |
| `POST /v1/jobs/{job_id}/cancel` | Cancel a queued or running job (`DELETE /v1/jobs/{job_id}` alias) |
| `GET /v1/jobs/{job_id}/audio` | Download completed async job audio |
| `GET /v1/jobs/{job_id}/timings` | Download completed async job word timestamps JSON (`speaker_similarity` included for clones) |

### History and MCP

| Method & path | Purpose |
|---|---|
| `GET /v1/history` | List and search generation history across Studio, API, and MCP (read-only) |
| `GET /v1/history/{item_id}` | Fetch a single history item |
| `GET /v1/history/{item_id}/audio` | Download history item audio |
| `GET /v1/history/{item_id}/timings` | Get word timestamps JSON (`speaker_similarity` included for clones) |
| `POST /mcp` | Streamable HTTP MCP server (`MCP_ENABLED=true` or Settings toggle; see [docs/mcp.md](./mcp.md)) |

## Query parameters

### `GET /v1/voices`

| Parameter | Values | Default |
|---|---|---|
| `limit`, `offset`, `all` | `limit`: `1..200`, `offset`: `>= 0`, `all`: `bool` | `20`, `0`, `false` |
| `sort` | `newest` \| `oldest` \| `name_asc` \| `name_desc` | `newest` |
| `q` | Case-insensitive regex or substring across `name`, `display_name`, `description`, `language`, `speaker`, `tags` | - |
| `gender`, `language`, `mode` | `gender`: `male`\|`female`\|`neutral`; `mode`: `custom_voice`\|`clone`\|`voice_design` | - |
| `tag` | Repeatable or comma-separated tags (AND match) | - |
| `favorite`, `published`, `ready` | `true` \| `false` | - |
| `deprecated` | `false` (active only) \| `true` (deprecated only) \| `all` | `false` |
| `force_reload` | `true` \| `false` (reload registry from SQLite DB) | `false` |

### `GET /v1/history`

Supports `q`, `voice`, `source` (`studio`\|`api`\|`mcp`), `status` (`done`\|`error`\|`cancelled`), `response_format`, `has_timings` (`true`\|`false`), `limit`, and `offset`.

## Synthesis parameters (`POST /v1/audio/speech` & `/v1/audio/speech-with-timings`)

| Field | Type / range | Default | Behavior |
|---|---|---|---|
| `save_history` | `bool` | Settings (`true`) | Set `false` to skip writing to `/history` (`HISTORY_MAX_ITEMS=100`). |
| `normalize_text` | `bool` | `true` | Cleans markdown wrappers, emojis, control chars, tildes (`5~10`), and repeated punctuation. |
| `sampling_preset` | `expressive` \| `native` \| `balanced` \| `stable` \| `strict` | - | Applies preset `temperature`, `top_p`, and `repetition_penalty` across all modes. |
| `temperature`, `top_p`, `repetition_penalty` | `0.05..2.0`, `0.1..1.0`, `1.0..2.0` | `0.9`, `1.0`, `1.05` | Per-request sampling overrides. |
| `trim_silence` | `bool` | `false` | Optional `ffmpeg` leading/trailing silence trim before Whisper alignment. |
| `normalize_loudness`, `target_lufs` | `bool`, `-36.0..-6.0` | `true`, `-16.0` | EBU R128 loudness normalization before Whisper alignment. |
| `auto_chunk`, `dynamic_batch` | `bool`, `bool` | `true`, `true` | Splits long inputs per sentence/paragraph; length-bucketed GPU `batch_generate` for `clone`/`custom_voice`. |
| `chunk_max_words`, `chunk_batch_size`, `chunk_max_batch_size` | `5..200`, `1..16`, `1..32`\|`null` | `25`, `4`, `null` | `null` auto-caps batch size by RAM (`8` for `<=18GB`, `12` for `<=36GB`, `16` for `>36GB`). |
| `crossfade_ms` | `0..500` | `50` | Boundary crossfade (`0ms` inside split oversized sentences). |
| `pause_preset`, `sentence_pause_ms`, `paragraph_pause_ms` | preset \| `0..5000`, `0..8000` | `-`, `1000`, `2000` | Inter-sentence and inter-paragraph silence durations. |

### Presets and precedence

| Preset group | Values (`GET /v1/presets`) |
|---|---|
| `sampling_preset` | `expressive` (`1.15/1.0/1.05`), `native` (`0.9/1.0/1.05`), `balanced` (`0.8/0.95/1.1`), `stable` (`0.7/0.9/1.15`), `strict` (`0.4/0.8/1.22`) |
| `pause_preset` (`sent`/`para` ms) | `4xs` (`100/200`), `3xs` (`200/400`), `2xs` (`400/800`), `xs` (`600/1200`), `s` (`800/1600`), `m` (`1000/2000`), `l` (`1200/2400`), `xl` (`1500/3000`), `2xl` (`1800/3600`), `3xl` (`2100/4200`), `4xl` (`2400/4800`) |
| `target_lufs` | `-14` (YouTube/Shorts), `-16` (Podcast), `-19` (Audiobook), `-23` (Broadcast) |

Precedence for sampling, pause, and loudness: `explicit numeric field > request preset > profile preset > global Settings`.

### Response headers and runtime behavior

- `POST /v1/audio/speech` headers: `X-Audio-Duration`, `X-Audio-Sample-Rate`, `X-Resolved-Voice`, `X-Job-Id`, `X-Chunk-Count`, `X-Generation-Time`, plus `X-Speaker-Similarity` for clone voices.
- `POST /v1/audio/speech-with-timings` JSON fields: `audio_base64`, `job_id`, `duration_sec`, `generation_time_sec`, `chunk_count`, `request_params`, `speaker_similarity` (`0.0..1.0` for clones), and `words: [{word, start, end}]`.
- `duration_sec` and `X-Audio-Duration` probe the encoded container via `ffprobe` for `mp3`, `opus`, and `aac` (PCM fallback for `wav`/`flac`).
- `voice_design` auditions enforce `auto_chunk=False` and reject inputs over 40 weighted words (save as a `clone` profile for long scripts).
- Sync, async, and MCP requests share one job registry (`GET /v1/jobs`). Queued jobs cancel immediately; running jobs stop after the active step (sync callers receive HTTP `499`), and failed/cancelled runs are logged in `/history` without audio files.
- Whisper alignment uses `condition_on_previous_text=False`, `hallucination_silence_threshold=1.5`, and trims words past the last audible waveform frame.

## Standard workflows

### Consume published voices

1. List ready, published voices: `GET /v1/voices?published=true&ready=true` (use `sample_audio_url` or `avatar_url` for pickers).
2. Synthesize via `POST /v1/audio/speech` or `POST /v1/audio/speech-with-timings`.
3. Release RAM after a batch: `POST /v1/unload` with `{"mode": "if_idle", "grace_seconds": 5}` (auto-cancels if a new request arrives; inspect via `GET /v1/status`).

### Audition, listen, and save as clone

1. Audition with `POST /v1/audio/speech` (`voice: "voice-design"`, `save_history: false`, English `instructions` with gender and register first, 12-15s comma-joined single sentence).
2. Listen to the returned audio and refine `instructions` until clean.
3. Lock the exact winning take without re-synthesizing via `POST /v1/voices/from-generation` (`{"name": "...", "source_job_id": "<job_id>"}`). Leave presets `null` on general-purpose profiles.
4. Update metadata with `PATCH /v1/voices/{name}`, create variants with `POST /v1/voices/{name}/duplicate`, or soft-deprecate with `PATCH /v1/voices/{name}/deprecate` for human review in Voice Studio.

## Examples

### List published voices (`curl`)

```bash
curl -s "http://127.0.0.1:8880/v1/voices?published=true&ready=true"
```

### OpenAI Python SDK (`POST /v1/audio/speech`)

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

### Word timestamps and deferred unload (`httpx`)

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
