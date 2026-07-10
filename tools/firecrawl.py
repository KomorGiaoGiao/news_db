"""Firecrawl Cloud scrape client.

Production module for Firecrawl v2 scrape API. Provides:
  - firecrawl_scrape(): single-page scrape returning structured result
  - summarize_content(): paywall/bot signal detection + content preview
  - firecrawl_batch(): rate-limited batch scrape for multiple URLs

Test-only scripts live under tests/ and import from here.
"""

from __future__ import annotations

import re
import time
from typing import Any

import requests

DEFAULT_API_URL = "https://api.firecrawl.dev/v2/scrape"
DEFAULT_SEARCH_API_URL = "https://api.firecrawl.dev/v2/search"

PAYWALL_PATTERNS = re.compile(
    r"paywall|subscribe|subscription|sign in|signin|login|register|metered|premium|unlock|reader|trial",
    re.I,
)
BOT_PATTERNS = re.compile(
    r"captcha|cloudflare|access denied|blocked|bot|verify you are human|perimeterx|datadome|akamai|forbidden|security verification",
    re.I,
)


def summarize_content(data: dict) -> dict:
    """Extract content summary, paywall/bot signals from Firecrawl response data."""
    markdown = data.get("markdown") or ""
    html = data.get("html") or data.get("rawHtml") or ""
    metadata = data.get("metadata") or {}

    sample_window = f"{markdown[:5000]} {html[:5000]}"

    pw_signals = sorted(set(
        m.group(0).lower() for m in PAYWALL_PATTERNS.finditer(sample_window)
    ))
    bot_signals = sorted(set(
        m.group(0).lower() for m in BOT_PATTERNS.finditer(sample_window)
    ))

    md_preview = markdown[:1500] if markdown else "(no markdown)"
    html_preview = html[:800] if html else ""

    return {
        "ok": True,
        "status_code": metadata.get("statusCode"),
        "content_type": metadata.get("contentType"),
        "title": (metadata.get("title") or data.get("title") or "")[:160],
        "markdown": markdown,
        "markdown_len": len(markdown),
        "html": html,
        "html_len": len(html),
        "markdown_preview": md_preview,
        "html_preview": html_preview,
        "paywall_signals": pw_signals,
        "bot_signals": bot_signals,
        "warning": data.get("warning"),
        "metadata_error": metadata.get("error"),
    }


def firecrawl_scrape(
    url: str,
    *,
    api_key: str,
    api_url: str = DEFAULT_API_URL,
    proxy: str = "auto",
    timeout_ms: int = 30000,
    wait_for_ms: int = 2000,
    country: str = "US",
    formats: list[str] | None = None,
    only_main_content: bool = True,
    block_ads: bool = True,
    remove_base64_images: bool = True,
) -> dict:
    """Scrape a single URL via Firecrawl v2 API.

    Returns a dict with at minimum: ok, http_status, firecrawl_error,
    plus all fields from summarize_content() on success.
    """
    payload: dict[str, Any] = {
        "url": url,
        "formats": formats or ["markdown", "html"],
        "onlyMainContent": only_main_content,
        "waitFor": wait_for_ms,
        "timeout": timeout_ms,
        "blockAds": block_ads,
        "proxy": proxy,
        "removeBase64Images": remove_base64_images,
    }
    if country:
        payload["location"] = {"country": country, "languages": ["en-US"]}

    try:
        response = requests.post(
            api_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=max(timeout_ms / 1000 + 20, 30),
        )
        body = response.json()
    except Exception as exc:
        return {"ok": False, "error": repr(exc), "http_status": None, "firecrawl_error": repr(exc)}

    success = response.ok and bool(body.get("success", True))
    firecrawl_error = body.get("error") or body.get("message")

    data = body.get("data") or {}
    row = summarize_content(data)
    row["ok"] = success
    row["http_status"] = response.status_code
    row["firecrawl_error"] = firecrawl_error
    return row


def firecrawl_search(
    query: str,
    *,
    api_key: str,
    limit: int = 10,
    api_url: str = DEFAULT_SEARCH_API_URL,
    timeout: int = 45,
) -> list[dict]:
    """Search the open web via Firecrawl v2 Search and normalize URL results."""
    response = requests.post(
        api_url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"query": query, "limit": limit},
        timeout=timeout,
    )
    try:
        body = response.json()
    except Exception as exc:
        raise RuntimeError(f"Firecrawl Search returned non-JSON response: {exc}") from exc

    if not response.ok or body.get("success") is False:
        message = body.get("error") or body.get("message") or response.text[:300]
        raise RuntimeError(f"Firecrawl Search failed ({response.status_code}): {message}")

    data = body.get("data") or {}
    web_results = data.get("web") if isinstance(data, dict) else data
    if not isinstance(web_results, list):
        web_results = []

    rows: list[dict] = []
    for index, item in enumerate(web_results, start=1):
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        rows.append(
            {
                "url": url,
                "title": str(item.get("title") or "").strip(),
                "snippet": str(item.get("description") or item.get("snippet") or "").strip(),
                "published_at": item.get("published_at") or item.get("publishedAt") or item.get("date"),
                "rank": int(item.get("position") or item.get("rank") or index),
                "source": "firecrawl_search",
            }
        )
    return rows


def firecrawl_batch(
    urls: list[str],
    *,
    api_key: str,
    api_url: str = DEFAULT_API_URL,
    proxy: str = "auto",
    timeout_ms: int = 30000,
    wait_for_ms: int = 2000,
    country: str = "US",
    rate_limit_seconds: float = 1.0,
    on_result: Any = None,
) -> list[dict]:
    """Scrape multiple URLs sequentially with rate limiting.

    Args:
        on_result: optional callback(index, url, result) called after each scrape.

    Returns list of result dicts, each with an added 'url' key.
    """
    results: list[dict] = []
    for i, url in enumerate(urls):
        row = firecrawl_scrape(
            url,
            api_key=api_key,
            api_url=api_url,
            proxy=proxy,
            timeout_ms=timeout_ms,
            wait_for_ms=wait_for_ms,
            country=country,
        )
        row["url"] = url
        results.append(row)

        if on_result is not None:
            on_result(i, url, row)

        if rate_limit_seconds > 0 and i < len(urls) - 1:
            time.sleep(rate_limit_seconds)

    return results
