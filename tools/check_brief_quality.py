from __future__ import annotations

import argparse
import json

import yaml

from tools.common.jsonl import read_jsonl
from tools.common.text import domain_from_url
from tools.score_source import weight_for_url


DEFAULT_SOURCE_CONFIG = "configs/source_weights.yaml"
REQUIRED_DISCOVERY_QUERY_SETS = [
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
]


BOOSTER_BATCHES = {
    "risk_litigation_booster": ["risk_litigation_booster", "family office lawsuit", "regulatory investigation"],
    "people_moves_booster": ["people_moves_booster", "private banker", "appointment"],
    "succession_governance_booster": ["succession_governance_booster", "family business succession", "founder steps down"],
    "unconfigured_open_web_booster": ["unconfigured_open_web_booster", "-site:familywealthreport.com", "open web"],
    "social_linkedin_booster": ["social_linkedin_booster", "site:x.com", "site:linkedin.com"],
    "macro_market_structure_booster": ["macro_market_structure_booster", "24-hour currency trading", "MSCI developed market"],
    "estate_tax_planning_booster": ["estate_tax_planning_booster", "Trump Accounts", "children account"],
    "institutional_research_booster": ["institutional_research_booster", "global family office", "site:hkma.gov.hk"],
}

VERTICAL_SOURCE_TYPES = {
    "family_office_vertical_media",
    "private_wealth_vertical_media",
    "wealth_management_vertical_media",
    "family_business_vertical_media",
    "family_office_community_media",
    "family_office_network",
    "family_office_newsletter",
    "family_office_investment_media",
    "family_office_data_provider",
}

WIDE_RECALL_BATCHES = {
    "private_wealth_macro_en": ["private_wealth_macro_en", "private wealth macro", "currency trading"],
    "estate_tax_planning_en": ["estate_tax_planning_en", "estate_tax_planning", "Trump Accounts"],
    "regional_market_structure_en": ["regional_market_structure_en", "regional market structure", "MSCI developed market"],
    "institutional_research_en": ["institutional_research_en", "institutional research", "global family office"],
    "private_banking_people_moves_en": ["private_banking_people_moves_en", "private banking people moves"],
    "family_office_events_en": ["family_office_events_en", "family office events"],
}

LOW_OUTPUT_CLOSURE_MARKERS = [
    "recall_expansion_completed=true",
    "strict_main_items",
    "background_items",
    "rejected_items",
    "why_no_more_strict_items",
]


