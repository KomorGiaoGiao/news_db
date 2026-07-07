from __future__ import annotations

import argparse
import hashlib
import json

import yaml

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.text import domain_from_url, normalize_space
from tools.research_candidates import candidate_from_search_result


def build_candidate_map(input_path: str, date_value: str, out: str, min_score: int = 1) -> dict:
    with open("configs/source_weights.yaml", "r", encoding="utf-8") as handle:
        weights = yaml.safe_load(handle)
    rows = []
    seen_urls = set()
    for record in read_jsonl(input_path):
        url = record.get("url") or ""
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        candidate = candidate_from_search_result(record, date_value, weights)
        if candidate and int(candidate.get("score") or 0) >= min_score:
            rows.append(_candidate_row(record, candidate, "candidate", ""))
        else:
            rows.append(_rejected_row(record, "failed relevance or score gate"))
    count = write_jsonl(out, rows)
    return {
        "out": out,
        "rows": count,
        "candidates": sum(1 for row in rows if row["status"] == "candidate"),
        "rejected": sum(1 for row in rows if row["status"] == "rejected"),
    }


def _candidate_row(record: dict, candidate: dict, status: str, rejection_reason: str) -> dict:
    url = record.get("url") or ""
    return {
        "candidate_id": _candidate_id(url or candidate.get("title_zh") or ""),
        "status": status,
        "rejection_reason": rejection_reason,
        "title": record.get("title") or candidate.get("title_zh") or "",
        "title_zh": candidate.get("title_zh") or "",
        "url": url,
        "domain": record.get("domain") or domain_from_url(url),
        "source": record.get("source") or "",
        "source_name": record.get("source_name") or candidate.get("source_name") or "",
        "query": record.get("query") or "",
        "query_set": record.get("query_set") or record.get("batch") or "",
        "boundary": record.get("boundary") or "",
        "category": candidate.get("category") or "",
        "content_tier": candidate.get("content_tier") or candidate.get("main_type") or "",
        "main_type": candidate.get("main_type") or candidate.get("content_tier") or "",
        "score": candidate.get("score") or 0,
        "date_status": candidate.get("date_status") or "",
        "date_evidence": candidate.get("date_evidence") or "",
        "why_relevant": candidate.get("why_it_matters") or "",
        "opened_url": bool(record.get("opened_url") or record.get("opened") or record.get("checked_url")),
        "follow_up_queries": candidate.get("follow_up_queries") or record.get("follow_up_queries") or [],
        "second_hop_queries": candidate.get("second_hop_queries") or record.get("second_hop_queries") or [],
        "corroboration_status": candidate.get("corroboration_status") or record.get("corroboration_status") or "",
    }


def _rejected_row(record: dict, reason: str) -> dict:
    url = record.get("url") or ""
    return {
        "candidate_id": _candidate_id(url or record.get("title") or ""),
        "status": "rejected",
        "rejection_reason": reason,
        "title": normalize_space(record.get("title") or ""),
        "title_zh": "",
        "url": url,
        "domain": record.get("domain") or domain_from_url(url),
        "source": record.get("source") or "",
        "source_name": record.get("source_name") or "",
        "query": record.get("query") or "",
        "query_set": record.get("query_set") or record.get("batch") or "",
        "boundary": record.get("boundary") or "",
        "category": "",
        "content_tier": "",
        "main_type": "",
        "score": 0,
        "date_status": "",
        "date_evidence": "",
        "why_relevant": "",
        "opened_url": bool(record.get("opened_url") or record.get("opened") or record.get("checked_url")),
        "follow_up_queries": record.get("follow_up_queries") or [],
        "second_hop_queries": record.get("second_hop_queries") or [],
        "corroboration_status": record.get("corroboration_status") or "",
    }


def _candidate_id(value: str) -> str:
    return "cm_" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an auditable candidate map from raw/open search results.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-score", type=int, default=1)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = build_candidate_map(args.input, args.date, args.out, args.min_score)
    payload = {"status": "success", **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
