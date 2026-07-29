"""Shared, deterministic helpers for the cross-month FOI event index."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def canonical_article_key(source_url: str) -> str:
    """Return the stable source URL key used by the global article index."""
    markdown = re.fullmatch(r"\[[^]]*\]\((https?://[^)]+)\)", source_url.strip())
    url = markdown.group(1) if markdown else source_url.strip()
    if "familywealthreport.com/article.php/" in url and "?id=" in url:
        url = "https://www.familywealthreport.com/article.php?id=" + url.split("?id=", 1)[1]
    parsed = urlsplit(url)
    # Fragments and campaign click identifiers do not identify a different
    # source article.  Keep every other query parameter because it may change
    # the actual page (for example an official notice's document id).
    query = [
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid", "mc_cid", "mc_eid"}
    ]
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, urlencode(query, doseq=True), ""))


def merge_link_ids(existing: list[str], incoming: list[str]) -> list[str]:
    """Append link IDs in first-seen order without dropping current sources."""
    return list(dict.fromkeys([*existing, *incoming]))


def merge_candidate_source_urls(candidate: dict) -> list[str]:
    """Return all source URLs referenced by a reviewed legacy merge candidate."""
    urls = []
    for event in candidate.get("events") or []:
        for source in event.get("sources") or []:
            url = str(source.get("source_url") or "")
            if url:
                urls.append(url)
    return list(dict.fromkeys(urls))


def event_index_key(fingerprint: str) -> str:
    """Namespace global event identities away from legacy per-news keys."""
    return f"global:{fingerprint}"
