from __future__ import annotations

import argparse
from pathlib import Path

from tools.common.db import initialize_database


def init_db(db_path: str | Path) -> None:
    initialize_database(db_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize Family Office Intel SQLite DB.")
    parser.add_argument("--db", required=True, help="SQLite database path.")
    args = parser.parse_args()
    init_db(args.db)
    print(f"initialized {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

