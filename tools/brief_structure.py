"""Structure extraction helpers and entity-name normalization."""
from __future__ import annotations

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


def validate_structure_against_article(structure: dict[str, Any], article: dict[str, Any]) -> dict[str, Any]:
    row = validate_event_structure(structure)
    if row["item_id"] != article["item_id"]:
        raise ValueError("structure item_id mismatch")
    if row["source_url"] != article["source_url"]:
        raise ValueError("structure source_url mismatch")
    return row
