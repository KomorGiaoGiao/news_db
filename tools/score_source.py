from __future__ import annotations

import argparse

import yaml

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import domain_from_url


def infer_litigation_status(text: str) -> str:
    lowered = text.lower()
    if "judgment" in lowered or "final judgment" in lowered:
        return "judgment"
    if "settled" in lowered or "settlement" in lowered:
        return "settled"
    if "dismissed" in lowered:
        return "dismissed"
    if "appeal" in lowered:
        return "appeal"
    if "investigation" in lowered:
        return "investigation"
    if "allege" in lowered or "complaint" in lowered or "filed" in lowered:
        return "alleged"
    return "unknown"


def weight_for_url(url: str, weights: dict) -> dict:
    domain = domain_from_url(url)
    if domain in {"twitter.com", "x.com", "facebook.com", "reddit.com"} or "forum" in domain:
        return {"source_type": "rumor_or_social", "base_evidence_level": "E", "reliability_score": 0.1}
    for configured, weight in weights.get("source_weights", {}).items():
        if domain == configured or domain.endswith("." + configured):
            return weight
    return weights["default"]


def combined_evidence_level(urls: list[str], weights: dict) -> str:
    if not urls:
        return "D"
    levels = [weight_for_url(url, weights)["base_evidence_level"] for url in urls]
    if "A" in levels:
        return "A"
    if "B" in levels:
        return "B"
    if "E" in levels and len(set(domain_from_url(url) for url in urls)) == 1:
        return "E"
    independent_domains = {domain_from_url(url) for url in urls}
    if len(independent_domains) >= 2 and all(level in {"D", "C"} for level in levels):
        return "C"
    if "E" in levels:
        return "E"
    return levels[0]


def score_records(input_path: str, is_claim: bool) -> list[dict]:
    with open("configs/source_weights.yaml", "r", encoding="utf-8") as handle:
        weights = yaml.safe_load(handle)
    with open("configs/evidence_rules.yaml", "r", encoding="utf-8") as handle:
        evidence_rules = yaml.safe_load(handle)
    unconfirmed_wording = evidence_rules.get("wording_rules", {}).get("unconfirmed", {})
    allegation_wording = evidence_rules.get("wording_rules", {}).get("allegation", {})
    scored: list[dict] = []
    for record in read_jsonl(input_path):
        urls = record.get("source_urls", [])
        if urls:
            record["evidence_level"] = combined_evidence_level(urls, weights)
        if is_claim:
            record["review_status"] = "needs_human_review"
            wording = unconfirmed_wording
            if record.get("claim_type") == "lawsuit":
                record["litigation_status"] = infer_litigation_status(record.get("claim_text", ""))
                if record["litigation_status"] == "alleged":
                    wording = allegation_wording
            if not record.get("allowed_wording_zh"):
                record["allowed_wording_zh"] = wording.get("zh", "据报道，尚未获得独立确认")
            if not record.get("allowed_wording_en"):
                record["allowed_wording_en"] = wording.get("en", "reportedly, not independently confirmed")
        elif record.get("is_sensitive"):
            record["review_status"] = "needs_human_review"
        elif record.get("evidence_level") in {"A", "B", "C"}:
            record["review_status"] = "pending_review"
        scored.append(record)
    return scored


def main() -> int:
    parser = argparse.ArgumentParser(description="Score evidence level by source.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--claims", required=True)
    parser.add_argument("--events-out", required=True)
    parser.add_argument("--claims-out", required=True)
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    ensure_parent(args.events_out)
    ensure_parent(args.claims_out)
    if args.dry_run:
        write_jsonl(args.events_out, [])
        write_jsonl(args.claims_out, [])
        print("events=0 claims=0 dry_run=true")
        return 0
    events = score_records(args.events, is_claim=False)
    claims = score_records(args.claims, is_claim=True)
    write_jsonl(args.events_out, events)
    write_jsonl(args.claims_out, claims)
    print(f"events={len(events)} claims={len(claims)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
