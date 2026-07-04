from __future__ import annotations

import argparse
import re

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.schema import validate_jsonl_file
from tools.common.text import contains_any, stable_id


SENSITIVE_TERMS = {
    "fraud": "fraud",
    "bribery": "bribery",
    "scandal": "scandal_allegation",
    "lawsuit": "lawsuit",
    "regulatory investigation": "regulatory_investigation",
    "inheritance dispute": "inheritance_dispute",
    "继承": "inheritance_dispute",
    "纠纷": "family_dispute",
    "丑闻": "scandal_allegation",
    "欺诈": "fraud",
}

EVENT_TERMS = {
    "announced an acquisition": "acquisition",
    "completed an acquisition": "acquisition",
    "acquisition of": "acquisition",
    "acquires": "acquisition",
    "announced an investment": "investment",
    "completed an investment": "investment",
    "invests": "investment",
    "financing": "financing",
    "lawsuit was filed": "lawsuit",
    "filed a lawsuit": "lawsuit",
    "succession": "succession",
    "regulatory investigation": "regulatory_action",
    "收购": "acquisition",
    "投资": "investment",
    "诉讼": "lawsuit",
}


def infer_event_type(text: str) -> str:
    lowered = text.lower()
    for term, event_type in EVENT_TERMS.items():
        if term.lower() in lowered:
            return event_type
    return "other"


def infer_event_types(text: str) -> list[str]:
    lowered = text.lower()
    event_types: list[str] = []
    for term, event_type in EVENT_TERMS.items():
        if term.lower() in lowered and event_type not in event_types:
            event_types.append(event_type)
    return event_types


def event_mentions(text: str) -> list[tuple[str, str]]:
    sentences = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+", text) if part.strip()]
    if not sentences:
        sentences = [text]
    mentions: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for sentence in sentences:
        for event_type in infer_event_types(sentence):
            key = (event_type, sentence)
            if key not in seen:
                seen.add(key)
                mentions.append((event_type, sentence))
    return mentions


def litigation_status(text: str) -> str:
    lowered = text.lower()
    if "dismissed" in lowered:
        return "dismissed"
    if "settled" in lowered:
        return "settled"
    if "judgment" in lowered:
        return "judgment"
    if "appeal" in lowered:
        return "appeal"
    if "investigation" in lowered:
        return "investigation"
    if "filed" in lowered or "allegation" in lowered or "alleged" in lowered:
        return "alleged"
    return "unknown"


def quote_for_term(text: str, term: str) -> tuple[str | None, int | None, int | None]:
    lowered = text.lower()
    index = lowered.find(term.lower())
    if index < 0:
        return None, None, None
    start = max(0, index - 80)
    end = min(len(text), index + len(term) + 120)
    return text[start:end].strip(), start, end


def entity_candidates(run_id: str, article: dict, event_id: str) -> list[dict]:
    text = f"{article.get('title', '')}. {article.get('raw_text', '')}"
    patterns = [
        (r"\b([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,3}\s+Family Office)\b", "family_office"),
        (r"\b([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,3}\s+Holdings)\b", "holding_company"),
    ]
    entities: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for pattern, entity_type in patterns:
        for match in re.finditer(pattern, text):
            name = match.group(1)
            key = (name.lower(), entity_type)
            if key in seen:
                continue
            seen.add(key)
            entities.append(
                {
                    "entity_id": stable_id("entity", f"{entity_type}:{name.lower()}"),
                    "name": name,
                    "entity_type": entity_type,
                    "aliases": [],
                    "countries": [],
                    "first_seen_at": article.get("fetched_at") or "",
                    "last_seen_at": article.get("fetched_at") or "",
                    "source_event_ids": [event_id],
                    "confidence": 0.55,
                    "run_id": run_id,
                    "article_id": article["article_id"],
                }
            )
    return entities


