#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATE="${1:-}"
if [[ -z "$DATE" ]]; then
  echo "usage: $0 YYYY-MM-DD [-- extra foi args]"
  echo "env: MODEL SEARCH_WORKERS SEARCH_ROUNDS FRESH=0|1"
  exit 2
fi
shift || true

LOG_DIR="$ROOT/logs/foi_daily/$DATE"
PID_FILE="$LOG_DIR/scheduler.pid"
LOG_FILE="$LOG_DIR/scheduler.log"
MODEL="${MODEL:-grok-4.5}"
SEARCH_WORKERS="${SEARCH_WORKERS:-20}"
SEARCH_ROUNDS="${SEARCH_ROUNDS:-1}"
FRESH="${FRESH:-0}"

mkdir -p "$LOG_DIR"

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "foi daily already running: date=$DATE pid=$old_pid"
    exit 1
  fi
  # stale pid file
  : > "$PID_FILE"
  command rm "$PID_FILE" 2>/dev/null || true
fi

cd "$ROOT"
export PYTHONUNBUFFERED=1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

cmd=(
  "$ROOT/.venv/bin/python" -u -m tools.foi run
  --date "$DATE"
  --workspace "$ROOT"
  --model "$MODEL"
  --search-workers "$SEARCH_WORKERS"
  --search-rounds "$SEARCH_ROUNDS"
  --pid-file "$PID_FILE"
  --detach-session
)
if [[ "$FRESH" == "1" ]]; then
  cmd+=(--fresh)
fi
# append any extra CLI args from caller
if [[ "$#" -gt 0 ]]; then
  cmd+=("$@")
fi

# Detach from caller process group: nohup + Python --detach-session (setpgrp).
nohup "${cmd[@]}" >>"$LOG_FILE" 2>&1 &

pid="$!"
echo "started foi daily date=$DATE pid=$pid"
echo "log=$LOG_FILE"
echo "pid_file=$PID_FILE"

for _ in $(seq 1 40); do
  if [[ -f "$PID_FILE" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "scheduler ready pid=$(tr -d '[:space:]' < "$PID_FILE")"
    exit 0
  fi
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "scheduler exited before writing pid file; recent log:"
    tail -40 "$LOG_FILE" 2>/dev/null || true
    exit 1
  fi
  sleep 0.25
done

echo "scheduler pid=$pid is running but did not write pid file yet; recent log:"
tail -40 "$LOG_FILE" 2>/dev/null || true
exit 1
