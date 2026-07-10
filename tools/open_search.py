from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import yaml

from tools.common.jsonl import write_jsonl
from tools.common.text import domain_from_url
from tools.common.time import utc_now_iso
from tools.firecrawl import firecrawl_search
from tools.fetch_article import DEFAULT_USER_AGENT, read_url_with_fallback
from tools.record_open_search_results import _is_configured_domain, _load_weights


DEFAULT_QUERY_SETS = [
    "freeform_open_sprint",
    "hard_news_core",
    "research_observation_core",
    "private_wealth_macro_en",
    "estate_tax_planning_en",
    "regional_market_structure_en",
    "institutional_research_en",
    "private_banking_people_moves_en",
    "family_office_events_en",
]


def load_open_search_queries(
    config_path: str,
    query_sets: list[str] | None,
    date: str,
    date_text: str,
    date_text_alt: str | None = None,
) -> list[tuple[str, str]]:
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    configured_sets = config.get("query_sets") or {}
    selected = query_sets or [name for name in DEFAULT_QUERY_SETS if name in configured_sets]
    queries: list[tuple[str, str]] = []
    replacements = {
        "{date}": date_text,
        "{date_text}": date_text,
        "{date_text_alt}": date_text_alt or date_text,
        "{iso_date}": date,
    }
    for set_name in selected:
        query_set = configured_sets.get(set_name) or {}
        for raw_query in query_set.get("queries") or []:
            query = str(raw_query)
            for needle, value in replacements.items():
                query = query.replace(needle, value)
            queries.append((set_name, query))
    return queries


