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

if [[ ! -f "$PID_FILE" ]]; then
  # Fallback: find live tools.foi for this date
  live="$(pgrep -f "tools.foi run --date $DATE" || true)"
  if [[ -z "$live" ]]; then
    echo "no pid file and no live process for $DATE"
    exit 0
  fi
  echo "no pid file; stopping live pids: $live"
  for pid in $live; do
    kill "$pid" 2>/dev/null || true
  done
  sleep 2
  for pid in $live; do
    kill -9 "$pid" 2>/dev/null || true
  done
  exit 0
fi

pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
if [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  echo "stale pid file removed: pid=${pid:-empty}"
  exit 0
fi

echo "stopping foi daily date=$DATE pid=$pid"
# Prefer process-group stop when this pid is the group leader (detach-session).
kill -TERM -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true

for _ in $(seq 1 30); do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "stopped scheduler pid=$pid"
    [[ -f "$LOG_FILE" ]] && tail -20 "$LOG_FILE" || true
    exit 0
  fi
  sleep 1
done

kill -KILL -"$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
rm -f "$PID_FILE"
echo "killed scheduler pid=$pid"
