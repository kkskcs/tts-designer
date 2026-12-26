#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

PORT="${TTS_PORT:-8880}"
PID_FILE="$ROOT_DIR/.run/server.pid"

TARGET_PIDS=()

add_pid() {
  local cand="$1"
  [[ -n "$cand" ]] || return 0
  kill -0 "$cand" 2>/dev/null || return 0
  local existing
  for existing in "${TARGET_PIDS[@]:-}"; do
    if [[ "$existing" == "$cand" ]]; then
      return 0
    fi
  done
  TARGET_PIDS+=("$cand")
}

if [[ -f "$PID_FILE" ]]; then
  FILE_PID="$(cat "$PID_FILE" || true)"
  if [[ -n "$FILE_PID" ]] && kill -0 "$FILE_PID" 2>/dev/null; then
    add_pid "$FILE_PID"
    if command -v pgrep >/dev/null 2>&1; then
      while IFS= read -r child_pid; do
        add_pid "$child_pid"
      done < <(pgrep -P "$FILE_PID" 2>/dev/null || true)
    fi
  fi
fi

if command -v lsof >/dev/null 2>&1; then
  while IFS= read -r listen_pid; do
    [[ -n "$listen_pid" ]] || continue
    cmd_line="$(ps -o command= -p "$listen_pid" 2>/dev/null || true)"
    if [[ "$cmd_line" == *tts-designer* || "$cmd_line" == *tts_designer* ]]; then
      add_pid "$listen_pid"
    fi
  done < <(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
fi

if [[ "${#TARGET_PIDS[@]}" -eq 0 ]]; then
  if [[ -f "$PID_FILE" ]]; then
    echo "Stale PID file found; cleaning up."
    rm -f "$PID_FILE"
  else
    echo "tts-designer is not running (no PID file or listener on port $PORT)."
  fi
  exit 0
fi

echo "Stopping tts-designer (PIDs: ${TARGET_PIDS[*]})..."
for pid in "${TARGET_PIDS[@]}"; do
  kill -TERM "$pid" 2>/dev/null || true
done

for _ in $(seq 1 15); do
  still_alive=0
  for pid in "${TARGET_PIDS[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then
      still_alive=1
      break
    fi
  done
  if [[ "$still_alive" -eq 0 ]]; then
    rm -f "$PID_FILE"
    echo "tts-designer stopped."
    exit 0
  fi
  sleep 1
done

echo "Process did not exit after SIGTERM; sending SIGKILL..."
for pid in "${TARGET_PIDS[@]}"; do
  if kill -0 "$pid" 2>/dev/null; then
    kill -KILL "$pid" 2>/dev/null || true
  fi
done
rm -f "$PID_FILE"
echo "tts-designer killed."
