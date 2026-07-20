"""Audit every Feishu news-row date against a fresh page-level evidence check.

The audit never writes to Feishu.  It appends one JSONL receipt per completed
row, so slow or unavailable publishers cannot hide partial progress.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from tools.brief_body import assess_body, html_to_article_text, markdown_to_article_text
from tools.brief_fetch import fetch
from tools.common.jsonl import append_jsonl, read_jsonl


URL_LINK = re.compile(r"\]\((https?://[^)]+)\)")


def _load_env(path: Path) -> None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def _base_rows(base_token: str, table_id: str) -> list[dict[str, str]]:
    command = [
        "lark-cli", "base", "+record-list", "--as", "user", "--base-token", base_token,
        "--table-id", table_id, "--field-id", "标题", "--field-id", "原文URL", "--limit", "200", "--format", "json",
    ]
    result = subprocess.run(command, text=True, capture_output=True, timeout=120, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr[-1000:])
    payload = json.loads(result.stdout)["data"]
    rows = []
    for title, source_cell in payload["data"]:
        match = URL_LINK.search(str(source_cell))
        if match:
            rows.append({"title": str(title), "source_url": match.group(1)})
    return rows


def _is_target_date(assessment: Any, target_date: str) -> bool:
    if assessment.date_published == target_date:
        return True
    year, month, day = target_date.split("-")
    month_name = __import__("datetime").date(int(year), int(month), int(day)).strftime("%B")
    visible = assessment.visible_date_text or ""
    return bool(re.search(rf"\b{month_name}\s+0?{int(day)},?\s*{year}\b|\b0?{int(day)}\s+{month_name}\s+{year}\b", visible, re.I))


def _audit_one(row: dict[str, str], target_date: str) -> dict[str, Any]:
    try:
        fetched = fetch(row["source_url"], timeout=25, firecrawl_api_key=os.environ.get("FIRECRAWL_API_KEY"))
        content = str(fetched.get("content") or "")
        is_markdown = fetched.get("content_format") == "markdown"
        raw_text = markdown_to_article_text(content) if is_markdown else html_to_article_text(content)
        assessment = assess_body(raw_text, "" if is_markdown else content)
        return {
            **row,
            "target_date": target_date,
            "verdict": "pass" if _is_target_date(assessment, target_date) else "fail",
            "body_status": assessment.status,
            "date_evidence_type": assessment.date_evidence_type,
            "date_evidence": assessment.date_published or assessment.visible_date_text,
            "fetch_method": fetched.get("fetch_method"),
        }
    except Exception as exc:  # Each URL must produce an auditable receipt.
        return {**row, "target_date": target_date, "verdict": "error", "reason": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    _load_env(Path(".env"))
    base_token = os.environ["FOI_BASE_TOKEN"]
    # Prefer monthly table for the audited date when available.
    daily_date = os.environ.get("FOI_AUDIT_DATE") or ""
    if daily_date:
        from tools.brief_publish import ensure_monthly_news_table
        table_id = str(ensure_monthly_news_table(base_token, daily_date)["table_id"])
    else:
        table_id = os.environ["FOI_NEWS_TABLE_ID"]
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    completed = {row["source_url"] for row in read_jsonl(output)} if output.exists() else set()
    pending = [row for row in _base_rows(base_token, table_id) if row["source_url"] not in completed]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(_audit_one, row, args.date) for row in pending]
        for future in as_completed(futures):
            receipt = future.result()
            append_jsonl(output, [receipt])
            print(json.dumps(receipt, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
