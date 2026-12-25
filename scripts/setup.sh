#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

NON_INTERACTIVE=false
if [[ "${1:-}" == "--defaults" || "${1:-}" == "-y" ]]; then
  NON_INTERACTIVE=true
fi

echo "==> tts-designer setup"

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is required. Install it from https://docs.astral.sh/uv/ and retry." >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Warning: 'ffmpeg' was not found. Install it with 'brew install ffmpeg' for MP3/OPUS/AAC encoding and voice cloning."
fi

echo "==> Syncing Python dependencies (uv sync)..."
uv sync

# Load existing .env values as defaults if present
CUR_HOST="127.0.0.1"
CUR_PORT="8880"
CUR_LANG="English"
CUR_DATA_ROOT=""

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
  CUR_HOST="${TTS_HOST:-$CUR_HOST}"
  CUR_PORT="${TTS_PORT:-$CUR_PORT}"
  CUR_LANG="${DEFAULT_LANGUAGE:-$CUR_LANG}"
  CUR_DATA_ROOT="${DATA_ROOT:-$CUR_DATA_ROOT}"
fi

if [[ "$NON_INTERACTIVE" == "false" && -t 0 ]]; then
  echo ""
  read -r -p "Server port [${CUR_PORT}]: " IN_PORT
  CUR_PORT="${IN_PORT:-$CUR_PORT}"

  DEFAULT_LAN="n"
  if [[ "$CUR_HOST" == "0.0.0.0" ]]; then
    DEFAULT_LAN="y"
  fi
  read -r -p "Allow Docker / LAN access (bind 0.0.0.0 instead of 127.0.0.1)? [${DEFAULT_LAN}]: " IN_LAN
  IN_LAN="${IN_LAN:-$DEFAULT_LAN}"
  case "$IN_LAN" in
    y|Y|yes|YES) CUR_HOST="0.0.0.0" ;;
    *) CUR_HOST="127.0.0.1" ;;
  esac

  read -r -p "Default synthesis language (English/Korean/Japanese/Chinese/Auto) [${CUR_LANG}]: " IN_LANG
  CUR_LANG="${IN_LANG:-$CUR_LANG}"

  read -r -p "Data folder path (leave blank for ./data) [${CUR_DATA_ROOT}]: " IN_DATA_ROOT
  if [[ -n "${IN_DATA_ROOT:-}" ]]; then
    CUR_DATA_ROOT="$IN_DATA_ROOT"
  fi
fi

cat > .env <<EOF
# Server binding (set TTS_HOST=0.0.0.0 to allow Docker host.docker.internal or LAN access)
TTS_HOST=${CUR_HOST}
TTS_PORT=${CUR_PORT}

# Hugging Face MLX models (quantized for 16GB Apple Silicon RAM)
TTS_CUSTOM_VOICE_MODEL=mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit
TTS_BASE_MODEL=mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit
TTS_VOICE_DESIGN_MODEL=mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit
WHISPER_MODEL=mlx-community/whisper-large-v3-turbo-q4

# Memory management (auto-unload models after idle period)
IDLE_TIMEOUT_SECONDS=300
IDLE_CHECK_INTERVAL_SECONDS=30

# Default synthesis settings
DEFAULT_LANGUAGE=${CUR_LANG}

# Storage (leave DATA_ROOT blank to use ./data inside the project folder)
DATA_ROOT=${CUR_DATA_ROOT}
# Model cache directory (leave blank for OS default ~/.cache/huggingface/hub; supports {data_root}/models)
MODEL_CACHE_DIR=
# HF_HOME=~/.cache/huggingface
EOF

echo ""
echo "Saved .env (host=${CUR_HOST}, port=${CUR_PORT}, default_language=${CUR_LANG})."
echo "Next steps:"
echo "  ./scripts/start.sh"
echo "  Open http://127.0.0.1:${CUR_PORT}/"
echo ""
echo "Or run directly via CLI without .env:"
echo "  uv run tts-designer serve --host ${CUR_HOST} --port ${CUR_PORT}"
