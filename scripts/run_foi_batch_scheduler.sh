#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="$ROOT/logs/foi_batch_scheduler"
PID_FILE="$LOG_DIR/scheduler.pid"
LOG_FILE="$LOG_DIR/scheduler.log"

if [[ "$#" -eq 0 ]]; then
  echo "usage: $0 YYYY-MM-DD [YYYY-MM-DD ...]"
  echo "       $0 YYYY-MM-DD:STAGE [YYYY-MM-DD:STAGE ...]"
  echo "stages: review writing dedupe structure publish"
  echo "env: MODEL MAX_DATES SEARCH_WORKERS SEARCH_ROUNDS MAX_RETRIES FOI_CODEX_PROFILE FOI_DISCOVERY_MODEL FOI_DISCOVERY_PROFILE FOI_DOWNSTREAM_PROFILE FOI_FRESH_DATES FOI_ONLY_DATES"
  exit 2
fi
mkdir -p "$LOG_DIR"
if [[ -f "$PID_FILE" ]]; then
  old_pid="$(tr -d '[:space:]' < "$PID_FILE" || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "foi batch scheduler already running: pid=$old_pid"
    exit 1
  fi
  rm -f "$PID_FILE"
fi

MODEL="${MODEL:-gpt-5.6-terra}"
MAX_DATES="${MAX_DATES:-2}"
SEARCH_WORKERS="${SEARCH_WORKERS:-7}"
SEARCH_ROUNDS="${SEARCH_ROUNDS:-1}"
MAX_RETRIES="${MAX_RETRIES:-3}"
NO_OUTPUT_TIMEOUT_MINUTES="${NO_OUTPUT_TIMEOUT_MINUTES:-90}"
FOI_REVIEW_WORKERS="${FOI_REVIEW_WORKERS:-20}"
FOI_CODEX_PROFILE="${FOI_CODEX_PROFILE:-terra}"
FOI_DISCOVERY_MODEL="${FOI_DISCOVERY_MODEL:-}"
FOI_DISCOVERY_PROFILE="${FOI_DISCOVERY_PROFILE:-yuren}"
FOI_DOWNSTREAM_PROFILE="${FOI_DOWNSTREAM_PROFILE:-$FOI_CODEX_PROFILE}"
FOI_FRESH_DATES="${FOI_FRESH_DATES:-}"
FOI_ONLY_DATES="${FOI_ONLY_DATES:-}"
REQUESTED_MODEL="$MODEL"
REQUESTED_PROFILE="$FOI_CODEX_PROFILE"

# Optional local provider secrets/profile defaults. Never commit this file.
if [[ -f "$HOME/.codex/${REQUESTED_PROFILE}.env" ]]; then
  # shellcheck disable=SC1090
  source "$HOME/.codex/${REQUESTED_PROFILE}.env"
fi
MODEL="$REQUESTED_MODEL"
FOI_CODEX_PROFILE="$REQUESTED_PROFILE"
export FOI_CODEX_PROFILE
export MODEL
export FOI_DISCOVERY_MODEL
export FOI_DISCOVERY_PROFILE
export FOI_DOWNSTREAM_PROFILE
cmd=("$ROOT/.venv/bin/python" -u -m tools.daily_brief_scheduler --workspace "$ROOT" run
  --model "$MODEL" --max-dates "$MAX_DATES" --search-workers "$SEARCH_WORKERS"
  --search-rounds "$SEARCH_ROUNDS" --max-retries "$MAX_RETRIES"
  --no-output-timeout-minutes "$NO_OUTPUT_TIMEOUT_MINUTES" --detach-session)
for value in "$@"; do
  if [[ "$value" == *:* ]]; then
    cmd+=(--rerun-date "$value")
  else
    cmd+=(--date "$value")
  fi
done
if [[ -n "$FOI_FRESH_DATES" ]]; then
  IFS=',' read -r -a fresh_dates <<< "$FOI_FRESH_DATES"
  for value in "${fresh_dates[@]}"; do
    value="${value//[[:space:]]/}"
    [[ -n "$value" ]] && cmd+=(--fresh-date "$value")
  done
fi
if [[ -n "$FOI_ONLY_DATES" ]]; then
  IFS=',' read -r -a only_dates <<< "$FOI_ONLY_DATES"
  for value in "${only_dates[@]}"; do
    value="${value//[[:space:]]/}"
    [[ -n "$value" ]] && cmd+=(--only-date "$value")
  done
fi

cd "$ROOT"
export FOI_REVIEW_WORKERS
nohup "${cmd[@]}" >> "$LOG_FILE" 2>&1 &
pid="$!"
echo "started foi batch scheduler pid=$pid"
echo "log=$LOG_FILE"
for _ in $(seq 1 40); do
  if [[ -f "$PID_FILE" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "scheduler ready pid=$(tr -d '[:space:]' < "$PID_FILE")"
    exit 0
  fi
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "scheduler exited before writing pid; recent log:"
    tail -40 "$LOG_FILE" 2>/dev/null || true
    exit 1
  fi
  sleep 0.25
done
echo "scheduler is running but did not write pid; recent log:"
tail -40 "$LOG_FILE" 2>/dev/null || true
exit 1
