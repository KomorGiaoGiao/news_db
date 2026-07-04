from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def ensure_parent(path: str | Path) -> Path:
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved

