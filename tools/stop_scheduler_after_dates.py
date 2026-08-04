"""Gracefully stop the batch scheduler after selected dates complete."""
from __future__ import annotations

import argparse
import os
import signal
import sqlite3
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--date", action="append", required=True)
    parser.add_argument("--scheduler-pid", type=int, required=True)
    parser.add_argument("--poll-seconds", type=float, default=5)
    args = parser.parse_args()
    db = Path(args.workspace).resolve() / "data" / "daily_brief_scheduler" / "queue.sqlite3"
    dates = set(args.date)
    while True:
        with sqlite3.connect(db) as conn:
            rows = dict(conn.execute(
                "SELECT date, status FROM daily_jobs WHERE date IN (%s)" % ",".join("?" for _ in dates),
                tuple(sorted(dates)),
            ).fetchall())
        if dates <= set(rows) and all(rows[date] == "completed" for date in dates):
            try:
                os.kill(args.scheduler_pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            print({"stopped_after": sorted(dates), "scheduler_pid": args.scheduler_pid}, flush=True)
            return 0
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
