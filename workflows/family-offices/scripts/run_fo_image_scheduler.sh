#!/usr/bin/env bash
set -euo pipefail

ROOT="/Users/x/Desktop/family_offices_db"
LOG_DIR="$ROOT/logs/fo_image_scheduler"
PID_FILE="$LOG_DIR/scheduler.pid"
LOG_FILE="$LOG_DIR/scheduler.log"

mkdir -p "$LOG_DIR"

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "family-office image scheduler already running: pid=$old_pid"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

cd "$ROOT"

BACKEND="${BACKEND:-codex}"
MODEL="${MODEL:-gpt-5.6-luna}"
CODEX_COMMAND="${CODEX_COMMAND:-/Users/x/.codex/bin/codex-gpt56-luna}"
MAX_WORKERS="${MAX_WORKERS:-5}"
TARGET_REPORTS="${TARGET_REPORTS:-90}"
POLL_INTERVAL="${POLL_INTERVAL:-20}"
TASK_TIMEOUT_MINUTES="${TASK_TIMEOUT_MINUTES:-120}"
NO_OUTPUT_TIMEOUT_MINUTES="${NO_OUTPUT_TIMEOUT_MINUTES:-15}"
FIRST_WRITE_TIMEOUT_MINUTES="${FIRST_WRITE_TIMEOUT_MINUTES:-25}"
MAX_RETRIES="${MAX_RETRIES:-11}"
FAILED_ONLY="${FAILED_ONLY:-1}"
FAILED_REASON_REGEX="${FAILED_REASON_REGEX:-}"

claim_scope=()
if [[ "$FAILED_ONLY" == "1" ]]; then
  claim_scope+=(--failed-only)
  if [[ -n "$FAILED_REASON_REGEX" ]]; then
    claim_scope+=(--failed-reason-regex "$FAILED_REASON_REGEX")
  fi
fi

# macOS ships Bash 3.2, where expanding an empty array with nounset enabled
# raises an error. The empty array here intentionally means "all candidates".
set +u

nohup python3 -u fo_image_scheduler.py \
  --backend "$BACKEND" \
  --codex-command "$CODEX_COMMAND" \
  --model "$MODEL" \
  "${claim_scope[@]}" \
  --max-workers "$MAX_WORKERS" \
  --target-reports "$TARGET_REPORTS" \
  --target-mode incremental \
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
echo "started family-office image scheduler pid=$pid"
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
