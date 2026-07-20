#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATE="${1:-}"
if [[ -z "$DATE" ]]; then
  echo "usage: $0 YYYY-MM-DD"
  exit 2
fi

PID_FILE="$ROOT/logs/foi_daily/$DATE/scheduler.pid"
LOG_FILE="$ROOT/logs/foi_daily/$DATE/scheduler.log"

if [[ -f "$PID_FILE" ]]; then
  pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "scheduler: running pid=$pid date=$DATE"
    ps -p "$pid" -o pid,ppid,pgid,etime,state,command || true
  else
    echo "scheduler: not running, stale pid=${pid:-empty}"
  fi
else
  live="$(pgrep -f "tools.foi run --date $DATE" || true)"
  if [[ -n "$live" ]]; then
    echo "scheduler: running without pid file pids=$live"
    ps -p $(echo "$live" | tr '\n' ',') -o pid,ppid,pgid,etime,state,command 2>/dev/null || true
  else
    echo "scheduler: not running, no pid file"
  fi
fi

cd "$ROOT"
PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}" "$ROOT/.venv/bin/python" -m tools.foi --json status --date "$DATE" --workspace "$ROOT"

if [[ -f "$LOG_FILE" ]]; then
  echo "--- last scheduler log lines ($LOG_FILE) ---"
  tail -40 "$LOG_FILE"
fi
