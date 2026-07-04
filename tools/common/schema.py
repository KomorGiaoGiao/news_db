from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from jsonschema import Draft202012Validator

from tools.common.jsonl import read_jsonl


@dataclass(frozen=True)
class ValidationResult:
    valid_count: int
    errors: list[str]


def load_schema(schema_path: str | Path) -> dict:
    with Path(schema_path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_jsonl_file(schema_path: str | Path, input_path: str | Path) -> ValidationResult:
    validator = Draft202012Validator(load_schema(schema_path))
    valid_count = 0
    errors: list[str] = []

    for line_number, record in enumerate(read_jsonl(input_path), start=1):
        line_errors = sorted(validator.iter_errors(record), key=lambda err: list(err.path))
        if line_errors:
            for error in line_errors:
                path = ".".join(str(part) for part in error.path) or "<root>"
                errors.append(f"line {line_number} {path}: {error.message}")
        else:
            valid_count += 1

    return ValidationResult(valid_count=valid_count, errors=errors)

