from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import requests

from tools.article_content import MAX_ARTICLE_CONTENT_CHARS, inspect_article_content
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import stable_id
from tools.common.time import utc_now_iso


DEFAULT_USER_AGENT = "FamilyOfficeIntelBot/0.1 (+local research; respects paywalls)"


def _fetch_with_requests(
    url: str,
    timeout: int,
    user_agent: str | None,
    proxy: str | None = None,
) -> tuple[int, str, str]:
    kwargs = {"timeout": timeout, "headers": {"User-Agent": user_agent or DEFAULT_USER_AGENT}}
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    response = requests.get(url, **kwargs)
    return response.status_code, response.text, response.headers.get("content-type", "")


def read_url_with_fallback(
    url: str,
    *,
    timeout: int,
    user_agent: str | None = None,
    proxy: str | None = None,
    firecrawl_api_key: str | None = None,
    firecrawl_timeout_ms: int = 30000,
) -> dict:
    """Read a known URL with requests first, then Firecrawl scrape as fallback."""
    record = {
        "url": url,
        "status_code": None,
        "fetch_status": "failed",
        "fetch_method": "requests",
        "content_format": None,
        "content_type": None,
        "content_length": 0,
        "page_type": "unknown",
        "proxy": proxy,
        "error": None,
        "content": "",
    }
    try:
        status_code, content, content_type = _fetch_with_requests(url, timeout, user_agent, proxy)
        record["status_code"] = status_code
        inspection = inspect_article_content(url, content, content_format="html", content_type=content_type)
        record.update(
            {
                "content_format": inspection.content_format,
                "content_type": inspection.content_type,
                "content_length": inspection.content_length,
                "page_type": inspection.page_type,
            }
        )
        if status_code == 200 and inspection.cacheable and inspection.content_format == "html":
            record["fetch_status"] = "ok"
            record["content"] = content
        else:
            record["error"] = inspection.reason or f"status={status_code} content_type={content_type}"
    except Exception as exc:
        record["error"] = str(exc)

    non_fallback_reasons = {
        "non_html_url",
        "pdf_content",
        "unsupported_content_type",
        "body_too_large",
        "non_article_page",
    }
    if record["fetch_status"] != "ok" and firecrawl_api_key and record.get("error") not in non_fallback_reasons:
        _read_with_firecrawl(url, record, firecrawl_api_key, firecrawl_timeout_ms)
    return record


def fetch_articles(
    run_id: str,
    input_path: str,
    out: str,
    html_dir: str,
    timeout: int,
    limit: int | None,
    failures_out: str | None = None,
    user_agent: str | None = None,
    rate_limit_seconds: float = 0.0,
    proxy: str | None = None,
    cached_content_path: str | None = None,
    firecrawl_api_key: str | None = None,
    firecrawl_timeout_ms: int = 30000,
    max_content_chars: int = MAX_ARTICLE_CONTENT_CHARS,
) -> tuple[int, int]:
    Path(html_dir).mkdir(parents=True, exist_ok=True)
    cached_content = _load_cached_content(cached_content_path, max_content_chars=max_content_chars)
    records: list[dict] = []
    failure_records: list[dict] = []
    failures = 0
    for index, result in enumerate(read_jsonl(input_path), start=1):
        if limit and index > limit:
            break
        url = result["url"]
        html_path = Path(html_dir) / f"{stable_id('html', url)}.html"
        record = {
            "run_id": run_id,
            "url": url,
            "title": result.get("title", ""),
            "query": result.get("query", ""),
            "published_at": result.get("published_at"),
            "fetched_at": utc_now_iso(),
            "status_code": None,
            "html_path": str(html_path),
            "fetch_status": "failed",
            "fetch_method": "requests",
            "content_format": None,
            "content_type": None,
            "content_length": 0,
            "page_type": "unknown",
            "cache_status": "miss",
            "proxy": proxy,
            "error": None,
        }
        cached = cached_content.get(url)
        if cached:
            html_path.write_text(cached["content"], encoding="utf-8", errors="ignore")
            record["status_code"] = 200
            record["fetch_status"] = "ok"
            record["fetch_method"] = "cached_source_patrol"
            record["content_format"] = cached["content_format"]
            record["content_type"] = cached["content_type"]
            record["content_length"] = cached["content_length"]
            record["page_type"] = cached["page_type"]
            record["cache_status"] = "hit"
        else:
            read_result = read_url_with_fallback(
                url,
                timeout=timeout,
                user_agent=user_agent,
                proxy=proxy,
                firecrawl_api_key=firecrawl_api_key,
                firecrawl_timeout_ms=firecrawl_timeout_ms,
            )
            record.update({key: value for key, value in read_result.items() if key != "content"})
            if record["fetch_status"] == "ok":
                content = read_result.get("content") or ""
                inspection = inspect_article_content(
                    url,
                    content,
                    content_format=record.get("content_format"),
                    content_type=record.get("content_type"),
                    max_content_chars=max_content_chars,
                )
                record.update(
                    {
                        "content_format": inspection.content_format,
                        "content_type": inspection.content_type,
                        "content_length": inspection.content_length,
                        "page_type": inspection.page_type,
                    }
                )
                if inspection.cacheable:
                    html_path.write_text(content, encoding="utf-8", errors="ignore")
                else:
                    record["fetch_status"] = "failed"
                    record["error"] = inspection.reason
            if record["fetch_status"] != "ok":
                failures += 1
                failure_records.append(dict(record))
        records.append(record)
        if rate_limit_seconds > 0:
            time.sleep(rate_limit_seconds)
    write_jsonl(out, records)
    if failure_records:
        write_jsonl(failures_out or f"{out}.failures.jsonl", failure_records)
    return len(records), failures


