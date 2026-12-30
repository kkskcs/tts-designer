# tts-designer

`tts-designer` is a local Voice Studio and OpenAI-compatible TTS server for Apple Silicon (MLX). It synthesizes speech with Qwen3-TTS (`mlx-audio`) using Voice Design, built-in `CustomVoice` speakers, or zero-shot voice cloning (`Base`), and extracts word-level timestamps with `mlx-whisper`.

![Platform: macOS Apple Silicon](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-1E293B?style=flat)
![Engine: Qwen3-TTS + mlx-whisper](https://img.shields.io/badge/Engine-Qwen3--TTS%20%2B%20mlx--whisper-0F766E?style=flat)
![API: OpenAI-Compatible](https://img.shields.io/badge/API-OpenAI--Compatible-4F46E5?style=flat)
[![License: MIT](https://img.shields.io/badge/License-MIT-334155?style=flat)](./LICENSE)

[한국어 문서 (Korean)](./README.ko.md)

https://github.com/user-attachments/assets/097a1302-3dfc-45b7-b989-0c4caa96afa4

## Why tts-designer

`tts-designer` pairs a local Voice Studio with an OpenAI-compatible TTS server on your Mac, with no cloud fees or desktop-app overhead.

- Audition new voices from natural-language prompts (`Voice Design : New Voice Audition`), or record/upload audio, trim segments with dual waveform handles, auto-transcribe with `mlx-whisper`, and save reusable clone profiles.
- Have any saved voice read your script (`Profile Voice : Read Script`) with clickable word-level playback, generation history, tag/gender/language filters, sampling presets, and portable `.zip` voice packs.
- Call `POST /v1/audio/speech-with-timings` for audio plus word timestamps, `POST /v1/audio/speech` for OpenAI-compatible streams, and `GET /v1/voices?published=true&ready=true` so external apps only use publish-locked voices.
- Run on 16GB Apple Silicon Macs using one active TTS model slot, `IDLE_TIMEOUT_SECONDS` auto-unload, deferred `POST /v1/unload` (`mode="if_idle"`), SQLite (`tts_designer.db` WAL + FTS5 trigram) + media folders under `DATA_ROOT`, and `/openapi.json` plus `/llms.txt` for AI agents.

## Voice production cycle

Raw TTS engines generate one-off audio clips; pairing the engine with Voice Studio (`/`), an OpenAI-compatible HTTP API (`/v1/*`), and an MCP server (`/mcp`) turns those models into a repeatable voice production pipeline. You (or an AI agent via MCP) describe the desired vocal nuance, audition candidates without cluttering your library, listen and trim the winning 12-15s take into a fixed `clone` profile, and then automate long-script synthesis with consistent speaker identity, `-14`/`-16 LUFS` loudness normalization, and Whisper word timestamps, while inspecting, retesting, or retiring voices from the unified `/history` and Studio UI.

![tts-designer Voice Production Cycle](./docs/images/cycle-en.png)

<details>
<summary>Mermaid diagram (text source)</summary>

```mermaid
flowchart TD
    subgraph Control["Human & AI Control Plane"]
        Human["Human · Web Studio (/)"]
        Agent["AI Agent · MCP (/mcp)"]
    end

    A["1. Audition — VoiceDesign instructions (12-15s) or Mic/Upload"]
    B["2. Listen & Verify — Audio review · Waveform trim · Whisper STT"]
    C["3. Lock Clone Profile — 24kHz ref WAV · Optional presets · Publish lock"]
    D["4. Automated TTS API — /v1/audio/speech · speech-with-timings · /v1/jobs"]
    E["5. Outputs & Review — Audio + Word timestamps · Similarity · /history"]

    Human --> A
    Agent --> A
    A -->|"Temp audition (job_id)"| B
    B -->|"Refine prompt & retry"| A
    B -->|"Winning take (source_job_id / trim)"| C
    C -->|"Published voice ID"| D
    D -->|"Chunked batch + LUFS + Whisper"| E
    E -->|"Verify / retest / clone from history"| B
    E -.->|"Soft-deprecate unused voices"| C
```

</details>

## Features

The built-in Voice Studio web UI (`/`) covers voice auditioning, profile management, and script reading:
- Audition new voices from natural-language `instructions` (`Voice Design : New Voice Audition`, capped at 40 words; save as a clone profile for long scripts), or clone a voice from mic recording, uploaded audio, or any generated sample using dual-handle waveform trimming and `mlx-whisper` auto-transcription. Saved `clone` reference WAVs automatically trim outer silence and apply linear RMS leveling (`-18 dBFS` target, `-1.5 dBFS` peak ceiling).
- Freeze profiles against edits and deletion with `published` so external callers only consume approved voices (`GET /v1/voices?published=true&ready=true`), and export/import portable `.zip` voice packs with reference audio and avatars.
- Tune sampling presets (`Expressive`, `Original`, `Balanced`, `Stable`, `Mechanical`), input text normalization, and optional `ffmpeg` post-processing (edge silence trim + EBU R128 loudness normalization with cascading `target_lufs`: request > profile > global Settings), and inspect `X-Speaker-Similarity` / `speaker_similarity` on clone outputs.
- Synthesize long scripts automatically with sentence-first, word/phrase-counted chunking (`budoux` phrase segmentation for unspaced Japanese/Chinese), `batch_generate` GPU batching for `clone` and `custom_voice`, configurable crossfade and sentence/paragraph pauses, and async Studio job polling to avoid proxy timeouts (such as Cloudflare's 100s limit).
- Inspect `Studio`, `API`, and `MCP` outputs in the unified `/history` tab (100 retained by default, including failed and cancelled runs with error details and `status` filtering) with full script/parameter details and one-click Studio retest, and watch or cancel running/queued jobs across all channels in the live queue panel.
- Add custom UI languages by dropping a JSON file into `src/tts_designer/static/locales/` (English and Korean included; see [Adding a new UI language pack](#adding-a-new-ui-language-pack)).

![tts-designer Voice Studio](./docs/images/studio-en.png)

![Generation Result, Word Timestamps, and History](./docs/images/result-en.png)

![Unified Generation History and Live Queue](./docs/images/history-en.png)

The HTTP API and MCP server cover external applications and AI agents:
- HTTP API ([docs/api.md](./docs/api.md)): 28 public endpoints for OpenAI-compatible speech (`POST /v1/audio/speech`), Whisper word timestamps (`POST /v1/audio/speech-with-timings`), voice cloning/lifecycle (`from-generation`, `from-audio`, `PATCH`, `publish`, `deprecate`, `duplicate`, `clip`), read-only history (`GET /v1/history`), presets (`GET /v1/presets`), unified jobs (`GET /v1/jobs`, `cancel`), and `POST /v1/unload`.
- MCP server ([docs/mcp.md](./docs/mcp.md)): 16 Streamable HTTP tools at `/mcp` for audition-to-clone voice casting, profile management, synthesis, job control, history search, and RAM management.
- Inference backends ([docs/backends.md](./docs/backends.md)): pluggable `InferenceBackend` interface (`MLXBackend` built in for Apple Silicon; add custom backends for CUDA/ROCm/CPU).

For 16GB Apple Silicon machines, the server uses 8-bit and 4-bit quantized MLX models by default (`Qwen3-TTS-12Hz-1.7B-*-8bit` and `whisper-large-v3-turbo-q4`), keeps one active TTS model slot on a dedicated MLX worker thread to avoid Metal GPU contention, and unloads idle models from RAM after `IDLE_TIMEOUT_SECONDS` (default `300`s).

## Requirements

- Built-in runtime: macOS (Apple Silicon), 16GB+ RAM recommended (`MLXBackend`)
- Other platforms (NVIDIA CUDA, Linux ROCm, CPU, etc.): the Web UI, HTTP API, MCP server, chunking, post-processing, and `.zip` voice packs are backend-agnostic. Implement the 3 required `InferenceBackend` methods and model defaults in [docs/backends.md](./docs/backends.md) to run on your hardware.
- Python 3.12 (`>=3.12,<3.13`)
- [uv](https://docs.astral.sh/uv/) and ffmpeg (`brew install uv ffmpeg`)

## Quick start

### 1. Install and configure

```bash
git clone https://github.com/kkskcs/tts-designer.git
cd tts-designer
./scripts/setup.sh            # interactive setup (syncs deps + writes .env)
# or non-interactive defaults:
# ./scripts/setup.sh --defaults
```

### 2. Start and healthcheck

```bash
./scripts/start.sh
./scripts/healthcheck.sh && echo "OK"
```

Open [http://127.0.0.1:8880/](http://127.0.0.1:8880/) in your browser to use Voice Studio, TTS API, and Settings.

You can also run directly via CLI without creating `.env`:

```bash
uv sync
uv run tts-designer serve --host 127.0.0.1 --port 8880
# Allow Docker / LAN access:
# uv run tts-designer serve --host 0.0.0.0 --port 8880
```

To stop the server:

```bash
./scripts/stop.sh
```

> Model weights download automatically from Hugging Face on the first synthesis request.

### 3. Try Voice Studio in the browser

1. Open Voice Studio (`/`). Pick a starter voice (`English Standard`, `Calm Narrator`, `Korean Standard`) under `Profile Voice : Read Script`, or stay in `Voice Design : New Voice Audition`, choose a language and example chips, and click Generate Speech. The required model downloads automatically on the first run.
2. To keep a generated voice with a fixed tone, open Result · History on the right rail and click Save as clone voice (with optional waveform trimming). You can also click Add in Voice Profiles to record from your microphone or upload a 12-15s (up to 18s) reference audio clip.
3. When a profile is ready for external apps, open its card menu and click Publish to lock editing and deletion and expose it at `GET /v1/voices?published=true&ready=true`. Ready-to-use `curl` and Python snippets appear in the TTS API tab.

### 4. Test via CLI

```bash
# List configured voices
uv run tts-designer voices

# Generate an MP3 using a starter voice
uv run tts-designer speak "Hello, this is a local TTS test." --voice vivian --output outputs/sample.mp3

# Generate audio + word-level timestamps JSON
uv run tts-designer speak "Hello, this is a local TTS test." --voice vivian --timings --output outputs/sample.mp3
```

## Models

By default, `tts-designer` uses the recommended 1.7B 8-bit Qwen3-TTS models and `whisper-large-v3-turbo-q4`. Each model is downloaded only when you first run a feature that needs it, and only one TTS model stays loaded in RAM at a time.

| Model | Role | Recommended default | Faster / lighter option |
|---|---|---|---|
| `CustomVoice` | Built-in speakers (`Vivian`, `Sohee`, `Ryan`, etc.) whose tone and emotion can be steered per request via `instructions` | `Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit` |
| `Base` (Clone) | Zero-shot voice cloning that reproduces a 5-15s reference audio clip with a consistent tone (`instructions` not used) | `Qwen3-TTS-12Hz-1.7B-Base-8bit` | `Qwen3-TTS-12Hz-0.6B-Base-8bit` |
| `VoiceDesign` | Generates a new synthetic voice from natural-language `instructions` so you can audition and save it as a clone profile | `Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | None (1.7B only) |
| `Whisper` | Extracts word-level timestamps (`words`) and auto-transcribes reference audio clips | `whisper-large-v3-turbo-q4` | `whisper-small-mlx` |

## Configuration and localization

### Settings

Server binding and storage paths can be configured in `.env` (created by `./scripts/setup.sh`), and runtime synthesis settings can be updated live in the Settings tab.

| Setting | Default | Where to set | Description |
|---|---|---|---|
| `TTS_HOST` | `127.0.0.1` | `.env`, CLI | Binds to localhost only by default. Set `0.0.0.0` for Docker (`host.docker.internal`) or LAN access. |
| `TTS_PORT` | `8880` | `.env`, CLI | HTTP server port. |
| `TTS_ROOT_PATH` | `""` (empty) | `.env`, CLI (`--root-path`) | Optional URL prefix when served behind a subpath reverse proxy (e.g. `/tts`). `X-Forwarded-Prefix` / `X-Script-Name` headers are also detected automatically. |
| `TTS_BACKEND` | `auto` | `.env`, Settings | Selects the active inference backend (`auto` picks the highest-priority available backend such as built-in `mlx`, or set a custom registered backend name; see [docs/backends.md](./docs/backends.md)). |
| `DEFAULT_LANGUAGE` | `English` | `.env`, Settings | Default synthesis language when requests omit `language` (`English`, `Korean`, `Japanese`, `Chinese`, `Auto`). |
| `TTS_CUSTOM_VOICE_MODEL`, `TTS_BASE_MODEL`, `TTS_VOICE_DESIGN_MODEL`, `WHISPER_MODEL` | 8-bit / 4-bit MLX | `.env`, Settings | Hugging Face model IDs for CustomVoice, Voice Cloning, VoiceDesign, and Whisper. Changing a model in Settings unloads the active RAM model so the new one downloads on the next request. |
| `IDLE_TIMEOUT_SECONDS` | `300` | `.env`, Settings | Seconds of inactivity before cached models unload from RAM (`0` disables auto-unload). |
| `HISTORY_MAX_ITEMS` | `100` | Settings | Maximum number of saved generation history entries. |
| `MCP_ENABLED` | `false` | `.env`, Settings | Enables the server-embedded Streamable HTTP MCP endpoint (`/mcp`). |
| `NORMALIZE_TEXT`, `TEMPERATURE`, `TOP_P`, `REPETITION_PENALTY` | `true`, `0.9`, `1.0`, `1.05` | `.env`, Settings | Default input text normalization and sampling parameters (overridable via sampling presets, profile settings, or per-request fields). |
| `TRIM_SILENCE`, `NORMALIZE_LOUDNESS`, `TARGET_LUFS` | `false`, `true`, `-16.0` | `.env`, Settings | Optional `ffmpeg` leading/trailing silence trimming and EBU R128 loudness normalization (`-36` to `-6` LUFS; cascades request > profile > global). |
| `AUTO_CHUNK`, `DYNAMIC_BATCH`, `CHUNK_MAX_WORDS`, `CHUNK_BATCH_SIZE`, `CHUNK_MAX_BATCH_SIZE`, `CROSSFADE_MS`, `SENTENCE_PAUSE_MS`, `PARAGRAPH_PAUSE_MS` | `true`, `true`, `25`, `4`, `auto`, `50`, `1000`, `2000` | `.env`, Settings | Sentence-per-chunk splitting, optional length-budgeted dynamic GPU batching (with RAM-aware or manual max cap), boundary crossfade, and inter-sentence/paragraph pauses (cascades request > `pause_preset` > profile > global). |
| `DATA_ROOT` | `./data` | `.env`, Settings | Root folder for `tts_designer.db`, `voices/`, and `history/`. Switching folders in Settings reloads data immediately without restarting. |
| `MODEL_CACHE_DIR` | OS default (`~/.cache/huggingface/hub`) | `.env`, Settings | Custom Hugging Face download and cache directory. Supports `{data_root}/models`. |

UI language, theme, playground selections, voice filters, and panel layout are saved in browser `localStorage` and can be cleared anytime in Settings under Browser Settings.

### Adding a new UI language pack

UI translations live in `src/tts_designer/static/locales/<code>.json` (discovered via `GET /admin/locales`).

1. Copy `src/tts_designer/static/locales/en.json` to `src/tts_designer/static/locales/<code>.json` (for example `ja.json`).
2. Set `"_meta": { "name": "日本語" }` and translate the remaining keys.
3. Reload the page, and the new language will appear in Settings under UI Language.

## API docs and AI agent integration

- Swagger UI: [http://127.0.0.1:8880/docs](http://127.0.0.1:8880/docs) (`TTS API` public endpoints only)
- OpenAPI JSON: [http://127.0.0.1:8880/openapi.json](http://127.0.0.1:8880/openapi.json)
- HTTP API Reference: [docs/api.md](./docs/api.md)
- MCP Guide (16 tools): [docs/mcp.md](./docs/mcp.md)
- Combined LLM Guide: `GET /llms.txt` (`docs/api.md` + `docs/mcp.md`)

When calling from a Docker container on macOS, set `TTS_HOST=0.0.0.0` in `.env` and connect to `http://host.docker.internal:8880`.

### Using with AI coding agents

When integrating `tts-designer` into another project, point your AI coding agent to `GET /llms.txt` for the workflow and `GET /openapi.json` for the schemas:

```text
Read http://127.0.0.1:8880/llms.txt (and http://127.0.0.1:8880/openapi.json if needed)
and integrate tts-designer into this project. Use GET /v1/voices?published=true&ready=true
for voice selection and POST /v1/unload {"mode":"if_idle","grace_seconds":5} after batches.
```

### MCP server (`/mcp` Streamable HTTP)

`tts-designer` embeds a Streamable HTTP MCP server at `/mcp` (disabled by default; enable **Enable MCP server (`/mcp`)** in Settings or set `MCP_ENABLED=true`). Any MCP-compatible agent client on macOS, Linux, Windows, or Docker can connect over HTTP with zero local package installation:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

It exposes 16 tools covering the full audition, listen, and save-as-clone voice-casting flow, profile updates/deprecation/duplication/clipping, preset inspection, history search, sync/async synthesis, job cancellation, and RAM unloading. See [docs/mcp.md](./docs/mcp.md) for the full tool reference and prompt tips.

Example prompt to cast and verify voices with an AI agent over MCP:

```text
Using tts-designer MCP, design 2 trustworthy Korean male documentary voices for YouTube
(one deep cinematic narrator and one crisp explainer). Audition and listen to each take
until there are no sighs or artifacts, save the winning takes as clone profiles, and run
a short side-by-side comparison test.
```

### Bundled agent skills (`skills/`)

Inside this repository, `.agents/skills/` is pre-linked for automatic workspace discovery. To install these MCP-powered skills globally for use in other projects, see [skills/README.md](./skills/README.md) (`ln -s` commands for Antigravity, Claude Code, and Codex):

| Skill | Workflow | Definition |
|---|---|---|
| `tts-voice-casting` | Natural-language vocal brief (or guided interview), VoiceDesign audition, audio review, and clone profile locking | [skills/tts-voice-casting/SKILL.md](./skills/tts-voice-casting/SKILL.md) |
| `tts-voice-street-casting` | Reference video/audio/URL, 5-axis acoustic analysis, iterative A/B auditions, and a clean original profile without direct cloning | [skills/tts-voice-street-casting/SKILL.md](./skills/tts-voice-street-casting/SKILL.md) |
| `tts-run` | Script and profile ID (or voice description) to finished audio with optional Whisper timestamps | [skills/tts-run/SKILL.md](./skills/tts-run/SKILL.md) |

### OpenAI Python SDK (`POST /v1/audio/speech`)

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8880/v1",
    api_key="local-unused",
)

with client.audio.speech.with_streaming_response.create(
    model="qwen3-tts",
    voice="vivian",
    input="Hello, this is a local TTS test.",
    response_format="mp3",
) as response:
    response.stream_to_file("narration.mp3")
```

### Word timestamps and deferred unload (`httpx`)

```python
import base64
import httpx

base = "http://127.0.0.1:8880"
resp = httpx.post(
    f"{base}/v1/audio/speech-with-timings",
    json={
        "model": "qwen3-tts",
        "voice": "vivian",
        "input": "Markets closed higher today led by semiconductor stocks.",
        "response_format": "mp3",
        "speed": 1.0,
    },
    timeout=120.0,
)
resp.raise_for_status()
data = resp.json()

with open("narration.mp3", "wb") as f:
    f.write(base64.b64decode(data["audio_base64"]))
words = data["words"]  # [{"word": "Markets", "start": 0.12, "end": 0.45}, ...]

# Schedule model unload 5s after all queued requests finish (cancels if a new request arrives)
httpx.post(f"{base}/v1/unload", json={"mode": "if_idle", "grace_seconds": 5.0})
```

## Data and model storage

By default, voice profiles, presets, runtime settings, and generation history metadata/timings are stored in `./data/tts_designer.db` (SQLite WAL + FTS5 trigram search), alongside binary media under `./data/voices/<id>/` and `./data/history/` (all gitignored). To keep data in another location, set `DATA_ROOT=/path/to/data` in `.env` or switch folders live in Settings under Folder Locations > Data Folder.

Model weights are not pre-downloaded during setup. On the first synthesis or transcription request that uses a model, it is downloaded automatically from Hugging Face into `MODEL_CACHE_DIR` (or `~/.cache/huggingface/hub` when `MODEL_CACHE_DIR` is blank). Setting `MODEL_CACHE_DIR={data_root}/models` keeps downloaded weights together with your voice data, and Folder Locations > Local Model Cache in Settings shows which models are cached or not yet downloaded.

## 16GB RAM tips

- `IDLE_TIMEOUT_SECONDS=300` automatically unloads models after 5 minutes of inactivity.
- To free RAM immediately after a batch, run `uv run tts-designer unload` or call `POST /v1/unload` (`mode: "now"` or `"if_idle"`).
- If memory is tight or you want faster generation, switch to `Qwen3-TTS 0.6B CustomVoice`, `Qwen3-TTS 0.6B Base`, and `Whisper small` in Settings or `.env`.

## License and third-party notices

The `tts-designer` source code is licensed under the [MIT License](LICENSE). Model weights and external binaries are not bundled in this repository and keep their respective licenses:
- Qwen3-TTS (`CustomVoice`, `Base`, `VoiceDesign`, and MLX quantized checkpoints): Apache-2.0
- Whisper (`whisper-large-v3-turbo-q4`, `whisper-small-mlx`): MIT
- MLX, `mlx-audio`, and `mlx-whisper`: MIT
- `budoux`: Apache-2.0
- `ffmpeg`: LGPL / GPL (installed separately by the user and invoked as a subprocess)
