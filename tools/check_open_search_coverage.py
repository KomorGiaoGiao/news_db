from __future__ import annotations

import argparse
import json

from tools.common.jsonl import read_jsonl
from tools.common.text import domain_from_url


def check_open_search_coverage(
    input_path: str,
    out: str,
    min_records: int = 25,
    min_adopted: int = 15,
    min_query_sets: int = 8,
    min_unconfigured_domains: int = 3,
    min_opened_urls: int = 8,
    min_rejected_with_reason: int = 5,
    min_hard_news: int = 3,
    min_research_observation: int = 2,
) -> dict:
    rows = list(read_jsonl(input_path))
    adopted = [row for row in rows if _is_adopted(row)]
    rejected = [row for row in rows if str(row.get("decision") or "").lower() == "reject"]
    query_sets = {str(row.get("query_set") or "") for row in rows if row.get("query_set")}
    opened = [row for row in rows if row.get("opened_url") or row.get("checked_url")]
    rejected_with_reason = [row for row in rejected if row.get("rejection_reason") or row.get("notes")]
    unconfigured_domains = {
        _domain(row)
        for row in rows
        if _domain(row) and "unconfigured" in str(row.get("boundary") or "").lower()
    }
    hard_news = [
        row for row in rows
        if row.get("query_set") == "hard_news_core" or row.get("content_tier") == "hard_news"
    ]
    research_observation = [
        row for row in rows
        if row.get("query_set") == "research_observation_core" or row.get("content_tier") == "research_observation"
    ]
    errors = []
    checks = {
        "records": (len(rows), min_records),
        "adopted": (len(adopted), min_adopted),
        "query_sets": (len(query_sets), min_query_sets),
        "unconfigured_domains": (len(unconfigured_domains), min_unconfigured_domains),
        "opened_urls": (len(opened), min_opened_urls),
        "rejected_with_reason": (len(rejected_with_reason), min_rejected_with_reason),
        "hard_news": (len(hard_news), min_hard_news),
        "research_observation": (len(research_observation), min_research_observation),
    }
    for key, (value, minimum) in checks.items():
        if value < minimum:
            errors.append(f"{key} below minimum ({value} < {minimum})")
    payload = {
        "decision": "PASS" if not errors else "REVISE",
        "input": input_path,
        "records": len(rows),
        "adopted": len(adopted),
        "rejected": len(rejected),
        "query_sets": len(query_sets),
        "query_sets_seen": sorted(query_sets),
        "unconfigured_domains": len(unconfigured_domains),
        "opened_urls": len(opened),
        "rejected_with_reason": len(rejected_with_reason),
        "hard_news": len(hard_news),
        "research_observation": len(research_observation),
        "errors": errors,
    }
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return payload


def _domain(row: dict) -> str:
    return str(row.get("domain") or domain_from_url(str(row.get("url") or "")) or "")


def _is_adopted(row: dict) -> bool:
    decision = str(row.get("decision") or "").lower()
    if decision:
        return decision == "adopt"
    return bool(row.get("url"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Check open-search breadth before candidate-map/depth gates.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-records", type=int, default=25)
    parser.add_argument("--min-adopted", type=int, default=15)
    parser.add_argument("--min-query-sets", type=int, default=8)
    parser.add_argument("--min-unconfigured-domains", type=int, default=3)
    parser.add_argument("--min-opened-urls", type=int, default=8)
    parser.add_argument("--min-rejected-with-reason", type=int, default=5)
    parser.add_argument("--min-hard-news", type=int, default=3)
    parser.add_argument("--min-research-observation", type=int, default=2)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = check_open_search_coverage(
        args.input,
        args.out,
        args.min_records,
        args.min_adopted,
        args.min_query_sets,
        args.min_unconfigured_domains,
        args.min_opened_urls,
        args.min_rejected_with_reason,
        args.min_hard_news,
        args.min_research_observation,
    )
    payload = {"status": "success", "out": args.out, **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
