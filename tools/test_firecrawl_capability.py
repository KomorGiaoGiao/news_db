"""Test Firecrawl API capability on known paywall/protected public pages.

This is a test/evaluation script — not used in production scraping.
Uses tools.firecrawl for the actual API calls.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from tools.common.jsonl import write_jsonl
from tools.firecrawl import firecrawl_scrape


DEFAULT_TARGETS = [
    ("wsj", "https://www.wsj.com/finance"),
    ("ft", "https://www.ft.com/companies"),
    ("bloomberg", "https://www.bloomberg.com/markets"),
    ("barrons", "https://www.barrons.com/market-data"),
]


def parse_targets(values: list[str] | None) -> list[tuple[str, str]]:
    if not values:
        return DEFAULT_TARGETS
    targets = []
    for value in values:
        name, url = value.split("=", 1)
        targets.append((name, url))
    return targets


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Test Firecrawl API capability on known paywall/protected public pages."
    )
    parser.add_argument("--out", required=True)
    parser.add_argument("--target", action="append", help="name=url; defaults to a small known paywall/protected set")
    parser.add_argument("--api-url", default=os.environ.get("FIRECRAWL_API_URL"))
    parser.add_argument("--api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--proxy", choices=["basic", "enhanced", "auto"], default="auto")
    parser.add_argument("--timeout-ms", type=int, default=60000)
    parser.add_argument("--wait-for-ms", type=int, default=3000)
    parser.add_argument("--country", default="US")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if not args.api_key:
        raise SystemExit("FIRECRAWL_API_KEY is required, or pass --api-key.")

    scrape_kwargs: dict = {}
    if args.api_url:
        scrape_kwargs["api_url"] = args.api_url

    rows = []
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    for name, url in parse_targets(args.target):
        result = firecrawl_scrape(
            url,
            api_key=args.api_key,
            proxy=args.proxy,
            timeout_ms=args.timeout_ms,
            wait_for_ms=args.wait_for_ms,
            country=args.country,
            **scrape_kwargs,
        )
        row = {
            "name": name,
            "url": url,
            "proxy": args.proxy,
            "wait_for_ms": args.wait_for_ms,
            "country": args.country,
            "firecrawl": result,
        }
        rows.append(row)
        write_jsonl(str(out_path), rows)

        if args.json:
            print(json.dumps(row, ensure_ascii=False, sort_keys=True))
        else:
            print(
                f"{name} http={result.get('http_status')} "
                f"status={result.get('status_code')} title={result.get('title')!r} "
                f"paywall={bool(result.get('paywall_signals'))} bot={bool(result.get('bot_signals'))}"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
