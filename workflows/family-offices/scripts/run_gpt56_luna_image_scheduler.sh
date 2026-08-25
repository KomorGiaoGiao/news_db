#!/usr/bin/env zsh
set -euo pipefail

cd /Users/x/Desktop/family_offices_db

exec /opt/homebrew/bin/python3 -u fo_image_scheduler.py \
  --backend codex \
  --codex-command /Users/x/.codex/bin/codex-gpt56-luna \
  --model gpt-5.6-luna \
  --failed-only \
  --failed-reason-regex '(?s)^(?!.*(?:Document page has been deleted|has been deleted)).+' \
  --max-workers 5 \
  --target-reports 95 \
  --target-mode incremental \
  --poll-interval 20 \
  --task-timeout-minutes 120 \
  --no-output-timeout-minutes 15 \
  --first-write-timeout-minutes 25 \
  --max-retries 11
