#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

PORT="${TTS_PORT:-8880}"
RUN_DIR="$ROOT_DIR/.run"
PID_FILE="$RUN_DIR/server.pid"
LOG_FILE="$RUN_DIR/server.log"

mkdir -p "$RUN_DIR"

if "$ROOT_DIR/scripts/healthcheck.sh" >/dev/null 2>&1; then
  echo "tts-designer is already running and healthy on port $PORT."
  exit 0
fi

if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" || true)"
  if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "tts-designer process ($OLD_PID) is starting or unresponsive; waiting for healthcheck..."
  else
    rm -f "$PID_FILE"
  fi
fi

if [[ ! -f "$PID_FILE" ]]; then
  nohup uv run tts-designer serve >"$LOG_FILE" 2>&1 &
  NEW_PID=$!
  echo "$NEW_PID" >"$PID_FILE"
  echo "Started tts-designer (PID $NEW_PID), waiting for healthcheck on port $PORT..."
fi

for _ in $(seq 1 30); do
  if "$ROOT_DIR/scripts/healthcheck.sh" >/dev/null 2>&1; then
    echo "tts-designer is healthy on http://127.0.0.1:$PORT"
    exit 0
  fi
  sleep 1
done

echo "tts-designer failed to become healthy within 30s. Check $LOG_FILE:" >&2
tail -n 30 "$LOG_FILE" >&2 || true
exit 1
