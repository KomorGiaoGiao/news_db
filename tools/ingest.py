from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path

from tools.common.db import connect, initialize_database, insert_audit_log
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.time import utc_now_iso


INTERNAL_SOURCE_TYPES = {"internal", "manual", "csv", "jsonl"}
SUPPORTED_SOURCE_TYPES = INTERNAL_SOURCE_TYPES


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _read_input(path: str | Path) -> list[dict]:
    input_path = Path(path)
    if input_path.suffix.lower() == ".csv":
        return _read_csv(input_path)
    return list(read_jsonl(input_path))


def _normalize_record(record: dict, run_id: str) -> dict:
    source_type = (record.get("source_type") or "manual").lower()
    if source_type not in SUPPORTED_SOURCE_TYPES:
        source_type = "manual"
    summary = record.get("summary") or record.get("abstract") or ""
    citation_id = record.get("citation_id") or record.get("id") or ""
    record_id = hashlib.sha1(f"{source_type}:{citation_id}:{summary}".encode("utf-8")).hexdigest()[:16]
    return {
        "record_id": record_id,
        "run_id": run_id,
        "source_type": source_type,
        "adapter": "manual_ingest",
        "url": record.get("url") or f"manual://{record.get('citation_id') or utc_now_iso()}",
        "title": record.get("title") or "",
        "summary": summary,
        "citation_id": citation_id,
        "copyright_safe": True,
        "copyright_note": "Licensed/internal ingest stores summary and citation only; full text is not exported.",
        "created_at": utc_now_iso(),
    }


def _safe_export(record: dict) -> dict:
    return {"citation_id": record["citation_id"], "summary": record["summary"]}


def ingest_records(input_path: str, db: str, run_id: str, out: str | None = None) -> tuple[int, list[dict]]:
    initialize_database(db)
    records = [_normalize_record(record, run_id) for record in _read_input(input_path)]
    with connect(db) as conn:
        for record in records:
            conn.execute(
                """
                INSERT INTO manual_sources
                  (record_id, run_id, source_type, adapter, citation_id, title, summary,
                   copyright_safe, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(record_id) DO UPDATE SET
                  summary = excluded.summary,
                  copyright_safe = excluded.copyright_safe
                """,
                (
                    record["record_id"],
                    record["run_id"],
                    record["source_type"],
                    record["adapter"],
                    record["citation_id"],
                    record.get("title"),
                    record["summary"],
                    1 if record.get("copyright_safe") else 0,
                    record["created_at"],
                ),
            )
            insert_audit_log(
                conn,
                run_id=run_id,
                action="ingest-source",
                object_type="source_record",
                object_id=record["citation_id"] or record["url"],
                before=None,
                after=record,
                reason=f"ingested {record['source_type']} summary/citation record",
            )
    if out:
        write_jsonl(out, [_safe_export(record) for record in records])
    return len(records), records


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest authorized manual source summary records.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--out")
    args = parser.parse_args()
    run_id = args.run_id or f"{Path(args.input).stem}-ingest"
    count, _ = ingest_records(args.input, args.db, run_id, args.out)
    print(f"records={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
