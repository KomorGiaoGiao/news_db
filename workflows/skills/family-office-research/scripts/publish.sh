#!/bin/bash
# Publish report: validate → upload Feishu → update DB
# Usage: bash publish.sh <markdown-file> <report-title> <db-id>

FILE="$1"
TITLE="$2"
DB_ID="$3"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DB_PATH="${FO_RESEARCHER_DB_PATH:-}"

if [ -z "$FILE" ] || [ -z "$TITLE" ]; then
  echo "Usage: bash publish.sh <markdown-file> <report-title> [db-id]"
  echo "  bash publish.sh ./report.md 'Brenninkmeijer' 'NO.256'"
  exit 1
fi
if [ ! -f "$FILE" ]; then echo "Error: file not found: $FILE"; exit 1; fi

# Step 1: Validate
echo "=== Step 1: Validate ==="
if ! python3 "$SCRIPT_DIR/validate.py" "$FILE"; then
  echo "Validation FAILED. Fix issues before publishing."
  exit 1
fi

# Step 2: Upload to Feishu
echo ""
echo "=== Step 2: Upload to Feishu ==="
cp "$FILE" /tmp/report-publish.md
cd /tmp
RESULT=$(lark-cli docs +create --doc-format markdown --content @report-publish.md --parent-position my_library 2>&1)
echo "$RESULT"
DOC_URL=$(echo "$RESULT" | grep -o 'https://[^"]*feishu.cn/docx/[^"]*' | head -1)
rm -f /tmp/report-publish.md

if [ -z "$DOC_URL" ]; then
  echo "Upload failed - no URL returned"
  exit 1
fi
echo "URL: $DOC_URL"

# Step 3: Update database
if [ -n "$DB_ID" ]; then
  if [ -z "$DB_PATH" ]; then
    echo "Set FO_RESEARCHER_DB_PATH before publishing with a database ID."
    exit 1
  fi
  echo ""
  echo "=== Step 3: Update Database ==="
sqlite3 "$DB_PATH" "
  UPDATE family_offices
  SET \"研究状态\" = 'completed',
      \"飞书云文档URL\" = '$DOC_URL'
  WHERE ID = '$DB_ID';
"
 echo "Database updated: $DB_ID"
fi

echo ""
echo "Done: $DOC_URL"
