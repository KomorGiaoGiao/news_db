from __future__ import annotations

import argparse

import yaml

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import contains_any


def classify_article(article: dict, rules: dict) -> dict:
    haystack = f"{article.get('title', '')} {article.get('raw_text', '')}"
    high = contains_any(haystack, rules["high_signal_terms"])
    context = contains_any(haystack, rules["compound_context_terms"])
    events = contains_any(haystack, rules["event_terms"])
    reasons = []
    score = 0.0
    if high:
        score += 0.7
        reasons.extend(f"mentions {term}" for term in high[:3])
    if context:
        score += 0.25
        reasons.extend(f"context {term}" for term in context[:3])
    if events:
        score += 0.15
        reasons.extend(f"event term {term}" for term in events[:3])
    score = min(score, 1.0)
    if score >= 0.7:
        label = "relevant"
    elif score >= 0.4:
        label = "possibly_relevant"
    else:
        label = "irrelevant"
    enriched = dict(article)
    enriched.update({"relevance_label": label, "relevance_score": score, "relevance_reasons": reasons})
    return enriched


def classify(
    input_path: str,
    out: str,
    min_score: float,
    rejected_out: str | None = None,
    method: str = "rules",
    false_positive_out: str | None = None,
) -> tuple[int, int]:
    with open("configs/relevance_rules.yaml", "r", encoding="utf-8") as handle:
        rules = yaml.safe_load(handle)
    kept: list[dict] = []
    rejected_records: list[dict] = []
    false_positive_review: list[dict] = []
    for article in read_jsonl(input_path):
        classified = classify_article(article, rules)
        if "llm" in {part.strip() for part in method.split(",")}:
            classified["relevance_reasons"].append("llm classifier not configured")
        if classified["relevance_score"] >= min_score:
            kept.append(classified)
            generic_hits = contains_any(
                f"{classified.get('title', '')} {classified.get('raw_text', '')}",
                rules.get("irrelevant_without_context", []),
            )
            if generic_hits:
                review_record = dict(classified)
                review_record["review_reason"] = "possible_false_positive_generic_finance_context"
                review_record["generic_context_terms"] = generic_hits
                false_positive_review.append(review_record)
        else:
            rejected_records.append(classified)
    write_jsonl(out, kept)
    if rejected_out:
        write_jsonl(rejected_out, rejected_records)
    if false_positive_out:
        write_jsonl(false_positive_out, false_positive_review)
    return len(kept), len(rejected_records)


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify family office relevance.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--method", default="rules")
    parser.add_argument("--min-score", type=float, default=0.55)
    parser.add_argument("--rejected-out")
    parser.add_argument("--false-positive-out")
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    ensure_parent(args.out)
    if args.dry_run:
        write_jsonl(args.out, [])
        print("count=0 rejected=0 dry_run=true")
        return 0
    count, rejected = classify(
        args.input,
        args.out,
        args.min_score,
        args.rejected_out,
        args.method,
        args.false_positive_out,
    )
    print(f"count={count} rejected={rejected}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
