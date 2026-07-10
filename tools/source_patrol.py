from __future__ import annotations

import argparse
import json
import os
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests
import yaml

from tools.common.jsonl import append_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.time import utc_now_iso


DEFAULT_SOURCE_CONFIG = "configs/source_weights.yaml"
DEFAULT_FETCH_ROUTE_CONFIG = "configs/source_fetch_routes.yaml"
DEFAULT_USER_AGENT = "FamilyOfficeIntelBot/0.1 (+local source patrol; respects paywalls)"
DEFAULT_PATROL_PATHS = [
    "/",
    "/news/",
    "/latest/",
    "/insights/",
    "/events/",
    "/press-releases/",
]

NAVIGATION_TEXT = {
    "home",
    "overview",
    "contact",
    "advertise",
    "editorial board",
    "terms & conditions",
    "privacy policy",
    "disclaimer",
    "facebook",
    "instagram",
    "x",
    "youtube",
    "linkedin",
}

SOCIAL_OR_UTILITY_DOMAINS = (
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "linkedin.com",
)

CONTENT_URL_MARKERS = (
    "/20",
    "/news",
    "/article",
    "/insight",
    "/press",
    "/release",
    "/event",
    "/category",
    "/wealth",
    "/family",
)

LISTING_URL_MARKERS = (
    "/category/",
    "/tag/",
    "/topics/",
    "/topic/",
    "/section/",
    "/page/",
)

PATROL_PATHS_BY_TYPE = {
    "official": ["/", "/news/", "/newsroom/", "/press-releases/", "/media-releases/"],
    "regulatory": ["/", "/news/", "/newsroom/", "/press-releases/", "/publications/"],
    "media": ["/", "/news/", "/latest/", "/wealth-management/", "/family-office/"],
    "family_office": ["/", "/news/", "/insights/", "/events/", "/research/"],
    "legal": ["/", "/news/", "/cases/", "/litigation/", "/insights/"],
    "press_release": ["/", "/news/", "/press-releases/", "/releases/", "/search/"],
    "events": ["/", "/events/", "/agenda/", "/program/", "/news/"],
}


