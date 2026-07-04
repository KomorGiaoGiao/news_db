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
    "pending_manual_search",
}


def _validation_error(resolution: dict) -> str:
    status = str(resolution.get("status") or "")
    if status == "pending_manual_search":
        return ""
    checked = str(resolution.get("checked_url_or_search") or "").strip()
    notes = str(resolution.get("notes") or "").strip()
    failure_reason = str(resolution.get("failure_reason") or "").strip()
    top_results_seen = resolution.get("top_results_seen")
    has_seen_count = top_results_seen is not None and str(top_results_seen).strip() != ""
    if not checked or not has_seen_count or (not notes and not failure_reason):
        return "missing resolution evidence: checked_url_or_search, top_results_seen, and notes/failure_reason are required"
    if status == "success_relevant" and not str(resolution.get("evidence_url") or "").strip():
        return "success_relevant requires evidence_url"
    return ""


def resolve_attempts(attempts_path: str, resolutions_path: str, out: str) -> dict[str, int]:
    attempts = list(read_jsonl(attempts_path))
    resolutions = {str(row.get("domain") or ""): row for row in read_jsonl(resolutions_path)}
    resolved = 0
    invalid = 0
    output = []
    for attempt in attempts:
        domain = str(attempt.get("domain") or "")
        resolution = resolutions.get(domain)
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
            updated["status"] = "pending_manual_search"
            updated["attempted"] = False
            updated["failure_reason"] = validation_error
            output.append(updated)
            continue
        updated = dict(attempt)
        updated["attempted"] = status != "pending_manual_search"
        updated["status"] = status
        updated["tool_source"] = resolution.get("tool_source") or updated.get("tool_source") or "manual_open_web"
        updated["result_count"] = int(resolution.get("result_count") or updated.get("result_count") or 0)
        updated["adopted_count"] = int(resolution.get("adopted_count") or updated.get("adopted_count") or 0)
        updated["excluded_count"] = int(resolution.get("excluded_count") or updated.get("excluded_count") or 0)
        updated["failure_reason"] = resolution.get("failure_reason") or updated.get("failure_reason") or ""
        if resolution.get("notes"):
            updated["notes"] = resolution["notes"]
        if resolution.get("checked_url_or_search"):
            updated["checked_url_or_search"] = resolution["checked_url_or_search"]
        if resolution.get("top_results_seen") is not None:
            updated["top_results_seen"] = resolution["top_results_seen"]
        if resolution.get("evidence_url"):
            updated["evidence_url"] = resolution["evidence_url"]
        output.append(updated)
        if status != "pending_manual_search":
            resolved += 1
    write_jsonl(out, output)
    pending = sum(1 for row in output if row.get("status") == "pending_manual_search")
    return {"total": len(output), "resolved": resolved, "pending": pending, "invalid": invalid}


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve source-sweep attempt rows from manual/live-search status JSONL.")
    parser.add_argument("--attempts", required=True)
    parser.add_argument("--resolutions", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = resolve_attempts(args.attempts, args.resolutions, args.out)
    if args.json:
        print(json.dumps({"status": "success", "out": args.out, **stats}, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in {"status": "success", **stats, "out": args.out}.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
