from __future__ import annotations

import argparse
import os
import time
import xml.etree.ElementTree as ET

import requests
import yaml

from tools.common.jsonl import write_jsonl
from tools.common.paths import ensure_parent
from tools.common.time import utc_now_iso


DEFAULT_USER_AGENT = "FamilyOfficeIntelBot/0.1 (+local research; respects paywalls)"


def load_queries(query_sets: str, config_path: str = "configs/discovery_queries.yaml", date_value: str | None = None) -> list[tuple[str, str]]:
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    queries: list[tuple[str, str]] = []
    for set_name in query_sets.split(","):
        query_set = config["query_sets"].get(set_name.strip())
        if not query_set:
            continue
        for query in query_set.get("queries", []):
            if date_value:
                query = query.replace("{date}", date_value)
            queries.append((set_name.strip(), query))
    return queries


def parse_rss_feed(run_id: str, query: str, xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    records: list[dict] = []
    for rank, item in enumerate(root.findall(".//item"), start=1):
        title = item.findtext("title") or ""
        link = item.findtext("link") or ""
        description = item.findtext("description") or ""
        pub_date = item.findtext("pubDate")
        if not link:
            continue
        records.append(
            {
                "run_id": run_id,
                "query": query,
                "source": "rss",
                "url": link.strip(),
                "title": title.strip(),
                "snippet": description.strip(),
                "published_at": pub_date.strip() if pub_date else None,
                "language": None,
                "rank": rank,
            }
        )
    return records


def load_rss_urls(config_path: str = "configs/rss_feeds.yaml") -> list[str]:
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    urls: list[str] = []
    for feed_set in (config.get("feeds") or {}).values():
        urls.extend(feed_set.get("urls") or [])
    return urls


def search_rss(
    run_id: str,
    query: str,
    limit: int,
    user_agent: str | None = None,
    request_timeout: int = 20,
) -> list[dict]:
    records: list[dict] = []
    for feed_url in load_rss_urls():
        response = requests.get(feed_url, timeout=request_timeout, headers={"User-Agent": user_agent or DEFAULT_USER_AGENT})
        response.raise_for_status()
        records.extend(parse_rss_feed(run_id, query, response.text))
        if len(records) >= limit:
            break
    return records[:limit]


def run_search(
    run_id: str,
    query_set: str,
    source: str,
    out: str,
    limit: int,
    failures_out: str | None = None,
    since: str | None = None,
    user_agent: str | None = None,
    rate_limit_seconds: float = 0.0,
    request_timeout: int = 20,
    max_queries: int | None = None,
    date_value: str | None = None,
) -> tuple[int, int]:
    records: list[dict] = []
    failures: list[dict] = []
    seen_urls: set[str] = set()
    per_query_limit = max(1, min(limit, 50))
    source_names = {name.strip() for name in source.split(",")}
    for query_index, (_, query) in enumerate(load_queries(query_set, date_value=date_value), start=1):
        if max_queries is not None and query_index > max_queries:
            break
        if len(records) >= limit:
            break
        try:
            articles = []
            if "rss" in source_names:
                articles.extend(search_rss(run_id, query, per_query_limit, user_agent, request_timeout))
            unsupported = source_names - {"rss"}
            if unsupported:
                raise RuntimeError(f"search API adapter not configured for source(s): {', '.join(sorted(unsupported))}")
        except Exception as exc:
            failures.append({"run_id": run_id, "query": query, "error": str(exc), "created_at": utc_now_iso()})
            if rate_limit_seconds > 0:
                time.sleep(rate_limit_seconds)
            continue
        for rank, article in enumerate(articles, start=1):
            article_url = article.get("url")
            if not article_url or article_url in seen_urls:
                continue
            seen_urls.add(article_url)
            records.append(
                {
                    "run_id": run_id,
                    "query": query,
                    "source": article.get("source") or "rss",
                    "url": article_url,
                    "title": article.get("title") or "",
                    "snippet": article.get("snippet") or article.get("seendate") or "",
                    "published_at": article.get("published_at") or article.get("seendate"),
                    "language": article.get("language"),
                    "rank": rank,
                    "created_at": utc_now_iso(),
                }
            )
            if len(records) >= limit:
                break
        if rate_limit_seconds > 0:
            time.sleep(rate_limit_seconds)
    write_jsonl(out, records)
    if failures:
        failure_path = failures_out or f"{out}.failures.jsonl"
        write_jsonl(failure_path, failures)
    return len(records), len(failures)


def main() -> int:
    parser = argparse.ArgumentParser(description="Search public news sources.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--query-set", required=True)
    parser.add_argument("--since", default="24h")
    parser.add_argument("--source", default="rss")
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--user-agent", default=os.environ.get("FOI_USER_AGENT", DEFAULT_USER_AGENT))
    parser.add_argument("--rate-limit-seconds", type=float, default=0.0)
    parser.add_argument("--request-timeout", type=int, default=20)
    parser.add_argument("--max-queries", type=int)
    parser.add_argument("--date")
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
    count, failures = run_search(
        args.run_id,
        args.query_set,
        args.source,
        args.out,
        args.limit,
        args.failures_out,
        args.since,
        args.user_agent,
        args.rate_limit_seconds,
        args.request_timeout,
        args.max_queries,
        args.date,
    )
    print(f"count={count} failures={failures}")
    if count == 0 and failures:
        return 3
    return 10 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