def check_brief_quality(
    gated_candidates: str,
    run_log: str,
    out: str,
    min_main_items: int = 4,
    min_readable_items: int = 12,
    min_candidate_items: int = 25,
    source_patrol_attempts: str | None = None,
    min_source_patrol_attempts: int = 1,
    source_config: str | None = DEFAULT_SOURCE_CONFIG,
    source_patrol_seen: str | None = None,
    discovery_attempts: str | None = None,
    allow_low_output: bool = False,
    min_discovery_attempts_per_required_set: int = 1,
) -> dict:
    rows = list(read_jsonl(gated_candidates))
    main_rows = [row for row in rows if row.get("eligible_for_daily_main")]
    readable_rows = [row for row in rows if _is_readable_item(row)]
    log_text = _read_text(run_log)
    missing_boosters = []
    low_output = (
        len(main_rows) < min_main_items
        or len(readable_rows) < min_readable_items
        or (min_candidate_items > 0 and len(rows) < min_candidate_items)
    )
    if low_output:
        missing_boosters = [
            name
            for name, markers in BOOSTER_BATCHES.items()
            if not any(marker.lower() in log_text.lower() for marker in markers)
        ]
    missing_wide_recall_batches = [
        name
        for name, markers in WIDE_RECALL_BATCHES.items()
        if not any(marker.lower() in log_text.lower() for marker in markers)
    ]
    missing_low_output_closure_markers = [
        marker for marker in LOW_OUTPUT_CLOSURE_MARKERS if marker.lower() not in log_text.lower()
    ] if low_output else []
    low_output_errors = []
    if low_output and not allow_low_output:
        low_output_errors.append(
            "low_output below thresholds; rerun discovery/booster search or pass --allow-low-output only with explicit human acceptance"
        )
    second_hop_missing = [_candidate_title(row) for row in main_rows if not _has_second_hop(row)]
    source_patrol_stats = _source_patrol_stats(source_patrol_attempts) if source_patrol_attempts else None
    source_patrol_seen_stats = _source_patrol_seen_stats(source_patrol_seen) if source_patrol_seen else None
    discovery_stats = _discovery_attempt_stats(discovery_attempts) if discovery_attempts else None
    source_patrol_errors = []
    if not source_patrol_attempts:
        source_patrol_errors.append("source_patrol_attempts missing")
    elif source_patrol_stats:
        expected_patrol_sources = _source_config_count(source_config)
        if source_patrol_stats["total"] < min_source_patrol_attempts:
            source_patrol_errors.append(
                f"source_patrol_attempts below minimum ({source_patrol_stats['total']} < {min_source_patrol_attempts})"
            )
        if expected_patrol_sources and source_patrol_stats["total"] != expected_patrol_sources:
            source_patrol_errors.append(
                f"source_patrol_attempts do not match configured sources ({source_patrol_stats['total']} != {expected_patrol_sources})"
            )
        if source_patrol_stats["not_attempted"]:
            source_patrol_errors.append(f"source_patrol has not_attempted={source_patrol_stats['not_attempted']}")
        if source_patrol_stats["missing_required_fields"]:
            source_patrol_errors.append(
                f"source_patrol missing required fields in {source_patrol_stats['missing_required_fields']} rows"
            )
        if source_patrol_stats["duplicate_domains"]:
            source_patrol_errors.append(
                f"source_patrol duplicate domains: {', '.join(source_patrol_stats['duplicate_domains'][:5])}"
            )
        if not source_patrol_seen:
            source_patrol_errors.append("source_patrol_seen missing")
        elif source_patrol_seen_stats and source_patrol_seen_stats["total"] == 0 and source_patrol_stats["items_seen"] > 0:
            source_patrol_errors.append("source_patrol_seen is empty despite attempts items_seen > 0")
    source_diversity_stats = _source_diversity_stats(readable_rows, source_config)
    source_diversity_errors = _source_diversity_errors(source_diversity_stats, allow_low_output)
    discovery_errors = []
    if not discovery_attempts:
        discovery_errors.append("discovery_attempts missing")
    elif discovery_stats:
        missing_required = [
            query_set for query_set in REQUIRED_DISCOVERY_QUERY_SETS if query_set not in discovery_stats["query_sets_seen"]
        ]
        if missing_required:
            discovery_errors.append(f"discovery missing required query sets: {', '.join(missing_required)}")
        insufficient_required = {
            query_set: discovery_stats["attempted_by_query_set"].get(query_set, 0)
            for query_set in REQUIRED_DISCOVERY_QUERY_SETS
            if discovery_stats["attempted_by_query_set"].get(query_set, 0) < min_discovery_attempts_per_required_set
        }
        if insufficient_required:
            formatted = ", ".join(
                f"{query_set}={count}" for query_set, count in sorted(insufficient_required.items())
            )
            discovery_errors.append(
                f"discovery required coverage below minimum {min_discovery_attempts_per_required_set}: {formatted}"
            )
    decision = (
        "PASS"
        if not missing_boosters
        and not missing_wide_recall_batches
        and not missing_low_output_closure_markers
        and not low_output_errors
        and not second_hop_missing
        and not source_patrol_errors
        and not source_diversity_errors
        and not discovery_errors
        else "REVISE"
    )
    payload = {
        "decision": decision,
        "candidate_items": len(rows),
        "main_items": len(main_rows),
        "readable_items": len(readable_rows),
        "low_output": low_output,
        "min_main_items": min_main_items,
        "min_readable_items": min_readable_items,
        "min_candidate_items": min_candidate_items,
        "missing_booster_batches": missing_boosters,
        "missing_wide_recall_batches": missing_wide_recall_batches,
        "missing_low_output_closure_markers": missing_low_output_closure_markers,
        "low_output_errors": low_output_errors,
        "allow_low_output": allow_low_output,
        "second_hop_missing": second_hop_missing,
        "source_patrol": source_patrol_stats,
        "source_patrol_seen": source_patrol_seen_stats,
        "source_patrol_errors": source_patrol_errors,
        "source_diversity": source_diversity_stats,
        "source_diversity_errors": source_diversity_errors,
        "discovery": discovery_stats,
        "discovery_errors": discovery_errors,
        "min_discovery_attempts_per_required_set": min_discovery_attempts_per_required_set,
        "required_booster_batches": list(BOOSTER_BATCHES),
        "required_wide_recall_batches": list(WIDE_RECALL_BATCHES),
    }
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return payload


def _read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def _has_second_hop(row: dict) -> bool:
    follow_up = row.get("follow_up_queries") or row.get("second_hop_queries") or []
    if isinstance(follow_up, str):
        follow_up = [follow_up]
    corroboration_status = str(row.get("corroboration_status") or "").lower()
    urls = row.get("corroboration_urls") or []
    if isinstance(urls, str):
        urls = [urls]
    evidence_url = row.get("secondary_source_url") or row.get("official_source_url")
    return bool(follow_up) and (corroboration_status in {"promoted", "rejected"} or bool(urls) or bool(evidence_url))


