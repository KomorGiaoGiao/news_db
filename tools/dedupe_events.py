from __future__ import annotations

import argparse
from datetime import datetime
from difflib import SequenceMatcher

from tools.common.db import connect, insert_audit_log
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import normalize_space
from tools.entity_resolution import alias_candidate, build_entity_review_record, normalize_entity_name, should_auto_merge_entities


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.fromisoformat(value[:10])
        except ValueError:
            return None


def _title_similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize_space(left).lower(), normalize_space(right).lower()).ratio()


def _entity_overlap(left: dict, right: dict) -> bool:
    left_countries = {normalize_entity_name(value) for value in (left.get("countries") or [])}
    right_countries = {normalize_entity_name(value) for value in (right.get("countries") or [])}
    if left_countries and right_countries and not (left_countries & right_countries):
        return False
    fields = ["family_name", "family_office_name"]
    for field in fields:
        if left.get(field) and right.get(field) and normalize_entity_name(left.get(field)) == normalize_entity_name(right.get(field)):
            return True
    for field in ["people", "companies", "countries"]:
        left_values = {normalize_entity_name(value) for value in (left.get(field) or [])}
        right_values = {normalize_entity_name(value) for value in (right.get(field) or [])}
        if left_values & right_values:
            return True
    return False


def _has_entity_country_conflict(left: dict, right: dict) -> bool:
    left_countries = {normalize_entity_name(value) for value in (left.get("countries") or [])}
    right_countries = {normalize_entity_name(value) for value in (right.get("countries") or [])}
    if not (left_countries and right_countries) or left_countries & right_countries:
        return False
    for field in ["family_name", "family_office_name"]:
        if left.get(field) and right.get(field) and normalize_entity_name(left.get(field)) == normalize_entity_name(right.get(field)):
            return True
    return False


def _entities_from_event(event: dict) -> list[dict]:
    entities: list[dict] = []
    if event.get("family_office_name"):
        entities.append(
            {
                "name": event["family_office_name"],
                "entity_type": "family_office",
                "countries": event.get("countries") or [],
                "confidence": event.get("confidence", 0.5),
                "source_event_ids": [event.get("event_id")],
            }
        )
    for company in event.get("companies") or []:
        entities.append(
            {
                "name": company,
                "entity_type": "company",
                "countries": event.get("countries") or [],
                "confidence": event.get("confidence", 0.5),
                "source_event_ids": [event.get("event_id")],
            }
        )
    return entities


def _entity_resolution_outputs(events: list[dict]) -> tuple[list[dict], list[dict]]:
    raw_entities: list[dict] = []
    for event in events:
        raw_entities.extend(_entities_from_event(event))
    candidates: list[dict] = []
    reviews: list[dict] = []
    for index, left in enumerate(raw_entities):
        for right in raw_entities[index + 1 :]:
            if left.get("entity_type") != right.get("entity_type"):
                continue
            left_norm = normalize_entity_name(left.get("name", ""))
            right_norm = normalize_entity_name(right.get("name", ""))
            if left_norm == right_norm:
                if should_auto_merge_entities(left, right):
                    record = alias_candidate(left, right)
                    record["review_status"] = "auto_merge_candidate"
                    record["relationship"] = "same_normalized_entity"
                    candidates.append(record)
                else:
                    candidates.append(alias_candidate(left, right))
                    reviews.append(build_entity_review_record(left, right))
            else:
                candidate = alias_candidate(left, right)
                if candidate["confidence"] >= 0.7:
                    candidates.append(candidate)
    return candidates, reviews


def _within_window(left: dict, right: dict, merge_window_days: int) -> bool:
    left_date = _parse_date(left.get("event_date"))
    right_date = _parse_date(right.get("event_date"))
    if not left_date or not right_date:
        return True
    return abs((left_date - right_date).days) <= merge_window_days


