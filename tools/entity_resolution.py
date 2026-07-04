from __future__ import annotations

import re
from difflib import SequenceMatcher


def normalize_entity_name(name: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return re.sub(r"\s+", " ", normalized)


def should_auto_merge_entities(left: dict, right: dict) -> bool:
    if left.get("entity_type") != right.get("entity_type"):
        return False
    if normalize_entity_name(left.get("name", "")) != normalize_entity_name(right.get("name", "")):
        return False
    left_countries = set(left.get("countries") or [])
    right_countries = set(right.get("countries") or [])
    if left_countries and right_countries and not (left_countries & right_countries):
        return False
    return min(left.get("confidence", 0), right.get("confidence", 0)) >= 0.7


def alias_candidate(left: dict, right: dict) -> dict:
    similarity = SequenceMatcher(
        None,
        normalize_entity_name(left.get("name", "")),
        normalize_entity_name(right.get("name", "")),
    ).ratio()
    return {
        "left_entity": left,
        "right_entity": right,
        "relationship": "possible_alias",
        "confidence": round(similarity, 3),
        "review_status": "needs_review",
        "reason": "name_similarity_only_not_identity_proof",
    }


def build_entity_review_record(left: dict, right: dict) -> dict:
    reasons: list[str] = []
    left_countries = set(left.get("countries") or [])
    right_countries = set(right.get("countries") or [])
    if left_countries and right_countries and not (left_countries & right_countries):
        reasons.append("country_conflict")
    if left.get("entity_type") != right.get("entity_type"):
        reasons.append("entity_type_conflict")
    if not reasons:
        reasons.append("manual_review_required")
    return {
        "left_entity": left,
        "right_entity": right,
        "review_status": "needs_human_review",
        "reasons": reasons,
    }