def _load_cached_content(path: str | None, *, max_content_chars: int) -> dict[str, dict]:
    if not path:
        return {}
    cached: dict[str, dict] = {}
    try:
        rows = read_jsonl(path)
    except FileNotFoundError:
        return cached
    for row in rows:
        url = row.get("url")
        content = row.get("content")
        if content is None:  # Legacy source-patrol cache before typed content records.
            content = row.get("markdown")
        if not url or not isinstance(content, str) or url in cached:
            continue
        inspection = inspect_article_content(
            url,
            content,
            content_format=row.get("content_format"),
            content_type=row.get("content_type"),
            max_content_chars=max_content_chars,
        )
        if inspection.cacheable:
            cached[url] = {
                "content": content,
                "content_format": inspection.content_format,
                "content_type": inspection.content_type,
                "content_length": inspection.content_length,
                "page_type": inspection.page_type,
            }
    return cached


def _fetch_with_firecrawl(
    url: str,
    html_path: Path,
    record: dict,
    api_key: str,
    timeout_ms: int,
) -> bool:
    try:
        from tools.firecrawl import firecrawl_scrape

        result = firecrawl_scrape(
            url,
            api_key=api_key,
            timeout_ms=timeout_ms,
            only_main_content=True,
        )
    except Exception as exc:
        record["error"] = f"{record.get('error') or ''}; firecrawl={exc}".strip("; ")
        return False
    markdown = result.get("markdown") or ""
    if not result.get("ok") or not markdown:
        error = result.get("firecrawl_error") or result.get("error") or "empty markdown"
        record["error"] = f"{record.get('error') or ''}; firecrawl={error}".strip("; ")
        return False
    html_path.write_text(markdown, encoding="utf-8", errors="ignore")
    record["status_code"] = result.get("http_status") or 200
    record["fetch_method"] = "firecrawl"
    record["content_format"] = "markdown"
    record["content_type"] = "text/markdown"
    record["content_length"] = len(markdown)
    record["error"] = None
    return True


def _read_with_firecrawl(
    url: str,
    record: dict,
    api_key: str,
    timeout_ms: int,
) -> bool:
    try:
        from tools.firecrawl import firecrawl_scrape

        result = firecrawl_scrape(
            url,
            api_key=api_key,
            timeout_ms=timeout_ms,
            only_main_content=True,
        )
    except Exception as exc:
        record["error"] = f"{record.get('error') or ''}; firecrawl={exc}".strip("; ")
        return False
    markdown = result.get("markdown") or ""
    if not result.get("ok") or not markdown:
        error = result.get("firecrawl_error") or result.get("error") or "empty markdown"
        record["error"] = f"{record.get('error') or ''}; firecrawl={error}".strip("; ")
        return False
    record["status_code"] = result.get("http_status") or 200
    record["fetch_status"] = "ok"
    record["fetch_method"] = "firecrawl"
    record["content_format"] = "markdown"
    record["content_type"] = "text/markdown"
    record["content_length"] = len(markdown)
    record["error"] = None
    record["content"] = markdown
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch article HTML from search results.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--html-dir", required=True)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--user-agent", default=os.environ.get("FOI_USER_AGENT", DEFAULT_USER_AGENT))
    parser.add_argument("--rate-limit-seconds", type=float, default=0.0)
    parser.add_argument("--proxy", default=os.environ.get("FOI_PROXY"))
    parser.add_argument("--cached-content")
    parser.add_argument("--firecrawl-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--no-firecrawl", action="store_true")
    parser.add_argument("--firecrawl-timeout-ms", type=int, default=30000)
    parser.add_argument("--max-content-chars", type=int, default=MAX_ARTICLE_CONTENT_CHARS)
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    ensure_parent(args.out)
    if args.dry_run:
        write_jsonl(args.out, [])
        print("count=0 failures=0 dry_run=true")
        return 0
    count, failures = fetch_articles(
        args.run_id,
        args.input,
        args.out,
        args.html_dir,
        args.timeout,
        args.limit,
        args.failures_out,
        args.user_agent,
        args.rate_limit_seconds,
        args.proxy,
        args.cached_content,
        None if args.no_firecrawl else args.firecrawl_api_key,
        args.firecrawl_timeout_ms,
        args.max_content_chars,
    )
    print(f"count={count} failures={failures}")
    if count == 0 and failures:
        return 3
    return 10 if count and failures / max(count, 1) > 0.7 else 0


if __name__ == "__main__":
    raise SystemExit(main())
