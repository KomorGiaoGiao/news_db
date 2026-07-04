from __future__ import annotations

import argparse
import json

from tools.common.jsonl import read_jsonl


BOOSTER_BATCHES = {
    "risk_litigation_booster": ["risk_litigation_booster", "family office lawsuit", "regulatory investigation"],
    "people_moves_booster": ["people_moves_booster", "private banker", "appointment"],
    "succession_governance_booster": ["succession_governance_booster", "family business succession", "founder steps down"],
    "unconfigured_open_web_booster": ["unconfigured_open_web_booster", "-site:familywealthreport.com", "open web"],
    "social_linkedin_booster": ["social_linkedin_booster", "site:x.com", "site:linkedin.com"],
}


def check_brief_quality(gated_candidates: str, run_log: str, out: str, min_main_items: int = 4) -> dict:
    rows = list(read_jsonl(gated_candidates))
    main_rows = [row for row in rows if row.get("eligible_for_daily_main")]
    log_text = _read_text(run_log)
    missing_boosters = []
    if len(main_rows) < min_main_items:
        missing_boosters = [
            name
            for name, markers in BOOSTER_BATCHES.items()
            if not any(marker.lower() in log_text.lower() for marker in markers)
        ]
    second_hop_missing = [_candidate_title(row) for row in main_rows if not _has_second_hop(row)]
    decision = "PASS" if not missing_boosters and not second_hop_missing else "REVISE"
    payload = {
        "decision": decision,
        "main_items": len(main_rows),
        "min_main_items": min_main_items,
        "missing_booster_batches": missing_boosters,
        "second_hop_missing": second_hop_missing,
        "required_booster_batches": list(BOOSTER_BATCHES),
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


def _candidate_title(row: dict) -> str:
    return str(row.get("title_zh") or row.get("title") or row.get("source_url") or "untitled")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check research brief quality gates before delivery.")
    parser.add_argument("--gated-candidates", required=True)
    parser.add_argument("--run-log", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-main-items", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = check_brief_quality(args.gated_candidates, args.run_log, args.out, args.min_main_items)
    payload = {"status": "success", "out": args.out, **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