def extract(
    run_id: str,
    input_path: str,
    events_out: str,
    claims_out: str,
    entities_out: str | None = None,
) -> tuple[int, int, int]:
    events: list[dict] = []
    claims: list[dict] = []
    entities: list[dict] = []
    for article in read_jsonl(input_path):
        url = (article.get("url") or "").strip()
        if not url:
            continue
        text = f"{article.get('title', '')}. {article.get('raw_text', '')}"
        mentions = event_mentions(article.get("raw_text", "") or text)
        if not mentions:
            continue
        sensitive_hits = contains_any(text, list(SENSITIVE_TERMS.keys()))
        sensitivity = "high" if sensitive_hits else "normal"
        review_status = "needs_human_review" if sensitive_hits else "pending_review"
        summary_source = article.get("raw_text", "")[:350].strip()
        notes = (
            "Rule-based MVP extraction; requires human review before publication."
            if sensitive_hits
            else "Rule-based MVP extraction; no external facts added."
        )
        mention_types = [event_type for event_type, _ in mentions]
        if "lawsuit" in mention_types or "lawsuit" in sensitive_hits:
            notes = f"{notes} litigation_status={litigation_status(text)}"
        first_event_id = None
        if summary_source:
            for index, (event_type, sentence) in enumerate(mentions, start=1):
                event_id = stable_id("event", f"{article['article_id']}:{event_type}:{index}:{sentence}")
                if first_event_id is None:
                    first_event_id = event_id
                event_summary = sentence
                if len(mentions) > 1:
                    event_summary = f"{event_type}: {sentence}"
                events.append(
                    {
                        "run_id": run_id,
                        "event_id": event_id,
                        "article_id": article["article_id"],
                        "event_type": event_type,
                        "event_date": article.get("published_at"),
                        "title": article.get("title", ""),
                        "summary": event_summary,
                        "family_name": None,
                        "family_office_name": None,
                        "people": [],
                        "companies": [],
                        "countries": [],
                        "source_urls": [url],
                        "evidence_level": "D",
                        "confidence": min(max(article.get("relevance_score", 0.5), 0.5), 0.8),
                        "sensitivity": sensitivity,
                        "is_sensitive": bool(sensitive_hits),
                        "review_status": review_status,
                        "extraction_notes": notes,
                    }
                )
                entities.extend(entity_candidates(run_id, article, event_id))
        for term in sensitive_hits:
            claim_type = SENSITIVE_TERMS[term]
            quote, quote_start, quote_end = quote_for_term(text, term)
            claim_text = f"Article mentions sensitive topic '{term}' in connection with this family office related item."
            claims.append(
                {
                    "run_id": run_id,
                    "claim_id": stable_id("claim", f"{article['article_id']}:{term}"),
                    "article_id": article["article_id"],
                    "event_id": first_event_id,
                    "claim_type": claim_type,
                    "claim_text": claim_text,
                    "subject_entities": [],
                    "source_urls": [url],
                    "evidence_level": "D",
                    "verification_status": "unverified",
                    "allowed_wording_zh": "据报道，尚未获得独立确认",
                    "allowed_wording_en": "reportedly, not independently confirmed",
                    "review_status": "needs_human_review",
                    "notes": "Rule-based sensitive topic flag with source quote span.",
                    "quote": quote,
                    "quote_start": quote_start,
                    "quote_end": quote_end,
                }
            )
    write_jsonl(events_out, events)
    write_jsonl(claims_out, claims)
    if entities_out:
        write_jsonl(entities_out, entities)
    event_validation = validate_jsonl_file("schemas/event.schema.json", events_out)
    claim_validation = validate_jsonl_file("schemas/claim.schema.json", claims_out)
    if event_validation.errors or claim_validation.errors:
        errors = event_validation.errors + claim_validation.errors
        raise ValueError("extract_event produced invalid schema records: " + "; ".join(errors[:5]))
    return len(events), len(claims), len(entities)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract events and sensitive claims.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--events-out", required=True)
    parser.add_argument("--claims-out", required=True)
    parser.add_argument("--entities-out")
    parser.add_argument("--model", default="rules")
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
        if args.entities_out:
            write_jsonl(args.entities_out, [])
        print("events=0 claims=0 entities=0 dry_run=true")
        return 0
    event_count, claim_count, entity_count = extract(
        args.run_id,
        args.input,
        args.events_out,
        args.claims_out,
        args.entities_out,
    )
    print(f"events={event_count} claims={claim_count} entities={entity_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
