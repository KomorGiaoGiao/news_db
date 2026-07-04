from __future__ import annotations

import argparse
from urllib.parse import urlparse

import yaml

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.time import utc_now_iso


DEFAULT_SOURCE_CONFIG = "configs/source_weights.yaml"

VERTICAL_SOURCE_TYPES = {
    "family_office_vertical_media",
    "private_wealth_vertical_media",
    "wealth_management_vertical_media",
    "family_business_vertical_media",
    "alternatives_vertical_media",
    "billionaire_wealth_vertical_media",
}


def _load_source_weights(config_path: str = DEFAULT_SOURCE_CONFIG) -> dict[str, dict]:
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    return config.get("source_weights") or {}


def _domain_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def build_source_queries(
    date_text: str,
    config_path: str = DEFAULT_SOURCE_CONFIG,
    include_official: bool = True,
    domains: list[str] | None = None,
) -> list[dict]:
    source_weights = _load_source_weights(config_path)
    allow_domains = set(domains or [])
    queries: list[dict] = []
    for domain, weight in source_weights.items():
        if allow_domains and domain not in allow_domains:
            continue
        source_type = weight.get("source_type") or "unknown"
        if source_type not in VERTICAL_SOURCE_TYPES and not include_official:
            continue
        queries.append(
            {
                "domain": domain,
                "query": f'site:{domain} "{date_text}"',
                "source_type": source_type,
                "reliability_score": weight.get("reliability_score", 0.0),
            }
        )
    return queries


def _normalize_manual_record(run_id: str, query_by_domain: dict[str, dict], record: dict, rank: int) -> dict:
    domain = record.get("domain") or _domain_from_url(record.get("url") or "")
    query_info = query_by_domain.get(domain) or {
        "query": f"site:{domain}",
        "source_type": "unconfigured",
        "reliability_score": 0.0,
    }
    configured = domain in query_by_domain
    return {
        "run_id": run_id,
        "query": record.get("query") or query_info["query"],
        "source": "source_sweep_manual",
        "source_name": record.get("source_name") or domain,
        "url": record.get("url") or "",
        "title": record.get("title") or "",
        "snippet": record.get("snippet") or "",
        "published_at": record.get("published_at"),
        "language": record.get("language"),
        "rank": int(record.get("rank") or rank),
        "domain": domain,
        "source_type": query_info["source_type"],
        "reliability_score": query_info["reliability_score"],
        "boundary": "source_sweep_manual; configured_source" if configured else "source_sweep_manual; unconfigured_source",
        "created_at": utc_now_iso(),
    }


def build_attempt_records(run_id: str, date_text: str, queries: list[dict], records: list[dict]) -> list[dict]:
    counts: dict[str, int] = {}
    manual_attempts: dict[str, dict] = {}
    for record in records:
        domain = record.get("domain") or ""
        if record.get("_attempt_only"):
            manual_attempts[domain] = record
        else:
            counts[domain] = counts.get(domain, 0) + 1
    attempts = []
    for query in queries:
        domain = query["domain"]
        manual_attempt = manual_attempts.get(domain, {})
        adopted_count = counts.get(domain, 0)
        result_count = int(manual_attempt.get("result_count") or adopted_count)
        excluded_count = int(manual_attempt.get("excluded_count") or max(result_count - adopted_count, 0))
        status = manual_attempt.get("status") or ("success" if adopted_count else "pending_manual_search")
        attempted = bool(manual_attempt) or adopted_count > 0
        attempts.append(
            {
                "run_id": run_id,
                "date_text": date_text,
                "domain": domain,
                "query": query["query"],
                "source_type": query.get("source_type") or "unknown",
                "attempted": attempted,
                "tool_source": manual_attempt.get("tool_source") or "manual_open_web",
                "status": status,
                "result_count": result_count,
                "adopted_count": adopted_count,
                "excluded_count": excluded_count,
                "failure_reason": manual_attempt.get("failure_reason") or "",
            }
        )
    return attempts


def _write_run_log(path: str, run_id: str, date_text: str, queries: list[dict], records: list[dict], failures: int) -> None:
    log_path = ensure_parent(path)
    attempts = build_attempt_records(run_id, date_text, queries, records)
    lines = [
        f"# {run_id} source-sweep run log",
        "",
        f"- date_text: {date_text}",
        f"- configured_queries: {len(queries)}",
        f"- records: {len(records)}",
        f"- failures: {failures}",
        "",
        "## 查询清单",
        "",
        "| domain | query | attempted | status | result_count | adopted_count | excluded_count | failure_reason |",
        "|---|---|---:|---|---:|---:|---:|---|",
    ]
    for attempt in attempts:
        lines.append(
            f"| {attempt['domain']} | `{attempt['query']}` | {str(attempt['attempted']).lower()} | {attempt['status']} | {attempt['result_count']} | {attempt['adopted_count']} | {attempt['excluded_count']} | {attempt['failure_reason']} |"
        )
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_source_sweep(
    run_id: str,
    date_text: str,
    out: str,
    config_path: str = DEFAULT_SOURCE_CONFIG,
    manual_results: str | None = None,
    run_log: str | None = None,
    attempts_out: str | None = None,
    include_official: bool = False,
    domains: list[str] | None = None,
) -> dict[str, int]:
    queries = build_source_queries(date_text, config_path, include_official, domains)
    query_by_domain = {query["domain"]: query for query in queries}
    records = []
    attempt_only_records = []
    if manual_results:
        for rank, record in enumerate(read_jsonl(manual_results), start=1):
            if not record.get("url") and record.get("domain") and record.get("status"):
                attempt_only_records.append(
                    {
                        "_attempt_only": True,
                        "domain": record["domain"],
                        "status": record.get("status"),
                        "result_count": int(record.get("result_count") or 0),
                        "adopted_count": int(record.get("adopted_count") or 0),
                        "excluded_count": int(record.get("excluded_count") or 0),
                        "failure_reason": record.get("failure_reason") or "",
                        "tool_source": record.get("tool_source") or "manual_open_web",
                    }
                )
                continue
            normalized = _normalize_manual_record(run_id, query_by_domain, record, rank)
            if normalized["url"]:
                records.append(normalized)
    write_jsonl(out, records)
    if attempts_out:
        write_jsonl(attempts_out, build_attempt_records(run_id, date_text, queries, [*records, *attempt_only_records]))
    if run_log:
        _write_run_log(run_log, run_id, date_text, queries, [*records, *attempt_only_records], failures=0)
    return {"queries": len(queries), "records": len(records), "failures": 0}


def main() -> int:
    parser = argparse.ArgumentParser(description="Sweep configured source domains and normalize manual results.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--date-text", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--config", default=DEFAULT_SOURCE_CONFIG)
    parser.add_argument("--manual-results")
    parser.add_argument("--run-log")
    parser.add_argument("--attempts-out")
    parser.add_argument("--include-official", action="store_true", default=True)
    parser.add_argument("--vertical-only", action="store_false", dest="include_official")
    parser.add_argument("--domain", action="append", dest="domains")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = run_source_sweep(
        args.run_id,
        args.date_text,
        args.out,
        args.config,
        args.manual_results,
        args.run_log,
        args.attempts_out,
        args.include_official,
        args.domains,
    )
    if args.json:
        import json

        print(json.dumps({"status": "success", **stats, "out": args.out}, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in {"status": "success", **stats}.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
