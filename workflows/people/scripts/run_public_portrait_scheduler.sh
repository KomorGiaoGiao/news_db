#!/usr/bin/env bash
set -euo pipefail

ROOT="/Users/x/Desktop/person_db_2"
LOG_DIR="$ROOT/logs/public_portrait_scheduler"
PID_FILE="$LOG_DIR/scheduler.pid"
LOG_FILE="$LOG_DIR/scheduler.log"

mkdir -p "$LOG_DIR"

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "public portrait scheduler already running: pid=$old_pid"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

cd "$ROOT"

MAX_WORKERS="${MAX_WORKERS:-2}"
TARGET_RECORDS="${TARGET_RECORDS:-10}"
MODEL="${MODEL:-gpt-5.6-luna}"
CODEX_BIN="${CODEX_BIN:-/Users/x/.codex/bin/codex-gpt56-luna}"
POLL_INTERVAL="${POLL_INTERVAL:-5}"
TASK_TIMEOUT_MINUTES="${TASK_TIMEOUT_MINUTES:-45}"
NO_OUTPUT_TIMEOUT_MINUTES="${NO_OUTPUT_TIMEOUT_MINUTES:-10}"

pid="$(python3 - "$ROOT" "$LOG_FILE" "$PID_FILE" "$MAX_WORKERS" "$TARGET_RECORDS" "$MODEL" "$CODEX_BIN" "$POLL_INTERVAL" "$TASK_TIMEOUT_MINUTES" "$NO_OUTPUT_TIMEOUT_MINUTES" "$@" <<'PY'
import os
import subprocess
import sys

root, log_path, pid_path, max_workers, target_records, model, codex_bin, poll_interval, task_timeout, no_output_timeout, *extra = sys.argv[1:]
command = [
    sys.executable, "-u", "public_portrait_scheduler.py",
    "--max-workers", max_workers,
    "--target-records", target_records,
    "--model", model,
    "--codex-bin", codex_bin,
    "--poll-interval", poll_interval,
    "--task-timeout-minutes", task_timeout,
    "--no-output-timeout-minutes", no_output_timeout,
    *extra,
]
log = open(log_path, "ab", buffering=0)
process = subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
with open(pid_path, "w", encoding="utf-8") as pid_file:
    pid_file.write(f"{process.pid}\n")
print(process.pid)
PY
)"

echo "started public portrait scheduler pid=$pid max_workers=$MAX_WORKERS target_records=$TARGET_RECORDS"
echo "log=$LOG_FILE"
