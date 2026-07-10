from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from tools.init_db import init_db
from tools.candidate_map import build_candidate_map
from tools.build_source_fetch_routes import build_source_fetch_routes
from tools.check_brief_quality import check_brief_quality
from tools.check_discovery_depth import check_discovery_depth
from tools.check_open_search_coverage import check_open_search_coverage
from tools.common.db import connect, initialize_database
from tools.discovery_attempts import build_discovery_attempts
from tools.ingest import ingest_records
from tools.editorial_gate import apply_editorial_gate
from tools.extract_article_text import extract_articles
from tools.fetch_article import fetch_articles
from tools.normalize_research_items import normalize_research_items
from tools.open_search import run_open_search
from tools.recover import recover_release_locks, recover_retry_failed
from tools.record_open_search_results import record_open_search_results
from tools.research_candidates import build_research_candidates
from tools.render_research_brief import render_research_brief
from tools.resolve_attempts import resolve_attempts
from tools.resolve_discovery_attempts import resolve_discovery_attempts
from tools.social_watchlist import flatten_accounts
from tools.source_patrol import run_source_patrol
from tools.source_sweep import run_source_sweep
from tools.validate_research_dates import validate_research_dates
from tools.write_research_items import write_research_items


def _print(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return
    print(" ".join(f"{key}={value}" for key, value in payload.items()))


def _require_discovery_depth_pass(run_id: str, allow_before_discovery: bool, as_json: bool) -> bool:
    if allow_before_discovery:
        return True
    path = Path("data/run_logs") / f"{run_id}.discovery_depth.json"
    if not path.exists():
        _print(
            {
                "status": "error",
                "error": "discovery_depth_missing",
                "run_id": run_id,
                "required": str(path),
                "hint": "Run open search, candidate-map, and check-discovery-depth first, or pass --allow-before-discovery for isolated tool tests.",
            },
            as_json,
        )
        return False
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    errors = list(payload.get("errors") or [])
    metric_errors = _discovery_depth_metric_errors(payload)
    if payload.get("decision") != "PASS" or metric_errors:
        _print(
            {
                "status": "error",
                "error": "discovery_depth_not_passed",
                "run_id": run_id,
                "required": str(path),
                "decision": payload.get("decision"),
                "errors": errors + metric_errors,
                "hint": "Do not use source-patrol/source-sweep to replace open discovery; revise open search first.",
            },
            as_json,
        )
        return False
    return True


def _discovery_depth_metric_errors(payload: dict) -> list[str]:
    thresholds = {
        "candidates": 25,
        "query_sets": 8,
        "opened_urls": 8,
        "second_hop_or_corroborated": 4,
        "unconfigured_sources": 3,
        "non_literal_queries": 5,
        "freeform_open_sprint_candidates": 5,
        "hard_news_candidates": 3,
        "research_observation_candidates": 2,
        "rejected_with_reason": 5,
    }
    errors = []
    for key, minimum in thresholds.items():
        try:
            value = int(payload.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        if value < minimum:
            errors.append(f"discovery_depth metric below minimum: {key} ({value} < {minimum})")
    return errors


def command_init_db(args: argparse.Namespace) -> int:
    init_db(args.db)
    _print({"status": "success", "db": args.db}, args.json)
    return 0

def command_research_brief(args: argparse.Namespace) -> int:
    payload = render_research_brief(args.input, args.date, args.out, args.format)
    _print({"status": "success", "out": args.out, **payload}, args.json)
    return 0


def command_research_candidates(args: argparse.Namespace) -> int:
    count = build_research_candidates(args.input, args.date, args.out, args.min_score)
    _print({"status": "success", "input": args.input, "out": args.out, "date": args.date, "candidates": count}, args.json)
    return 0


def command_candidate_map(args: argparse.Namespace) -> int:
    stats = build_candidate_map(args.input, args.date, args.out, args.min_score)
    _print({"status": "success", "input": args.input, "date": args.date, **stats}, args.json)
    return 0


def command_check_discovery_depth(args: argparse.Namespace) -> int:
    stats = check_discovery_depth(
        args.candidate_map,
        args.out,
        args.min_candidates,
        args.min_query_sets,
        args.min_opened_urls,
        args.min_second_hop,
        args.min_unconfigured_sources,
        args.min_non_literal_queries,
        args.min_rejected_with_reason,
        args.min_hard_news_candidates,
        args.min_research_observation_candidates,
    )
    _print({"status": "success", "out": args.out, **stats}, args.json)
    return 0


def command_check_open_search_coverage(args: argparse.Namespace) -> int:
    stats = check_open_search_coverage(
        args.input,
        args.out,
        args.min_records,
        args.min_adopted,
        args.min_query_sets,
        args.min_unconfigured_domains,
        args.min_opened_urls,
        args.min_rejected_with_reason,
        args.min_hard_news,
        args.min_research_observation,
    )
    _print({"status": "success", "out": args.out, **stats}, args.json)
    return 0


def command_validate_dates(args: argparse.Namespace) -> int:
    stats = validate_research_dates(args.input, args.date, args.out)
    _print({"status": "success", "input": args.input, "out": args.out, "date": args.date, **stats}, args.json)
    return 0


def command_editorial_gate(args: argparse.Namespace) -> int:
    stats = apply_editorial_gate(args.input, args.out)
    _print({"status": "success", "input": args.input, "out": args.out, **stats}, args.json)
    return 0


def command_check_brief_quality(args: argparse.Namespace) -> int:
    stats = check_brief_quality(
        args.gated_candidates,
        args.run_log,
        args.out,
        args.min_main_items,
        args.min_readable_items,
        args.min_candidate_items,
        args.source_patrol_attempts,
        args.min_source_patrol_attempts,
        args.source_config,
        args.source_patrol_seen,
        args.discovery_attempts,
        args.allow_low_output,
        args.min_discovery_attempts_per_required_set,
    )
    _print({"status": "success", "out": args.out, **stats}, args.json)
    return 0


def command_normalize_items(args: argparse.Namespace) -> int:
    count = normalize_research_items(args.input, args.out)
    _print({"status": "success", "input": args.input, "out": args.out, "items": count}, args.json)
    return 0


def command_write_items(args: argparse.Namespace) -> int:
    stats = write_research_items(args.run_id, args.db, args.input)
    _print({"status": "success", "run_id": args.run_id, "db": args.db, "input": args.input, **stats}, args.json)
    return 0

def command_recover(args: argparse.Namespace) -> int:
    if args.mode == "release-locks":
        count = recover_release_locks(args.db, args.run_id, args.stale_minutes)
        key = "released"
    elif args.mode == "retry-failed":
        count = recover_retry_failed(args.db, args.run_id)
        key = "retried"
    else:
        raise ValueError(f"unsupported recovery mode: {args.mode}")
    _print({"status": "success", "run_id": args.run_id, key: count, "db": args.db}, args.json)
    return 0


def status_payload(db: str) -> dict:
    initialize_database(db)
    with connect(db) as conn:
        total_runs = conn.execute("SELECT COUNT(*) FROM pipeline_runs").fetchone()[0]
        failed_runs = conn.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status = 'failed'").fetchone()[0]
        running_runs = conn.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status = 'running'").fetchone()[0]
        failed_tasks = conn.execute("SELECT COUNT(*) FROM pipeline_tasks WHERE status = 'failed'").fetchone()[0]
        running_tasks = conn.execute("SELECT COUNT(*) FROM pipeline_tasks WHERE status = 'running'").fetchone()[0]
        latest = conn.execute(
            """
            SELECT run_id, pipeline_name, status, started_at, finished_at
            FROM pipeline_runs
            ORDER BY started_at DESC
            LIMIT 1
            """
        ).fetchone()
    return {
        "status": "success",
        "db": db,
        "total_runs": total_runs,
        "failed_runs": failed_runs,
        "running_runs": running_runs,
        "failed_tasks": failed_tasks,
        "running_tasks": running_tasks,
        "failure_rate": round(failed_runs / total_runs, 4) if total_runs else 0.0,
        "latest_run": {
            "run_id": latest[0],
            "pipeline_name": latest[1],
            "status": latest[2],
            "started_at": latest[3],
            "finished_at": latest[4],
        }
        if latest
        else None,
    }


def command_status(args: argparse.Namespace) -> int:
    _print(status_payload(args.db), args.json)
    return 0


def command_ingest(args: argparse.Namespace) -> int:
    count, _ = ingest_records(args.input, args.db, args.run_id or f"{Path(args.input).stem}-ingest", args.out)
    _print({"status": "success", "records": count, "input": args.input, "db": args.db, "out": args.out}, args.json)
    return 0


def command_source_sweep(args: argparse.Namespace) -> int:
    if not _require_discovery_depth_pass(args.run_id, args.allow_before_discovery, args.json):
        return 2
    stats = run_source_sweep(
        args.run_id,
        args.date_text,
        args.out,
        args.config,
        args.manual_results,
        args.run_log,
        args.attempts_out,
        args.include_official,
        args.domain,
    )
    _print(
        {
            "status": "success",
            "run_id": args.run_id,
            "out": args.out,
            "run_log": args.run_log,
            "attempts_out": args.attempts_out,
            **stats,
        },
        args.json,
    )
    return 0


def command_discovery_attempts(args: argparse.Namespace) -> int:
    stats = build_discovery_attempts(
        args.run_id,
        args.date,
        args.date_text,
        args.out,
        args.config,
        args.query_set,
        args.date_text_alt,
    )
    _print({"status": "success", "run_id": args.run_id, **stats}, args.json)
    return 0


def command_source_patrol(args: argparse.Namespace) -> int:
    if not _require_discovery_depth_pass(args.run_id, args.allow_before_discovery, args.json):
        return 2
    stats = run_source_patrol(
        args.run_id,
        args.date,
        args.date_text,
        args.out,
        args.attempts_out,
        args.seen_out,
        args.config,
        args.domain,
        args.max_items_per_source,
        args.max_entrypoints_per_source,
        args.max_follow_links_per_source,
        args.workers,
        args.deadline_seconds,
        args.timeout,
        args.user_agent,
        args.proxy,
        firecrawl_api_key=getattr(args, "firecrawl_api_key", None),
        no_firecrawl=getattr(args, "no_firecrawl", False),
        firecrawl_budget=getattr(args, "firecrawl_budget", 200),
        fetch_route_config=getattr(args, "fetch_route_config", None),
    )
    _print({"status": "success", "run_id": args.run_id, **stats}, args.json)
    return 0


def command_build_source_fetch_routes(args: argparse.Namespace) -> int:
    stats = build_source_fetch_routes(args.attempts, args.out)
    _print({"status": "success", "attempts": args.attempts, **stats}, args.json)
    return 0


def command_resolve_attempts(args: argparse.Namespace) -> int:
    stats = resolve_attempts(args.attempts, args.resolutions, args.out)
    _print({"status": "success", "attempts": args.attempts, "resolutions": args.resolutions, "out": args.out, **stats}, args.json)
    return 0


def command_resolve_discovery_attempts(args: argparse.Namespace) -> int:
    stats = resolve_discovery_attempts(args.attempts, args.resolutions, args.out)
    _print({"status": "success", "attempts": args.attempts, "resolutions": args.resolutions, "out": args.out, **stats}, args.json)
    return 0


def command_record_open_search_results(args: argparse.Namespace) -> int:
    stats = record_open_search_results(
        args.input,
        args.run_id,
        args.results_out,
        args.resolutions_out,
        args.source_config,
    )
    _print({"status": "success", **stats}, args.json)
    return 0


def command_open_search(args: argparse.Namespace) -> int:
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
    _print({"status": "success", **stats}, args.json)
    return 0


def command_fetch_articles(args: argparse.Namespace) -> int:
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
    _print(
        {
            "status": "success",
            "run_id": args.run_id,
            "input": args.input,
            "out": args.out,
            "html_dir": args.html_dir,
            "count": count,
            "failures": failures,
        },
        args.json,
    )
    return 0


def command_extract_articles(args: argparse.Namespace) -> int:
    count, skipped = extract_articles(
        args.run_id,
        args.input,
        args.out,
        args.min_text_length,
        args.failures_out,
        args.text_dir,
    )
    _print(
        {
            "status": "success",
            "run_id": args.run_id,
            "input": args.input,
            "out": args.out,
            "count": count,
            "skipped": skipped,
        },
        args.json,
    )
    return 0


def command_social_watchlist(args: argparse.Namespace) -> int:
    rows = flatten_accounts(args.config, args.watchlist)
    if args.json:
        _print({"status": "success", "accounts": len(rows), "rows": rows}, True)
        return 0
    for row in rows:
        print(f"{row['watchlist']}\t@{row['handle']}\t{row['category']}\t{row['priority']}")
    return 0

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default="data/intel.db")
    common.add_argument("--json", action="store_true")

    parser = argparse.ArgumentParser(prog="foi", description="Family Office Intel unified CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-db", parents=[common])
    init_parser.set_defaults(func=command_init_db)

    research_brief_parser = subparsers.add_parser("research-brief", parents=[common])
    research_brief_parser.add_argument("--input", required=True)
    research_brief_parser.add_argument("--date", required=True)
    research_brief_parser.add_argument("--out", required=True)
    research_brief_parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    research_brief_parser.set_defaults(func=command_research_brief)

    research_candidates_parser = subparsers.add_parser("research-candidates", parents=[common])
    research_candidates_parser.add_argument("--input", required=True)
    research_candidates_parser.add_argument("--date", required=True)
    research_candidates_parser.add_argument("--out", required=True)
    research_candidates_parser.add_argument("--min-score", type=int, default=3)
    research_candidates_parser.set_defaults(func=command_research_candidates)

    candidate_map_parser = subparsers.add_parser("candidate-map", parents=[common])
    candidate_map_parser.add_argument("--input", required=True)
    candidate_map_parser.add_argument("--date", required=True)
    candidate_map_parser.add_argument("--out", required=True)
    candidate_map_parser.add_argument("--min-score", type=int, default=1)
    candidate_map_parser.set_defaults(func=command_candidate_map)

    discovery_depth_parser = subparsers.add_parser("check-discovery-depth", parents=[common])
    discovery_depth_parser.add_argument("--candidate-map", required=True)
    discovery_depth_parser.add_argument("--out", required=True)
    discovery_depth_parser.add_argument("--min-candidates", type=int, default=25)
    discovery_depth_parser.add_argument("--min-query-sets", type=int, default=8)
    discovery_depth_parser.add_argument("--min-opened-urls", type=int, default=8)
    discovery_depth_parser.add_argument("--min-second-hop", type=int, default=4)
    discovery_depth_parser.add_argument("--min-unconfigured-sources", type=int, default=3)
    discovery_depth_parser.add_argument("--min-non-literal-queries", type=int, default=5)
    discovery_depth_parser.add_argument("--min-rejected-with-reason", type=int, default=5)
    discovery_depth_parser.add_argument("--min-hard-news-candidates", type=int, default=3)
    discovery_depth_parser.add_argument("--min-research-observation-candidates", type=int, default=2)
    discovery_depth_parser.set_defaults(func=command_check_discovery_depth)

    open_coverage_parser = subparsers.add_parser("check-open-search-coverage", parents=[common])
    open_coverage_parser.add_argument("--input", required=True)
    open_coverage_parser.add_argument("--out", required=True)
    open_coverage_parser.add_argument("--min-records", type=int, default=25)
    open_coverage_parser.add_argument("--min-adopted", type=int, default=15)
    open_coverage_parser.add_argument("--min-query-sets", type=int, default=8)
    open_coverage_parser.add_argument("--min-unconfigured-domains", type=int, default=3)
    open_coverage_parser.add_argument("--min-opened-urls", type=int, default=8)
    open_coverage_parser.add_argument("--min-rejected-with-reason", type=int, default=5)
    open_coverage_parser.add_argument("--min-hard-news", type=int, default=3)
    open_coverage_parser.add_argument("--min-research-observation", type=int, default=2)
    open_coverage_parser.set_defaults(func=command_check_open_search_coverage)

    validate_dates_parser = subparsers.add_parser("validate-dates", parents=[common])
    validate_dates_parser.add_argument("--input", required=True)
    validate_dates_parser.add_argument("--date", required=True)
    validate_dates_parser.add_argument("--out", required=True)
    validate_dates_parser.set_defaults(func=command_validate_dates)

    editorial_gate_parser = subparsers.add_parser("editorial-gate", parents=[common])
    editorial_gate_parser.add_argument("--input", required=True)
    editorial_gate_parser.add_argument("--out", required=True)
    editorial_gate_parser.set_defaults(func=command_editorial_gate)

    check_quality_parser = subparsers.add_parser("check-brief-quality", parents=[common])
    check_quality_parser.add_argument("--gated-candidates", required=True)
    check_quality_parser.add_argument("--run-log", required=True)
    check_quality_parser.add_argument("--out", required=True)
    check_quality_parser.add_argument("--min-main-items", type=int, default=4)
    check_quality_parser.add_argument("--min-readable-items", type=int, default=12)
    check_quality_parser.add_argument("--min-candidate-items", type=int, default=25)
    check_quality_parser.add_argument("--source-patrol-attempts")
    check_quality_parser.add_argument("--min-source-patrol-attempts", type=int, default=1)
    check_quality_parser.add_argument("--source-config", default="configs/source_weights.yaml")
    check_quality_parser.add_argument("--source-patrol-seen")
    check_quality_parser.add_argument("--discovery-attempts")
    check_quality_parser.add_argument("--min-discovery-attempts-per-required-set", type=int, default=1)
    check_quality_parser.add_argument("--allow-low-output", action="store_true")
    check_quality_parser.set_defaults(func=command_check_brief_quality)

    normalize_items_parser = subparsers.add_parser("normalize-items", parents=[common])
    normalize_items_parser.add_argument("--input", required=True)
    normalize_items_parser.add_argument("--out", required=True)
    normalize_items_parser.set_defaults(func=command_normalize_items)

    write_items_parser = subparsers.add_parser("write-items", parents=[common])
    write_items_parser.add_argument("--run-id", required=True)
    write_items_parser.add_argument("--input", required=True)
    write_items_parser.set_defaults(func=command_write_items)

    recover_parser = subparsers.add_parser("recover", parents=[common])
    recover_parser.add_argument("--run-id", required=True)
    recover_parser.add_argument("--mode", choices=["release-locks", "retry-failed"], default="release-locks")
    recover_parser.add_argument("--stale-minutes", type=int, default=30)
    recover_parser.set_defaults(func=command_recover)

    status_parser = subparsers.add_parser("status", parents=[common])
    status_parser.set_defaults(func=command_status)

    ingest_parser = subparsers.add_parser("ingest", parents=[common])
    ingest_parser.add_argument("--input", required=True)
    ingest_parser.add_argument("--run-id")
    ingest_parser.add_argument("--out")
    ingest_parser.set_defaults(func=command_ingest)

    source_sweep_parser = subparsers.add_parser("source-sweep", parents=[common])
    source_sweep_parser.add_argument("--run-id", required=True)
    source_sweep_parser.add_argument("--date-text", required=True)
    source_sweep_parser.add_argument("--out", required=True)
    source_sweep_parser.add_argument("--config", default="configs/source_weights.yaml")
    source_sweep_parser.add_argument("--manual-results")
    source_sweep_parser.add_argument("--run-log")
    source_sweep_parser.add_argument("--attempts-out")
    source_sweep_parser.add_argument("--include-official", action="store_true", default=True)
    source_sweep_parser.add_argument("--vertical-only", action="store_false", dest="include_official")
    source_sweep_parser.add_argument("--domain", action="append")
    source_sweep_parser.add_argument("--allow-before-discovery", action="store_true", help=argparse.SUPPRESS)
    source_sweep_parser.set_defaults(func=command_source_sweep)

    discovery_attempts_parser = subparsers.add_parser("discovery-attempts", parents=[common])
    discovery_attempts_parser.add_argument("--run-id", required=True)
    discovery_attempts_parser.add_argument("--date", required=True)
    discovery_attempts_parser.add_argument("--date-text", required=True)
    discovery_attempts_parser.add_argument("--date-text-alt")
    discovery_attempts_parser.add_argument("--out", required=True)
    discovery_attempts_parser.add_argument("--config", default="configs/discovery_queries.yaml")
    discovery_attempts_parser.add_argument("--query-set", action="append")
    discovery_attempts_parser.set_defaults(func=command_discovery_attempts)

    source_patrol_parser = subparsers.add_parser("source-patrol", parents=[common])
    source_patrol_parser.add_argument("--run-id", required=True)
    source_patrol_parser.add_argument("--date", required=True)
    source_patrol_parser.add_argument("--date-text", required=True)
    source_patrol_parser.add_argument("--out", required=True)
    source_patrol_parser.add_argument("--attempts-out", required=True)
    source_patrol_parser.add_argument("--seen-out")
    source_patrol_parser.add_argument("--config", default="configs/source_weights.yaml")
    source_patrol_parser.add_argument("--domain", action="append")
    source_patrol_parser.add_argument("--max-items-per-source", type=int, default=100)
    source_patrol_parser.add_argument("--max-entrypoints-per-source", type=int, default=5)
    source_patrol_parser.add_argument("--max-follow-links-per-source", type=int, default=20)
    source_patrol_parser.add_argument("--workers", type=int, default=8)
    source_patrol_parser.add_argument("--deadline-seconds", type=int)
    source_patrol_parser.add_argument("--timeout", type=int, default=15)
    source_patrol_parser.add_argument("--allow-before-discovery", action="store_true", help=argparse.SUPPRESS)
    source_patrol_parser.add_argument(
        "--user-agent",
        default="FamilyOfficeIntelBot/0.1 (+local source patrol; respects paywalls)",
    )
    source_patrol_parser.add_argument("--proxy")
    source_patrol_parser.add_argument("--firecrawl-api-key", default=os.environ.get("FIRECRAWL_API_KEY"), help="Firecrawl API key (or set FIRECRAWL_API_KEY env var)")
    source_patrol_parser.add_argument("--no-firecrawl", action="store_true", help="Disable Firecrawl fallback entirely")
    source_patrol_parser.add_argument("--firecrawl-budget", type=int, default=200, help="Max Firecrawl calls per run (default: 200)")
    source_patrol_parser.add_argument("--fetch-route-config", default="configs/source_fetch_routes.yaml", help="Persisted requests/Firecrawl source routing; missing file uses legacy requests-first fallback")
    source_patrol_parser.set_defaults(func=command_source_patrol)

    fetch_routes_parser = subparsers.add_parser("build-source-fetch-routes", parents=[common])
    fetch_routes_parser.add_argument("--attempts", required=True)
    fetch_routes_parser.add_argument("--out", required=True)
    fetch_routes_parser.set_defaults(func=command_build_source_fetch_routes)

    resolve_attempts_parser = subparsers.add_parser("resolve-attempts", parents=[common])
    resolve_attempts_parser.add_argument("--attempts", required=True)
    resolve_attempts_parser.add_argument("--resolutions", required=True)
    resolve_attempts_parser.add_argument("--out", required=True)
    resolve_attempts_parser.set_defaults(func=command_resolve_attempts)

    resolve_discovery_parser = subparsers.add_parser("resolve-discovery-attempts", parents=[common])
    resolve_discovery_parser.add_argument("--attempts", required=True)
    resolve_discovery_parser.add_argument("--resolutions", required=True)
    resolve_discovery_parser.add_argument("--out", required=True)
    resolve_discovery_parser.set_defaults(func=command_resolve_discovery_attempts)

    record_open_parser = subparsers.add_parser("record-open-search-results", parents=[common])
    record_open_parser.add_argument("--input", required=True)
    record_open_parser.add_argument("--run-id", required=True)
    record_open_parser.add_argument("--results-out", required=True)
    record_open_parser.add_argument("--resolutions-out", required=True)
    record_open_parser.add_argument("--source-config", default="configs/source_weights.yaml")
    record_open_parser.set_defaults(func=command_record_open_search_results)

    open_search_parser = subparsers.add_parser("open-search", parents=[common])
    open_search_parser.add_argument("--run-id", required=True)
    open_search_parser.add_argument("--date", required=True)
    open_search_parser.add_argument("--date-text", required=True)
    open_search_parser.add_argument("--date-text-alt")
    open_search_parser.add_argument("--provider", choices=["codex", "firecrawl"], default="codex")
    open_search_parser.add_argument("--out", required=True)
    open_search_parser.add_argument("--config", default="configs/discovery_queries.yaml")
    open_search_parser.add_argument("--query-set", action="append")
    open_search_parser.add_argument("--limit-per-query", type=int, default=5)
    open_search_parser.add_argument("--max-queries", type=int)
    open_search_parser.add_argument("--failures-out")
    open_search_parser.add_argument("--source-config", default="configs/source_weights.yaml")
    open_search_parser.add_argument("--firecrawl-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    open_search_parser.add_argument("--rate-limit-seconds", type=float, default=0.0)
    open_search_parser.add_argument("--request-timeout", type=int, default=45)
    open_search_parser.add_argument("--read-adopted-limit", type=int, default=25)
    open_search_parser.add_argument("--user-agent", default=os.environ.get("FOI_USER_AGENT", "FamilyOfficeIntelBot/0.1 (+local research; respects paywalls)"))
    open_search_parser.add_argument("--proxy", default=os.environ.get("FOI_PROXY"))
    open_search_parser.add_argument("--firecrawl-scrape-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    open_search_parser.add_argument("--firecrawl-scrape-timeout-ms", type=int, default=30000)
    open_search_parser.set_defaults(func=command_open_search)

    fetch_articles_parser = subparsers.add_parser("fetch-articles", parents=[common])
    fetch_articles_parser.add_argument("--run-id", required=True)
    fetch_articles_parser.add_argument("--input", required=True)
    fetch_articles_parser.add_argument("--out", required=True)
    fetch_articles_parser.add_argument("--html-dir", required=True)
    fetch_articles_parser.add_argument("--timeout", type=int, default=20)
    fetch_articles_parser.add_argument("--limit", type=int)
    fetch_articles_parser.add_argument("--failures-out")
    fetch_articles_parser.add_argument("--user-agent", default=os.environ.get("FOI_USER_AGENT", "FamilyOfficeIntelBot/0.1 (+local research; respects paywalls)"))
    fetch_articles_parser.add_argument("--rate-limit-seconds", type=float, default=0.0)
    fetch_articles_parser.add_argument("--proxy", default=os.environ.get("FOI_PROXY"))
    fetch_articles_parser.add_argument("--cached-content")
    fetch_articles_parser.add_argument("--firecrawl-api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    fetch_articles_parser.add_argument("--no-firecrawl", action="store_true")
    fetch_articles_parser.add_argument("--firecrawl-timeout-ms", type=int, default=30000)
    fetch_articles_parser.add_argument("--max-content-chars", type=int, default=5_000_000)
    fetch_articles_parser.set_defaults(func=command_fetch_articles)

    extract_articles_parser = subparsers.add_parser("extract-articles", parents=[common])
    extract_articles_parser.add_argument("--run-id", required=True)
    extract_articles_parser.add_argument("--input", required=True)
    extract_articles_parser.add_argument("--out", required=True)
    extract_articles_parser.add_argument("--min-text-length", type=int, default=500)
    extract_articles_parser.add_argument("--failures-out")
    extract_articles_parser.add_argument("--text-dir")
    extract_articles_parser.set_defaults(func=command_extract_articles)

    social_watchlist_parser = subparsers.add_parser("social-watchlist", parents=[common])
    social_watchlist_parser.add_argument("--config", default="configs/social_watchlist.yaml")
    social_watchlist_parser.add_argument("--watchlist")
    social_watchlist_parser.set_defaults(func=command_social_watchlist)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
