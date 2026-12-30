# Configuration and Operations Guide

[한국어 문서](./configuration.ko.md)

Reference details for models, `.env` and Settings options, storage layout, 16GB RAM tuning, Docker/reverse proxy setup, and UI localization.

## Model IDs and switching

Each model downloads from Hugging Face on first use. Only one TTS model stays loaded in RAM on a dedicated MLX worker thread to avoid Metal GPU contention, so changing a model ID in **Settings** immediately evicts the active model and loads the new one on the next request.

| `.env` key | Default Hugging Face repo ID | Lighter repo ID |
|---|---|---|
| `TTS_VOICE_DESIGN_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | - |
| `TTS_BASE_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit` | `mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit` |
| `TTS_CUSTOM_VOICE_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit` |
| `WHISPER_MODEL` | `mlx-community/whisper-large-v3-turbo-q4` | `mlx-community/whisper-small-mlx` |

## Environment variables and settings

Server binding and storage paths can be set in `.env` (created by `./scripts/setup.sh`). Synthesis and model options can also be changed live in the **Settings** tab without restarting.

| Setting | Default | Where to set | Description |
|---|---|---|---|
| `TTS_HOST` | `127.0.0.1` | `.env`, CLI | Binds to localhost only by default. Set `0.0.0.0` for Docker (`host.docker.internal`) or LAN access. |
| `TTS_PORT` | `8880` | `.env`, CLI | HTTP server port. |
| `TTS_ROOT_PATH` | `""` (empty) | `.env`, CLI (`--root-path`) | Optional URL prefix when served behind a subpath reverse proxy (e.g. `/tts`). `X-Forwarded-Prefix` and `X-Script-Name` headers are also detected automatically. |
| `TTS_BACKEND` | `auto` | `.env`, Settings | Active inference backend (`auto` picks the highest-priority available backend such as built-in `mlx`; see [docs/backends.md](./backends.md)). |
| `DEFAULT_LANGUAGE` | `English` | `.env`, Settings | Default synthesis language when requests omit `language` (`English`, `Korean`, `Japanese`, `Chinese`, `Auto`). |
| `TTS_CUSTOM_VOICE_MODEL`, `TTS_BASE_MODEL`, `TTS_VOICE_DESIGN_MODEL`, `WHISPER_MODEL` | 8-bit / 4-bit MLX | `.env`, Settings | Hugging Face model IDs. Changing a model in Settings unloads the active RAM model so the new one downloads on the next request. |
| `IDLE_TIMEOUT_SECONDS` | `300` | `.env`, Settings | Seconds of inactivity before cached models unload from RAM (`0` disables auto-unload). |
| `HISTORY_MAX_ITEMS` | `100` | Settings | Maximum number of saved generation history entries. |
| `MCP_ENABLED` | `false` | `.env`, Settings | Enables the server-embedded Streamable HTTP MCP endpoint (`/mcp`). |
| `NORMALIZE_TEXT`, `TEMPERATURE`, `TOP_P`, `REPETITION_PENALTY` | `true`, `0.9`, `1.0`, `1.05` | `.env`, Settings | Default input text normalization and sampling parameters (overridable via sampling presets, profile settings, or per-request fields). |
| `TRIM_SILENCE`, `NORMALIZE_LOUDNESS`, `TARGET_LUFS` | `false`, `true`, `-16.0` | `.env`, Settings | Optional `ffmpeg` leading/trailing silence trimming and EBU R128 loudness normalization (`-36` to `-6` LUFS; cascades request > profile > global). |
| `AUTO_CHUNK`, `DYNAMIC_BATCH`, `CHUNK_MAX_WORDS`, `CHUNK_BATCH_SIZE`, `CHUNK_MAX_BATCH_SIZE`, `CROSSFADE_MS`, `SENTENCE_PAUSE_MS`, `PARAGRAPH_PAUSE_MS` | `true`, `true`, `25`, `4`, `auto`, `50`, `1000`, `2000` | `.env`, Settings | Sentence-per-chunk splitting, optional length-budgeted dynamic GPU batching (RAM-aware or manual cap), boundary crossfade, and inter-sentence/paragraph pauses (cascades request > `pause_preset` > profile > global). |
| `DATA_ROOT` | `./data` | `.env`, Settings | Root folder for `tts_designer.db`, `voices/`, and `history/`. Switching folders in Settings reloads data immediately without restarting. |
| `MODEL_CACHE_DIR` | OS default (`~/.cache/huggingface/hub`) | `.env`, Settings | Custom Hugging Face download and cache directory. Supports `{data_root}/models`. |

UI language, theme, playground selections, voice filters, and panel layout are saved in browser `localStorage` and can be cleared in Settings under **Browser Settings**.

## Data and model storage

Voice profiles, presets, runtime settings, and generation history metadata/timings are stored in `./data/tts_designer.db` (SQLite WAL + FTS5 trigram search), alongside binary media under `./data/voices/<id>/` and `./data/history/` (all gitignored).

- To move data elsewhere, set `DATA_ROOT=/path/to/data` in `.env` or switch folders live in Settings under **Folder Locations > Data Folder**.
- Setting `MODEL_CACHE_DIR={data_root}/models` keeps downloaded Hugging Face weights together with your voice data.
- **Folder Locations > Local Model Cache** in Settings shows which models are cached or not yet downloaded.

## 16GB RAM, Docker, and reverse proxy tips

- `IDLE_TIMEOUT_SECONDS=300` unloads models after 5 minutes of inactivity.
- To unload immediately after a batch, run `uv run tts-designer unload` or call `POST /v1/unload` (`mode: "now"` or `"if_idle"`).
- Switch to `Qwen3-TTS 0.6B CustomVoice`, `Qwen3-TTS 0.6B Base`, and `Whisper small` in Settings or `.env` if memory is tight.
- To run without `.env`:
  ```bash
  uv sync
  uv run tts-designer serve --host 127.0.0.1 --port 8880
  ```
- For Docker or LAN access, set `TTS_HOST=0.0.0.0` in `.env` (or `--host 0.0.0.0`) and connect from containers via `http://host.docker.internal:8880`.
- Behind a subpath reverse proxy, set `TTS_ROOT_PATH=/tts` (or `--root-path /tts`), or forward `X-Forwarded-Prefix` / `X-Script-Name`.

## AI coding agent integration

For full HTTP endpoint specs, OpenAI SDK snippets, and `httpx` word-timestamp / deferred-unload examples, see [docs/api.md](./api.md).

Point your coding agent to `GET /llms.txt` (combined [docs/api.md](./api.md) + [docs/mcp.md](./mcp.md)) and `GET /openapi.json`:

```text
Read http://127.0.0.1:8880/llms.txt (and http://127.0.0.1:8880/openapi.json if needed)
and integrate tts-designer into this project. Use GET /v1/voices?published=true&ready=true
for voice selection and POST /v1/unload {"mode":"if_idle","grace_seconds":5} after batches.
```

## Adding a UI language pack

UI translations live in `src/tts_designer/static/locales/<code>.json` (discovered via `GET /admin/locales`).

1. Copy `src/tts_designer/static/locales/en.json` to `src/tts_designer/static/locales/<code>.json` (for example `ja.json`).
2. Set `"_meta": { "name": "日本語" }` and translate the remaining keys.
3. Reload the page, and the new language appears in Settings under **UI Language**.
