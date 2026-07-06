from __future__ import annotations

import argparse
import json

from tools.common.jsonl import read_jsonl, write_jsonl


ALLOWED_STATUSES = {
    "success_relevant",
    "success_no_relevant",
    "failed",
    "blocked_paywall",
    "not_machine_readable",
    "backlog_optional",
    "pending_live_search",
}


def _attempt_key(row: dict) -> str:
    if row.get("attempt_id"):
        return str(row["attempt_id"])
    return f"{row.get('query_set') or ''}::{row.get('query_index') or ''}::{row.get('query') or ''}"


def _validation_error(resolution: dict) -> str:
    status = str(resolution.get("status") or "")
    if status == "pending_live_search":
        return ""
    if status == "backlog_optional":
        return "" if str(resolution.get("notes") or "").strip() else "backlog_optional requires notes"
    checked = str(resolution.get("checked_url_or_search") or resolution.get("query") or "").strip()
    notes = str(resolution.get("notes") or "").strip()
    failure_reason = str(resolution.get("failure_reason") or "").strip()
    result_count = resolution.get("result_count")
    has_result_count = result_count is not None and str(result_count).strip() != ""
    if not checked or not has_result_count or (not notes and not failure_reason):
        return "missing discovery resolution evidence: checked_url_or_search/query, result_count, and notes/failure_reason are required"
    if status == "success_relevant" and int(resolution.get("adopted_count") or 0) < 1:
        return "success_relevant requires adopted_count >= 1"
    return ""


def resolve_discovery_attempts(attempts_path: str, resolutions_path: str, out: str) -> dict[str, int]:
    attempts = list(read_jsonl(attempts_path))
    resolutions = {}
    for row in read_jsonl(resolutions_path):
        key = _attempt_key(row)
        if key.strip(":"):
            resolutions[key] = row
        if row.get("query"):
            resolutions[str(row["query"])] = row

    resolved = 0
    invalid = 0
    output = []
    for attempt in attempts:
        resolution = resolutions.get(_attempt_key(attempt)) or resolutions.get(str(attempt.get("query") or ""))
        if not resolution:
            output.append(attempt)
            continue
        status = str(resolution.get("status") or "")
        if status not in ALLOWED_STATUSES:
            invalid += 1
            output.append(attempt)
            continue
        validation_error = _validation_error(resolution)
        if validation_error:
            invalid += 1
            updated = dict(attempt)
            updated["status"] = "pending_live_search"
            updated["attempted"] = False
            updated["failure_reason"] = validation_error
            output.append(updated)
            continue
        updated = dict(attempt)
        updated["status"] = status
        updated["attempted"] = status not in {"pending_live_search", "backlog_optional"}
        updated["result_count"] = _int_value(resolution.get("result_count"), updated.get("result_count"))
        updated["adopted_count"] = _int_value(resolution.get("adopted_count"), updated.get("adopted_count"))
        updated["excluded_count"] = _int_value(resolution.get("excluded_count"), updated.get("excluded_count"))
        updated["checked_url_or_search"] = resolution.get("checked_url_or_search") or resolution.get("query") or updated.get("checked_url_or_search") or ""
        updated["failure_reason"] = resolution.get("failure_reason") or updated.get("failure_reason") or ""
        updated["notes"] = resolution.get("notes") or updated.get("notes") or ""
        for key in ("tool_source", "top_results_seen", "evidence_url", "adopted_urls", "rejected_urls"):
            if key in resolution:
                updated[key] = resolution[key]
        output.append(updated)
        if updated["attempted"]:
            resolved += 1
    write_jsonl(out, output)
    pending = sum(1 for row in output if str(row.get("status") or "").startswith("pending"))
    backlog = sum(1 for row in output if row.get("status") == "backlog_optional")
    return {"total": len(output), "resolved": resolved, "pending": pending, "backlog_optional": backlog, "invalid": invalid}


def _int_value(value: object, fallback: object = 0) -> int:
    try:
        return int(value if value is not None else fallback or 0)
    except (TypeError, ValueError):
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve discovery attempts from live/open web search status JSONL.")
    parser.add_argument("--attempts", required=True)
    parser.add_argument("--resolutions", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = resolve_discovery_attempts(args.attempts, args.resolutions, args.out)
    payload = {"status": "success", "out": args.out, **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
