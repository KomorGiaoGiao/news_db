"""Fetch and programmatically reject pages that do not expose an article body."""
from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape
from urllib.parse import urlparse


PAYWALL = re.compile(r"\b(to continue reading|sign in(?:to)? continue reading|subscribe to continue|subscribe now|unlock this|register to read|purchase a subscription)\b", re.I)
RECOMMENDATIONS = re.compile(
    r"\b(read next|related articles|recommended for you|more from|latest news|don.?t miss|top stories|most commented)\b",
    re.I,
)
DATE_PUBLISHED = re.compile(r'"datePublished"\s*:\s*"(?P<date>\d{4}-\d{2}-\d{2})(?:[T\s][^"]*)?"', re.I)
META_PUBLISHED = re.compile(
    r'<meta\b[^>]*(?:property|name)=["\'](?:article:published_time|datePublished|datepublished)["\'][^>]*content=["\'](?P<date>\d{4}-\d{2}-\d{2})',
    re.I,
)
META_PUBDATE = re.compile(
    r'<meta\b[^>]*name=["\']PubDate["\'][^>]*content=["\'](?P<date>\d{4}-\d{2}-\d{2})(?:[T\s][^"\']*)?',
    re.I,
)
TIME_PUBLISHED = re.compile(
    r'<time\b[^>]*datetime=["\'](?P<date>\d{4}-\d{2}-\d{2})(?:[T\s][^"\']*)?["\'][^>]*>',
    re.I,
)
VISIBLE_DATES = re.compile(
    r"\b(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)(?:,)?\s+)?(?:"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4})\b",
    re.I,
)


@dataclass(frozen=True)
class BodyAssessment:
    status: str
    reason: str
    raw_text: str
    visible_date_text: str | None
    date_published: str | None
    date_evidence_type: str | None


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", unescape(text or "")).strip()


def html_to_article_text(html: str) -> str:
    """Small dependency-free extractor used only by the rebuilt pipeline."""
    body = re.sub(r"<(script|style|noscript|nav|footer|header)\b[^>]*>.*?</\1>", " ", html or "", flags=re.I | re.S)
    article = re.search(r"<article\b[^>]*>(?P<body>.*?)</article>", body, flags=re.I | re.S)
    body = article.group("body") if article else body
    paragraphs = re.findall(r"<(?:p|h[1-6]|li|blockquote)\b[^>]*>(.*?)</(?:p|h[1-6]|li|blockquote)>", body, flags=re.I | re.S)
    source = " ".join(paragraphs) if paragraphs else body
    source = re.sub(r"<br\s*/?>", " ", source, flags=re.I)
    return normalize_text(re.sub(r"<[^>]+>", " ", source))


def markdown_to_article_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown or "", flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^\s{0,3}[#>*-]+\s*", "", text, flags=re.M)
    return normalize_text(text)


def canonical_url(html: str, fallback: str) -> str:
    match = re.search(r'<link\b[^>]*rel=["\'][^"\']*canonical[^"\']*["\'][^>]*href=["\'](?P<url>[^"\']+)', html or "", flags=re.I)
    return unescape(match.group("url")).strip() if match else fallback


def assess_body(raw_text: str, page_html: str = "") -> BodyAssessment:
    """Decide whether text is a continuous body for the current article.

    A paywall after a substantial article is allowed; a paywall immediately
    after the headline/byline is not.  Recommendation streams after a paywall
    are never passed to writing.
    """
    text = normalize_text(raw_text)
    paywall = PAYWALL.search(text)
    recommendation = RECOMMENDATIONS.search(text)
    if not text:
        return _assessment("unusable", "body_missing", text, page_html)
    if paywall:
        before = normalize_text(text[:paywall.start()])
        after = text[paywall.end():]
        if len(before) < 900:
            return _assessment("unusable", "paywall_before_body", text, page_html)
        if RECOMMENDATIONS.search(after):
            text = before
    if recommendation:
        before = normalize_text(text[:recommendation.start()])
        if len(before) < 900:
            return _assessment("unusable", "body_mixed_with_recommendations", text, page_html)
        # A recommendation rail is never part of the article.  Preserve the
        # continuous article before it and discard the rest instead of asking
        # a later model to distinguish it.
        text = before
    if len(text) < 900:
        return _assessment("unusable", "not_an_article_body", text, page_html)
    return _assessment("usable", "ok", text, page_html)


def _assessment(status: str, reason: str, text: str, page_html: str) -> BodyAssessment:
    html = page_html or ""
    for pattern, evidence_type in (
        (DATE_PUBLISHED, "json_ld_datePublished"),
        (META_PUBLISHED, "meta_article_published_time"),
        (META_PUBDATE, "meta_pubdate"),
        (TIME_PUBLISHED, "article_time_datetime"),
    ):
        match = pattern.search(html)
        if match:
            return BodyAssessment(status, reason, text, None, match.group("date"), evidence_type)
    # Only use prose dates in the first article-sized region. A later date in
    # long-form body text is more likely to be a historical event or caption.
    visible = VISIBLE_DATES.search(text[:1500])
    return BodyAssessment(status, reason, text, visible.group(0) if visible else None, None, "article_dateline" if visible else None)


def publisher_name(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host
