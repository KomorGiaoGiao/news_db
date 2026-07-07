from __future__ import annotations

import argparse
import json

from tools.common.jsonl import read_jsonl


REQUIRED_QUERY_SETS = {
    "hard_news_core",
    "research_observation_core",
    "freeform_open_sprint",
    "batch0_family_capital_ecosystem_en",
    "private_wealth_macro_en",
    "estate_tax_planning_en",
    "regional_market_structure_en",
    "institutional_research_en",
    "private_banking_people_moves_en",
    "family_office_events_en",
}


def check_discovery_depth(
    candidate_map: str,
    out: str,
    min_candidates: int = 25,
    min_query_sets: int = 8,
    min_opened_urls: int = 8,
    min_second_hop: int = 4,
    min_unconfigured_sources: int = 3,
    min_non_literal_queries: int = 5,
    min_rejected_with_reason: int = 5,
    min_hard_news_candidates: int = 3,
    min_research_observation_candidates: int = 2,
) -> dict:
    rows = list(read_jsonl(candidate_map))
    candidates = [row for row in rows if row.get("status") == "candidate"]
    rejected = [row for row in rows if row.get("status") == "rejected"]
    query_sets = {str(row.get("query_set") or "") for row in rows if row.get("query_set")}
    opened_urls = [row for row in rows if row.get("opened_url")]
    second_hop = [row for row in rows if row.get("follow_up_queries") or row.get("second_hop_queries") or row.get("corroboration_status")]
    unconfigured = [row for row in rows if "unconfigured" in str(row.get("boundary") or "").lower()]
    non_literal_queries = {
        str(row.get("query") or "")
        for row in rows
        if row.get("query") and "family office" not in str(row.get("query") or "").lower()
    }
    freeform_candidates = [
        row for row in candidates if str(row.get("query_set") or "") == "freeform_open_sprint"
    ]
    hard_news_candidates = [
        row for row in candidates
        if str(row.get("query_set") or "") == "hard_news_core"
        or str(row.get("content_tier") or row.get("main_type") or "") == "hard_news"
    ]
    research_observation_candidates = [
        row for row in candidates
        if str(row.get("query_set") or "") == "research_observation_core"
        or str(row.get("content_tier") or row.get("main_type") or "") == "research_observation"
    ]
    rejected_with_reason = [row for row in rejected if row.get("rejection_reason")]
    missing_required_query_sets = sorted(REQUIRED_QUERY_SETS - query_sets)
    errors = []
    if len(candidates) < min_candidates:
        errors.append(f"candidate_map candidates below minimum ({len(candidates)} < {min_candidates})")
    if len(query_sets) < min_query_sets:
        errors.append(f"query_set coverage below minimum ({len(query_sets)} < {min_query_sets})")
    if missing_required_query_sets:
        errors.append(f"missing required query sets: {', '.join(missing_required_query_sets)}")
    if len(opened_urls) < min_opened_urls:
        errors.append(f"opened_url count below minimum ({len(opened_urls)} < {min_opened_urls})")
    if len(second_hop) < min_second_hop:
        errors.append(f"second_hop/corroboration count below minimum ({len(second_hop)} < {min_second_hop})")
    if len(unconfigured) < min_unconfigured_sources:
        errors.append(f"unconfigured source count below minimum ({len(unconfigured)} < {min_unconfigured_sources})")
    if len(non_literal_queries) < min_non_literal_queries:
        errors.append(f"non-family-office-literal query count below minimum ({len(non_literal_queries)} < {min_non_literal_queries})")
    if len(freeform_candidates) < 5:
        errors.append(f"freeform_open_sprint candidates below minimum ({len(freeform_candidates)} < 5)")
    if len(hard_news_candidates) < min_hard_news_candidates:
        errors.append(f"hard_news candidates below minimum ({len(hard_news_candidates)} < {min_hard_news_candidates})")
    if len(research_observation_candidates) < min_research_observation_candidates:
        errors.append(
            "research_observation candidates below minimum "
            f"({len(research_observation_candidates)} < {min_research_observation_candidates})"
        )
    if len(rejected_with_reason) < min_rejected_with_reason:
        errors.append(f"rejected-with-reason count below minimum ({len(rejected_with_reason)} < {min_rejected_with_reason})")
    payload = {
        "decision": "PASS" if not errors else "REVISE",
        "candidate_map": candidate_map,
        "rows": len(rows),
        "candidates": len(candidates),
        "rejected": len(rejected),
        "query_sets": len(query_sets),
        "query_sets_seen": sorted(query_sets),
        "missing_required_query_sets": missing_required_query_sets,
        "opened_urls": len(opened_urls),
        "second_hop_or_corroborated": len(second_hop),
        "unconfigured_sources": len(unconfigured),
        "non_literal_queries": len(non_literal_queries),
        "freeform_open_sprint_candidates": len(freeform_candidates),
        "hard_news_candidates": len(hard_news_candidates),
        "research_observation_candidates": len(research_observation_candidates),
        "rejected_with_reason": len(rejected_with_reason),
        "errors": errors,
    }
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Check whether open discovery was deep enough before source-patrol/quality gates.")
    parser.add_argument("--candidate-map", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-candidates", type=int, default=25)
    parser.add_argument("--min-query-sets", type=int, default=8)
    parser.add_argument("--min-opened-urls", type=int, default=8)
    parser.add_argument("--min-second-hop", type=int, default=4)
    parser.add_argument("--min-unconfigured-sources", type=int, default=3)
    parser.add_argument("--min-non-literal-queries", type=int, default=5)
    parser.add_argument("--min-rejected-with-reason", type=int, default=5)
    parser.add_argument("--min-hard-news-candidates", type=int, default=3)
    parser.add_argument("--min-research-observation-candidates", type=int, default=2)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = check_discovery_depth(
        args.candidate_map,
        args.out,
        args.min_candidates,
        args.min_query_sets,
        args.min_opened_urls,
        args.min_second_hop,
        args.min_unconfigured_sources,
        args.min_non_literal_queries,
        args.min_rejected_with_reason,
        args.min_hard_news_candidates,
        args.min_research_observation_candidates,
    )
    payload = {"status": "success", "out": args.out, **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
