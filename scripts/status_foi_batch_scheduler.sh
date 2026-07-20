#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$ROOT/logs/foi_batch_scheduler/scheduler.pid"
LOG_FILE="$ROOT/logs/foi_batch_scheduler/scheduler.log"
if [[ -f "$PID_FILE" ]]; then
  pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "scheduler: running pid=$pid"
    ps -p "$pid" -o pid,ppid,pgid,etime,state,command || true
  else
    echo "scheduler: not running, stale pid=${pid:-empty}"
  fi
else
  echo "scheduler: not running, no pid file"
fi
cd "$ROOT"
"$ROOT/.venv/bin/python" -m tools.daily_brief_scheduler --workspace "$ROOT" status
if [[ -f "$LOG_FILE" ]]; then
  echo "--- last scheduler log lines ---"
  tail -40 "$LOG_FILE"
fi
