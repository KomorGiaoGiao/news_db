#!/bin/bash
# Publish person research report: validate → upload Feishu → update people.db
# Usage: bash publish.sh <markdown-file> <person-name>

FILE="$1"
PERSON_NAME="$2"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PEOPLE_DB="${PERSON_RESEARCHER_DB_PATH:-}"

if [ -z "$FILE" ] || [ -z "$PERSON_NAME" ]; then
  echo "Usage: bash publish.sh <markdown-file> <person-name>"
  echo "  bash publish.sh ./report.md 'Max Fink'"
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
cp "$FILE" /tmp/person-report-publish.md
cd /tmp
RESULT=$(lark-cli docs +create --doc-format markdown --content @person-report-publish.md --parent-position my_library 2>&1)
echo "$RESULT"
DOC_URL=$(echo "$RESULT" | grep -o 'https://[^"]*feishu.cn/docx/[^"]*' | head -1)
rm -f /tmp/person-report-publish.md

if [ -z "$DOC_URL" ]; then
  echo "Upload failed - no URL returned"
  exit 1
fi
echo "URL: $DOC_URL"

# Step 3: Update people.db
echo ""
echo "=== Step 3: Update people.db ==="
if [ -z "$PEOPLE_DB" ]; then
  echo "Set PERSON_RESEARCHER_DB_PATH before publishing."
  exit 1
fi
sqlite3 "$PEOPLE_DB" "
  UPDATE people
  SET \"处理状态\" = '已完成',
      \"最近处理日期\" = datetime('now'),
      \"来源文档\" = CASE
          WHEN \"来源文档\" IS NULL OR \"来源文档\" = '' THEN '$DOC_URL'
          ELSE \"来源文档\" || ', ' || '$DOC_URL'
      END
  WHERE (\"First Name\" || ' ' || \"Last Name\") = '$PERSON_NAME';
"
echo "Updated: $PERSON_NAME → $DOC_URL"
echo ""
echo "✅ 发布完成"
