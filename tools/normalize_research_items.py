from __future__ import annotations

import argparse
import hashlib
import re
from urllib.parse import urlparse

from tools.common.jsonl import read_jsonl, write_jsonl


EVENT_TYPES = {
    "personnel_change": "personnel_move",
    "family_office_structure": "structure_change",
    "ownership_control_change": "ownership_change",
    "family_business_succession": "succession_governance",
    "family_dispute_inheritance": "inheritance_dispute",
    "governance": "governance",
    "litigation_regulatory": "litigation_regulatory",
    "scandal_reputation": "reputation_risk",
    "trust_estate_structure": "trust_estate_structure",
    "tax_residency_citizenship": "tax_residency_citizenship",
    "philanthropy_foundation": "philanthropy_foundation",
    "investment_allocation": "investment_allocation",
    "regional_migration": "regional_ecosystem",
    "industry_infrastructure": "wealth_infrastructure",
}


def normalize_research_items(input_path: str, out: str) -> int:
    items = [research_item_from_candidate(record) for record in read_jsonl(input_path)]
    return write_jsonl(out, items)


def research_item_from_candidate(record: dict) -> dict:
    source_url = record.get("source_url") or ""
    category = record.get("category") or "background_signal"
    return {
        "item_id": item_id(record),
        "headline_zh": record.get("title_zh") or record.get("title") or "未命名资讯",
        "category": category,
        "score": int(record.get("score") or 0),
        "evidence_level": record.get("evidence_level") or "D",
        "entities": infer_entities(record),
        "event": {
            "type": EVENT_TYPES.get(category, category),
            "action": infer_action(record),
            "event_date": record.get("event_date"),
            "published_date": record.get("published_date"),
            "location": infer_location(record),
            "amount": infer_amount(record),
            "status": infer_status(record),
        },
        "summary": {
            "what_happened": record.get("what_happened") or "",
            "why_it_matters": record.get("why_it_matters") or "",
        },
        "date_validation": {
            "target_date": record.get("target_date"),
            "event_date": record.get("event_date"),
            "published_date": record.get("published_date"),
            "url_date": record.get("url_date"),
            "date_basis": record.get("date_basis") or "unclear",
            "date_status": record.get("date_status") or "unclear",
            "date_confidence": record.get("date_confidence") or "low",
            "date_evidence": record.get("date_evidence") or "",
            "date_eligible_for_daily_main": bool(record.get("date_eligible_for_daily_main", record.get("eligible_for_daily_main"))),
            "eligible_for_daily_main": bool(record.get("eligible_for_daily_main")),
            "date_mismatch_reason": record.get("date_mismatch_reason"),
            "editorial_gate_status": record.get("editorial_gate_status"),
            "editorial_gate_reason": record.get("editorial_gate_reason"),
        },
        "sources": [
            {
                "name": record.get("source_name") or domain_name(source_url) or "来源",
                "url": source_url,
                "role": "primary",
                "published_date": record.get("published_date"),
            }
        ],
        "risk": {
            "sensitive": bool(record.get("risk_language_needed")),
            "wording_rule": "使用据报道、索赔、指称等限定语；不得把未审结事项写成事实成立。"
            if record.get("risk_language_needed")
            else None,
        },
    }


def item_id(record: dict) -> str:
    date_part = record.get("target_date") or record.get("published_date") or record.get("event_date") or "undated"
    domain = domain_name(record.get("source_url") or "") or "source"
    title = record.get("title_zh") or record.get("title") or "item"
    slug_source = record.get("source_url") or title
    slug = slugify(slug_tail(slug_source) or title)
    identity = "|".join(
        str(record.get(key) or "")
        for key in (
            "source_url",
            "title_zh",
            "title",
            "category",
            "event_action",
            "event_date",
            "published_date",
        )
    )
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:8]
    base = f"{date_part}-{slugify(domain)}-{slug}"[:171].strip("-")
    return f"{base}-{digest}".strip("-")


def slug_tail(value: str) -> str:
    parsed = urlparse(value)
    if parsed.path:
        parts = [part for part in parsed.path.split("/") if part]
        if parts:
            return parts[-1]
    return value


def slugify(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9]+", "-", value.lower()).strip("-")
    return normalized or "item"


def domain_name(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host or None


def infer_entities(record: dict) -> list[dict]:
    text = " ".join(str(record.get(key) or "") for key in ("title_zh", "what_happened", "source_name"))
    entities: list[dict] = []
    add_known_entities(text, entities)
    if not entities and record.get("source_name"):
        entities.append({"name": record["source_name"], "type": "organization", "role": "source_subject"})
    return entities


def add_known_entities(text: str, entities: list[dict]) -> None:
    known = [
        ("Michael Sutter", "person", "new_senior_relationship_manager"),
        ("Alex Grindley", "person", "new_senior_relationship_manager"),
        ("UBS", "organization", "former_employer"),
        ("HP Wealth Management", "organization", "new_employer"),
        ("GROW Investment Group", "organization", "appointing_organization"),
        ("Alan Lau", "person", "appointed_chairman"),
        ("Standard Chartered Bank Singapore", "organization", "defendant_bank"),
        ("1MDB", "organization", "case_subject"),
        ("Dis-Chem", "organization", "family_business"),
        ("Ivan Saltzman", "person", "founder"),
    ]
    seen = set()
    for name, entity_type, role in known:
        if name in text and (name, role) not in seen:
            entities.append({"name": name, "type": entity_type, "role": role})
            seen.add((name, role))


def infer_action(record: dict) -> str | None:
    category = record.get("category")
    text = f"{record.get('title_zh') or ''} {record.get('what_happened') or ''}".lower()
    if category == "personnel_change":
        if "join" in text or "加入" in text:
            return "joined"
        if "appoint" in text or "任命" in text:
            return "appointed"
    if category == "litigation_regulatory":
        return "legal_proceeding_continues"
    if category == "investment_allocation":
        return "allocation_view"
    return None


def infer_location(record: dict) -> str | None:
    text = f"{record.get('title_zh') or ''} {record.get('what_happened') or ''}"
    for zh_location, en_location in {"新加坡": "Singapore", "伦敦": "London", "亚洲": "Asia", "中国": "China", "瑞士": "Switzerland"}.items():
        if zh_location in text:
            return en_location
    for location in ("Singapore", "London", "China", "Switzerland", "Asia"):
        if location in text:
            return location
    return None


def infer_amount(record: dict) -> str | None:
    text = f"{record.get('title_zh') or ''} {record.get('what_happened') or ''}"
    match = re.search(r"(\d+(?:\.\d+)?\s*(?:亿美元|million|billion|万|亿|美元))", text, flags=re.IGNORECASE)
    return match.group(1) if match else None


def infer_status(record: dict) -> str:
    if record.get("risk_language_needed"):
        return "reported_sensitive"
    if record.get("date_status") == "target_date":
        return "reported"
    return "background"


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize research brief candidates into event-level research items.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    count = normalize_research_items(args.input, args.out)
    print(f"items={count} out={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
