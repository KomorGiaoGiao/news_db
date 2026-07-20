#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$ROOT/logs/foi_batch_scheduler/scheduler.pid"
if [[ ! -f "$PID_FILE" ]]; then
  echo "no batch scheduler pid file"
  exit 0
fi
pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
if [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  echo "stale pid file removed: pid=${pid:-empty}"
  exit 0
fi
echo "stopping foi batch scheduler pid=$pid"
kill -TERM "$pid" 2>/dev/null || true
for _ in $(seq 1 30); do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "stopped batch scheduler pid=$pid"
    exit 0
  fi
  sleep 1
done
kill -KILL "$pid" 2>/dev/null || true
rm -f "$PID_FILE"
echo "killed batch scheduler pid=$pid"