def _duplicate_reasons(existing: dict, event: dict, merge_window_days: int) -> list[str]:
    reasons: list[str] = []
    if set(existing.get("source_urls", [])) & set(event.get("source_urls", [])):
        reasons.append("source_url_overlap")
    if existing.get("text_hash") and existing.get("text_hash") == event.get("text_hash") and _within_window(existing, event, merge_window_days):
        reasons.append("text_hash_match")
    if existing.get("event_type") != event.get("event_type"):
        return reasons
    if not _within_window(existing, event, merge_window_days):
        return reasons
    title_similarity = _title_similarity(existing.get("title", ""), event.get("title", ""))
    summary_similarity = _title_similarity(existing.get("summary", ""), event.get("summary", ""))
    if title_similarity >= 0.78:
        reasons.append("title_similarity")
    if summary_similarity >= 0.82:
        reasons.append("summary_similarity")
    if _entity_overlap(existing, event):
        reasons.append("entity_overlap")
    return reasons


def _is_duplicate(existing: dict, event: dict, merge_window_days: int) -> bool:
    if _has_entity_country_conflict(existing, event):
        return False
    reasons = _duplicate_reasons(existing, event, merge_window_days)
    if "source_url_overlap" in reasons or "text_hash_match" in reasons:
        return True
    if existing.get("event_type") != event.get("event_type"):
        return False
    if {"title_similarity", "summary_similarity"} <= set(reasons):
        return True
    if "entity_overlap" in reasons and ("title_similarity" in reasons or "summary_similarity" in reasons):
        return True
    return False


def dedupe(
    input_path: str,
    out: str,
    merge_window_days: int = 14,
    db_path: str | None = None,
    run_id: str | None = None,
    entity_candidates_out: str | None = None,
    entity_review_out: str | None = None,
) -> tuple[int, int]:
    records: list[dict] = []
    merge_audits: list[tuple[dict, dict, list[str]]] = []
    duplicates = 0
    for event in read_jsonl(input_path):
        match = next((existing for existing in records if _is_duplicate(existing, event, merge_window_days)), None)
        if not match:
            records.append(event)
            continue
        duplicates += 1
        before = dict(match)
        reasons = _duplicate_reasons(match, event, merge_window_days)
        existing_urls = set(match.get("source_urls", []))
        existing_urls.update(event.get("source_urls", []))
        match["source_urls"] = sorted(existing_urls)
        match["confidence"] = max(match.get("confidence", 0), event.get("confidence", 0))
        merged_count = 1 + duplicates
        match["extraction_notes"] = f"{match.get('extraction_notes', '')} Merged {merged_count} source events. reasons={','.join(reasons)}"
        merge_audits.append((before, dict(match), reasons))
    write_jsonl(out, records)
    entity_candidates, entity_reviews = _entity_resolution_outputs(records)
    if entity_candidates_out:
        write_jsonl(entity_candidates_out, entity_candidates)
    if entity_review_out:
        write_jsonl(entity_review_out, entity_reviews)
    if db_path and merge_audits:
        with connect(db_path) as conn:
            for before, after, reasons in merge_audits:
                insert_audit_log(
                    conn,
                    run_id=run_id,
                    action="dedupe-events",
                    object_type="event",
                    object_id=after.get("event_id"),
                    before=before,
                    after=after,
                    reason=",".join(reasons),
                )
    return len(records), duplicates


def main() -> int:
    parser = argparse.ArgumentParser(description="Deduplicate extracted events.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--merge-window-days", type=int, default=14)
    parser.add_argument("--db")
    parser.add_argument("--entity-candidates-out")
    parser.add_argument("--entity-review-out")
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    ensure_parent(args.out)
    if args.dry_run:
        write_jsonl(args.out, [])
        print("count=0 duplicates=0 dry_run=true")
        return 0
    count, duplicates = dedupe(
        args.input,
        args.out,
        args.merge_window_days,
        args.db,
        args.run_id,
        args.entity_candidates_out,
        args.entity_review_out,
    )
    print(f"count={count} duplicates={duplicates}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
