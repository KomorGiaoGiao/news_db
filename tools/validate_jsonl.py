from __future__ import annotations

import argparse

from tools.common.schema import validate_jsonl_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate JSONL records against a JSON schema.")
    parser.add_argument("--schema", required=True)
    parser.add_argument("--input", required=True)
    args = parser.parse_args()

    result = validate_jsonl_file(args.schema, args.input)
    for error in result.errors:
        print(error)
    print(f"valid_count={result.valid_count} error_count={len(result.errors)}")
    return 0 if not result.errors else 2


if __name__ == "__main__":
    raise SystemExit(main())