def _is_readable_item(row: dict) -> bool:
    if not _has_publishable_text(row):
        return False
    if row.get("date_status") == "unclear":
        return False
    if row.get("eligible_for_daily_main"):
        return True
    status = str(row.get("editorial_gate_status") or row.get("main_type") or "").lower()
    if status in {"background_curated", "observe_curated", "research_observation_curated"}:
        return True
    return status == "background" and int(row.get("score") or 0) >= 5


def _has_publishable_text(row: dict) -> bool:
    what = str(row.get("what_happened_zh") or row.get("what_happened") or row.get("summary_zh") or row.get("summary") or "")
    why = str(row.get("why_it_matters_zh") or row.get("why_it_matters") or "")
    if not what or "请补写中文表述" in what or "英文摘要未进入正式正文" in what:
        return False
    if why and ("请补写中文表述" in why or "英文摘要未进入正式正文" in why):
        return False
    if _looks_like_english_body(what):
        return False
    if why and _looks_like_english_body(why):
        return False
    return True


def _looks_like_english_body(text: str) -> bool:
    import re

    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = re.findall(r"[A-Za-z]{3,}", text)
    if cjk_count >= 6:
        return False
    return len(latin_words) >= 6


def _candidate_title(row: dict) -> str:
    return str(row.get("title_zh") or row.get("title") or row.get("source_url") or "untitled")


def _source_patrol_stats(path: str) -> dict:
    rows = list(read_jsonl(path))
    required_fields = {
        "domain",
        "attempted",
        "status",
        "entrypoints",
        "items_seen",
        "pages_read",
        "followed_links",
        "adopted_count",
        "excluded_count",
        "failure_reason",
    }
    domains = [str(row.get("domain") or "") for row in rows if row.get("domain")]
    duplicate_domains = sorted({domain for domain in domains if domains.count(domain) > 1})
    return {
        "path": path,
        "total": len(rows),
        "attempted": sum(1 for row in rows if row.get("attempted")),
        "not_attempted": sum(1 for row in rows if not row.get("attempted")),
        "success_relevant": sum(1 for row in rows if row.get("status") == "success_relevant"),
        "success_no_relevant": sum(1 for row in rows if row.get("status") == "success_no_relevant"),
        "failed": sum(1 for row in rows if row.get("status") == "failed"),
        "items_seen": sum(int(row.get("items_seen") or 0) for row in rows),
        "adopted_count": sum(int(row.get("adopted_count") or 0) for row in rows),
        "excluded_count": sum(int(row.get("excluded_count") or 0) for row in rows),
        "missing_required_fields": sum(1 for row in rows if any(field not in row for field in required_fields)),
        "duplicate_domains": duplicate_domains,
    }


def _source_config_count(path: str | None) -> int:
    if not path:
        return 0
    try:
        with open(path, "r", encoding="utf-8") as handle:
            config = yaml.safe_load(handle) or {}
    except FileNotFoundError:
        return 0
    return len(config.get("source_weights") or {})


def _source_patrol_seen_stats(path: str) -> dict:
    rows = list(read_jsonl(path))
    return {
        "path": path,
        "total": len(rows),
        "matched": sum(1 for row in rows if row.get("matched")),
        "candidate_links": sum(1 for row in rows if row.get("candidate_link")),
        "not_matched": sum(1 for row in rows if not row.get("matched")),
        "domains": len({row.get("domain") for row in rows if row.get("domain")}),
    }


def _source_diversity_stats(rows: list[dict], source_config: str | None) -> dict:
    weights = _load_source_weights(source_config)
    domains = []
    vertical_domains = []
    unconfigured_domains = []
    configured_domains = []
    for row in rows:
        url = str(row.get("source_url") or row.get("url") or "")
        domain = str(row.get("domain") or domain_from_url(url) or row.get("source_name") or "")
        if not domain:
            continue
        domains.append(domain)
        configured = _is_configured_domain(domain, weights)
        if configured:
            configured_domains.append(domain)
        else:
            unconfigured_domains.append(domain)
        source_type = str(row.get("source_type") or row.get("source_category") or "")
        if not source_type and url:
            source_type = str(weight_for_url(url, weights).get("source_type") or "")
        if source_type in VERTICAL_SOURCE_TYPES:
            vertical_domains.append(domain)
    total = len(rows)
    unique_domains = sorted(set(domains))
    vertical_total = len(vertical_domains)
    return {
        "total": total,
        "unique_domains": len(unique_domains),
        "domains": unique_domains,
        "configured_domains": len(set(configured_domains)),
        "unconfigured_domains": len(set(unconfigured_domains)),
        "vertical_items": vertical_total,
        "vertical_share": round(vertical_total / total, 4) if total else 0.0,
    }


