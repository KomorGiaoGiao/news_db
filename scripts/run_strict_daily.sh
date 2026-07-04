#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REPORT_DATE="${REPORT_DATE:-$(date +%F)}"
DATE_TEXT="${DATE_TEXT:-$(date '+%B %-d, %Y')}"
RUN_ID="${RUN_ID:-${REPORT_DATE}-strict-daily}"
DB_PATH="${DB_PATH:-data/intel.db}"
LOG_PATH="logs/strict-daily-${RUN_ID}.log"
RUN_LOG_PATH="data/run_logs/${RUN_ID}.run_log.md"

mkdir -p logs data/run_logs data/reports/daily data/raw/search_results data/processed/research_briefs data/processed/research_items

cat > "$RUN_LOG_PATH" <<EOF
# ${RUN_ID} run log

- status: started
- date: ${REPORT_DATE}
- date_text: ${DATE_TEXT}
- db: ${DB_PATH}
- shell_log: ${LOG_PATH}
- command: foi run strict-daily

Note: this shell wrapper records process start and links to the shell log. Agents performing manual web search must append query-level search details here.
EOF

{
  printf '{"run_id":"%s","date":"%s","status":"started","run_log":"%s"}\n' "$RUN_ID" "$REPORT_DATE" "$RUN_LOG_PATH"
  PYTHONPATH=. .venv/bin/python -m tools.foi run strict-daily \
    --date "$REPORT_DATE" \
    --date-text "$DATE_TEXT" \
    --run-id "$RUN_ID" \
    --db "$DB_PATH" \
    --json
} | tee -a "$LOG_PATH"
