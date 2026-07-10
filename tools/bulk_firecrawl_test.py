#!/usr/bin/env python3
"""Bulk Firecrawl test: scrape multiple URLs, save results, print readable summary.

This is a test/evaluation script — not used in production scraping.
Uses tools.firecrawl for the actual API calls.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from tools.firecrawl import firecrawl_batch


def _print_result(index: int, url: str, row: dict) -> None:
    """Callback to print each result as it comes in."""
    status = "OK" if row["ok"] else f"FAIL({row.get('http_status')})"
    p = chr(0x1F512) if row.get("paywall_signals") else "  "
    b = chr(0x1F916) if row.get("bot_signals") else "  "
    md_k = row.get("markdown_len", 0)
    title = (row.get("title") or "(no title)")[:100]
    print(f"  {status} {p}{b} md={md_k} \"{title}\"")
    err = row.get("firecrawl_error")
    if err:
        print(f"  error: {err}")
    if row.get("paywall_signals"):
        print(f"  paywall words: {row['paywall_signals']}")
    if row.get("bot_signals"):
        print(f"  bot words: {row['bot_signals']}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Bulk Firecrawl test.")
    parser.add_argument("--api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--api-url", default=os.environ.get("FIRECRAWL_API_URL"))
    parser.add_argument("--out", default="data/run_logs/firecrawl_tests/bulk_test.jsonl")
    parser.add_argument("--proxy", default="auto")
    parser.add_argument("--country", default="US")
    parser.add_argument("--rate-limit", type=float, default=1.0, help="seconds between requests")
    parser.add_argument("--timeout-ms", type=int, default=30000, help="per-request timeout ms")
    parser.add_argument("--wait-ms", type=int, default=2000, help="wait before scrape ms")
    parser.add_argument("urls", nargs="*", help="URLs to scrape (or pass via stdin)")
    args = parser.parse_args()

    if not args.api_key:
        print("FIRECRAWL_API_KEY required", file=sys.stderr)
        return 1

    urls = args.urls
    if not urls and not sys.stdin.isatty():
        urls = [line.strip() for line in sys.stdin if line.strip()]

    if not urls:
        print("Usage: provide URLs as arguments or via stdin", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _progress(index: int, url: str, row: dict) -> None:
        print(f"[{index + 1}/{len(urls)}] {url}")
        _print_result(index, url, row)

    scrape_kwargs: dict = {}
    if args.api_url:
        scrape_kwargs["api_url"] = args.api_url

    results = firecrawl_batch(
        urls,
        api_key=args.api_key,
        proxy=args.proxy,
        timeout_ms=args.timeout_ms,
        wait_for_ms=args.wait_ms,
        country=args.country,
        rate_limit_seconds=args.rate_limit,
        on_result=_progress,
        **scrape_kwargs,
    )

    with open(out_path, "w") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"Saved {len(results)} results to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
