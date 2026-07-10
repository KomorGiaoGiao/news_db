from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Iterator

from tools.common.paths import ensure_parent


def read_jsonl(path: str | Path) -> Iterator[dict]:
    jsonl_path = Path(path)
    with jsonl_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{jsonl_path}: invalid JSON on line {line_number}: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"{jsonl_path}: line {line_number} is not a JSON object")
            yield value


def write_jsonl(path: str | Path, records: Iterable[dict]) -> int:
    jsonl_path = ensure_parent(path)
    count = 0
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
            handle.write("\n")
            count += 1
    return count


def append_jsonl(path: str | Path, records: Iterable[dict]) -> int:
    jsonl_path = ensure_parent(path)
    count = 0
    with jsonl_path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
            handle.write("\n")
            count += 1
        handle.flush()
    return count
