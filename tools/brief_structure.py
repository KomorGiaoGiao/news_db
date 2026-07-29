"""Structure extraction helpers and entity-name normalization."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

from tools.daily_brief_contract import validate_event_structure


_LEGAL_SUFFIX_RE = re.compile(
    r"^(incorporated|inc|limited|ltd|llc|l\.l\.c|corp|corporation|co|company|plc|gmbh|ag|sa|nv|bv|pty|pvt|holdings|holding|group|partners|lp|llp)\.?$",
    re.I,
)


def normalize_entity_name(name: str) -> str:
    """Normalize entity names for dedupe without changing the display name.

    Trailing legal-form tokens (Inc, Group, Partners, AG, ...) are peeled while
    at least one token remains. This keeps real firms like ``Partners Group``
    as ``partners`` instead of collapsing to empty, and still dedupes
    ``Blue Origin Inc.`` with ``blue origin``.
    """
    text = unicodedata.normalize("NFKC", name or "")
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("·", " ").replace("・", " ").replace("．", " ")
    text = text.lower().strip()
    text = re.sub(r"[\[\](){}<>]", " ", text)
    text = re.sub(r"[,，/|]+", " ", text)
    text = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff&+'\- ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -&'")
    if not text:
        return ""
    tokens = text.split()
    # Peel trailing legal suffixes, but never discard the final remaining token.
    while len(tokens) > 1 and _LEGAL_SUFFIX_RE.match(tokens[-1]):
        tokens.pop()
    return " ".join(tokens)


def structure_event_key(news_record_id: str, event_name: str) -> str:
    return f"{news_record_id}::{normalize_entity_name(event_name)}"


def event_fingerprint(
    event: dict[str, Any], *, core_entity_ids: list[str], object_entity_ids: list[str],
) -> str:
    """Return a conservative cross-source identity for one real-world event.

    Editorial event titles vary by publisher, so they deliberately do not take
    part in identity.  A match instead requires the same involved entities,
    action/type, event date, and transaction facts where supplied.  This keeps
    different rounds or follow-on deals between the same parties separate.
    """
    def canonical_ids(values: list[str]) -> list[str]:
        return sorted({str(value).strip() for value in values if str(value).strip()})

    def canonical_texts(values: Any) -> list[str]:
        if not isinstance(values, list):
            values = []
        return sorted({str(value).strip() for value in values if str(value).strip()})

    amount = event.get("amount_original")
    payload = {
        "core_entity_ids": canonical_ids(core_entity_ids),
        "object_entity_ids": canonical_ids(object_entity_ids),
        "event_type": str(event.get("event_type") or "").strip(),
        "action_tags": canonical_texts(event.get("action_tags")),
        "event_date": str(event.get("event_date") or "").strip(),
        "round": str(event.get("round") or "").strip(),
        "amount_original": amount if isinstance(amount, (int, float)) else None,
        "currency": str(event.get("currency") or "").strip(),
        "amount_type": str(event.get("amount_type") or "").strip(),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def event_is_safe_to_auto_merge(event: dict[str, Any], *, object_entity_ids: list[str]) -> bool:
    """Require an object or a concrete transaction discriminator for auto-merge.

    Same organization + same date + same generic action is common for unrelated
    product launches or appointments.  We only merge without human review when
    an object entity identifies the target, or the record has transaction facts
    (amount/currency, round) that make the event materially specific.
    """
    if any(str(value).strip() for value in object_entity_ids):
        return True
    if str(event.get("round") or "").strip():
        return True
    amount = event.get("amount_original")
    return isinstance(amount, (int, float)) and bool(str(event.get("currency") or "").strip())


def validate_structure_against_article(structure: dict[str, Any], article: dict[str, Any]) -> dict[str, Any]:
    row = validate_event_structure(structure)
    if row["item_id"] != article["item_id"]:
        raise ValueError("structure item_id mismatch")
    if row["source_url"] != article["source_url"]:
        raise ValueError("structure source_url mismatch")
    return row
