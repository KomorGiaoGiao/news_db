from __future__ import annotations

import argparse
import json
from collections import defaultdict

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.text import domain_from_url
from tools.common.time import utc_now_iso
from tools.score_source import weight_for_url


VALID_DECISIONS = {"adopt", "reject"}
VALID_STATUSES = {"success_relevant", "success_no_relevant", "failed", "blocked_paywall", "not_machine_readable"}


def record_open_search_results(
    input_path: str,
    run_id: str,
    results_out: str,
    resolutions_out: str,
    source_config: str = "configs/source_weights.yaml",
) -> dict:
    records = list(read_jsonl(input_path))
    normalized_results = []
    resolutions: dict[str, dict] = {}
    grouped = defaultdict(list)
    invalid = []
    for index, record in enumerate(records, start=1):
        error = _validate_input_record(record)
        if error:
            invalid.append({"line": index, "error": error})
            continue
        query = str(record.get("query") or "").strip()
        grouped[query].append(record)
        if str(record.get("decision") or "").lower() == "adopt":
            normalized_results.append(_normalize_result(record, run_id, index, source_config))
    if invalid:
        raise ValueError(f"invalid open search records: {invalid[:3]}")
    for query, rows in grouped.items():
        resolutions[query] = _resolution_for_query(query, rows)
    write_jsonl(results_out, normalized_results)
    write_jsonl(resolutions_out, resolutions.values())
    return {
        "input_records": len(records),
        "records": len(normalized_results),
        "resolutions": len(resolutions),
        "adopted": len(normalized_results),
        "rejected": sum(1 for row in records if str(row.get("decision") or "").lower() == "reject"),
        "results_out": results_out,
        "resolutions_out": resolutions_out,
    }


def _validate_input_record(record: dict) -> str:
    query = str(record.get("query") or "").strip()
    if not query:
        return "query is required"
    status = str(record.get("status") or "").strip()
    decision = str(record.get("decision") or "").lower().strip()
    if status and status not in VALID_STATUSES:
        return f"invalid status: {status}"
    if not status and decision not in VALID_DECISIONS:
        return "decision adopt/reject or status is required"
    if decision and decision not in VALID_DECISIONS:
        return f"invalid decision: {decision}"
    if decision == "adopt":
        for key in ("url", "title"):
            if not str(record.get(key) or "").strip():
                return f"{key} is required for adopted records"
    if decision == "reject" and not str(record.get("rejection_reason") or record.get("notes") or "").strip():
        return "rejected records require rejection_reason or notes"
    if status in {"failed", "blocked_paywall", "not_machine_readable"} and not str(record.get("failure_reason") or "").strip():
        return f"{status} requires failure_reason"
    return ""


def _normalize_result(record: dict, run_id: str, rank: int, source_config: str) -> dict:
    url = str(record.get("url") or "")
    domain = record.get("domain") or domain_from_url(url)
    weights = _load_weights(source_config)
    weight = weight_for_url(url, weights)
    configured = _is_configured_domain(str(domain), weights)
    return {
        "run_id": run_id,
        "query": record.get("query") or "",
        "query_set": record.get("query_set") or "",
        "source": record.get("source") or "open_web",
        "source_name": record.get("source_name") or domain,
        "url": url,
        "title": record.get("title") or "",
        "snippet": record.get("snippet") or "",
        "published_at": record.get("published_at"),
        "language": record.get("language"),
        "rank": int(record.get("rank") or rank),
        "domain": domain,
        "source_type": weight.get("source_type") or "unconfigured",
        "reliability_score": weight.get("reliability_score", 0.0),
        "boundary": record.get("boundary")
        or ("manual_open_web; configured_source" if configured else "manual_open_web; unconfigured_source"),
        "opened_url": record.get("opened_url") or record.get("url") or "",
        "follow_up_queries": record.get("follow_up_queries") or record.get("second_hop_queries") or [],
        "second_hop_queries": record.get("second_hop_queries") or [],
        "corroboration_status": record.get("corroboration_status") or "",
        "corroboration_urls": record.get("corroboration_urls") or [],
        "created_at": utc_now_iso(),
    }


def _resolution_for_query(query: str, rows: list[dict]) -> dict:
    failure = next((row for row in rows if row.get("status") in {"failed", "blocked_paywall", "not_machine_readable"}), None)
    adopted = [row for row in rows if str(row.get("decision") or "").lower() == "adopt"]
    rejected = [row for row in rows if str(row.get("decision") or "").lower() == "reject"]
    result_count = max(_int(row.get("result_count"), 0) for row in rows)
    if not result_count:
        result_count = len(adopted) + len(rejected)
    if failure:
        status = failure.get("status")
    elif adopted:
        status = "success_relevant"
    else:
        status = "success_no_relevant"
    return {
        "query": query,
        "query_set": rows[0].get("query_set") or "",
        "status": status,
        "result_count": result_count,
        "adopted_count": len(adopted),
        "excluded_count": len(rejected),
        "checked_url_or_search": rows[0].get("checked_url_or_search") or query,
        "failure_reason": (failure or {}).get("failure_reason") or "",
        "notes": _resolution_notes(rows, adopted, rejected),
        "tool_source": rows[0].get("tool_source") or "codex_live_search",
        "top_results_seen": result_count,
        "adopted_urls": [row.get("url") for row in adopted if row.get("url")],
        "rejected_urls": [row.get("url") for row in rejected if row.get("url")],
    }


def _resolution_notes(rows: list[dict], adopted: list[dict], rejected: list[dict]) -> str:
    notes = [str(row.get("notes") or row.get("rejection_reason") or "").strip() for row in rows]
    notes = [note for note in notes if note]
    if notes:
        return "; ".join(notes[:5])
    if adopted:
        return f"adopted {len(adopted)} open-search result(s)"
    if rejected:
        return f"rejected {len(rejected)} open-search result(s)"
    return "searched live web"


def _load_weights(source_config: str) -> dict:
    import yaml

    with open(source_config, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _is_configured_domain(domain: str, weights: dict) -> bool:
    for configured in (weights.get("source_weights") or {}):
        if domain == configured or domain.endswith("." + configured):
            return True
    return False


def _int(value: object, fallback: int) -> int:
    try:
        return int(value if value is not None else fallback)
    except (TypeError, ValueError):
        return fallback


def main() -> int:
    parser = argparse.ArgumentParser(description="Record agent/live open web search results into raw results and discovery resolutions.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--results-out", required=True)
    parser.add_argument("--resolutions-out", required=True)
    parser.add_argument("--source-config", default="configs/source_weights.yaml")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = record_open_search_results(args.input, args.run_id, args.results_out, args.resolutions_out, args.source_config)
    payload = {"status": "success", **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
