from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.time import utc_now_iso


def failure_bucket(reason: str) -> str:
    lowered = reason.lower()
    if "http 401" in lowered:
        return "auth_or_paywall"
    if "http 429" in lowered:
        return "rate_limited"
    if "http 403" in lowered:
        return "blocked_or_bot_wall"
    if "empty or inaccessible (http 200)" in lowered:
        return "js_shell_or_thin_page"
    if "ssl" in lowered or "certificate" in lowered or "tls" in lowered:
        return "ssl_or_tls_failure"
    if "timed out" in lowered:
        return "timeout"
    return "other_request_failure"


def priority_for_bucket(bucket: str) -> str:
    if bucket in {"js_shell_or_thin_page", "blocked_or_bot_wall", "ssl_or_tls_failure", "timeout", "rate_limited"}:
        return "recommended"
    if bucket == "auth_or_paywall":
        return "review_before_spend"
    return "optional"


def build_firecrawl_needed(attempts_path: str, out: str, summary_out: str | None = None) -> dict:
    attempts = list(read_jsonl(attempts_path))
    rows: list[dict] = []
    bucket_counts: Counter[str] = Counter()
    for attempt in attempts:
        if attempt.get("status") != "failed":
            continue
        reason = attempt.get("failure_reason") or "requests_failed_without_reason"
        bucket = failure_bucket(reason)
        entrypoints = attempt.get("entrypoints") or []
        bucket_counts[bucket] += 1
        rows.append(
            {
                "domain": attempt.get("domain"),
                "primary_entrypoint": entrypoints[0] if entrypoints else None,
                "entrypoints": entrypoints,
                "source_type": attempt.get("source_type"),
                "requests_status": attempt.get("status"),
                "requests_failure_bucket": bucket,
                "requests_failure_reason": reason,
                "pages_read": attempt.get("pages_read", 0),
                "firecrawl_priority": priority_for_bucket(bucket),
                "decision": "pending_user_approval",
                "created_at": utc_now_iso(),
            }
        )
    write_jsonl(out, rows)
    summary = {
        "attempts": len(attempts),
        "requests_failed_sources": sum(1 for attempt in attempts if attempt.get("status") == "failed"),
        "firecrawl_candidate_sources": len(rows),
        "first_pass_firecrawl_calls": len(rows),
        "requests_readable_sources": sum(1 for attempt in attempts if attempt.get("pages_read", 0) > 0),
        "status_counts": dict(Counter(str(attempt.get("status")) for attempt in attempts)),
        "failure_bucket_counts": dict(bucket_counts),
        "created_at": utc_now_iso(),
    }
    if summary_out:
        ensure_parent(summary_out)
        Path(summary_out).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Firecrawl fallback candidates from requests-only source-patrol attempts.")
    parser.add_argument("--attempts", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--summary-out")
    args = parser.parse_args()
    print(json.dumps(build_firecrawl_needed(args.attempts, args.out, args.summary_out), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
