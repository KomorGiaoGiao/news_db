#!/usr/bin/env python3
"""Run only the discovery stage for one date and exit."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.brief_pipeline import Paths, _run_discovery  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--search-workers", type=int, default=7)
    parser.add_argument("--search-rounds", type=int, default=1)
    parser.add_argument("--workspace", default=str(ROOT))
    parser.add_argument("--fresh", action="store_true", help="Wipe run dir before discovery")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    paths = Paths(workspace, args.date)
    if args.fresh:
        shutil.rmtree(paths.run, ignore_errors=True)
    paths.run.mkdir(parents=True, exist_ok=True)

    print(
        f"[discovery-only] date={args.date} model={args.model} "
        f"workers={args.search_workers} rounds={args.search_rounds} run_dir={paths.run}",
        flush=True,
    )
    _run_discovery(paths, args.model, args.search_workers, args.search_rounds)

    summary = paths.run / "discovery_summary.json"
    urls = paths.run / "discovery_urls.jsonl"
    count = 0
    if urls.exists():
        count = sum(1 for line in urls.read_text(encoding="utf-8").splitlines() if line.strip())
    print(f"[discovery-only] done unique_urls={count} summary={summary}", flush=True)
    if summary.exists():
        print(summary.read_text(encoding="utf-8"), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
