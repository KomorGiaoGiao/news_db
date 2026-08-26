#!/usr/bin/env bash
set -euo pipefail

ROOT="/Users/x/Desktop/family_offices_db"
PID_FILE="$ROOT/logs/fo_image_scheduler/scheduler.pid"
LOG_FILE="$ROOT/logs/fo_image_scheduler/scheduler.log"

if [[ -f "$PID_FILE" ]]; then
  pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "scheduler: running pid=$pid"
  else
    echo "scheduler: not running, stale pid=${pid:-empty}"
  fi
else
  echo "scheduler: not running, no pid file"
fi

python3 "$ROOT/researcher.py" status

if [[ -f "$LOG_FILE" ]]; then
  echo "--- last scheduler log lines ---"
  tail -40 "$LOG_FILE"
fi
