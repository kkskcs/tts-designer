# tts-designer

Local Voice Studio and OpenAI-compatible TTS server for Apple Silicon (MLX). Create original voices from text prompts or audio clips with Qwen3-TTS, extract word timestamps with `mlx-whisper`, and reuse locked voice profiles across Web UI, HTTP API, and MCP agents.

![Platform: macOS Apple Silicon](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-1E293B?style=flat)
![Engine: Qwen3-TTS + mlx-whisper](https://img.shields.io/badge/Engine-Qwen3--TTS%20%2B%20mlx--whisper-0F766E?style=flat)
![API: OpenAI-Compatible](https://img.shields.io/badge/API-OpenAI--Compatible-4F46E5?style=flat)
[![License: MIT](https://img.shields.io/badge/License-MIT-334155?style=flat)](./LICENSE)

[한국어 문서 (Korean)](./README.ko.md)

https://github.com/user-attachments/assets/097a1302-3dfc-45b7-b989-0c4caa96afa4

## Why `tts-designer`

- Design and clone voices locally with zero cloud or API fees. Use built-in Qwen3-TTS speakers right away with tone instructions, audition new voices from prompts, or clone from a mic recording or audio file, then lock finished profiles with `Publish`.
- Reuse the same locked voice profiles continuously across the Web Studio, OpenAI-compatible HTTP API, and MCP agents, with unified generation history and `.zip` voice packs.
- Long scripts are split into sentences automatically, synthesized in GPU batches, normalized for consistent loudness, and returned with clickable word-level timestamps.
- Manages RAM automatically on 16GB Apple Silicon Macs using quantized 8-bit/4-bit MLX models, a single active TTS slot, idle auto-unload, and on-demand or deferred unload.

## How you can use it

1. Use built-in Qwen3-TTS speakers (`CustomVoice`) immediately, design a new voice from a prompt (`VoiceDesign`), or trim an audio sample in Studio, lock the winning 12-15s take as a `clone` profile with `Publish`, and reuse it across HTTP API (`/v1/*`) and MCP (`/mcp`).
2. Delegate the audition loop to an LLM agent over `/mcp`: the agent writes prompts, runs auditions, listens to the audio, retries until clean, and saves the clone profile automatically.
3. Run bundled skills (`tts-voice-casting`, `tts-voice-scout`, `tts-voice-street-casting`, `tts-run`) to scout vocal metrics, cast a new voice, or synthesize a script with timestamps from a single chat request.

| Mode | Best for | Entry point |
|---|---|---|
| **Voice Studio Web UI** | Auditioning voices, trimming reference audio, reading scripts with word playback, reviewing `/history` | `http://127.0.0.1:8880/` |
| **OpenAI-compatible HTTP API** | Video pipelines, apps, and batch scripts (`POST /v1/audio/speech`, `/v1/audio/speech-with-timings`) | `/v1/*` · [docs/api.md](./docs/api.md) |
| **MCP Server & Skills** | Letting AI agents audition, listen, lock clone profiles, and synthesize narration end-to-end | `/mcp` · [docs/mcp.md](./docs/mcp.md) |

![tts-designer Voice Production Cycle](./docs/images/cycle-en.png)

## Models

| Role | Default model (MLX) | Lighter option | Purpose |
|---|---|---|---|
| `VoiceDesign` | `Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | - | Audition new synthetic voices from natural-language prompts |
| `Base` (Clone) | `Qwen3-TTS-12Hz-1.7B-Base-8bit` | `0.6B-8bit` | Clone a 5-15s reference audio clip with a fixed tone |
| `CustomVoice` | `Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `0.6B-8bit` | Built-in speakers (`Vivian`, `Sohee`, `Ryan`, etc.) with per-request instructions |
| `Whisper` | `whisper-large-v3-turbo-q4` | `whisper-small-mlx` | Word-level timestamps (`words`) and reference transcription |

Only one TTS model stays loaded in RAM at a time, and weights download on first use. See [docs/configuration.md](./docs/configuration.md) to switch models or change `MODEL_CACHE_DIR`.

## Quick start

### Requirements

- Apple Silicon Mac (16GB+ RAM recommended; other GPUs and CPUs can plug into `InferenceBackend` via [docs/backends.md](./docs/backends.md))
- Python 3.12 (`>=3.12,<3.13`)
- `uv` and `ffmpeg` (`brew install uv ffmpeg`)

### Install and start

```bash
git clone https://github.com/kkskcs/tts-designer.git
cd tts-designer
./scripts/setup.sh --defaults
./scripts/start.sh
```

Open [http://127.0.0.1:8880/](http://127.0.0.1:8880/) in your browser. Model weights download automatically from Hugging Face on your first generation. For `.env` options, `DATA_ROOT`, 16GB RAM tuning, or Docker/LAN setup, see [docs/configuration.md](./docs/configuration.md).

To check status or stop the server:

```bash
./scripts/healthcheck.sh && echo "OK"
./scripts/stop.sh
```

### First 2 minutes in Voice Studio

1. Open [http://127.0.0.1:8880/](http://127.0.0.1:8880/). Pick a starter voice under **Read with Profile** (`English Standard`, `Calm Narrator`, `Korean Standard`) or switch to **New Voice Audition**, enter a short prompt, and click **Generate Speech**.
2. To reuse a generated tone, open **Result · History** on the right rail and click **Save as Clone** (or click **+ Add** in **Voice Profiles** to upload or record a 12-15s sample).
3. When a voice is ready for external apps, open its `⋮` card menu and click **Publish** so it appears at `GET /v1/voices?published=true&ready=true`.

### Quick CLI test

```bash
uv run tts-designer voices
uv run tts-designer speak "Hello, this is a local TTS test." --voice vivian --timings --output outputs/sample.mp3
```

## Screenshots

![tts-designer Voice Studio](./docs/images/studio-en.png)
*Voice Studio: prompt-based audition, profile reading, and filterable voice library.*

![Generation Result, Word Timestamps, and History](./docs/images/result-en.png)
*Result & History drawer: audio playback synced with clickable Whisper word timestamps.*

![Unified Generation History and Live Queue](./docs/images/history-en.png)
*Unified `/history` tab: Studio, API, and MCP outputs with speaker similarity and job details.*

## Connect apps and AI agents

### HTTP API (OpenAI-compatible)

`tts-designer` runs an HTTP REST server you can call from any language (`curl`, `fetch`, `httpx`, etc.). Its `POST /v1/audio/speech` endpoint matches the [OpenAI Audio Speech API](https://platform.openai.com/docs/api-reference/audio/createSpeech) spec, so you can point any official OpenAI SDK to `http://127.0.0.1:8880/v1`: [Python](https://github.com/openai/openai-python) · [Node.js / TypeScript](https://github.com/openai/openai-node) · [Go](https://github.com/openai/openai-go) · [Java](https://github.com/openai/openai-java) · [.NET](https://github.com/openai/openai-dotnet).

```bash
curl -s http://127.0.0.1:8880/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen3-tts","voice":"vivian","input":"Hello, this is a local TTS test.","response_format":"mp3"}' \
  --output narration.mp3
```

For word-level timestamps, call `POST /v1/audio/speech-with-timings`. See [docs/api.md](./docs/api.md) for Python SDK and `httpx` examples, `http://127.0.0.1:8880/docs` for Swagger UI, and `GET /llms.txt` for the combined LLM guide.

### MCP server & bundled skills

Enable **MCP server (`/mcp`)** in **Settings** (or set `MCP_ENABLED=true` in `.env`) and add the URL to your MCP client:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

Example agent request:

```text
Using tts-designer MCP, audition a calm 30s male documentary voice, listen until there are no sighs or artifacts, save it as a clone profile, and test it on a 20s script.
```

| Skill | Workflow | Definition |
|---|---|---|
| `tts-voice-casting` | Natural-language brief, VoiceDesign audition, audio review, and clone profile locking | [skills/tts-voice-casting/SKILL.md](./skills/tts-voice-casting/SKILL.md) |
| `tts-voice-scout` | Standalone acoustic metric extraction (`ref_profile.json`) and `VoiceDesign` prompt generation | [skills/tts-voice-scout/SKILL.md](./skills/tts-voice-scout/SKILL.md) |
| `tts-voice-street-casting` | Reference video/audio profiling and hybrid numeric/listening auditions for a clean original voice | [skills/tts-voice-street-casting/SKILL.md](./skills/tts-voice-street-casting/SKILL.md) |
| `tts-run` | Script + profile ID (or voice description) to finished audio with optional timestamps | [skills/tts-run/SKILL.md](./skills/tts-run/SKILL.md) |

## Documentation

| Guide | What it covers |
|---|---|
| [docs/configuration.md](./docs/configuration.md) | Model options, `.env` / Settings table, data storage, 16GB RAM tips, Docker/proxy, and UI language packs |
| [docs/api.md](./docs/api.md) | Full HTTP API reference (28 endpoints) |
| [docs/mcp.md](./docs/mcp.md) | MCP server guide and 16 tool references |
| [docs/backends.md](./docs/backends.md) | Implementing custom `InferenceBackend` engines (CUDA / ROCm / CPU) |
| [skills/README.md](./skills/README.md) | Installing bundled skills globally for Antigravity, Claude Code, and Codex |

## Responsible use

> [!WARNING]
> Do not clone or upload anyone's voice without their explicit consent. Even when you generate an original or similar-sounding voice from text prompts (`VoiceDesign`, `tts-voice-casting`, `tts-voice-street-casting`), do not impersonate real people, produce deceptive or fraudulent audio, or pass synthetic speech off as a real person's recording.

You are responsible for checking local laws, rights of publicity, and platform AI disclosure rules before publishing generated audio. Review the upstream model documentation and notices for [Qwen3-TTS on GitHub](https://github.com/QwenLM/Qwen3-TTS) and [Qwen3-TTS-12Hz-1.7B-Base on Hugging Face](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base).

## License

Source code is licensed under the [MIT License](./LICENSE). Downloaded model weights and external binaries follow their own licenses: Qwen3-TTS and `budoux` (Apache-2.0), Whisper / MLX / `mlx-audio` / `mlx-whisper` (MIT), and `ffmpeg` (LGPL / GPL).
