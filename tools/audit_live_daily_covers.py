"""Audit current Feishu daily-gallery attachments by content SHA-256."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.brief_publish import _lark
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.repair_duplicate_covers import _daily_records


def audit_date(daily_date: str, *, workspace: str | Path = ".") -> dict:
    root = Path(workspace).resolve()
    connection, records = _daily_records(root, daily_date)
    receipt_path = root / "tmp" / "live_cover_audit" / f"{daily_date}.jsonl"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    prior = {
        row["record_id"]: row
        for row in (read_jsonl(receipt_path) if receipt_path.is_file() else [])
    }
    receipts = []
    for record in records:
        covers = [row for row in record.get("cover") or [] if isinstance(row, dict)]
        token = str(covers[0].get("file_token") or "") if len(covers) == 1 else ""
        cached = prior.get(record["record_id"])
        if cached and cached.get("file_token") == token:
            receipts.append(cached)
            continue
        row = {
            "record_id": record["record_id"], "title": record["title"],
            "attachment_count": len(covers), "file_token": token,
        }
        if token:
            output = receipt_path.parent / f"{daily_date}-{record['record_id']}.bin"
            response = _lark([
                "base", "+record-download-attachment", "--as", "user",
                "--base-token", connection["base_token"], "--table-id", connection["table_id"],
                "--record-id", record["record_id"], "--file-token", token,
                "--output", str(output.relative_to(Path.cwd())), "--overwrite", "--format", "json",
            ])
            if not output.is_file():
                raise RuntimeError(
                    f"attachment download returned without output for {record['record_id']}: {response}"
                )
            row["sha256"] = hashlib.sha256(output.read_bytes()).hexdigest()
            output.unlink()
        receipts.append(row)
        write_jsonl(receipt_path, receipts)
    groups: dict[str, list[dict]] = {}
    for row in receipts:
        if row.get("sha256"):
            groups.setdefault(row["sha256"], []).append({"record_id": row["record_id"], "title": row["title"]})
    return {
        "date": daily_date, "records": len(records),
        "attachment_issues": [row for row in receipts if row["attachment_count"] != 1],
        "duplicate_hashes": {digest: rows for digest, rows in groups.items() if len(rows) > 1},
        "receipt": str(receipt_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--workspace", default=".")
    args = parser.parse_args()
    print(json.dumps(audit_date(args.date, workspace=args.workspace), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
