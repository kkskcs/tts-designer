#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_FILE="$ROOT_DIR/.run/server.pid"

if [[ ! -f "$PID_FILE" ]]; then
  echo "No PID file found ($PID_FILE); tts-designer is not running."
  exit 0
fi

PID="$(cat "$PID_FILE" || true)"
if [[ -z "$PID" ]] || ! kill -0 "$PID" 2>/dev/null; then
  echo "Stale PID file found; cleaning up."
  rm -f "$PID_FILE"
  exit 0
fi

echo "Stopping tts-designer (PID $PID)..."
kill -TERM "$PID"

for _ in $(seq 1 15); do
  if ! kill -0 "$PID" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "tts-designer stopped."
    exit 0
  fi
  sleep 1
done

echo "Process $PID did not exit after SIGTERM; sending SIGKILL..."
kill -KILL "$PID" 2>/dev/null || true
rm -f "$PID_FILE"
echo "tts-designer killed."
