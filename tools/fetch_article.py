from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import requests

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import stable_id
from tools.common.time import utc_now_iso


DEFAULT_USER_AGENT = "FamilyOfficeIntelBot/0.1 (+local research; respects paywalls)"


def fetch_articles(
    run_id: str,
    input_path: str,
    out: str,
    html_dir: str,
    timeout: int,
    limit: int | None,
    failures_out: str | None = None,
    user_agent: str | None = None,
    rate_limit_seconds: float = 0.0,
) -> tuple[int, int]:
    Path(html_dir).mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    failure_records: list[dict] = []
    failures = 0
    for index, result in enumerate(read_jsonl(input_path), start=1):
        if limit and index > limit:
            break
        url = result["url"]
        html_path = Path(html_dir) / f"{stable_id('html', url)}.html"
        record = {
            "run_id": run_id,
            "url": url,
            "title": result.get("title", ""),
            "query": result.get("query", ""),
            "published_at": result.get("published_at"),
            "fetched_at": utc_now_iso(),
            "status_code": None,
            "html_path": str(html_path),
            "fetch_status": "failed",
            "error": None,
        }
        try:
            response = requests.get(url, timeout=timeout, headers={"User-Agent": user_agent or DEFAULT_USER_AGENT})
            record["status_code"] = response.status_code
            if response.status_code == 200 and "text/html" in response.headers.get("content-type", ""):
                html_path.write_text(response.text, encoding="utf-8", errors="ignore")
                record["fetch_status"] = "ok"
            else:
                record["error"] = f"status={response.status_code} content_type={response.headers.get('content-type', '')}"
                failures += 1
                failure_records.append(dict(record))
        except Exception as exc:
            record["error"] = str(exc)
            failures += 1
            failure_records.append(dict(record))
        records.append(record)
        if rate_limit_seconds > 0:
            time.sleep(rate_limit_seconds)
    write_jsonl(out, records)
    if failure_records:
        write_jsonl(failures_out or f"{out}.failures.jsonl", failure_records)
    return len(records), failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch article HTML from search results.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--html-dir", required=True)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--user-agent", default=os.environ.get("FOI_USER_AGENT", DEFAULT_USER_AGENT))
    parser.add_argument("--rate-limit-seconds", type=float, default=0.0)
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    ensure_parent(args.out)
    if args.dry_run:
        write_jsonl(args.out, [])
        print("count=0 failures=0 dry_run=true")
        return 0
    count, failures = fetch_articles(
        args.run_id,
        args.input,
        args.out,
        args.html_dir,
        args.timeout,
        args.limit,
        args.failures_out,
        args.user_agent,
        args.rate_limit_seconds,
    )
    print(f"count={count} failures={failures}")
    if count == 0 and failures:
        return 3
    return 10 if count and failures / max(count, 1) > 0.7 else 0


if __name__ == "__main__":
    raise SystemExit(main())
