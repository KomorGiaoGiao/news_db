#!/usr/bin/env bash
set -euo pipefail

ROOT="/Users/x/Desktop/person_db 2"
PID_FILE="$ROOT/logs/person_image_scheduler/scheduler.pid"

if [[ ! -f "$PID_FILE" ]]; then
  echo "no pid file: $PID_FILE"
  exit 0
fi

pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
if [[ -z "$pid" ]]; then
  rm -f "$PID_FILE"
  echo "empty pid file removed"
  exit 0
fi

if ! kill -0 "$pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  echo "stale pid file removed: pid=$pid"
  exit 0
fi

kill "$pid"
for _ in {1..20}; do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "stopped person image scheduler pid=$pid"
    exit 0
  fi
  sleep 1
done

echo "scheduler pid=$pid did not exit after SIGTERM; sending SIGKILL"
kill -9 "$pid" 2>/dev/null || true
rm -f "$PID_FILE"
echo "killed person image scheduler pid=$pid"