def _source_diversity_errors(stats: dict, allow_low_output: bool) -> list[str]:
    if stats["total"] < 6:
        return []
    errors = []
    if stats["unique_domains"] < 4:
        errors.append(f"readable source domains below minimum ({stats['unique_domains']} < 4)")
    if stats["unconfigured_domains"] < 2:
        errors.append(f"unconfigured readable source domains below minimum ({stats['unconfigured_domains']} < 2)")
    if stats["vertical_share"] > 0.6 and not allow_low_output:
        errors.append(f"vertical source share too high ({stats['vertical_share']} > 0.6)")
    return errors


def _load_source_weights(path: str | None) -> dict:
    if not path:
        return {"source_weights": {}, "default": {"source_type": "unknown", "base_evidence_level": "D", "reliability_score": 0.4}}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return yaml.safe_load(handle) or {}
    except FileNotFoundError:
        return {"source_weights": {}, "default": {"source_type": "unknown", "base_evidence_level": "D", "reliability_score": 0.4}}


def _is_configured_domain(domain: str, weights: dict) -> bool:
    for configured in (weights.get("source_weights") or {}):
        if domain == configured or domain.endswith("." + configured):
            return True
    return False


def _discovery_attempt_stats(path: str) -> dict:
    rows = list(read_jsonl(path))
    query_sets_seen = sorted({str(row.get("query_set")) for row in rows if row.get("query_set")})
    attempted_statuses = {"success_relevant", "success_no_relevant", "failed", "blocked_paywall", "not_machine_readable"}
    attempted_by_query_set = {}
    backlog_by_query_set = {}
    pending_by_query_set = {}
    for row in rows:
        query_set = str(row.get("query_set") or "")
        if not query_set:
            continue
        status = str(row.get("status") or "")
        if row.get("attempted") and status in attempted_statuses:
            attempted_by_query_set[query_set] = attempted_by_query_set.get(query_set, 0) + 1
        elif status == "backlog_optional":
            backlog_by_query_set[query_set] = backlog_by_query_set.get(query_set, 0) + 1
        elif status.startswith("pending") or not row.get("attempted"):
            pending_by_query_set[query_set] = pending_by_query_set.get(query_set, 0) + 1
    return {
        "path": path,
        "total": len(rows),
        "attempted": sum(1 for row in rows if row.get("attempted") and str(row.get("status") or "") in attempted_statuses),
        "not_attempted": sum(1 for row in rows if not row.get("attempted")),
        "pending": sum(1 for row in rows if str(row.get("status") or "").startswith("pending")),
        "backlog_optional": sum(1 for row in rows if row.get("status") == "backlog_optional"),
        "success_relevant": sum(1 for row in rows if row.get("status") == "success_relevant"),
        "success_no_relevant": sum(1 for row in rows if row.get("status") == "success_no_relevant"),
        "failed": sum(1 for row in rows if row.get("status") == "failed"),
        "query_sets": len(query_sets_seen),
        "query_sets_seen": query_sets_seen,
        "attempted_by_query_set": attempted_by_query_set,
        "pending_by_query_set": pending_by_query_set,
        "backlog_by_query_set": backlog_by_query_set,
        "result_count": sum(int(row.get("result_count") or 0) for row in rows if row.get("result_count") is not None),
        "adopted_count": sum(int(row.get("adopted_count") or 0) for row in rows),
        "excluded_count": sum(int(row.get("excluded_count") or 0) for row in rows),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check research brief quality gates before delivery.")
    parser.add_argument("--gated-candidates", required=True)
    parser.add_argument("--run-log", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-main-items", type=int, default=4)
    parser.add_argument("--min-readable-items", type=int, default=12)
    parser.add_argument("--min-candidate-items", type=int, default=25)
    parser.add_argument("--source-patrol-attempts")
    parser.add_argument("--min-source-patrol-attempts", type=int, default=1)
    parser.add_argument("--source-config", default=DEFAULT_SOURCE_CONFIG)
    parser.add_argument("--source-patrol-seen")
    parser.add_argument("--discovery-attempts")
    parser.add_argument("--min-discovery-attempts-per-required-set", type=int, default=1)
    parser.add_argument("--allow-low-output", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = check_brief_quality(
        args.gated_candidates,
        args.run_log,
        args.out,
        args.min_main_items,
        args.min_readable_items,
        args.min_candidate_items,
        args.source_patrol_attempts,
        args.min_source_patrol_attempts,
        args.source_config,
        args.source_patrol_seen,
        args.discovery_attempts,
        args.allow_low_output,
        args.min_discovery_attempts_per_required_set,
    )
    payload = {"status": "success", "out": args.out, **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
