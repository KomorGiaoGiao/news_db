"""Dependency-free known-URL fetcher for the rebuilt daily brief."""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from tools.brief_body import assess_body, html_to_article_text, markdown_to_article_text


MAX_ATTEMPTS = 3


def fetch(url: str, *, firecrawl_api_key: str | None, timeout: int = 25) -> dict[str, str]:
    """Prefer a usable HTTP body, then use Firecrawl when HTTP fails or is unusable."""
    unusable_http_result: dict[str, str] | None = None
    for _attempt in range(MAX_ATTEMPTS):
        try:
            request = Request(url, headers={"User-Agent": "FamilyOfficeIntelBot/1.0"})
            with urlopen(request, timeout=timeout) as response:
                content_type = response.headers.get("content-type", "")
                content = response.read().decode("utf-8", errors="ignore")
                if response.status == 200 and content.strip() and "html" in content_type:
                    candidate = {"content": content, "content_format": "html", "fetch_method": "http"}
                    if _has_usable_body(content, "html"):
                        return candidate
                    unusable_http_result = candidate
                    break
        except (HTTPError, URLError, TimeoutError, OSError):
            continue
    if firecrawl_api_key:
        fallback = _firecrawl(url, firecrawl_api_key)
        if fallback["content"]:
            return fallback
    if unusable_http_result is not None:
        return unusable_http_result
    return {"content": "", "content_format": "html", "fetch_method": "http"}


def _firecrawl(url: str, api_key: str) -> dict[str, str]:
    payload = json.dumps({
        "url": url, "formats": ["markdown"], "onlyMainContent": True, "waitFor": 3000,
        "timeout": 30000, "blockAds": True, "proxy": "auto",
    }).encode("utf-8")
    request = Request(
        "https://api.firecrawl.dev/v2/scrape", data=payload, method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    for _attempt in range(MAX_ATTEMPTS):
        try:
            with urlopen(request, timeout=55) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError):
            continue
        content = str((data.get("data") or {}).get("markdown") or "") if data.get("success", True) else ""
        if content and _has_usable_body(content, "markdown"):
            return {"content": content, "content_format": "markdown", "fetch_method": "firecrawl"}
    return {"content": "", "content_format": "markdown", "fetch_method": "firecrawl"}


def _has_usable_body(content: str, content_format: str) -> bool:
    if content_format == "markdown":
        assessment = assess_body(markdown_to_article_text(content))
    else:
        assessment = assess_body(html_to_article_text(content), content)
    return assessment.status == "usable"
