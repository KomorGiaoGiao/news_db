from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml


DEFAULT_WATCHLIST = "configs/social_watchlist.yaml"


def load_watchlist(path: str = DEFAULT_WATCHLIST) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def flatten_accounts(path: str = DEFAULT_WATCHLIST, watchlist_name: str | None = None) -> list[dict]:
    config = load_watchlist(path)
    rows: list[dict] = []
    for name, watchlist in (config.get("watchlists") or {}).items():
        if watchlist_name and name != watchlist_name:
            continue
        for account in watchlist.get("accounts") or []:
            rows.append(
                {
                    "watchlist": name,
                    "platform": watchlist.get("platform", "x"),
                    "handle": account.get("handle", ""),
                    "name": account.get("name", ""),
                    "category": account.get("category", ""),
                    "priority": account.get("priority", ""),
                    "evidence_policy": watchlist.get("evidence_policy", "social_signal_only"),
                }
            )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="List configured social/X watchlist accounts.")
    parser.add_argument("--config", default=DEFAULT_WATCHLIST)
    parser.add_argument("--watchlist")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = flatten_accounts(args.config, args.watchlist)
    if args.json:
        print(json.dumps({"status": "success", "accounts": len(rows), "rows": rows}, ensure_ascii=False, sort_keys=True))
        return 0
    for row in rows:
        print(f"{row['watchlist']}\t@{row['handle']}\t{row['category']}\t{row['priority']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