class LinkExtractor(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.links: list[dict] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        attr_map = {key.lower(): value for key, value in attrs}
        href = attr_map.get("href")
        if not href:
            return
        try:
            self._href = urljoin(self.base_url, href)
        except ValueError:
            self._href = None
            return
        self._text = []

    def handle_data(self, data: str) -> None:
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or not self._href:
            return
        text = normalize_text(" ".join(self._text))
        if text:
            self.links.append({"url": self._href, "title": text})
        self._href = None
        self._text = []


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def load_source_weights(config_path: str = DEFAULT_SOURCE_CONFIG) -> dict[str, dict]:
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    return config.get("source_weights") or {}


def load_fetch_routes(config_path: str | None) -> dict[str, dict]:
    if not config_path or not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    routes = config.get("routes") or {}
    return {str(domain): route for domain, route in routes.items() if isinstance(route, dict)}


def _paths_for_source_type(source_type: str) -> list[str]:
    lowered = (source_type or "").lower()
    for marker, paths in PATROL_PATHS_BY_TYPE.items():
        if marker in lowered:
            return paths
    return DEFAULT_PATROL_PATHS


def entrypoints_for_domain(domain: str, source_config: dict, max_entrypoints: int | None = None) -> list[str]:
    entrypoints = source_config.get("entrypoints") or source_config.get("patrol_entrypoints") or []
    if isinstance(entrypoints, str):
        entrypoints = [entrypoints]
    if entrypoints:
        selected = list(entrypoints)
    else:
        base_url = f"https://{domain}/"
        selected = [urljoin(base_url, path) for path in _paths_for_source_type(source_config.get("source_type") or "")]
    seen = set()
    output = []
    for entrypoint in selected:
        absolute = entrypoint if str(entrypoint).startswith(("http://", "https://")) else urljoin(f"https://{domain}/", str(entrypoint))
        if absolute in seen:
            continue
        seen.add(absolute)
        output.append(absolute)
        if max_entrypoints and len(output) >= max_entrypoints:
            break
    return output


def keywords_for_source(source_config: dict) -> list[str]:
    configured = source_config.get("keywords") or source_config.get("patrol_keywords") or []
    if isinstance(configured, str):
        configured = [configured]
    defaults = [
        "family office",
        "family offices",
        "single family office",
        "multi-family office",
        "private wealth",
        "UHNW",
        "billionaire",
        "family business",
        "succession",
        "trust",
        "foundation",
        "offshore",
        "currency",
        "MSCI",
        "tax",
        "residence",
        "golden visa",
    ]
    seen = set()
    output = []
    for keyword in [*configured, *defaults]:
        lowered = keyword.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        output.append(keyword)
    return output


def link_matches(link: dict, keywords: list[str], date_texts: list[str]) -> bool:
    haystack = f"{link.get('title') or ''} {link.get('url') or ''}".lower()
    return any(keyword.lower() in haystack for keyword in keywords) or any(date.lower() in haystack for date in date_texts)


def same_registered_domain(url: str, domain: str) -> bool:
    host = urlparse(url).netloc.lower()
    configured = domain.lower().removeprefix("www.")
    host = host.removeprefix("www.")
    return host == configured or host.endswith(f".{configured}")


def fetch_entrypoint(url: str, user_agent: str, timeout: int) -> tuple[int, str]:
    response = requests.get(url, timeout=timeout, headers={"User-Agent": user_agent})
    return response.status_code, response.text


def fetch_entrypoint_via_requests(
    url: str,
    user_agent: str,
    timeout: int,
    proxy: str | None = None,
) -> tuple[int, str]:
    kwargs = {"timeout": timeout, "headers": {"User-Agent": user_agent}}
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    response = requests.get(url, **kwargs)
    return response.status_code, response.text


def _html_is_empty(html: str, status_code: int) -> bool:
    """Check if HTML is too thin to extract links from (JS-rendered or error page)."""
    if status_code >= 400:
        return True
    stripped = html.strip()
    if len(stripped) < 20:
        return True
    # If it has <a> tags, it's usable even if short
    lower = stripped.lower()
    if '<a ' in lower:
        return False
    # No links — likely a JS-rendered shell or error page
    if len(stripped) < 500:
        return True
    return False


_MD_LINK_RE = re.compile(r'\[([^\]]{1,200})\]\((https?://[^)]+)\)')


def _markdown_to_link_html(base_url: str, markdown: str) -> str:
    """Convert markdown links to simple <a> tags so extract_links() can parse them."""
    def _replace(match: re.Match) -> str:
        text = match.group(1)
        href = match.group(2)
        return f'<a href="{href}">{text}</a>'
    return _MD_LINK_RE.sub(_replace, markdown)


class FirecrawlBudget:
    """Thread-safe budget tracker for Firecrawl API calls with rate limiting."""

    def __init__(self, api_key: str, max_calls: int) -> None:
        self.api_key = api_key
        self.max_calls = max_calls
        self._lock = threading.Lock()
        self._used = 0
        self._last_call_time = 0.0
        self._min_interval = 1.0  # minimum seconds between calls

    def try_acquire(self) -> bool:
        with self._lock:
            if self._used >= self.max_calls:
                return False
            # Rate limit: ensure minimum interval between calls
            now = time.monotonic()
            elapsed = now - self._last_call_time
            if elapsed < self._min_interval:
                time.sleep(self._min_interval - elapsed)
            self._used += 1
            self._last_call_time = time.monotonic()
            return True

    @property
    def used(self) -> int:
        return self._used


def fetch_via_firecrawl(
    url: str,
    budget: FirecrawlBudget,
    timeout_ms: int = 30000,
    max_retries: int = 2,
) -> tuple[int, str]:
    """Fetch a URL via Firecrawl v2 API. Returns (status_code, markdown).

    Falls back gracefully: returns (0, '') if budget exhausted or API fails.
    Includes retry with backoff to handle rate limiting.
    """
    if not budget.try_acquire():
        return 0, ""
    try:
        from tools.firecrawl import firecrawl_scrape

        for attempt in range(max_retries + 1):
            result = firecrawl_scrape(
                url,
                api_key=budget.api_key,
                timeout_ms=timeout_ms,
                only_main_content=True,
            )
            if result.get("ok"):
                md = result.get("markdown") or ""
                status = result.get("http_status") or 200
                if len(md) > 100:
                    return status, md
                # Got ok but empty/thin content — likely rate limited, retry
                if attempt < max_retries:
                    time.sleep(2 * (attempt + 1))
                    continue
                return status, md
            # Not ok — retry on timeout/rate limit errors
            err = (result.get("firecrawl_error") or "").lower()
            if attempt < max_retries and ("timeout" in err or "rate" in err or "limit" in err):
                time.sleep(2 * (attempt + 1))
                continue
            return 0, ""
        return 0, ""
    except Exception:
        return 0, ""


def extract_links(url: str, html: str, limit: int) -> list[dict]:
    parser = LinkExtractor(url)
    parser.feed(html)
    output = []
    seen = set()
    content_links = []
    fallback_links = []
    for link in parser.links:
        href = link["url"]
        if href in seen:
            continue
        seen.add(href)
        if _is_utility_link(link):
            continue
        if _looks_like_content_link(link):
            content_links.append(link)
        else:
            fallback_links.append(link)
    content_links.sort(key=_link_priority)
    fallback_links.sort(key=_link_priority)
    for link in [*content_links, *fallback_links]:
        output.append(link)
        if len(output) >= limit:
            break
    return output


def _is_utility_link(link: dict) -> bool:
    title = normalize_text(link.get("title") or "").lower()
    href = str(link.get("url") or "").lower()
    return title in NAVIGATION_TEXT or any(domain in href for domain in SOCIAL_OR_UTILITY_DOMAINS)


def _looks_like_content_link(link: dict) -> bool:
    title = normalize_text(link.get("title") or "")
    href = str(link.get("url") or "").lower()
    if any(marker in href for marker in CONTENT_URL_MARKERS):
        return True
    return len(title.split()) >= 5


def _link_priority(link: dict) -> tuple[int, str]:
    href = str(link.get("url") or "").lower()
    title = normalize_text(link.get("title") or "")
    if re.search(r"/20\d{2}/\d{2}/\d{2}/", href):
        return (0, href)
    if re.search(r"/20\d{2}/", href) and len(title.split()) >= 5:
        return (1, href)
    if len(title.split()) >= 8:
        return (2, href)
    if any(marker in href for marker in LISTING_URL_MARKERS):
        return (5, href)
    return (3, href)


def _is_candidate_link(link: dict) -> bool:
    href = str(link.get("url") or "").lower()
    title = normalize_text(link.get("title") or "")
    if any(marker in href for marker in LISTING_URL_MARKERS):
        return False
    if re.search(r"/20\d{2}/", href):
        return True
    if len(title.split()) >= 6:
        return True
    return any(marker in href for marker in ("/article", "/press-release", "/release", "/insight"))


def _date_status_for_link(link: dict, target_date: str, date_text: str) -> str:
    haystack = f"{link.get('title') or ''} {link.get('url') or ''}".lower()
    target_variants = {
        target_date.lower(),
        date_text.lower(),
        _slash_date(target_date),
        _compact_date(target_date),
        _day_month_compact_date(target_date),
    }
    if any(variant and variant in haystack for variant in target_variants):
        return "target_date"
    match = re.search(r"20\d{2}[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])", haystack)
    if match:
        return "other_date"
    match = re.search(r"/20\d{2}/(0?[1-9]|1[0-2])/", haystack)
    if match:
        return "other_date"
    return "unclear"


def _slash_date(date_value: str) -> str:
    parts = date_value.split("-")
    if len(parts) != 3:
        return ""
    year, month, day = parts
    return f"{year}/{int(month)}/{int(day)}"


def _compact_date(date_value: str) -> str:
    parts = date_value.split("-")
    if len(parts) != 3:
        return ""
    _, month, day = parts
    return f"{int(month)}/{int(day)}/{parts[0][-2:]}"


def _day_month_compact_date(date_value: str) -> str:
    parts = date_value.split("-")
    if len(parts) != 3:
        return ""
    _, month, day = parts
    return f"{int(day)}/{int(month)}/{parts[0][-2:]}"


def patrol_source(
    run_id: str,
    date: str,
    date_text: str,
    domain: str,
    source_config: dict,
    max_items: int,
    max_entrypoints: int | None,
    max_follow_links: int,
    timeout: int,
    user_agent: str,
    proxy: str | None = None,
    firecrawl_budget: FirecrawlBudget | None = None,
    fetch_route: str = "requests_then_firecrawl",
) -> tuple[list[dict], list[dict], dict]:
    entrypoints = entrypoints_for_domain(domain, source_config, max_entrypoints)
    keywords = keywords_for_source(source_config)
    date_texts = [date, date_text]
    attempt = {
        "run_id": run_id,
        "date": date,
        "date_text": date_text,
        "domain": domain,
        "source_type": source_config.get("source_type") or "unknown",
        "entrypoints": entrypoints,
        "attempted": True,
        "status": "success_no_relevant",
        "items_seen": 0,
        "pages_read": 0,
        "followed_links": 0,
        "adopted_count": 0,
        "excluded_count": 0,
        "failure_reason": "",
        "proxy": proxy,
        "fetch_route": fetch_route,
        "requests_attempted": False,
        "firecrawl_used": False,
        "firecrawl_fallback_count": 0,
        "sample_seen_links": [],
        "created_at": utc_now_iso(),
    }
    records: list[dict] = []
    seen_records: list[dict] = []
    errors: list[str] = []
    fetched_urls: set[str] = set()
    follow_queue: list[dict] = []
    followed_content_by_url: dict[str, str] = {}
    content_format_by_url: dict[str, str] = {}
    read_entrypoints = entrypoints[:1] if fetch_route == "firecrawl" else entrypoints
    attempt["read_entrypoints"] = read_entrypoints
    for entrypoint in read_entrypoints:
        html = ""
        status_code = 0
        used_firecrawl = False
        fetched_urls.add(entrypoint)
        if fetch_route != "firecrawl":
            attempt["requests_attempted"] = True
            try:
                if proxy:
                    status_code, html = fetch_entrypoint_via_requests(entrypoint, user_agent, timeout, proxy)
                else:
                    status_code, html = fetch_entrypoint(entrypoint, user_agent, timeout)
            except Exception as exc:
                errors.append(f"{entrypoint}: {exc}")
        if firecrawl_budget and (fetch_route == "firecrawl" or (fetch_route == "requests_then_firecrawl" and _html_is_empty(html, status_code))):
            fc_status, fc_html = fetch_via_firecrawl(entrypoint, firecrawl_budget)
            if fc_html and len(fc_html) > len(html):
                html = fc_html
                status_code = fc_status
                used_firecrawl = True
                attempt["firecrawl_used"] = True
                attempt["firecrawl_fallback_count"] += 1
        if _html_is_empty(html, status_code):
            if not errors or f"{entrypoint}:" not in errors[-1]:
                errors.append(f"{entrypoint}: empty or inaccessible (HTTP {status_code})")
            continue
        attempt["pages_read"] += 1
        # For Firecrawl results, convert markdown to simple HTML for link extraction
        if used_firecrawl:
            html_for_links = _markdown_to_link_html(entrypoint, html)
            followed_content_by_url[entrypoint] = html
            content_format_by_url[entrypoint] = "markdown"
        else:
            html_for_links = html
            followed_content_by_url[entrypoint] = html
            content_format_by_url[entrypoint] = "html"
        links = [{"url": entrypoint, "title": entrypoint}]
        links.extend(extract_links(entrypoint, html_for_links, max_items))
        _record_links(
            run_id,
            date,
            date_text,
            domain,
            source_config,
            entrypoint,
            links,
            keywords,
            date_texts,
            records,
            seen_records,
            attempt,
            depth=0,
            parent_url=None,
            content_by_url=followed_content_by_url,
            content_format_by_url=content_format_by_url,
        )
        follow_queue.extend(_followable_links(links, keywords, date_texts, domain, fetched_urls))
    followed = 0
    for follow in follow_queue:
        if followed >= max_follow_links:
            break
        url = follow["url"]
        if url in fetched_urls:
            continue
        fetched_urls.add(url)
        if fetch_route != "firecrawl":
            attempt["requests_attempted"] = True
            try:
                if proxy:
                    status_code, html = fetch_entrypoint_via_requests(url, user_agent, timeout, proxy)
                else:
                    status_code, html = fetch_entrypoint(url, user_agent, timeout)
            except Exception as exc:
                errors.append(f"{url}: {exc}")
        used_firecrawl_follow = False
        if firecrawl_budget and (fetch_route == "firecrawl" or (fetch_route == "requests_then_firecrawl" and _html_is_empty(html, status_code))):
            fc_status, fc_html = fetch_via_firecrawl(url, firecrawl_budget)
            if fc_html and len(fc_html) > len(html):
                html = fc_html
                status_code = fc_status
                used_firecrawl_follow = True
                attempt["firecrawl_used"] = True
                attempt["firecrawl_fallback_count"] += 1
        if _html_is_empty(html, status_code):
            errors.append(f"{url}: empty or inaccessible (HTTP {status_code})")
            continue
        followed += 1
        attempt["pages_read"] += 1
        attempt["followed_links"] = followed
        if used_firecrawl_follow:
            html_for_links = _markdown_to_link_html(url, html)
            followed_content_by_url[url] = html
            content_format_by_url[url] = "markdown"
        else:
            html_for_links = html
            followed_content_by_url[url] = html
            content_format_by_url[url] = "html"
        links = extract_links(url, html_for_links, max_items)
        # Include the followed page URL itself as first item so its content
        # gets stored in the seen record via _record_links.
        all_items = [{"url": url, "title": follow.get("title", "")}]
        all_items.extend(links)
        _record_links(
            run_id, date, date_text, domain, source_config,
            url,
            all_items,
            keywords, date_texts, records, seen_records, attempt,
            depth=1,
            parent_url=follow.get("parent_url") or follow.get("url"),
            content_by_url=followed_content_by_url,
            content_format_by_url=content_format_by_url,
        )
    attempt["adopted_count"] = len(records)
    if records:
        attempt["status"] = "success_relevant"
    elif errors and attempt["items_seen"] == 0:
        attempt["status"] = "failed"
        attempt["failure_reason"] = "; ".join(errors)[:500]
    elif errors:
        attempt["failure_reason"] = "; ".join(errors)[:500]
    return records, seen_records, attempt


def lookup_cached_content(seen_records: list[dict], url: str) -> str | None:
    """Look up cached markdown content for a URL from seen records.

    Returns the markdown string if found and non-empty, else None.
    Used by agents to avoid re-fetching content already obtained during source-patrol.
    """
    for record in seen_records:
        if record.get("url") == url:
            md = record.get("markdown")
            if md:
                return md
    return None


def lookup_cached_content_from_file(seen_file: str, url: str) -> str | None:
    """Load a seen.jsonl file and look up cached markdown for a URL.

    Returns the markdown string if found and non-empty, else None.
    """
    if not os.path.exists(seen_file):
        return None
    with open(seen_file, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("url") == url:
                md = record.get("markdown")
                if md:
                    return md
    return None


def failed_attempt(
    run_id: str,
    date: str,
    date_text: str,
    domain: str,
    source_config: dict,
    entrypoints: list[str],
    reason: str,
) -> dict:
    return {
        "run_id": run_id,
        "date": date,
        "date_text": date_text,
        "domain": domain,
        "source_type": source_config.get("source_type") or "unknown",
        "entrypoints": entrypoints,
        "attempted": True,
        "status": "failed",
        "items_seen": 0,
        "pages_read": 0,
        "followed_links": 0,
        "adopted_count": 0,
        "excluded_count": 0,
        "failure_reason": reason,
        "firecrawl_used": False,
        "firecrawl_fallback_count": 0,
        "sample_seen_links": [],
        "created_at": utc_now_iso(),
    }


def _record_links(
    run_id: str,
    date: str,
    date_text: str,
    domain: str,
    source_config: dict,
    entrypoint: str,
    links: list[dict],
    keywords: list[str],
    date_texts: list[str],
    records: list[dict],
    seen_records: list[dict],
    attempt: dict,
    depth: int,
    parent_url: str | None,
    content_by_url: dict[str, str] | None = None,
    content_format_by_url: dict[str, str] | None = None,
) -> None:
    existing_record_urls = {record.get("url") for record in records}
    attempt["items_seen"] += len(links)
    for rank, link in enumerate(links, start=1):
        matched = link_matches(link, keywords, date_texts)
        date_status = _date_status_for_link(link, date, date_text)
        candidate_link = matched and _is_candidate_link(link) and date_status == "target_date"
        seen_record = {
            "run_id": run_id,
            "date": date,
            "date_text": date_text,
            "domain": domain,
            "source": "source_patrol",
            "source_name": domain,
            "source_type": source_config.get("source_type") or "unknown",
            "entrypoint": entrypoint,
            "depth": depth,
            "parent_url": parent_url,
            "rank": rank,
            "url": link["url"],
            "title": link["title"],
            "matched": matched,
            "candidate_link": candidate_link,
            "date_status": date_status,
            "match_reason": (
                "keyword_or_date_candidate"
                if candidate_link
                else f"keyword_or_date_not_target_date:{date_status}"
                if matched and _is_candidate_link(link)
                else "keyword_or_date_non_candidate"
                if matched
                else "no_keyword_or_date_match"
            ),
            "created_at": utc_now_iso(),
        }
        if content_by_url is not None:
            content = content_by_url.get(link["url"]) or None
            content_format = (content_format_by_url or {}).get(link["url"]) or None
            seen_record["content"] = content
            seen_record["markdown"] = content  # Legacy field retained for cached runs.
            seen_record["content_format"] = content_format
            seen_record["content_type"] = "text/markdown" if content_format == "markdown" else "text/html" if content_format == "html" else None
            seen_record["content_length"] = len(content) if content else 0
        else:
            seen_record["content"] = None
            seen_record["markdown"] = None
            seen_record["content_format"] = None
            seen_record["content_type"] = None
            seen_record["content_length"] = 0
        seen_records.append(seen_record)
        if len(attempt["sample_seen_links"]) < 10:
            attempt["sample_seen_links"].append(
                {
                    "entrypoint": entrypoint,
                    "depth": depth,
                    "parent_url": parent_url,
                    "title": link["title"],
                    "url": link["url"],
                    "matched": matched,
                    "candidate_link": candidate_link,
                }
            )
        if candidate_link and link["url"] not in existing_record_urls:
            existing_record_urls.add(link["url"])
            records.append(
                {
                    "run_id": run_id,
                    "query": f"source_patrol:{domain}",
                    "source": "source_patrol",
                    "source_name": domain,
                    "url": link["url"],
                    "title": link["title"],
                    "snippet": f"Matched source patrol keywords/date on {entrypoint}",
                    "published_at": None,
                    "date_status": date_status,
                    "date_evidence": f"source_patrol link matched target date {date} in title/url",
                    "language": None,
                    "rank": rank,
                    "domain": domain,
                    "source_type": source_config.get("source_type") or "unknown",
                    "reliability_score": source_config.get("reliability_score", 0.0),
                    "boundary": "source_patrol; configured_source",
                    "entrypoint": entrypoint,
                    "depth": depth,
                    "parent_url": parent_url,
                    "created_at": utc_now_iso(),
                }
            )
        else:
            attempt["excluded_count"] += 1


def _followable_links(
    links: list[dict],
    keywords: list[str],
    date_texts: list[str],
    domain: str,
    fetched_urls: set[str],
) -> list[dict]:
    output = []
    seen = set()
    for link in links:
        url = link["url"]
        if url in seen or url in fetched_urls:
            continue
        if not same_registered_domain(url, domain):
            continue
        if not (link_matches(link, keywords, date_texts) or _looks_like_content_link(link)):
            continue
        seen.add(url)
        output.append({"url": url, "parent_url": url})
    output.sort(key=lambda item: _link_priority(item))
    return output


def run_source_patrol(
    run_id: str,
    date: str,
    date_text: str,
    out: str,
    attempts_out: str,
    seen_out: str | None = None,
    config_path: str = DEFAULT_SOURCE_CONFIG,
    domains: list[str] | None = None,
    max_items_per_source: int = 100,
    max_entrypoints_per_source: int | None = 5,
    max_follow_links_per_source: int = 20,
    workers: int = 8,
    deadline_seconds: int | None = None,
    timeout: int = 15,
    user_agent: str = DEFAULT_USER_AGENT,
    proxy: str | None = None,
    firecrawl_api_key: str | None = None,
    firecrawl_budget: int = 200,
    no_firecrawl: bool = False,
    fetch_route_config: str | None = None,
) -> dict:
    source_weights = load_source_weights(config_path)
    fetch_routes = load_fetch_routes(fetch_route_config)
    allow = set(domains or [])
    _fc_budget = None
    if firecrawl_api_key and not no_firecrawl:
        _fc_budget = FirecrawlBudget(firecrawl_api_key, firecrawl_budget)
    write_jsonl(out, [])
    if seen_out:
        write_jsonl(seen_out, [])
    write_jsonl(attempts_out, [])
    records: list[dict] = []
    seen_records: list[dict] = []
    attempts: list[dict] = []
    selected_sources = [
        (domain, source_config)
        for domain, source_config in source_weights.items()
        if not allow or domain in allow
    ]
    def route_for_domain(domain: str) -> str:
        mode = fetch_routes.get(domain, {}).get("mode")
        if mode in {"requests", "firecrawl"}:
            return mode
        return "requests_then_firecrawl"
    workers = max(1, workers)
    def persist_result(result: tuple[list[dict], list[dict], dict]) -> None:
        source_records, source_seen_records, attempt = result
        records.extend(source_records)
        seen_records.extend(source_seen_records)
        attempts.append(attempt)
        append_jsonl(out, source_records)
        if seen_out:
            append_jsonl(seen_out, source_seen_records)
        append_jsonl(attempts_out, [attempt])

    def failed_result_for_exception(domain: str, source_config: dict, exc: BaseException) -> tuple[list[dict], list[dict], dict]:
        return (
            [],
            [],
            failed_attempt(
                run_id,
                date,
                date_text,
                domain,
                source_config,
                entrypoints_for_domain(domain, source_config, max_entrypoints_per_source),
                f"source patrol worker exception: {exc}",
            ),
        )

    if workers == 1 or len(selected_sources) <= 1:
        for domain, source_config in selected_sources:
            try:
                result = patrol_source(
                    run_id,
                    date,
                    date_text,
                    domain,
                    source_config,
                    max_items_per_source,
                    max_entrypoints_per_source,
                    max_follow_links_per_source,
                    timeout,
                    user_agent,
                    proxy,
                    _fc_budget,
                    route_for_domain(domain),
                )
            except Exception as exc:
                result = failed_result_for_exception(domain, source_config, exc)
            persist_result(result)
    else:
        executor = ThreadPoolExecutor(max_workers=workers)
        start_time = time.monotonic()
        futures = {
            executor.submit(
                patrol_source,
                run_id,
                date,
                date_text,
                domain,
                source_config,
                max_items_per_source,
                max_entrypoints_per_source,
                max_follow_links_per_source,
                timeout,
                user_agent,
                proxy,
                _fc_budget,
                route_for_domain(domain),
            ): index
            for index, (domain, source_config) in enumerate(selected_sources)
        }
        pending = set(futures)
        try:
            while pending:
                wait_timeout = None
                if deadline_seconds is not None:
                    remaining = deadline_seconds - (time.monotonic() - start_time)
                    if remaining <= 0:
                        break
                    wait_timeout = min(1.0, remaining)
                try:
                    completed_iter = as_completed(pending, timeout=wait_timeout)
                    future = next(completed_iter)
                except StopIteration:
                    continue
                except TimeoutError:
                    continue
                pending.remove(future)
                index = futures[future]
                domain, source_config = selected_sources[index]
                try:
                    result = future.result()
                except Exception as exc:
                    result = failed_result_for_exception(domain, source_config, exc)
                persist_result(result)
        finally:
            for future in pending:
                future.cancel()
                index = futures[future]
                domain, source_config = selected_sources[index]
                persist_result(
                    (
                        [],
                        [],
                        failed_attempt(
                            run_id,
                            date,
                            date_text,
                            domain,
                            source_config,
                            entrypoints_for_domain(domain, source_config, max_entrypoints_per_source),
                            "source patrol deadline exceeded",
                        ),
                    )
                )
            executor.shutdown(wait=False, cancel_futures=True)
    firecrawl_used_count = sum(1 for a in attempts if a.get("firecrawl_used"))
    firecrawl_fallback_total = sum(a.get("firecrawl_fallback_count", 0) for a in attempts)
    return {
        "sources": len(attempts),
        "attempted": sum(1 for attempt in attempts if attempt.get("attempted")),
        "records": len(records),
        "seen_records": len(seen_records),
        "success_relevant": sum(1 for attempt in attempts if attempt.get("status") == "success_relevant"),
        "failed": sum(1 for attempt in attempts if attempt.get("status") == "failed"),
        "firecrawl_used_sources": firecrawl_used_count,
        "firecrawl_fallback_total": firecrawl_fallback_total,
        "firecrawl_budget_used": _fc_budget.used if _fc_budget else 0,
        "fetch_route_config": fetch_route_config,
        "fetch_route_counts": dict(Counter(route_for_domain(domain) for domain, _ in selected_sources)),
        "out": out,
        "seen_out": seen_out,
        "attempts_out": attempts_out,
        "workers": workers,
        "deadline_seconds": deadline_seconds,
        "proxy": proxy,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Patrol configured sources by reading entrypoints/latest pages.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--date-text", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--attempts-out", required=True)
    parser.add_argument("--seen-out")
    parser.add_argument("--config", default=DEFAULT_SOURCE_CONFIG)
    parser.add_argument("--domain", action="append", dest="domains")
    parser.add_argument("--max-items-per-source", type=int, default=100)
    parser.add_argument("--max-entrypoints-per-source", type=int, default=5)
    parser.add_argument("--max-follow-links-per-source", type=int, default=20)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--deadline-seconds", type=int)
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--proxy")
    parser.add_argument("--firecrawl-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--no-firecrawl", action="store_true", help="Disable Firecrawl fallback")
    parser.add_argument("--firecrawl-budget", type=int, default=200, help="Max Firecrawl API calls per run (default: 200)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    firecrawl_key = None if args.no_firecrawl else args.firecrawl_api_key
    stats = run_source_patrol(
        args.run_id,
        args.date,
        args.date_text,
        args.out,
        args.attempts_out,
        args.seen_out,
        args.config,
        args.domains,
        args.max_items_per_source,
        args.max_entrypoints_per_source,
        args.max_follow_links_per_source,
        args.workers,
        args.deadline_seconds,
        args.timeout,
        args.user_agent,
        args.proxy,
        firecrawl_api_key=firecrawl_key,
        firecrawl_budget=args.firecrawl_budget,
        no_firecrawl=args.no_firecrawl,
    )
    if args.json:
        import json

        print(json.dumps({"status": "success", **stats}, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in {"status": "success", **stats}.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
