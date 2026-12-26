# tts-designer API Guide

Machine-readable endpoints:
- OpenAPI JSON: `GET /openapi.json` (public `TTS API` routes only)
- Swagger UI: `GET /docs`
- Plain-text LLM guide: `GET /llms.txt`

Default local base URL: `http://127.0.0.1:8880` (from Docker on macOS: set `TTS_HOST=0.0.0.0` in `.env` and connect to `http://host.docker.internal:8880`).

## Recommended external app workflow

Creating, editing, cloning, and publishing voices is managed directly by the user in the Voice Studio web UI (`/`). External apps and AI agents should only consume published voices; if no suitable voice is available, ask the user to create and publish one in Voice Studio.

1. Discover published, ready voices with `GET /v1/voices?published=true&ready=true`.
   Only voices marked `published: true` and `ready: true` are intended for external apps. Use `sample_audio_url` (e.g. `/voices/{name}/sample`) or `avatar_url` when building voice pickers.
2. Synthesize speech.
   Use `POST /v1/audio/speech` for OpenAI-compatible audio bytes (returns `X-Audio-Duration`, `X-Audio-Sample-Rate`, `X-Resolved-Voice`, and for clone voices `X-Speaker-Similarity` headers), or `POST /v1/audio/speech-with-timings` for JSON containing `audio_base64`, `duration_sec`, `speaker_similarity` (clone voices), and `words: [{word, start, end}]`.
3. Release RAM cleanly after a batch with `POST /v1/unload` (`{"mode": "if_idle", "grace_seconds": 5}`).
   This schedules unload after active and queued synthesis finishes plus the grace period, and cancels automatically if a new synthesis request arrives. Check queue and unload state anytime via `GET /v1/status` (`queued_requests`, `unload_pending`, `unload_in_seconds`).

## Public `TTS API` endpoints

| Method & Path | Purpose |
|---|---|
| `GET /v1/status` (alias `GET /health`) | Server health, loaded model, queue depth, and pending unload countdown |
| `GET /v1/models` | List available model identifiers (`qwen3-tts`, HF repo IDs) |
| `GET /v1/voices` | List, filter, sort, and paginate voice profiles (`{total, limit, offset, has_more, voices}`) |
| `GET /v1/voices/{name}` | Fetch a single `VoiceInfo` profile by ID |
| `GET /voices/{name}/sample` | Stream the voice's reference sample WAV audio (if available) |
| `GET /voices/{name}/avatar` | Fetch the voice's avatar image (if available) |
| `POST /v1/audio/speech` | Synthesize speech audio (returns binary audio stream) |
| `POST /v1/audio/speech-with-timings` | Synthesize speech + `mlx-whisper` word-level timestamps |
| `POST /v1/unload` | Unload models (`mode: "if_idle" \| "now"`, `grace_seconds: 0..300`) |

### `GET /v1/voices` query parameters

- `limit` (`1..200`, default `20`), `offset` (`>= 0`, default `0`), `all` (`bool`, default `false`)
- `sort`: `newest` | `oldest` | `name_asc` | `name_desc`
- `q`: case-insensitive regex or substring search across `name`, `display_name`, `description`, `language`, `speaker`, `tags`
- `gender`: `male` | `female` | `neutral`
- `language`: e.g. `Korean`, `English`, `Japanese`, `Chinese`
- `mode`: `custom_voice` | `clone` | `voice_design`
- `tag`: repeatable or comma-separated tags (AND match)
- `favorite`, `published`, `ready`: `true` | `false`
- `force_reload`: `true` to refresh the voice registry from SQLite DB

### Speech synthesis options (`POST /v1/audio/speech` & `/v1/audio/speech-with-timings`)

- `normalize_text` (`bool`, optional, default `true`): cleans markdown wrappers, emojis, control chars, tildes (`5~10` -> `5 to 10` / `5에서 10`), and repeated punctuation before synthesis.
- `sampling_preset` (`expressive` | `native` | `balanced` | `stable` | `strict`, optional): applies a sampling preset across all synthesis modes (`custom_voice`, `clone`, etc.).
- `temperature` (`0.05..2.0`), `top_p` (`0.1..1.0`), `repetition_penalty` (`1.0..2.0`): optional per-request sampling overrides.
- `trim_silence` (`bool`, optional, default `false`), `normalize_loudness` (`bool`, optional, default `false`), `target_lufs` (`-36.0..-6.0`, optional, default `-16.0`): optional `ffmpeg` post-processing applied before Whisper word-timestamp alignment (`request target_lufs > profile target_lufs > global Settings`; specifying `target_lufs` enables loudness normalization unless `normalize_loudness: false`).
- Precedence: `explicit numeric param > request sampling_preset > profile sampling_preset > global Settings`.
- For `clone` voices, `X-Speaker-Similarity` (HTTP header) and `speaker_similarity` (JSON field) return a calibrated `0.0..1.0` speaker similarity score against the reference audio so callers can decide whether to re-request.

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
