from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from tools.common.jsonl import read_jsonl
from tools.init_db import init_db
from tools.build_profile import build_profile
from tools.check_brief_quality import check_brief_quality
from tools.common.db import connect, initialize_database
from tools.ingest import ingest_records
from tools.editorial_gate import apply_editorial_gate
from tools.normalize_research_items import normalize_research_items
from tools.recover import recover_release_locks, recover_retry_failed
from tools.research_candidates import build_research_candidates
from tools.render_research_brief import render_research_brief
from tools.resolve_attempts import resolve_attempts
from tools.search_news import run_search
from tools.social_watchlist import flatten_accounts
from tools.source_sweep import run_source_sweep
from tools.validate_research_dates import validate_research_dates
from tools.verify_claim import verify_claims
from tools.write_research_items import write_research_items


def _print(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return
    print(" ".join(f"{key}={value}" for key, value in payload.items()))


def _default_run_id(suffix: str) -> str:
    return f"{date.today().isoformat()}-{suffix}"


def _search_failure_excerpt(path: Path, limit: int = 8) -> list[str]:
    if not path.exists():
        return []
    excerpts = []
    for record in read_jsonl(path):
        query = record.get("query") or ""
        error = record.get("error") or ""
        excerpts.append(f"- query: {query}\n  error: {error}")
        if len(excerpts) >= limit:
            break
    return excerpts


def _write_strict_daily_run_log(
    path: Path,
    *,
    run_id: str,
    date_value: str,
    primary_source: str,
    primary_query_set: str,
    primary_count: int,
    primary_failures: int,
    primary_failures_path: Path,
    fallback_used: bool,
    fallback_source: str | None,
    fallback_count: int,
    fallback_failures: int,
    search_path: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    failure_excerpt = "\n".join(_search_failure_excerpt(primary_failures_path)) or "无"
    fallback_line = f"fallback source: {fallback_source}" if fallback_used else "fallback source: 未触发"
    reason = "primary_search_failed_or_empty" if fallback_used else "primary_search_sufficient"
    path.write_text(
        "\n".join(
            [
                f"# {date_value} strict-daily run log",
                "",
                "## 搜索编排",
                "",
                f"- run_id: `{run_id}`",
                f"- primary source: {primary_source}",
                f"- primary query_set: {primary_query_set}",
                f"- primary count: {primary_count}",
                f"- primary failures: {primary_failures}",
                f"- fallback used: {str(fallback_used).lower()}",
                f"- {fallback_line}",
                f"- fallback count: {fallback_count}",
                f"- fallback failures: {fallback_failures}",
                f"- selected search_results: `{search_path}`",
                f"- decision: {reason}",
                "",
                "## primary failures 摘要",
                "",
                failure_excerpt,
                "",
                "## source boundary 结论",
                "",
                "- 配置源和 registry 是优先级，不是来源围栏。",
                "- 本地工具化搜索默认只使用 RSS；开放 web/manual 搜索由 agent 执行并落 JSONL。",
                "- 当任一搜索源失败或返回 0 条时，strict-daily 必须降级到 RSS/open/manual 路径。",
                "- 本日志只记录工具化搜索链路；人工 open web fallback 仍应在研究员执行记录中追加 query、域名和采用/剔除理由。",
                "",
            ]
        ),
        encoding="utf-8",
    )


def command_init_db(args: argparse.Namespace) -> int:
    init_db(args.db)
    _print({"status": "success", "db": args.db}, args.json)
    return 0


def command_review_claims(args: argparse.Namespace) -> int:
    run_id = args.run_id or _default_run_id("claim-review")
    out = args.out or f"data/review_queue/{run_id}.claim_review.md"
    count = verify_claims(run_id, args.db, args.claim_status, out)
    _print({"status": "success", "run_id": run_id, "claims": count, "out": out, "db": args.db}, args.json)
    return 0


def command_research_brief(args: argparse.Namespace) -> int:
    payload = render_research_brief(args.input, args.date, args.out, args.format)
    _print({"status": "success", "out": args.out, **payload}, args.json)
    return 0


def command_research_candidates(args: argparse.Namespace) -> int:
    count = build_research_candidates(args.input, args.date, args.out, args.min_score)
    _print({"status": "success", "input": args.input, "out": args.out, "date": args.date, "candidates": count}, args.json)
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
    stats = check_brief_quality(args.gated_candidates, args.run_log, args.out, args.min_main_items)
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


def command_run_strict_daily(args: argparse.Namespace) -> int:
    run_id = args.run_id or f"{args.date}-strict-daily"
    out_dir = Path(args.out_dir)
    search_out = out_dir / "raw" / "search_results" / f"{args.date}.{run_id}.search_results.jsonl"
    primary_failures_out = Path(f"{search_out}.failures.jsonl")
    fallback_failures_out = Path(f"{search_out}.fallback-rss.failures.jsonl")
    run_log_out = out_dir / "run_logs" / f"{run_id}.run_log.md"
    candidates_out = out_dir / "processed" / "research_briefs" / f"{args.date}.{run_id}.candidates.jsonl"
    validated_out = out_dir / "processed" / "research_briefs" / f"{args.date}.{run_id}.validated_candidates.jsonl"
    gated_out = out_dir / "processed" / "research_briefs" / f"{args.date}.{run_id}.gated_candidates.jsonl"
    items_out = out_dir / "processed" / "research_items" / f"{args.date}.{run_id}.items.jsonl"
    report_out = out_dir / "reports" / "daily" / f"{args.date}.strict_research_brief.md"

    if args.search_input:
        search_path = args.search_input
        search_source = "provided"
        search_fallback_used = False
        primary_count = primary_failures = fallback_count = fallback_failures = 0
    else:
        search_path = str(search_out)
        primary_count, primary_failures = run_search(
            run_id,
            args.query_set,
            args.source,
            search_path,
            args.limit,
            failures_out=str(primary_failures_out),
            since=args.since,
            max_queries=args.max_queries,
            request_timeout=args.request_timeout,
            date_value=args.date_text or args.date,
        )
        search_source = args.source
        search_fallback_used = False
        fallback_count = 0
        fallback_failures = 0
        if primary_count == 0 or primary_failures > 0:
            fallback_count, fallback_failures = run_search(
                run_id,
                args.query_set,
                "rss",
                str(search_out),
                args.limit,
                failures_out=str(fallback_failures_out),
                since=args.since,
                max_queries=args.max_queries,
                request_timeout=args.request_timeout,
                date_value=args.date_text or args.date,
            )
            search_fallback_used = True
            if fallback_count > 0:
                search_source = "rss"
        _write_strict_daily_run_log(
            run_log_out,
            run_id=run_id,
            date_value=args.date,
            primary_source=args.source,
            primary_query_set=args.query_set,
            primary_count=primary_count,
            primary_failures=primary_failures,
            primary_failures_path=primary_failures_out,
            fallback_used=search_fallback_used,
            fallback_source="rss" if search_fallback_used else None,
            fallback_count=fallback_count,
            fallback_failures=fallback_failures,
            search_path=search_path,
        )

    candidate_count = build_research_candidates(search_path, args.date, str(candidates_out), args.min_score)
    date_stats = validate_research_dates(str(candidates_out), args.date, str(validated_out))
    gate_stats = apply_editorial_gate(str(validated_out), str(gated_out))
    item_count = normalize_research_items(str(gated_out), str(items_out))
    write_stats = write_research_items(run_id, args.db, str(items_out))
    brief_stats = render_research_brief(str(gated_out), args.date, str(report_out), "markdown")
    _print(
        {
            "status": "success",
            "run_id": run_id,
            "date": args.date,
            "search_results": search_path,
            "search_source": search_source,
            "search_fallback_used": search_fallback_used,
            "search_primary_count": primary_count,
            "search_primary_failures": primary_failures,
            "search_fallback_count": fallback_count,
            "search_fallback_failures": fallback_failures,
            "run_log": str(run_log_out) if not args.search_input else None,
            "candidates_path": str(candidates_out),
            "validated_candidates": str(validated_out),
            "gated_candidates": str(gated_out),
            "items_path": str(items_out),
            "report": str(report_out),
            "candidates": candidate_count,
            "items": item_count,
            "date_eligible_for_daily_main": date_stats["eligible_for_daily_main"],
            "eligible_for_daily_main": gate_stats["editorial_main"],
            "background_or_mismatch": gate_stats["editorial_background"],
            "db_items": write_stats["items"],
            "kept_count": brief_stats["kept_count"],
        },
        args.json,
    )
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
        backlog = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE review_status = 'needs_human_review'"
        ).fetchone()[0]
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
        "sensitive_claim_backlog": backlog,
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


def command_resolve_attempts(args: argparse.Namespace) -> int:
    stats = resolve_attempts(args.attempts, args.resolutions, args.out)
    _print({"status": "success", "attempts": args.attempts, "resolutions": args.resolutions, "out": args.out, **stats}, args.json)
    return 0


def command_social_watchlist(args: argparse.Namespace) -> int:
    rows = flatten_accounts(args.config, args.watchlist)
    if args.json:
        _print({"status": "success", "accounts": len(rows), "rows": rows}, True)
        return 0
    for row in rows:
        print(f"{row['watchlist']}\t@{row['handle']}\t{row['category']}\t{row['priority']}")
    return 0


def command_build_profile(args: argparse.Namespace) -> int:
    data = build_profile(args.entity_id, args.db, args.include_sensitive, args.format, args.output)
    _print(
        {
            "status": "success",
            "entity_id": args.entity_id,
            "events": len(data["events"]),
            "output": args.output,
            "db": args.db,
        },
        args.json,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default="data/intel.db")
    common.add_argument("--json", action="store_true")

    parser = argparse.ArgumentParser(prog="foi", description="Family Office Intel unified CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-db", parents=[common])
    init_parser.set_defaults(func=command_init_db)

    run_parser = subparsers.add_parser("run")
    run_sub = run_parser.add_subparsers(dest="run_command", required=True)
    strict_daily_parser = run_sub.add_parser("strict-daily", parents=[common])
    strict_daily_parser.add_argument("--date", required=True)
    strict_daily_parser.add_argument("--date-text")
    strict_daily_parser.add_argument("--run-id")
    strict_daily_parser.add_argument("--search-input")
    strict_daily_parser.add_argument("--out-dir", default="data")
    strict_daily_parser.add_argument("--query-set", default="batch0_family_capital_ecosystem_en,vertical_source_sweep_en,date_anchor_en,vertical_sources_en,personnel_en,succession_governance_en,family_dispute_inheritance_en,structure_en,risk_en,trust_estate_structure_en,ownership_control_en")
    strict_daily_parser.add_argument("--source", default="rss")
    strict_daily_parser.add_argument("--since", default="7d")
    strict_daily_parser.add_argument("--limit", type=int, default=200)
    strict_daily_parser.add_argument("--max-queries", type=int)
    strict_daily_parser.add_argument("--request-timeout", type=int, default=20)
    strict_daily_parser.add_argument("--min-score", type=int, default=5)
    strict_daily_parser.set_defaults(func=command_run_strict_daily)

    review_parser = subparsers.add_parser("review")
    review_sub = review_parser.add_subparsers(dest="review_command", required=True)
    claims_parser = review_sub.add_parser("claims", parents=[common])
    claims_parser.add_argument("--run-id")
    claims_parser.add_argument("--claim-status", default="needs_human_review")
    claims_parser.add_argument("--out")
    claims_parser.set_defaults(func=command_review_claims)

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
    research_candidates_parser.add_argument("--min-score", type=int, default=5)
    research_candidates_parser.set_defaults(func=command_research_candidates)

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
    source_sweep_parser.set_defaults(func=command_source_sweep)

    resolve_attempts_parser = subparsers.add_parser("resolve-attempts", parents=[common])
    resolve_attempts_parser.add_argument("--attempts", required=True)
    resolve_attempts_parser.add_argument("--resolutions", required=True)
    resolve_attempts_parser.add_argument("--out", required=True)
    resolve_attempts_parser.set_defaults(func=command_resolve_attempts)

    social_watchlist_parser = subparsers.add_parser("social-watchlist", parents=[common])
    social_watchlist_parser.add_argument("--config", default="configs/social_watchlist.yaml")
    social_watchlist_parser.add_argument("--watchlist")
    social_watchlist_parser.set_defaults(func=command_social_watchlist)

    profile_parser = subparsers.add_parser("build-profile", parents=[common])
    profile_parser.add_argument("--entity-id", required=True)
    profile_parser.add_argument("--include-sensitive", choices=["none", "reviewed_only", "all_with_warnings"], default="reviewed_only")
    profile_parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    profile_parser.add_argument("--output", required=True)
    profile_parser.set_defaults(func=command_build_profile)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
