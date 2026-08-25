#!/usr/bin/env bash
set -euo pipefail

ROOT="/Users/x/Desktop/person_db 2"
LOG_DIR="$ROOT/logs/person_image_scheduler"
PID_FILE="$LOG_DIR/scheduler.pid"
LOG_FILE="$LOG_DIR/scheduler.log"

mkdir -p "$LOG_DIR"

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "person image scheduler already running: pid=$old_pid"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

cd "$ROOT"

BACKEND="${BACKEND:-codex}"
MODEL="${MODEL:-gpt-5.4}"
MAX_WORKERS="${MAX_WORKERS:-1}"
TARGET_REPORTS="${TARGET_REPORTS:-5}"
POLL_INTERVAL="${POLL_INTERVAL:-10}"
TASK_TIMEOUT_MINUTES="${TASK_TIMEOUT_MINUTES:-120}"
NO_OUTPUT_TIMEOUT_MINUTES="${NO_OUTPUT_TIMEOUT_MINUTES:-15}"
FIRST_WRITE_TIMEOUT_MINUTES="${FIRST_WRITE_TIMEOUT_MINUTES:-25}"
MAX_RETRIES="${MAX_RETRIES:-3}"

nohup python3 -u person_image_scheduler.py \
  --backend "$BACKEND" \
  --model "$MODEL" \
  --max-workers "$MAX_WORKERS" \
  --target-reports "$TARGET_REPORTS" \
  --poll-interval "$POLL_INTERVAL" \
  --task-timeout-minutes "$TASK_TIMEOUT_MINUTES" \
  --no-output-timeout-minutes "$NO_OUTPUT_TIMEOUT_MINUTES" \
  --first-write-timeout-minutes "$FIRST_WRITE_TIMEOUT_MINUTES" \
  --max-retries "$MAX_RETRIES" \
  --scheduler-log "$LOG_FILE" \
  --no-scheduler-log \
  --pid-file "$PID_FILE" \
  "$@" >> "$LOG_FILE" 2>&1 &

pid="$!"
echo "started person image scheduler pid=$pid"
echo "log=$LOG_FILE"

for _ in {1..20}; do
  if [[ -f "$PID_FILE" ]] && kill -0 "$pid" 2>/dev/null; then
    exit 0
  fi
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "scheduler exited before writing pid file; recent log:"
    tail -40 "$LOG_FILE" 2>/dev/null || true
    exit 1
  fi
  sleep 0.5
done

echo "scheduler pid=$pid is running but did not write pid file yet; recent log:"
tail -40 "$LOG_FILE" 2>/dev/null || true
