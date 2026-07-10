from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import yaml

from tools.build_firecrawl_needed import failure_bucket
from tools.common.jsonl import read_jsonl
from tools.common.paths import ensure_parent
from tools.common.time import utc_now_iso


FIRECRAWL_BUCKETS = {
    "blocked_or_bot_wall",
    "js_shell_or_thin_page",
    "rate_limited",
    "ssl_or_tls_failure",
    "timeout",
    "other_request_failure",
}


def build_source_fetch_routes(attempts_path: str, out: str) -> dict:
    attempts = list(read_jsonl(attempts_path))
    routes: dict[str, dict] = {}
    mode_counts: Counter[str] = Counter()
    for attempt in attempts:
        domain = str(attempt.get("domain") or "").strip()
        if not domain:
            continue
        reason = str(attempt.get("failure_reason") or "")
        bucket = failure_bucket(reason) if attempt.get("status") == "failed" else None
        mode = "firecrawl" if bucket in FIRECRAWL_BUCKETS else "requests"
        route = {
            "mode": mode,
            "last_requests_status": attempt.get("status"),
            "last_requests_pages_read": attempt.get("pages_read", 0),
            "last_validated_at": attempt.get("created_at"),
        }
        if bucket:
            route["last_failure_bucket"] = bucket
            route["last_failure_reason"] = reason
        routes[domain] = route
        mode_counts[mode] += 1

    payload = {
        "version": 1,
        "generated_at": utc_now_iso(),
        "generated_from": attempts_path,
        "routes": dict(sorted(routes.items())),
    }
    ensure_parent(out)
    Path(out).write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return {"sources": len(routes), "mode_counts": dict(mode_counts), "out": out}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build persistent source fetch routes from requests-only source-patrol attempts.")
    parser.add_argument("--attempts", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    print(json.dumps(build_source_fetch_routes(args.attempts, args.out), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
