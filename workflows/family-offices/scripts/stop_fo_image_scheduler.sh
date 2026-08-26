#!/usr/bin/env bash
set -euo pipefail

ROOT="/Users/x/Desktop/family_offices_db"
PID_FILE="$ROOT/logs/fo_image_scheduler/scheduler.pid"

if [[ ! -f "$PID_FILE" ]]; then
  echo "no pid file: $PID_FILE"
  exit 0
fi

pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
if [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  echo "stale pid file removed: pid=${pid:-empty}"
  exit 0
fi

kill "$pid"
for _ in {1..20}; do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "stopped scheduler pid=$pid"
    exit 0
  fi
  sleep 1
done

kill -9 "$pid" 2>/dev/null || true
rm -f "$PID_FILE"
echo "killed scheduler pid=$pid"
