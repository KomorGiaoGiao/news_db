from __future__ import annotations

import argparse
import json

from tools.common.db import connect, initialize_database, record_pipeline_run
from tools.common.jsonl import read_jsonl
from tools.common.time import utc_now_iso


def write_research_items(run_id: str, db: str, input_path: str) -> dict:
    initialize_database(db)
    stats = {"items": 0, "skipped": 0}
    with connect(db) as conn:
        for item in read_jsonl(input_path):
            if not should_write_item(item):
                stats["skipped"] += 1
                continue
            upsert_research_item(conn, run_id, item)
            stats["items"] += 1
        record_pipeline_run(
            conn,
            run_id,
            "write_research_items",
            "success",
            {"db": db, "input": input_path},
            finished_at=utc_now_iso(),
            stats=stats,
        )
    return stats


def should_write_item(item: dict) -> bool:
    date_validation = item.get("date_validation") or {}
    if date_validation.get("eligible_for_daily_main"):
        return True
    status = str(date_validation.get("editorial_gate_status") or item.get("editorial_gate_status") or "")
    if status in {"background_curated", "observe_curated", "research_observation_curated"}:
        return True
    if status != "background":
        return False
    if date_validation.get("date_status") == "unclear":
        return False
    return int(item.get("score") or 0) >= 5


def upsert_research_item(conn, run_id: str, item: dict) -> None:
    now = utc_now_iso()
    event = item.get("event") or {}
    summary = item.get("summary") or {}
    date_validation = item.get("date_validation") or {}
    risk = item.get("risk") or {}
    conn.execute(
        """
        INSERT INTO research_items
          (item_id, run_id, headline_zh, category, score, evidence_level,
           event_type, event_action, event_date, published_date, target_date,
           date_basis, date_status, date_confidence, date_evidence,
           eligible_for_daily_main, date_mismatch_reason, location, amount,
           event_status, what_happened, why_it_matters, is_sensitive,
           wording_rule, entities_json, sources_json, risk_json, raw_json,
           created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(item_id) DO UPDATE SET
          run_id = excluded.run_id,
          headline_zh = excluded.headline_zh,
          category = excluded.category,
          score = excluded.score,
          evidence_level = excluded.evidence_level,
          event_type = excluded.event_type,
          event_action = excluded.event_action,
          event_date = excluded.event_date,
          published_date = excluded.published_date,
          target_date = excluded.target_date,
          date_basis = excluded.date_basis,
          date_status = excluded.date_status,
          date_confidence = excluded.date_confidence,
          date_evidence = excluded.date_evidence,
          eligible_for_daily_main = excluded.eligible_for_daily_main,
          date_mismatch_reason = excluded.date_mismatch_reason,
          location = excluded.location,
          amount = excluded.amount,
          event_status = excluded.event_status,
          what_happened = excluded.what_happened,
          why_it_matters = excluded.why_it_matters,
          is_sensitive = excluded.is_sensitive,
          wording_rule = excluded.wording_rule,
          entities_json = excluded.entities_json,
          sources_json = excluded.sources_json,
          risk_json = excluded.risk_json,
          raw_json = excluded.raw_json,
          updated_at = excluded.updated_at
        """,
        (
            item["item_id"],
            run_id,
            item["headline_zh"],
            item["category"],
            item.get("score"),
            item.get("evidence_level"),
            event.get("type"),
            event.get("action"),
            event.get("event_date"),
            event.get("published_date"),
            date_validation.get("target_date"),
            date_validation.get("date_basis"),
            date_validation.get("date_status"),
            date_validation.get("date_confidence"),
            date_validation.get("date_evidence"),
            1 if date_validation.get("eligible_for_daily_main") else 0,
            date_validation.get("date_mismatch_reason"),
            event.get("location"),
            event.get("amount"),
            event.get("status"),
            summary.get("what_happened"),
            summary.get("why_it_matters"),
            1 if risk.get("sensitive") else 0,
            risk.get("wording_rule"),
            json.dumps(item.get("entities", []), ensure_ascii=False, sort_keys=True),
            json.dumps(item.get("sources", []), ensure_ascii=False, sort_keys=True),
            json.dumps(risk, ensure_ascii=False, sort_keys=True),
            json.dumps(item, ensure_ascii=False, sort_keys=True),
            now,
            now,
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Write normalized research items into SQLite.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--input", required=True)
    args = parser.parse_args()
    stats = write_research_items(args.run_id, args.db, args.input)
    print(f"items={stats['items']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