def run_open_search(
    run_id: str,
    date: str,
    date_text: str,
    out: str,
    *,
    config: str = "configs/discovery_queries.yaml",
    query_sets: list[str] | None = None,
    date_text_alt: str | None = None,
    provider: str = "codex",
    api_key: str | None = None,
    limit_per_query: int = 5,
    max_queries: int | None = None,
    failures_out: str | None = None,
    source_config: str = "configs/source_weights.yaml",
    rate_limit_seconds: float = 0.0,
    request_timeout: int = 45,
    read_adopted_limit: int = 25,
    user_agent: str | None = None,
    proxy: str | None = None,
    firecrawl_scrape_api_key: str | None = None,
    firecrawl_scrape_timeout_ms: int = 30000,
) -> dict:
    if provider not in {"codex", "firecrawl"}:
        raise ValueError(f"unsupported open-search provider: {provider}")
    api_key = api_key or os.environ.get("FIRECRAWL_API_KEY")
    if provider == "firecrawl" and not api_key:
        raise RuntimeError("FIRECRAWL_API_KEY is required for foi open-search --provider firecrawl")

    queries = load_open_search_queries(config, query_sets, date, date_text, date_text_alt)
    if max_queries is not None:
        queries = queries[:max_queries]

    if provider == "codex":
        records = [_pending_codex_record(run_id, query_set, query) for query_set, query in queries]
        write_jsonl(out, records)
        write_jsonl(failures_out or f"{out}.failures.jsonl", [])
        return {
            "run_id": run_id,
            "provider": provider,
            "queries": len(queries),
            "records": len(records),
            "adopted": 0,
            "rejected": 0,
            "pending_manual_search": len(records),
            "failures": 0,
            "read_attempts": 0,
            "read_ok": 0,
            "out": out,
            "failures_out": failures_out or f"{out}.failures.jsonl",
        }

    weights = _load_weights(source_config)
    records: list[dict] = []
    failures: list[dict] = []
    seen_urls: set[str] = set()
    read_count = 0

    for query_index, (query_set, query) in enumerate(queries, start=1):
        try:
            results = firecrawl_search(
                query,
                api_key=api_key,
                limit=limit_per_query,
                timeout=request_timeout,
            )
        except Exception as exc:
            failures.append(
                {
                    "run_id": run_id,
                    "query": query,
                    "query_set": query_set,
                    "status": "failed",
                    "failure_reason": str(exc),
                    "created_at": utc_now_iso(),
                }
            )
            records.append(_failed_record(run_id, query_set, query, str(exc)))
            if rate_limit_seconds > 0 and query_index < len(queries):
                time.sleep(rate_limit_seconds)
            continue

        result_count = len(results)
        adopted_for_query = 0
        for result in results:
            url = str(result.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            adopted_for_query += 1
            read_result = None
            if read_adopted_limit and read_count < read_adopted_limit:
                read_result = read_url_with_fallback(
                    url,
                    timeout=request_timeout,
                    user_agent=user_agent or DEFAULT_USER_AGENT,
                    proxy=proxy,
                    firecrawl_api_key=firecrawl_scrape_api_key or api_key,
                    firecrawl_timeout_ms=firecrawl_scrape_timeout_ms,
                )
                read_count += 1
            records.append(_adopted_record(run_id, query_set, query, result, result_count, weights, read_result))

        if adopted_for_query == 0:
            records.append(_rejected_record(run_id, query_set, query, result_count))

        if rate_limit_seconds > 0 and query_index < len(queries):
            time.sleep(rate_limit_seconds)

    write_jsonl(out, records)
    write_jsonl(failures_out or f"{out}.failures.jsonl", failures)
    return {
        "run_id": run_id,
        "provider": provider,
        "queries": len(queries),
        "records": len(records),
        "adopted": sum(1 for row in records if row.get("decision") == "adopt"),
        "rejected": sum(1 for row in records if row.get("decision") == "reject"),
        "pending_manual_search": 0,
        "failures": len(failures),
        "read_attempts": read_count,
        "read_ok": sum(1 for row in records if row.get("fetch_status") == "ok"),
        "out": out,
        "failures_out": failures_out or f"{out}.failures.jsonl",
    }


def _pending_codex_record(run_id: str, query_set: str, query: str) -> dict:
    return {
        "run_id": run_id,
        "query": query,
        "query_set": query_set,
        "status": "pending_manual_search",
        "result_count": 0,
        "tool_source": "codex_builtin_search_required",
        "boundary": "codex_builtin_search; open_web",
        "notes": "Use Codex built-in search for this query and replace this row with adopted/rejected URL records.",
        "created_at": utc_now_iso(),
    }


def _adopted_record(
    run_id: str,
    query_set: str,
    query: str,
    result: dict,
    result_count: int,
    weights: dict,
    read_result: dict | None = None,
) -> dict:
    url = str(result.get("url") or "")
    domain = domain_from_url(url)
    configured = _is_configured_domain(domain, weights)
    read_result = read_result or {}
    opened_url = url if read_result.get("fetch_status") == "ok" else ""
    return {
        "run_id": run_id,
        "query": query,
        "query_set": query_set,
        "decision": "adopt",
        "result_count": result_count,
        "url": url,
        "title": result.get("title") or "",
        "snippet": result.get("snippet") or "",
        "published_at": result.get("published_at"),
        "opened_url": opened_url,
        "fetch_status": read_result.get("fetch_status") or "not_attempted",
        "fetch_method": read_result.get("fetch_method") or "",
        "content_format": read_result.get("content_format") or "",
        "status_code": read_result.get("status_code"),
        "read_error": read_result.get("error") or "",
        "source": result.get("source") or "firecrawl_search",
        "source_name": domain,
        "domain": domain,
        "rank": result.get("rank") or 1,
        "tool_source": "firecrawl_search",
        "boundary": "firecrawl_search; open_web; configured_source"
        if configured
        else "firecrawl_search; open_web; unconfigured_source",
        "follow_up_queries": [],
        "second_hop_queries": [],
        "corroboration_status": "pending",
        "corroboration_urls": [],
        "created_at": utc_now_iso(),
    }


def _rejected_record(run_id: str, query_set: str, query: str, result_count: int) -> dict:
    return {
        "run_id": run_id,
        "query": query,
        "query_set": query_set,
        "decision": "reject",
        "result_count": result_count,
        "rejection_reason": "Firecrawl Search returned no results",
        "tool_source": "firecrawl_search",
        "boundary": "firecrawl_search; open_web",
        "created_at": utc_now_iso(),
    }


def _failed_record(run_id: str, query_set: str, query: str, failure_reason: str) -> dict:
    return {
        "run_id": run_id,
        "query": query,
        "query_set": query_set,
        "status": "failed",
        "result_count": 0,
        "failure_reason": failure_reason,
        "tool_source": "firecrawl_search",
        "boundary": "firecrawl_search; open_web",
        "created_at": utc_now_iso(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run repo-native query-to-URL open search with Firecrawl Search.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--date-text", required=True)
    parser.add_argument("--date-text-alt")
    parser.add_argument("--provider", choices=["codex", "firecrawl"], default="codex")
    parser.add_argument("--out", required=True)
    parser.add_argument("--config", default="configs/discovery_queries.yaml")
    parser.add_argument("--query-set", action="append")
    parser.add_argument("--limit-per-query", type=int, default=5)
    parser.add_argument("--max-queries", type=int)
    parser.add_argument("--failures-out")
    parser.add_argument("--source-config", default="configs/source_weights.yaml")
    parser.add_argument("--firecrawl-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--rate-limit-seconds", type=float, default=0.0)
    parser.add_argument("--request-timeout", type=int, default=45)
    parser.add_argument("--read-adopted-limit", type=int, default=25)
    parser.add_argument("--user-agent", default=os.environ.get("FOI_USER_AGENT", DEFAULT_USER_AGENT))
    parser.add_argument("--proxy", default=os.environ.get("FOI_PROXY"))
    parser.add_argument("--firecrawl-scrape-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--firecrawl-scrape-timeout-ms", type=int, default=30000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    stats = run_open_search(
        args.run_id,
        args.date,
        args.date_text,
        args.out,
        config=args.config,
        query_sets=args.query_set,
        date_text_alt=args.date_text_alt,
        provider=args.provider,
        api_key=args.firecrawl_api_key,
        limit_per_query=args.limit_per_query,
        max_queries=args.max_queries,
        failures_out=args.failures_out,
        source_config=args.source_config,
        rate_limit_seconds=args.rate_limit_seconds,
        request_timeout=args.request_timeout,
        read_adopted_limit=args.read_adopted_limit,
        user_agent=args.user_agent,
        proxy=args.proxy,
        firecrawl_scrape_api_key=args.firecrawl_scrape_api_key,
        firecrawl_scrape_timeout_ms=args.firecrawl_scrape_timeout_ms,
    )
    payload = {"status": "success", **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
