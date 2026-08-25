"""The rebuilt, single-path global family-office daily brief pipeline.

There are exactly five stages.  Each stage writes one contract file below
``data/daily_brief/<date>/`` and never reads legacy research tables or state.
The only LLM work is URL discovery, review, fixed-format writing, day-level dedupe review, and structure extraction.
"""
from __future__ import annotations

import json
import re
import os
import signal
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date as Date
from pathlib import Path
from typing import Any

from tools.brief_body import assess_body, canonical_url, html_to_article_text, markdown_to_article_text, publisher_name
from tools.daily_brief_contract import ContractError, validate_article_body, validate_discovery_url, validate_reviewed_article
from tools.brief_fetch import fetch
from tools.common.jsonl import append_jsonl, read_jsonl, write_jsonl
from tools.common.text import stable_id
from tools.brief_publish import publish


STAGES = ("discovery", "fetch", "review", "writing", "dedupe", "structure", "publish")
RERUNNABLE_STAGES = STAGES[2:]
STAGE_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "review": (
        "reviewed_articles.jsonl", "review_rejections.jsonl", "review_workstation",
    ),
    "writing": (
        "detail_briefs.jsonl", "writing_rejections.jsonl", "writing_attempts.jsonl",
        "writing_workstation",
    ),
    "dedupe": (
        "slate.json", "dedupe_decisions.json", "dedupe_report.json", "publish_queue.jsonl",
        "dedupe_attempts.jsonl", "dedupe_workstation", "covers",
    ),
    "structure": (
        "event_structures.jsonl", "structure_rejections.jsonl", "structure_attempts.jsonl",
        "structure_workstations",
    ),
    # Keep the final ledger and per-item receipts in place so publish can resume
    # after an interruption.  Move each reconciliation snapshot into the rerun
    # backup so every remote cleanup decision remains auditable.
    "publish": ("publish_reconciliation.json",),
}
REVIEW_WORKERS = int(os.environ.get("FOI_REVIEW_WORKERS", "20"))
WRITING_WORKERS = 10
STRUCTURE_WORKERS = int(os.environ.get("FOI_STRUCTURE_WORKERS", "10"))
FETCH_WORKERS = 8
DISCOVERY_ROUNDS = 1
DISCOVERY_WORKSTATIONS = (
    """中国大陆：政策、监管与司法。优先发现影响家族财富、家族企业、超高净值人群或跨境财富结构的中国大陆正式政策、监管执法和司法动态。重点检索财政部、国家税务总局、人民银行、金融监管总局、证监会、外汇局、民政部、法院及地方金融管理部门；可用域名包括 mof.gov.cn、chinatax.gov.cn、pbc.gov.cn、nfsa.gov.cn、csrc.gov.cn、safe.gov.cn。必须覆盖的中文概念包括：离岸信托、家族信托、个人所得税、税务居民、跨境资产、实际控制人、境外实体、财富传承、慈善信托、监管公告。官方材料不足时，可补充当日律所、税所、金融机构对同类政策的专业解读，但仍只返回真实文章 URL。""",
    """中国大陆：家族财富与商业生态。专注中国大陆的家族企业、家族办公室、信托、私人银行、财富管理、传承治理、慈善基金会及其专业服务生态；搜索中文报道、机构公告和当日专业解读，不要只搜索标题中含“家族办公室”的文章。重点概念包括：家族财富、家族企业、私人财富、财富管理、家族治理、传承、受益所有人、信托、慈善、跨境配置。""",
    """香港、新加坡及亚洲跨境。覆盖香港、新加坡、日本及其他亚洲财富中心的家办设立、迁移、监管、信托税务、家族企业、投资和专业服务动态；特别关注与中国内地之间的跨境财富安排。""",
    """北美。覆盖美国、加拿大的家办、家族企业、投资配置、继承与诉讼、税务和监管动态；使用英文公开新闻、官方机构及专业服务来源。""",
    """欧洲、英国与瑞士。覆盖英国、瑞士、欧盟及欧洲其他司法辖区的家办、财富结构、税务、信托、投资、传承、监管与区域生态动态。""",
    """中东、阿联酋及新兴财富中心。覆盖阿联酋、沙特及其他中东和新兴财富中心的家办政策、落地、投资、财富管理、监管与生态变化。""",
    """全球补漏。搜索前六个工位可能遗漏的当天全球重大家办、家族企业、慈善、机构人事、交易、研究报告或跨区域事件；优先选择具有明确家办或家族财富关系的原始报道。""",
)
DEFAULT_SEARCH_WORKERS = len(DISCOVERY_WORKSTATIONS)
DISCOVERY_MIN_URLS = 30
DISCOVERY_MAX_URLS = 40
DISCOVERY_MAX_ATTEMPTS = 2  # infra-only rediscovery budget (timeout/429/concurrency)
DISCOVERY_CODEX_TIMEOUT_SECONDS = 600
# Minimum live-search actions before an empty workstation may claim "no results".
# Below this, empty output is treated as early_stop and retried with a stronger note.
DISCOVERY_MIN_SEARCH_ATTEMPTS = int(os.environ.get("FOI_DISCOVERY_MIN_SEARCH_ATTEMPTS", "10"))
# Stagger parallel discovery workers to reduce live-search / provider stampedes.
DISCOVERY_WORKER_STAGGER_SECONDS = float(os.environ.get("FOI_DISCOVERY_STAGGER_SECONDS", "15"))
# Keep enough CLI output to diagnose empty successful exits without huge logs.
CODEX_OUTPUT_TAIL_CHARS = 8000
MAX_ATTEMPTS = 3
CODEX_TIMEOUT_SECONDS = 300
WRITING_CODEX_TIMEOUT_SECONDS = 900


def _log(message: str) -> None:
    """Line-buffered progress for daemon logs."""
    print(message, flush=True)


@dataclass(frozen=True)
class Paths:
    root: Path
    date: str

    @property
    def run(self) -> Path: return self.root / "data" / "daily_brief" / self.date
    @property
    def state(self) -> Path: return self.run / "state.json"
    @property
    def discovery(self) -> Path: return self.run / "discovery_urls.jsonl"
    @property
    def bodies(self) -> Path: return self.run / "article_bodies.jsonl"
    @property
    def reviewed(self) -> Path: return self.run / "reviewed_articles.jsonl"
    @property
    def details(self) -> Path: return self.run / "detail_briefs.jsonl"
    @property
    def dedupe_decisions(self) -> Path: return self.run / "dedupe_decisions.json"
    @property
    def structures(self) -> Path: return self.run / "event_structures.jsonl"
    @property
    def raw_html(self) -> Path: return self.run / "raw_html"


def run(
    date: str, *, workspace: str | Path = ".", model: str | None = None, fresh: bool = False,
    search_workers: int = DEFAULT_SEARCH_WORKERS, search_rounds: int = DISCOVERY_ROUNDS,
    rerun_stage: str | None = None, rerun_token: str | None = None,
    stop_after: str | None = None,
) -> dict[str, Any]:
    Date.fromisoformat(date)
    if stop_after not in {None, "discovery", "fetch", "review"}:
        raise ValueError("stop_after must be discovery, fetch, review, or None")
    paths = Paths(Path(workspace).resolve(), date)
    if fresh and rerun_stage:
        raise ValueError("--fresh and --rerun-stage cannot be used together")
    if fresh:
        shutil.rmtree(paths.run, ignore_errors=True)
    paths.run.mkdir(parents=True, exist_ok=True)
    state = _load_state(paths)
    if rerun_stage:
        state = prepare_stage_rerun(paths, rerun_stage, request_token=rerun_token)
    _log(f"[foi] date={date} model={model or '-'} workers={search_workers} rounds={search_rounds} run_dir={paths.run}")
    if not state["stages"]["discovery"]:
        _log("[foi] stage=discovery start")
        _run_discovery(paths, model, search_workers, search_rounds)
        state["stages"]["discovery"] = True
        _save_state(paths, state)
        _log("[foi] stage=discovery done")
    else:
        _log("[foi] stage=discovery skip")
    if stop_after == "discovery":
        return {"state": "partial", "date": date, "run_dir": str(paths.run), "stages": state["stages"]}
    if not state["stages"]["fetch"]:
        _log("[foi] stage=fetch start")
        _run_fetch(paths)
        state["stages"]["fetch"] = True
        _save_state(paths, state)
        _log("[foi] stage=fetch done")
    else:
        _log("[foi] stage=fetch skip")
    if stop_after == "fetch":
        return {"state": "partial", "date": date, "run_dir": str(paths.run), "stages": state["stages"]}
    if not state["stages"]["review"]:
        _log("[foi] stage=review start")
        _run_review(paths, model)
        state["stages"]["review"] = True
        _save_state(paths, state)
        _log("[foi] stage=review done")
    else:
        _log("[foi] stage=review skip")
    if stop_after == "review":
        return {"state": "partial", "date": date, "run_dir": str(paths.run), "stages": state["stages"]}
    if not state["stages"]["writing"]:
        _log("[foi] stage=writing start")
        _run_writing(paths, model)
        state["stages"]["writing"] = True
        _save_state(paths, state)
        _log("[foi] stage=writing done")
    else:
        _log("[foi] stage=writing skip")
    if not state["stages"].get("dedupe"):
        _log("[foi] stage=dedupe start")
        _run_dedupe(paths, model)
        state["stages"]["dedupe"] = True
        _save_state(paths, state)
        _log("[foi] stage=dedupe done")
    else:
        _log("[foi] stage=dedupe skip")
    if not state["stages"].get("structure"):
        _log("[foi] stage=structure start")
        _run_structure(paths, model)
        state["stages"]["structure"] = True
        # If news already published before structure existed, re-run publish to sync entities/events.
        state["stages"]["publish"] = False
        _save_state(paths, state)
        _log("[foi] stage=structure done")
    else:
        _log("[foi] stage=structure skip")
    if not state["stages"]["publish"]:
        _log("[foi] stage=publish start")
        publish(paths.run)
        state["stages"]["publish"] = True
        _save_state(paths, state)
        _log("[foi] stage=publish done")
    else:
        _log("[foi] stage=publish skip")
    _log("[foi] completed")
    return {"state": "completed", "date": date, "run_dir": str(paths.run), "stages": state["stages"]}


def status(date: str, *, workspace: str | Path = ".") -> dict[str, Any]:
    paths = Paths(Path(workspace).resolve(), date)
    state = _load_state(paths)
    def _count(path: Path) -> int:
        if not path.exists():
            return 0
        return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    bodies = list(read_jsonl(paths.bodies)) if paths.bodies.exists() else []
    usable = sum(1 for row in bodies if row.get("body_status") == "usable")
    return {
        **state,
        "run_dir": str(paths.run),
        "counts": {
            "discovery_urls": _count(paths.discovery),
            "article_bodies": len(bodies),
            "usable_bodies": usable,
            "reviewed_articles": _count(paths.reviewed),
            "detail_briefs": _count(paths.details),
            "event_structures": _count(paths.structures),
            "published": _count(paths.run / "published.jsonl"),
            "fetch_failures": _count(paths.run / "fetch_failures.jsonl"),
            "discovery_failures": _count(paths.run / "discovery_failures.jsonl"),
        },
    }


def publish_run(date: str, *, workspace: str | Path = ".") -> dict[str, Any]:
    paths = Paths(Path(workspace).resolve(), date)
    state = _load_state(paths)
    if not state["stages"]["writing"]:
        raise ContractError("writing must complete before publishing")
    if not state["stages"].get("dedupe"):
        raise ContractError("dedupe must complete before publishing")
    if not state["stages"].get("structure"):
        raise ContractError("structure must complete before publishing")
    stats = publish(paths.run)
    state["stages"]["publish"] = True
    _save_state(paths, state)
    return {"state": "published", "date": date, **stats}


def prepare_stage_rerun(
    paths: Paths, stage: str, *, request_token: str | None = None,
) -> dict[str, Any]:
    """Invalidate one stage and its downstream outputs exactly once.

    Files are moved into a request-specific backup before regeneration.  The
    published ledger is copied but retained in place because publish uses it to
    update existing Feishu documents and records instead of creating duplicates.
    """
    if stage not in RERUNNABLE_STAGES:
        allowed = ", ".join(RERUNNABLE_STAGES)
        raise ValueError(f"unsupported rerun stage {stage!r}; choose one of: {allowed}")
    token = request_token or stable_id("rerun", f"{paths.date}:{stage}:{os.urandom(16).hex()}")
    state = _load_state(paths)
    history = list(state.get("rerun_history") or [])
    if any(str(row.get("request_token") or "") == token for row in history if isinstance(row, dict)):
        return state
    stages = state["stages"]
    stage_index = STAGES.index(stage)
    missing_prerequisites = [name for name in STAGES[:stage_index] if not stages.get(name)]
    if missing_prerequisites:
        raise ContractError(
            f"cannot rerun {stage} before prerequisites complete: {', '.join(missing_prerequisites)}"
        )
    if stages.get("publish") and stage != "publish":
        raise ContractError(
            "published date only supports rerunning publish; use rewrite-details for item-level content changes"
        )

    backup_name = f"{stage}_{stable_id('request', token)}"
    backup = paths.run / "rerun_backups" / backup_name
    backup.mkdir(parents=True, exist_ok=True)
    if paths.state.exists() and not (backup / "state.json").exists():
        shutil.copy2(paths.state, backup / "state.json")

    artifacts: list[str] = []
    for downstream_stage in STAGES[stage_index:]:
        for relative in STAGE_ARTIFACTS.get(downstream_stage, ()):
            if relative not in artifacts:
                artifacts.append(relative)
    for relative in artifacts:
        source = paths.run / relative
        destination = backup / relative
        if not source.exists() or destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))

    ledger = paths.run / "published.jsonl"
    if ledger.exists() and not (backup / "published.jsonl").exists():
        shutil.copy2(ledger, backup / "published.jsonl")
    for downstream_stage in STAGES[stage_index:]:
        stages[downstream_stage] = False
    history.append({
        "request_token": token,
        "stage": stage,
        "backup_dir": str(backup.relative_to(paths.run)),
    })
    state["rerun_history"] = history
    _save_state(paths, state)
    _log(f"[foi] rerun stage={stage} backup={backup}")
    return state


def _run_discovery(paths: Paths, model: str | None, workers: int, rounds: int = DISCOVERY_ROUNDS) -> None:
    """Run independent URL-only discovery rounds and dedupe globally."""
    if workers < 1:
        raise ValueError("search_workers must be positive")
    if rounds < 1:
        raise ValueError("search_rounds must be positive")
    unique: dict[str, dict[str, Any]] = {}
    round_summaries = []
    for round_number in range(1, rounds + 1):
        round_rows: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"foi-search-r{round_number}") as executor:
            futures = {
                executor.submit(
                    _discovery_worker,
                    paths,
                    paths.date,
                    model,
                    round_number,
                    index,
                    workers,
                    rounds,
                    stagger_seconds=(index - 1) * DISCOVERY_WORKER_STAGGER_SECONDS,
                ): index
                for index in range(1, workers + 1)
            }
            for future in as_completed(futures):
                worker_number = futures[future]
                run_label = f"round-{round_number}-worker-{worker_number:02d}"
                try:
                    rows = future.result()
                except Exception as exc:  # noqa: BLE001 - isolate one search worker
                    append_jsonl(paths.run / "discovery_failures.jsonl", [{
                        "search_run": run_label,
                        "round": round_number,
                        "worker": worker_number,
                        "error": f"{type(exc).__name__}: {exc}",
                    }])
                    _log(f"[foi] discovery worker failed {run_label}: {exc}")
                    continue
                for row in rows:
                    try:
                        validate_discovery_url(row)
                    except Exception as exc:  # noqa: BLE001
                        append_jsonl(paths.run / "discovery_failures.jsonl", [{
                            "search_run": run_label,
                            "round": round_number,
                            "worker": worker_number,
                            "error": f"invalid row: {exc}",
                            "row": row,
                        }])
                        continue
                    round_rows.setdefault(row["url"], row)
        write_jsonl(paths.run / f"discovery_round_{round_number}.jsonl", round_rows.values())
        before = len(unique)
        for url, row in round_rows.items():
            unique.setdefault(url, row)
        round_summaries.append({"round": round_number, "unique_urls": len(round_rows), "new_global_urls": len(unique) - before})
    if not unique:
        raise ContractError("discovery produced no valid URLs")
    write_jsonl(paths.discovery, unique.values())
    paths.run.joinpath("discovery_summary.json").write_text(json.dumps({
        "rounds": rounds, "workers_per_round": workers, "total_workers": rounds * workers,
        "unique_urls": len(unique), "rounds_summary": round_summaries,
    }, ensure_ascii=False, indent=2), encoding="utf-8")



def _discovery_effort_stats(workstation: Path, attempt_label: str) -> dict[str, Any]:
    """Count how hard a discovery attempt searched.

    Prefer ``discovery_attempts.jsonl`` (model ledger). Fall back to counting
    ``web search:`` markers in the persisted Codex stderr for that attempt.
    """
    attempts_path = workstation / "discovery_attempts.jsonl"
    attempt_rows = list(read_jsonl(attempts_path)) if attempts_path.exists() else []
    search_count = len(attempt_rows)
    source = "attempts_file" if search_count else "none"
    if search_count == 0:
        stderr_path = workstation / f"codex_{attempt_label}.stderr.txt"
        if stderr_path.is_file():
            stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace")
            web_hits = stderr_text.count("web search:")
            if web_hits:
                search_count = web_hits
                source = "stderr_web_search"
    return {
        "search_count": search_count,
        "search_count_source": source,
        "attempt_ledger_rows": len(attempt_rows),
    }


def _discovery_is_early_stop(*, url_rows: int, search_count: int) -> bool:
    """Empty result with too little search effort is an early stop, not exhaustion.

    The parent sends one explicit continuation prompt for a clean under-quota
    exit because a completed Codex CLI session cannot receive more feedback.
    """
    return url_rows <= 0 and search_count < DISCOVERY_MIN_SEARCH_ATTEMPTS


def _discovery_meets_quota(rows: list[dict[str, Any]]) -> bool:
    """Per-worker hard floor; fewer than DISCOVERY_MIN_URLS is never success."""
    return len(rows) >= DISCOVERY_MIN_URLS


def _discovery_is_infra_retryable(error: Exception | None) -> bool:
    """Process-level discovery retries only for timeout / 429 / concurrency faults."""
    if error is None:
        return False
    if isinstance(error, subprocess.TimeoutExpired):
        return True
    text = f"{type(error).__name__}: {error}".lower()
    needles = (
        "timed out",
        "timeout",
        "429",
        "rate limit",
        "rate_limit",
        "too many requests",
        "resource_exhausted",
        "overloaded",
        "capacity",
        "concurrent",
        "concurrency",
        "503",
        "502",
        "temporarily unavailable",
        "connection reset",
        "connection aborted",
        "server disconnected",
        "econnreset",
    )
    return any(needle in text for needle in needles)


def _discovery_retry_note(
    *,
    attempt: int,
    previous_error: str,
    previous_url_rows: int,
) -> str:
    """Instructions for an infrastructure-only rediscovery attempt."""
    previous = attempt - 1
    return (
        f"\n上一次尝试因超时/限流/并发等基础设施故障中断"
        f"（attempt {previous}/{DISCOVERY_MAX_ATTEMPTS}）：{previous_error}。"
        f"当时 discovery_urls.jsonl 仅有 {previous_url_rows} 行，目标至少 {DISCOVERY_MIN_URLS} 条。"
        "本轮是父进程仅在可恢复故障下发起的重试。保留已有文件内容，不得清空或覆盖；"
        "继续 live web search，边搜边落盘；"
        f"在凑满至少 {DISCOVERY_MIN_URLS} 条真实文章 URL 之前不得结束。"
        "排除活动/注册/目录/招聘页之后，唯一合法动作是换 query 继续搜。"
        f"本轮至少执行 {DISCOVERY_MIN_SEARCH_ATTEMPTS} 次彼此不同的 live web search，"
        "并在每次搜索后立即追加一行到 discovery_attempts.jsonl。"
        "聊天输出不能代替文件落盘。"
    )


def _discovery_continuation_note(*, attempt: int, previous_url_rows: int, search_count: int) -> str:
    """Feedback for one output-gate continuation after a clean under-quota exit."""
    missing = max(0, DISCOVERY_MIN_URLS - previous_url_rows)
    return (
        f"\n父进程的数量门发现你上一轮正常结束时只写了 {previous_url_rows} 条 URL"
        f"（少 {missing} 条，attempt {attempt - 1}/{DISCOVERY_MAX_ATTEMPTS}；"
        f"已执行 {search_count} 次 live search）。"
        "这不是超时/429 重试，而是针对输出不足的明确续搜指令。"
        "保留 discovery_urls.jsonl 和 discovery_attempts.jsonl 现有内容，绝对不得清空、覆盖或删除。"
        f"从当前数量继续换 query 搜索并追加，凑满至少 {DISCOVERY_MIN_URLS} 条不同的真实 URL 后才可以结束。"
        "此前因活动/注册/目录等被排除的页面不是结论；必须换主题、实体、域名或日期查询继续搜。"
    )


def _discovery_worker_prompt(
    date: str,
    *,
    round_number: int,
    rounds: int,
    worker_number: int,
    workers: int,
    run_label: str,
    responsibility: str,
    retry_note: str = "",
) -> str:
    """Full prompt for one discovery workstation attempt."""
    return (
        _discovery_prompt(date)
        + (
            f"\n你是第 {round_number}/{rounds} 轮的独立搜索工位 {worker_number}/{workers}。"
            f"\n本工位固定职责：{responsibility}"
            f"你必须至少提供 {DISCOVERY_MIN_URLS} 条、最多 {DISCOVERY_MAX_URLS} 条彼此不同的真实 URL；"
            f"不足 {DISCOVERY_MIN_URLS} 条不得结束。"
            f"search_run 必须逐字写为 {run_label}，不得自行改名或拆分。"
            "主要写入 discovery_urls.jsonl；每行字段只能是 url、title、search_run。"
            "边搜边落盘：每确认一条 URL 就立刻追加一行，不要等凑齐后再写，避免超时丢结果。"
            "每执行一次 live web search，立即向 discovery_attempts.jsonl 追加一行 JSON，"
            '字段包含 query、kept、rejected_count，可选 note（如 all_event_pages）。'
            f"在 discovery_urls.jsonl 不足 {DISCOVERY_MIN_URLS} 条时，你必须在本会话内继续换 query 搜索；"
            f"至少完成 {DISCOVERY_MIN_SEARCH_ATTEMPTS} 次 live web search 之前，禁止以“没有结果/全是活动页”为由结束。"
            "排除噪音页不是终点：排除后唯一合法动作是换 query 再搜。"
            f"父进程不会因为你只写了 0 到 {DISCOVERY_MIN_URLS - 1} 条就轻易重跑工位；"
            f"不足 {DISCOVERY_MIN_URLS} 条会被判失败。继续搜是你在本会话内的义务。"
        )
        + retry_note
    )


def _discovery_worker(
    paths: Paths,
    date: str,
    model: str | None,
    round_number: int,
    worker_number: int,
    workers: int,
    rounds: int,
    stagger_seconds: float = 0.0,
) -> list[dict[str, Any]]:
    """One search workstation; harvest partial URLs even when codex times out or exits non-zero."""
    run_label = f"round-{round_number}-worker-{worker_number:02d}"
    responsibility = _discovery_responsibility(worker_number)
    workstation = paths.run / "discovery_workstations" / run_label
    shutil.rmtree(workstation, ignore_errors=True)
    workstation.mkdir(parents=True)
    urls_path = workstation / "discovery_urls.jsonl"
    attempts_path = workstation / "discovery_attempts.jsonl"
    urls_path.touch()
    attempts_path.touch()
    error: Exception | None = None
    # Keep failed/empty workstations for diagnosis (stdout/stderr tails, zero files).
    keep_workstation = True
    previous_error_text = ""
    previous_url_rows = 0
    previous_search_count = 0
    previous_retry_kind = ""
    if stagger_seconds > 0:
        _log(f"[foi] discovery stagger {run_label}: sleep {stagger_seconds:.0f}s")
        time.sleep(stagger_seconds)
    try:
        for attempt in range(1, DISCOVERY_MAX_ATTEMPTS + 1):
            attempt_label = f"attempt-{attempt}"
            # The continuation must see and append to the first session's work.
            # A new work station starts with empty ledgers only on attempt one.
            if attempt == 1:
                urls_path.write_text("", encoding="utf-8")
                attempts_path.write_text("", encoding="utf-8")
            retry_note = ""
            if attempt > 1:
                if previous_retry_kind == "infra":
                    retry_note = _discovery_retry_note(
                        attempt=attempt,
                        previous_error=previous_error_text,
                        previous_url_rows=previous_url_rows,
                    )
                else:
                    retry_note = _discovery_continuation_note(
                        attempt=attempt,
                        previous_url_rows=previous_url_rows,
                        search_count=previous_search_count,
                    )
            error = None
            try:
                # Exit code 0 only says the CLI completed. A discovery worker
                # succeeds only after it persists at least DISCOVERY_MIN_URLS rows.
                _codex(
                    workstation,
                    _discovery_worker_prompt(
                        date,
                        round_number=round_number,
                        rounds=rounds,
                        worker_number=worker_number,
                        workers=workers,
                        run_label=run_label,
                        responsibility=responsibility,
                        retry_note=retry_note,
                    ),
                    model,
                    search=True,
                    max_attempts=1,
                    timeout_seconds=DISCOVERY_CODEX_TIMEOUT_SECONDS,
                    persist_cli_output=True,
                    attempt_label=attempt_label,
                )
            except Exception as exc:  # noqa: BLE001 - harvest whatever was already written
                error = exc
                rows = list(read_jsonl(urls_path))
                effort = _discovery_effort_stats(workstation, attempt_label)
                previous_error_text = f"{type(exc).__name__}: {exc}"
                previous_url_rows = len(rows)
                previous_search_count = effort["search_count"]
                _log(
                    f"[foi] discovery worker error {run_label} attempt={attempt}/{DISCOVERY_MAX_ATTEMPTS} "
                    f"urls={len(rows)} searches={effort['search_count']} "
                    f"via={effort['search_count_source']} error={type(exc).__name__}"
                )
                if _discovery_meets_quota(rows):
                    # Quota already met before the infrastructure fault; keep harvest.
                    append_jsonl(paths.run / "discovery_failures.jsonl", [{
                        "search_run": run_label,
                        "round": round_number,
                        "worker": worker_number,
                        "partial_harvest": True,
                        "harvested": len(rows),
                        "min_urls": DISCOVERY_MIN_URLS,
                        "attempt": attempt,
                        "error": previous_error_text,
                    }])
                    _log(
                        f"[foi] discovery partial harvest {run_label}: "
                        f"{len(rows)} urls kept after {type(exc).__name__}"
                    )
                    keep_workstation = False
                    return rows
                infra_retryable = _discovery_is_infra_retryable(exc)
                early_stop = _discovery_is_early_stop(url_rows=len(rows), search_count=effort["search_count"])
                append_jsonl(paths.run / "discovery_failures.jsonl", [{
                    "search_run": run_label,
                    "round": round_number,
                    "worker": worker_number,
                    "empty_output": len(rows) == 0,
                    "thin_output": 0 < len(rows) < DISCOVERY_MIN_URLS,
                    "early_stop": early_stop,
                    "infra_retryable": infra_retryable,
                    "attempt": attempt,
                    "max_attempts": DISCOVERY_MAX_ATTEMPTS,
                    "url_rows": len(rows),
                    "min_urls": DISCOVERY_MIN_URLS,
                    "search_count": effort["search_count"],
                    "search_count_source": effort["search_count_source"],
                    "min_search_attempts": DISCOVERY_MIN_SEARCH_ATTEMPTS,
                    "error": previous_error_text,
                }])
                if infra_retryable and attempt < DISCOVERY_MAX_ATTEMPTS:
                    previous_retry_kind = "infra"
                    _log(
                        f"[foi] discovery infra fault {run_label}; "
                        f"retrying {attempt + 1}/{DISCOVERY_MAX_ATTEMPTS}"
                    )
                    continue
                break
            rows = list(read_jsonl(urls_path))
            effort = _discovery_effort_stats(workstation, attempt_label)
            previous_url_rows = len(rows)
            previous_search_count = effort["search_count"]
            _log(
                f"[foi] discovery attempt done {run_label} attempt={attempt}/{DISCOVERY_MAX_ATTEMPTS} "
                f"urls={len(rows)} searches={effort['search_count']} via={effort['search_count_source']}"
            )
            if _discovery_meets_quota(rows):
                keep_workstation = False
                return rows
            # Codex has ended, so deliver the output-gate feedback in exactly
            # one fresh model invocation while preserving its first artifact.
            early_stop = _discovery_is_early_stop(url_rows=len(rows), search_count=effort["search_count"])
            append_jsonl(paths.run / "discovery_failures.jsonl", [{
                "search_run": run_label,
                "round": round_number,
                "worker": worker_number,
                "empty_output": len(rows) == 0,
                "thin_output": 0 < len(rows) < DISCOVERY_MIN_URLS,
                "early_stop": early_stop,
                "infra_retryable": False,
                "model_continuation": attempt < DISCOVERY_MAX_ATTEMPTS,
                "attempt": attempt,
                "max_attempts": DISCOVERY_MAX_ATTEMPTS,
                "url_rows": len(rows),
                "min_urls": DISCOVERY_MIN_URLS,
                "search_count": effort["search_count"],
                "search_count_source": effort["search_count_source"],
                "min_search_attempts": DISCOVERY_MIN_SEARCH_ATTEMPTS,
            }])
            _log(
                f"[foi] discovery under-quota clean exit {run_label}: "
                f"urls={len(rows)} < min={DISCOVERY_MIN_URLS}; "
                f"model continuation={attempt < DISCOVERY_MAX_ATTEMPTS}"
            )
            if attempt < DISCOVERY_MAX_ATTEMPTS:
                previous_retry_kind = "continuation"
                continue
            break
        rows = list(read_jsonl(urls_path))
        if error is not None and not _discovery_meets_quota(rows):
            if _discovery_is_infra_retryable(error):
                raise ContractError(
                    f"discovery worker {run_label} infra fault after "
                    f"{DISCOVERY_MAX_ATTEMPTS} attempts with {len(rows)} urls "
                    f"(<{DISCOVERY_MIN_URLS}): {type(error).__name__}: {error}"
                ) from error
            raise error
        raise ContractError(
            f"discovery worker {run_label} exited with {len(rows)} URLs "
            f"(need >={DISCOVERY_MIN_URLS}) after its output-gate continuation"
        )
    finally:
        if not keep_workstation:
            shutil.rmtree(workstation, ignore_errors=True)


def _discovery_responsibility(worker_number: int) -> str:
    """Return the fixed remit for one discovery workstation.

    Custom worker counts remain supported: the first seven have distinct regional
    remits, while any additional workers take the global-supplement remit.
    """
    return DISCOVERY_WORKSTATIONS[min(worker_number - 1, len(DISCOVERY_WORKSTATIONS) - 1)]


def _run_fetch(paths: Paths) -> None:
    api_key = os.environ.get("FIRECRAWL_API_KEY")
    discovered = list(read_jsonl(paths.discovery))
    completed = {row["url"] for row in read_jsonl(paths.bodies)} if paths.bodies.exists() else set()
    pending = [row for row in discovered if row["url"] not in completed]
    _log(f"[foi] fetch pending={len(pending)} completed={len(completed)} total={len(discovered)}")
    if not pending:
        return
    with ThreadPoolExecutor(max_workers=FETCH_WORKERS, thread_name_prefix="foi-fetch") as executor:
        futures = {
            executor.submit(_fetch_one, row, api_key, paths.raw_html): row
            for row in pending
        }
        for future in as_completed(futures):
            discovered_row = futures[future]
            # Persist one completed URL at a time so a stopped batch resumes
            # from durable progress instead of repeating the whole candidate pool.
            try:
                body = future.result()
            except Exception as exc:  # noqa: BLE001 - one bad URL must not kill the day
                body = _fetch_failure_row(discovered_row, exc)
                append_jsonl(paths.run / "fetch_failures.jsonl", [{
                    "url": discovered_row["url"],
                    "title": discovered_row.get("title"),
                    "error": f"{type(exc).__name__}: {exc}",
                }])
                _log(f"[foi] fetch failed {discovered_row['url']}: {exc}")
            append_jsonl(paths.bodies, [body])


def _fetch_failure_row(discovered: dict[str, Any], exc: BaseException) -> dict[str, Any]:
    """Durable unusable placeholder so resume skips a permanently broken URL."""
    url = str(discovered.get("url") or "")
    row = {
        "url": url,
        "canonical_url": url,
        "source_name": publisher_name(url) if url else "unknown",
        "fetch_method": "error",
        "raw_text": "",
        "body_status": "unusable",
        "body_reason": "body_missing",
        "visible_date_text": None,
        "date_published": None,
        "date_evidence_type": None,
        "title_original": str(discovered.get("title") or url or "unknown"),
    }
    validate_article_body(row)
    return row


def _fetch_one(discovered: dict[str, Any], api_key: str | None, raw_html_dir: Path) -> dict[str, Any]:
    """Fetch exactly one known URL; fetch() owns retry and timeout policy."""
    url = discovered["url"]
    fetched = fetch(url, timeout=25, firecrawl_api_key=api_key)
    content = str(fetched.get("content") or "")
    is_markdown = fetched.get("content_format") == "markdown"
    if not is_markdown and content:
        raw_html_dir.mkdir(parents=True, exist_ok=True)
        (raw_html_dir / f"{stable_id('html', url)}.html").write_text(content, encoding="utf-8")
    raw_text = markdown_to_article_text(content) if is_markdown else html_to_article_text(content)
    canonical = url if is_markdown else canonical_url(content, url)
    assessment = assess_body(raw_text, "" if is_markdown else content)
    row = {
        "url": url, "canonical_url": canonical, "source_name": publisher_name(canonical),
        "fetch_method": str(fetched.get("fetch_method") or "requests"), "raw_text": assessment.raw_text,
        "body_status": assessment.status, "body_reason": assessment.reason,
        "visible_date_text": assessment.visible_date_text, "date_published": assessment.date_published,
        "date_evidence_type": assessment.date_evidence_type,
        "title_original": discovered["title"],
    }
    validate_article_body(row)
    return row


def _run_review(paths: Paths, model: str | None) -> None:
    workstation = paths.run / "review_workstation"
    shutil.rmtree(workstation, ignore_errors=True)
    workstation.mkdir()
    bodies = {row["canonical_url"]: row for row in read_jsonl(paths.bodies) if row["body_status"] == "usable"}
    accepted_path = paths.reviewed
    rejected_path = paths.run / "review_rejections.jsonl"
    if not accepted_path.exists():
        write_jsonl(accepted_path, [])
    if not rejected_path.exists():
        write_jsonl(rejected_path, [])
    accepted = list(read_jsonl(accepted_path))
    rejected = list(read_jsonl(rejected_path))
    resolved_urls = {
        row.get("source_url")
        for row in [*accepted, *rejected]
        if row.get("source_url")
    }
    pending_bodies = [source for source in bodies.values() if source["canonical_url"] not in resolved_urls]
    _log(
        f"[foi] review pending={len(pending_bodies)} accepted={len(accepted)} "
        f"rejected={len(rejected)} total_usable={len(bodies)}"
    )
    tasks = []
    # Use a bounded pool: each worker owns exactly one cached article.
    with ThreadPoolExecutor(max_workers=REVIEW_WORKERS, thread_name_prefix="foi-review") as executor:
        for index, source in enumerate(pending_bodies, start=1):
            tasks.append(executor.submit(_review_one, workstation, source, paths.date, model, index))
        for future in as_completed(tasks):
            source, rows, error = future.result()
            if error:
                rejection = {"source_url": source["canonical_url"], "reason": error}
                rejected.append(rejection)
                append_jsonl(rejected_path, [rejection])
                continue
            if not rows:
                rejection = {"source_url": source["canonical_url"], "reason": "review worker wrote no receipt"}
                rejected.append(rejection)
                append_jsonl(rejected_path, [rejection])
                continue
            try:
                accepted_row = _validate_review_row(rows[0], source, paths.date)
                accepted.append(accepted_row)
                append_jsonl(accepted_path, [accepted_row])
            except ContractError as exc:
                rejection = {"source_url": source["canonical_url"], "reason": str(exc)}
                rejected.append(rejection)
                append_jsonl(rejected_path, [rejection])
    if not accepted:
        raise ContractError("review accepted no strictly dated, categorized articles")
    shutil.rmtree(workstation, ignore_errors=True)


def _review_one(
    root: Path, source: dict[str, Any], target_date: str, model: str | None, index: int,
) -> tuple[dict[str, Any], list[dict[str, Any]], str | None]:
    """Review one cached page in isolation so partial model output is contained."""
    workstation = root / f"item-{index:03d}"
    workstation.mkdir()
    html_cache = root.parent / "raw_html" / f"{stable_id('html', source['url'])}.html"
    page_html = html_cache.read_text(encoding="utf-8") if html_cache.exists() else ""
    # Re-derive visible dates from cached text so date-parser fixes apply to
    # prior fetches without spending another network request.
    assessment = assess_body(str(source["raw_text"]), page_html)
    task = dict(source)
    task["date_published"] = assessment.date_published or source.get("date_published")
    task["visible_date_text"] = assessment.visible_date_text or source.get("visible_date_text")
    task["date_evidence_type"] = assessment.date_evidence_type or source.get("date_evidence_type")
    task["item_id"] = stable_id("article", source["canonical_url"])
    write_jsonl(workstation / "article_bodies.jsonl", [task])
    if page_html:
        (workstation / "page.html").write_text(page_html, encoding="utf-8")
    task["page_html"] = page_html
    (workstation / "reviewed_articles.jsonl").touch()
    try:
        _codex(workstation, _review_prompt(target_date) + "\n当前目录只含一篇文章。若存在 page.html，必须同时阅读它：可从标题附近、作者块、页面顶部或元数据识别当前文章发布日期。若依据 page.html 通过日期，date_evidence 必须逐字摘录该页面中包含目标日期的最短可见片段。若不通过，必须写一行 JSON，且仅包含 decision=reject_date 或 reject_relevance、reason；通过时写一行完整审核 JSON。", model)
        rows = list(read_jsonl(workstation / "reviewed_articles.jsonl"))
        if len(rows) > 1:
            return source, [], "single-article review wrote more than one row"
        if len(rows) == 1 and rows[0].get("decision") in {"reject_date", "reject_relevance"}:
            reason = str(rows[0].get("reason") or "model rejected without a reason")
            return source, [], f"{rows[0]['decision']}: {reason}"
        return task, rows, None
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        return source, [], f"review worker failed: {exc}"
    finally:
        shutil.rmtree(workstation, ignore_errors=True)


def _validate_review_row(row: dict[str, Any], source: dict[str, Any], target_date: str) -> dict[str, Any]:
    validate_reviewed_article(row)
    if row["source_url"] != source["canonical_url"]:
        raise ContractError("review output URL was not the current usable fetched body")
    if row["raw_text"] != source["raw_text"]:
        raise ContractError("review output changed raw_text")
    if row["source_name"] != source["source_name"] or row["title_original"] != source["title_original"]:
        raise ContractError("review output changed program-owned source fields")
    if not _has_target_date(source, target_date, row["date_evidence"]):
        raise ContractError("review output lacks program-verified target-date evidence")
    if row["item_id"] != stable_id("article", row["source_url"]):
        raise ContractError("review output has a non-deterministic item_id")
    if row["published_date"] != target_date:
        raise ContractError("review output has non-target date")
    return row


def _has_target_date(source: dict[str, Any], target_date: str, model_evidence: str = "") -> bool:
    """A review can pass only when the fetched page itself exposes the date."""
    if source.get("date_published") == target_date:
        return True
    if model_evidence:
        page_html = str(source.get("page_html") or "")
        local_text = f"{page_html}\n{source.get('raw_text') or ''}"
        if _evidence_has_target_date(model_evidence, target_date):
            return model_evidence in local_text
    return _evidence_has_target_date(str(source.get("visible_date_text") or ""), target_date)


def _evidence_has_target_date(evidence: str, target_date: str) -> bool:
    """Recognize English, ISO, and Chinese display forms for one target date."""
    target = Date.fromisoformat(target_date)
    month = target.strftime("%B")
    abbreviated_month = target.strftime("%b").rstrip(".")
    return bool(
        re.search(rf"\b(?:{month}|{abbreviated_month}\.?)\s+0?{target.day},?\s*{target.year}\b", evidence, re.I)
        or re.search(rf"\b0?{target.day}\s+(?:{month}|{abbreviated_month}\.?)\s+{target.year}\b", evidence, re.I)
        or re.search(rf"\b{target.year}-0?{target.month}-0?{target.day}\b", evidence)
        or re.search(rf"{target.year}年0?{target.month}月0?{target.day}日", evidence)
    )


def _run_writing(paths: Paths, model: str | None) -> None:
    workstation = paths.run / "writing_workstation"
    shutil.rmtree(workstation, ignore_errors=True)
    workstation.mkdir()
    reviewed = list(read_jsonl(paths.reviewed))
    completed = {row["item_id"] for row in read_jsonl(paths.details)} if paths.details.exists() else set()
    pending = [article for article in reviewed if article["item_id"] not in completed]
    if not paths.details.exists():
        write_jsonl(paths.details, [])
    rejected_path = paths.run / "writing_rejections.jsonl"
    if not rejected_path.exists():
        write_jsonl(rejected_path, [])
    with ThreadPoolExecutor(max_workers=WRITING_WORKERS, thread_name_prefix="foi-writing") as executor:
        tasks = [executor.submit(_write_one, workstation, article, paths.root / "skills" / "single-brief-format.md", model, index) for index, article in enumerate(pending, start=1)]
        for future in as_completed(tasks):
            article, detail, error = future.result()
            if error:
                append_jsonl(rejected_path, [{"item_id": article["item_id"], "source_url": article["source_url"], "reason": error}])
                continue
            append_jsonl(paths.details, [detail])
    if not list(read_jsonl(paths.details)):
        raise ContractError("writing produced no publishable detail briefs")
    shutil.rmtree(workstation, ignore_errors=True)




def _run_dedupe(paths: Paths, model: str | None) -> None:
    """Day-level model review for semantic duplicates and cover collisions."""
    from tools.brief_dedupe import build_slate, enforce_cover_collisions, write_dedupe_artifacts, write_json
    from tools.daily_brief_contract import validate_dedupe_against_slate

    if not paths.details.exists():
        raise ContractError("detail briefs required before dedupe")
    slate = build_slate(paths.run)
    write_json(paths.run / "slate.json", slate)
    if not slate["items"]:
        write_dedupe_artifacts(paths.run, {"date": paths.date, "items": []})
        return

    skill = paths.root / "skills" / "slate-dedupe-format.md"
    workstation = paths.run / "dedupe_workstation"
    shutil.rmtree(workstation, ignore_errors=True)
    workstation.mkdir(parents=True)
    shutil.copyfile(skill, workstation / "slate-dedupe-format.md")
    (workstation / "slate.json").write_text(
        json.dumps(slate, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (workstation / "dedupe_decisions.json").write_text("{}\n", encoding="utf-8")
    prompt = (
        "完整读取 slate-dedupe-format.md，再读取 slate.json。"
        "只审查语义重复与封面重复，不得搜索、打开 URL 或改写正文。"
        "只写 dedupe_decisions.json，必须是单个合法 JSON 对象，覆盖 slate 全部 item_id。"
        "禁止输出 Markdown 或解释性前后文。"
    )
    last_error = "dedupe format did not pass after 3 attempts"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        (workstation / "dedupe_decisions.json").write_text("{}\n", encoding="utf-8")
        try:
            _codex(workstation, prompt if attempt == 1 else (
                prompt + f"\n上一轮校验失败：{last_error}。请按失败原因重写完整 dedupe_decisions.json。"
            ), model)
            raw = (workstation / "dedupe_decisions.json").read_text(encoding="utf-8").strip()
            if not raw:
                raise ValueError("dedupe worker wrote empty decisions")
            payload = json.loads(raw)
            validated = validate_dedupe_against_slate(payload, slate)
            enforced = enforce_cover_collisions(validated, slate)
            validated = validate_dedupe_against_slate(enforced, slate)
            write_dedupe_artifacts(paths.run, validated)
            append_jsonl(paths.run / "dedupe_attempts.jsonl", [{
                "attempt": attempt, "result": "ok", "keep": sum(1 for row in validated["items"] if row["decision"] == "keep"),
                "suppress": sum(1 for row in validated["items"] if row["decision"] != "keep"),
            }])
            shutil.rmtree(workstation, ignore_errors=True)
            return
        except Exception as exc:  # noqa: BLE001 - collected into retry ledger
            last_error = str(exc)
            append_jsonl(paths.run / "dedupe_attempts.jsonl", [{
                "attempt": attempt, "result": "error", "error": last_error[:500],
            }])
    raise ContractError(f"dedupe failed after {MAX_ATTEMPTS} attempts: {last_error}")


def _run_structure(paths: Paths, model: str | None) -> None:
    """Extract closed-vocabulary events/entities from approved article bodies."""
    from tools.brief_dedupe import load_keep_ids

    workstation_root = paths.run / "structure_workstations"
    shutil.rmtree(workstation_root, ignore_errors=True)
    workstation_root.mkdir()
    reviewed = list(read_jsonl(paths.reviewed))
    keep_ids = load_keep_ids(paths.run)
    if keep_ids is not None:
        reviewed = [article for article in reviewed if article["item_id"] in keep_ids]
    completed = {row["item_id"] for row in read_jsonl(paths.structures)} if paths.structures.exists() else set()
    pending = [article for article in reviewed if article["item_id"] not in completed]
    if not paths.structures.exists():
        write_jsonl(paths.structures, [])
    rejected_path = paths.run / "structure_rejections.jsonl"
    if not rejected_path.exists():
        write_jsonl(rejected_path, [])
    skill = paths.root / "skills" / "event-structure-format.md"
    with ThreadPoolExecutor(max_workers=STRUCTURE_WORKERS, thread_name_prefix="foi-structure") as executor:
        tasks = [
            executor.submit(_structure_one, workstation_root, article, skill, model, index)
            for index, article in enumerate(pending, start=1)
        ]
        for future in as_completed(tasks):
            article, structure, error = future.result()
            if error:
                append_jsonl(rejected_path, [{
                    "item_id": article["item_id"], "source_url": article["source_url"], "reason": error,
                }])
                continue
            append_jsonl(paths.structures, [structure])
    done = {row["item_id"] for row in read_jsonl(paths.structures)}
    missing = [article["item_id"] for article in reviewed if article["item_id"] not in done]
    if missing:
        raise ContractError(f"structure missing for {len(missing)} reviewed articles")
    shutil.rmtree(workstation_root, ignore_errors=True)


def _structure_one(workstation_root: Path, article: dict[str, Any], skill: Path, model: str | None, index: int):
    """Extract one article structure with format retries, same budget as writing."""
    from tools.brief_structure import validate_structure_against_article

    workstation = workstation_root / f"structure_{index}_{article['item_id']}"
    shutil.rmtree(workstation, ignore_errors=True)
    workstation.mkdir(parents=True)
    (workstation / "article.json").write_text(json.dumps(article, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copyfile(skill, workstation / "event-structure-format.md")
    attempts_path = workstation_root.parent / "structure_attempts.jsonl"
    base_prompt = (
        "完整读取 event-structure-format.md，再读取 article.json 中唯一一篇文章。"
        "不搜索、不访问 URL、不调用外部工具、不解释过程。"
        "只写 event_structures.jsonl，且只能写一行合法 JSON。"
        "顶层字段必须且只能是 item_id、source_url、events；item_id 与 source_url 必须逐字原样回填 article.json。"
        "events 最多 3 条；若无可统计事件则 events 为空数组。"
        "所有枚举必须落在 event-structure-format.md 的封闭词表。"
        "地区字段 event_region、core_entities[].regions 只能从：中国内地、香港、新加坡、美国、英国、瑞士、欧洲、中东、阿联酋、全球、跨境 中选择；"
        "墨西哥、加拿大等不在词表的地点不得直接填入，跨国事实用跨境或留空。"
        "amount_original 必须是 JSON 数字（例如 50）或 null，绝不能是字符串、带货币符号文本或中文金额。"
    )
    prompt = base_prompt
    last_error = "structure format did not pass after 3 attempts"
    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            write_jsonl(workstation / "event_structures.jsonl", [])
            try:
                _codex(workstation, prompt, model)
                rows = list(read_jsonl(workstation / "event_structures.jsonl"))
                if len(rows) != 1:
                    raise ValueError(f"structure worker wrote {len(rows)} rows")
                structure = validate_structure_against_article(rows[0], article)
            except Exception as exc:  # noqa: BLE001 - convert validation/runtime errors into retries
                last_error = str(exc)
                append_jsonl(attempts_path, [{
                    "item_id": article["item_id"],
                    "source_url": article["source_url"],
                    "attempt": attempt,
                    "result": "format_error",
                    "error": last_error,
                }])
                prompt = (
                    base_prompt
                    + "\n上一版未通过程序校验，必须重写同一篇文章的结构抽取，不得换文章。"
                    + f"具体错误：{last_error}。"
                    + f"item_id 必须逐字等于 {article['item_id']}；source_url 必须逐字等于 {article['source_url']}。"
                )
                continue
            append_jsonl(attempts_path, [{
                "item_id": article["item_id"],
                "source_url": article["source_url"],
                "attempt": attempt,
                "result": "ok",
            }])
            return article, structure, None
        return article, None, f"structure worker failed after {MAX_ATTEMPTS} attempts: {last_error}"
    except (OSError, RuntimeError, ValueError, ContractError, subprocess.TimeoutExpired) as exc:
        return article, None, f"structure worker failed: {exc}"
    finally:
        shutil.rmtree(workstation, ignore_errors=True)


def _write_one(
    root: Path, article: dict[str, Any], skill: Path, model: str | None, index: int,
) -> tuple[dict[str, Any], dict[str, Any] | None, str | None]:
    """Write and validate one approved article so a slow article cannot stall a batch."""
    from tools.sync_feishu_detail_docs import _load_detail_briefs

    workstation = root / f"item-{index:03d}"
    workstation.mkdir()
    attempts_path = root.parent / "writing_attempts.jsonl"
    write_jsonl(workstation / "reviewed_articles.jsonl", [article])
    shutil.copyfile(skill, workstation / "single-brief-format.md")
    chinese_original_mode = _is_chinese_source(article["raw_text"])
    try:
        prompt = _writing_prompt(bilingual=not chinese_original_mode)
        for format_attempt in range(1, MAX_ATTEMPTS + 1):
            write_jsonl(workstation / "detail_briefs.jsonl", [])
            _codex(workstation, prompt, model, timeout_seconds=WRITING_CODEX_TIMEOUT_SECONDS)
            try:
                details = _load_detail_briefs(workstation / "detail_briefs.jsonl")
            except ValueError as exc:
                append_jsonl(attempts_path, [{
                    "item_id": article["item_id"], "source_url": article["source_url"],
                    "attempt": format_attempt, "result": "format_error", "error": str(exc),
                }])
                prompt = (
                    _writing_prompt(bilingual=not chinese_original_mode)
                    + "\n上一版只因展示格式未通过校验，必须重写同一篇，不得拒绝文章。"
                    + f"具体错误：{exc}。"
                    + _writing_retry_feedback(workstation / "detail_briefs.jsonl", str(exc))
                    + ("若错误涉及字段结构、关键词或词表，优先修正对应字段；若错误涉及 paragraphs 切分或原文摘录，必须按完整意群重写中文原文段落；每个 zh 必须是 raw_text 中按顺序的连续摘录，original 必须为 null。" if chinese_original_mode else "若错误涉及字段结构、关键词或词表，优先修正对应字段；若错误涉及 paragraphs 切分或 original 摘录，必须重写 paragraphs（按自然段或完整意群切开，original 仍须是 raw_text 连续摘录并跳过非正文）。")
                )
                continue
            if set(details) != {article["item_id"]}:
                append_jsonl(attempts_path, [{"item_id": article["item_id"], "source_url": article["source_url"], "attempt": format_attempt, "result": "hard_error", "error": "writing output did not contain exactly the current article"}])
                return article, None, "writing output did not contain exactly the current article"
            detail = details[article["item_id"]]
            if detail["source"]["url"] != article["source_url"] or detail["source"]["name"] != article["source_name"]:
                append_jsonl(attempts_path, [{"item_id": article["item_id"], "source_url": article["source_url"], "attempt": format_attempt, "result": "hard_error", "error": "detail brief changed source"}])
                return article, None, "detail brief changed source"
            if detail["keywords"][0] != article["category"]:
                append_jsonl(attempts_path, [{"item_id": article["item_id"], "source_url": article["source_url"], "attempt": format_attempt, "result": "hard_error", "error": "detail brief changed category keyword"}])
                return article, None, "detail brief changed category keyword"
            if _is_chinese_original_detail(detail) != chinese_original_mode:
                expected = "all original=null and zh copied from raw_text" if chinese_original_mode else "all original blocks present"
                append_jsonl(attempts_path, [{"item_id": article["item_id"], "source_url": article["source_url"], "attempt": format_attempt, "result": "format_error", "error": f"writing language mode mismatch; expected {expected}"}])
                prompt = _writing_prompt(bilingual=not chinese_original_mode) + "\n上一版语言模式错误。必须严格按本次指定的原文模式重写 paragraphs。"
                continue
            _validate_original_sequence(detail, article["raw_text"], article["item_id"])
            _validate_chinese_original_sequence(detail, article["raw_text"], article["item_id"])
            _validate_cover_anchors(detail, article["raw_text"], article["item_id"])
            try:
                _validate_paragraph_split(detail, article["raw_text"], article["item_id"])
                _validate_translation_fidelity(workstation, detail, article, model)
            except ContractError as exc:
                append_jsonl(attempts_path, [{
                    "item_id": article["item_id"], "source_url": article["source_url"],
                    "attempt": format_attempt, "result": "translation_fidelity_error", "error": str(exc),
                }])
                prompt = (
                    _writing_prompt(bilingual=not chinese_original_mode)
                    + "\n上一版未通过段落或翻译忠实度校验，必须重写同一篇，不得拒绝文章。"
                    + f"具体错误：{exc}。"
                    + _writing_retry_feedback(workstation / "detail_briefs.jsonl", str(exc))
                    + ("若错误涉及 paragraphs 切分，必须把中文原文按完整意群拆成多组；每个 zh 必须是 raw_text 中按顺序的连续摘录，original 必须为 null。" if chinese_original_mode else "逐段重译，不得新增原文没有的事实、判断、建议、数字、主体或因果；不得删减限定条件、时间、数字、主体或链接；不得把推测译成事实。")
                )
                continue
            append_jsonl(attempts_path, [{"item_id": article["item_id"], "source_url": article["source_url"], "attempt": format_attempt, "result": "ok"}])
            return article, detail, None
        return article, None, "writing format did not pass after 3 attempts"
    except (OSError, RuntimeError, ValueError, ContractError, subprocess.TimeoutExpired) as exc:
        return article, None, f"writing worker failed: {exc}"
    finally:
        shutil.rmtree(workstation, ignore_errors=True)


def _is_chinese_source(raw_text: str) -> bool:
    """Treat a body as Chinese when CJK characters clearly dominate its letters."""
    cjk = _cjk_len(raw_text)
    latin = sum(1 for char in raw_text if char.isascii() and char.isalpha())
    return cjk > 0 and cjk >= latin


def _is_chinese_original_detail(detail: dict[str, Any]) -> bool:
    return bool(detail.get("paragraphs")) and all(paragraph.get("original") is None for paragraph in detail["paragraphs"])


def _writing_prompt(*, bilingual: bool = True) -> str:
    """A compact executable contract; the long skill remains the source spec."""
    return """完整读取 single-brief-format.md，再读取 reviewed_articles.jsonl 中唯一一条文章。你不搜索、不拒绝文章、不解释过程；即使页面像活动页，也必须根据已给 raw_text 生成合格详情。

只写 detail_briefs.jsonl，且只能写一行合法 JSON。顶层字段必须且只能是：status、item_id、title_zh、quicklook_zh、keywords、paragraphs、commentary_zh、source、cover_anchors。禁止输出 Markdown、代码围栏、reason、decision、额外字段或第二行。

硬格式：status 固定为 ok；item_id 原样回填；title_zh、quicklook_zh 和 commentary_zh 的内容长度不设硬限制，但必须分别保持字符串、单段字符串、恰好两段字符串的结构；keywords 为 2-6 项，第一项必须等于输入 category，后续只可从 single-brief-format.md 的封闭词表选且不重复；paragraphs 必须按自然段或完整意群切分，长文门槛：raw_text≥500 至少 2 组，≥1500 至少 3 组，≥3000 至少 4 组；导航、广告、相关推荐、订阅、cookie、页脚等非正文不得进入 paragraphs；source 只能原样回填输入 source_name 和 source_url；cover_anchors 为 0-4 条 {query,evidence}，只提取正文明确出现的主体、项目、公共机构或地点，query 用其原文常用名，evidence 必须是 raw_text 内的逐字短摘录。它只供程序检索合规图，绝不代表你在选图；正文没有可靠锚点时输出空数组。

以下只是字段形状示例，内容必须换成当前文章事实与原文：
{"status":"ok","item_id":"article_example","title_zh":"某机构发布跨境财富规划服务并扩展客户支持范围","quicklook_zh":"这里是一个单段中文快览示例：开头说明主体、动作和对象，随后只说明正文明确呈现的家办或财富管理关系，不加入原文没有披露的数字、因果或判断。不能换行、不能写成项目符号，也不能使用文章、本文或值得关注等词。","keywords":["税务居民、身份与跨境规划","跨境","财富管理"],"paragraphs":[{"zh":"这里是对应英文原文段落的完整中文翻译。","original":"An exact English paragraph copied from raw_text."}],"commentary_zh":["这里是第一段家办评论：先限定家办视角，给出功能判断，点出谁会用以及正文关键机制或数字，不重复快览。","这里是第二段家办评论：用正文其他事实坐实判断，或并读同篇线索后收成结构观点；不写仍需观察式备忘，不编造事实，不作投资建议。"],"source":{"name":"example.com","url":"https://example.com/story"},"cover_anchors":[{"query":"Example Wealth Group","evidence":"Example Wealth Group announced the new service."}]}

现在只生成当前文章的一行 JSON 到 detail_briefs.jsonl。""" + ("\n\n本篇为英文原文：每个 paragraphs.original 必须为 raw_text 中逐字连续的英文摘录；zh 是对应完整中文翻译。" if bilingual else "\n\n本篇为中文原文：不翻译、不改写。每个 paragraphs.zh 必须为 raw_text 中逐字连续的中文原文摘录；每个 paragraphs.original 必须为 JSON null。")


def _validate_original_sequence(detail: dict[str, Any], raw_text: str, item_id: str) -> None:
    """English blocks must be unchanged, ordered excerpts; Chinese bodies use null originals."""
    cursor = 0
    for paragraph in detail["paragraphs"]:
        original = paragraph["original"]
        if original is None:
            continue
        position = raw_text.find(original, cursor)
        if position < 0:
            raise ContractError(f"detail brief original is not an approved body excerpt: {item_id}")
        cursor = position + len(original)


def _validate_chinese_original_sequence(detail: dict[str, Any], raw_text: str, item_id: str) -> None:
    """Chinese original blocks must be unchanged, ordered excerpts of the approved body."""
    if not _is_chinese_original_detail(detail):
        return
    cursor = 0
    for paragraph in detail["paragraphs"]:
        original = paragraph["zh"]
        position = raw_text.find(original, cursor)
        if position < 0:
            raise ContractError(f"detail brief Chinese original is not an approved body excerpt: {item_id}")
        cursor = position + len(original)


def _validate_cover_anchors(detail: dict[str, Any], raw_text: str, item_id: str) -> None:
    """Anchors must be traceable to the approved article, never model invention."""
    for anchor in detail.get("cover_anchors") or []:
        query = str(anchor.get("query") or "").strip()
        evidence = str(anchor.get("evidence") or "").strip()
        if not query or not evidence or evidence not in raw_text or query.casefold() not in raw_text.casefold():
            raise ContractError(f"detail brief cover anchor is not an approved body excerpt: {item_id}")


def _validate_translation_fidelity(
    workstation: Path,
    detail: dict[str, Any],
    article: dict[str, Any],
    model: str | None,
) -> None:
    """Reject bilingual output unless an isolated second pass finds it faithful."""
    if _is_chinese_original_detail(detail):
        return
    audit_path = workstation / "translation_audit.json"
    audit_path.unlink(missing_ok=True)
    audit_input = {
        "item_id": article["item_id"],
        "paragraphs": [
            {"index": index, "original": paragraph["original"], "zh": paragraph["zh"]}
            for index, paragraph in enumerate(detail["paragraphs"], start=1)
        ],
    }
    (workstation / "translation_audit_input.json").write_text(
        json.dumps(audit_input, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _codex(workstation, _translation_audit_prompt(), model)
    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ContractError(f"translation fidelity audit did not produce valid JSON: {article['item_id']}") from exc
    if not isinstance(audit, dict) or audit.get("status") not in {"pass", "fail"} or not isinstance(audit.get("issues"), list):
        raise ContractError(f"translation fidelity audit has invalid schema: {article['item_id']}")
    if audit["status"] == "pass" and not audit["issues"]:
        return
    issues = []
    for issue in audit["issues"][:3]:
        if not isinstance(issue, dict):
            continue
        index = issue.get("paragraph_index")
        issue_type = str(issue.get("type") or "mismatch")
        required_fix = str(issue.get("required_fix") or "rewrite faithfully")
        issues.append(f"paragraph {index}: {issue_type}: {required_fix}")
    summary = "; ".join(issues) or "auditor rejected the translation"
    raise ContractError(f"translation fidelity failed: {summary}: {article['item_id']}")


def _translation_audit_prompt() -> str:
    return """You are a translation fidelity auditor. Read translation_audit_input.json only. Do not browse, search, edit detail_briefs.jsonl, or translate text yourself.

For every original/zh pair, reject any added fact, interpretation, recommendation, entity, number, time, causal claim, or certainty; any omitted qualification, condition, entity, number, time, quote, link, or material fact; any conversion of speculation to fact; or any summary, restructuring, or editorial rewrite instead of a complete translation.

Write exactly one JSON object to translation_audit.json and nothing else. Use this pass form: {"status":"pass","issues":[]}.
Use this fail form: {"status":"fail","issues":[{"paragraph_index":1,"type":"added_fact|omission|overstatement|rewrite","source_evidence":"...","translation_evidence":"...","required_fix":"..."}]}.
Use pass only when every pair is a direct, complete translation. Any uncertainty is fail."""


def _rewrite_chinese_detail_as_original(article: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    """Switch a previously validated Chinese brief from translation to original-text mode."""
    if _is_chinese_original_detail(detail):
        _validate_chinese_original_sequence(detail, article["raw_text"], article["item_id"])
        _validate_paragraph_split(detail, article["raw_text"], article["item_id"])
        return detail
    rewritten = {**detail, "paragraphs": []}
    for paragraph in detail["paragraphs"]:
        original = paragraph.get("original")
        if not isinstance(original, str) or not original:
            raise ContractError(f"Chinese original rewrite requires validated original paragraphs: {article['item_id']}")
        rewritten["paragraphs"].append({"zh": original, "original": None})
    _validate_chinese_original_sequence(rewritten, article["raw_text"], article["item_id"])
    _validate_paragraph_split(rewritten, article["raw_text"], article["item_id"])
    return rewritten


def _cjk_len(text: str) -> int:
    return sum(1 for char in text if "\u4e00" <= char <= "\u9fff")


def _writing_retry_feedback(detail_path: Path, error: str) -> str:
    """Add structural guidance to a format-retry prompt without length gates."""
    try:
        rows = list(read_jsonl(detail_path))
    except (OSError, ValueError, json.JSONDecodeError):
        return "\n结构自检不可用：先按字段契约逐项自查后再输出。"
    if len(rows) != 1:
        return "\n结构自检不可用：当前输出必须恰好一行 JSON。"
    return (
        "\n结构自检：标题和正文内容长度不设硬门槛；请只修复字段类型、单段/两段结构、"
        "顶层字段集合、关键词枚举、原文段落对应关系和证据引用问题。\n"
    )


def _validate_paragraph_split(detail: dict[str, Any], raw_text: str, item_id: str) -> None:
    """Reject undivided or under-split bilingual bodies.

    Gates:
    1. Long articles cannot be a single {zh, original} pair.
    2. Required minimum paragraph count scales with raw_text length.
    3. No single original block may swallow almost the whole body.
    """
    paragraphs = detail.get("paragraphs") or []
    if not paragraphs:
        raise ContractError(f"detail brief missing paragraphs: {item_id}")

    raw = (raw_text or "").strip()
    raw_len = len(raw)
    chinese_original_mode = all(p.get("original") is None for p in paragraphs)
    originals = [str(p.get("original") or "") for p in paragraphs]
    zhs = [str(p.get("zh") or "") for p in paragraphs]
    n = len(paragraphs)
    max_original = max((len(o) for o in originals), default=0)
    max_zh_cjk = max((_cjk_len(z) for z in zhs), default=0)

    # Truly short notes may stay one paragraph.
    if n == 1 and raw_len < 500 and max_original < 400 and max_zh_cjk < 180:
        return

    # Minimum split count by body length.
    if raw_len >= 3000:
        min_paras = 4
    elif raw_len >= 1500:
        min_paras = 3
    elif raw_len >= 500:
        min_paras = 2
    else:
        min_paras = 1
    if n < min_paras:
        raise ContractError(
            "detail brief under-split paragraphs "
            f"(got {n}, need >={min_paras}; raw_text={raw_len} chars): {item_id}"
        )

    # Even with multiple pairs, forbid one mega original that is most of the body.
    if not chinese_original_mode and raw_len >= 600 and max_original >= max(800, int(raw_len * 0.7)):
        raise ContractError(
            "detail brief has an oversized original block that must be split further "
            f"(max_original={max_original}, raw_text={raw_len}): {item_id}"
        )
    if max_zh_cjk >= 350 and n < 3 and raw_len >= 800:
        raise ContractError(
            "detail brief Chinese side is still too chunky; split into more paragraphs "
            f"(max_zh_cjk={max_zh_cjk}, paragraphs={n}): {item_id}"
        )


def rewrite_details(
    date: str,
    item_ids: list[str] | None = None,
    *,
    workspace: str | Path = ".",
    model: str | None = None,
    workers: int = WRITING_WORKERS,
    refresh_all: bool = False,
) -> dict[str, Any]:
    """Rewrite selected detail briefs in place, then return rewrite stats.

    If item_ids is None, rewrite every published detail that currently fails the
    multi-paragraph split gate. ``refresh_all`` deliberately rewrites selected
    items even when their page prose is already valid, for contract additions
    such as evidenced cover anchors.
    """
    paths = Paths(Path(workspace).resolve(), date)
    if not paths.reviewed.exists() or not paths.details.exists():
        raise ContractError(f"missing reviewed/details for {date}")
    reviewed = {row["item_id"]: row for row in read_jsonl(paths.reviewed)}
    details = {row["item_id"]: row for row in read_jsonl(paths.details)}
    published_ids = {row["item_id"] for row in read_jsonl(paths.run / "published.jsonl")} if (paths.run / "published.jsonl").exists() else set()

    if item_ids is None:
        targets = []
        for item_id, detail in details.items():
            if published_ids and item_id not in published_ids:
                continue
            article = reviewed.get(item_id)
            if not article:
                continue
            try:
                _validate_paragraph_split(detail, article.get("raw_text") or "", item_id)
            except ContractError:
                targets.append(item_id)
    else:
        targets = list(dict.fromkeys(item_ids))

    missing = [item_id for item_id in targets if item_id not in reviewed]
    if missing:
        raise ContractError(f"rewrite targets missing from reviewed_articles: {missing}")

    # Backup current details once per rewrite batch.
    backup = paths.run / f"detail_briefs.pre_rewrite_{Date.today().isoformat()}.jsonl"
    if not backup.exists():
        backup.write_text(paths.details.read_text(encoding="utf-8"), encoding="utf-8")

    workstation = paths.run / "rewrite_workstation"
    shutil.rmtree(workstation, ignore_errors=True)
    workstation.mkdir(parents=True)
    skill = paths.root / "skills" / "single-brief-format.md"
    rejected_path = paths.run / "rewrite_rejections.jsonl"
    if not rejected_path.exists():
        write_jsonl(rejected_path, [])

    rewritten: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="foi-rewrite") as executor:
        futures = {}
        for index, item_id in enumerate(targets, start=1):
            article = reviewed[item_id]
            if _is_chinese_source(article["raw_text"]) and not refresh_all:
                try:
                    rewritten[item_id] = _rewrite_chinese_detail_as_original(article, details[item_id])
                    _log(f"[foi] rewrite Chinese original ok {item_id} paragraphs={len(rewritten[item_id]['paragraphs'])}")
                except ContractError as exc:
                    failures.append({"item_id": item_id, "reason": str(exc)})
                    append_jsonl(rejected_path, [{"item_id": item_id, "source_url": article["source_url"], "reason": str(exc)}])
                continue
            futures[executor.submit(_write_one, workstation, article, skill, model, index)] = item_id
        for future in as_completed(futures):
            item_id = futures[future]
            article, detail, error = future.result()
            if error or detail is None:
                failures.append({"item_id": item_id, "reason": error or "empty detail"})
                append_jsonl(rejected_path, [{"item_id": item_id, "source_url": article["source_url"], "reason": error or "empty detail"}])
                _log(f"[foi] rewrite fail {item_id}: {error}")
                continue
            rewritten[item_id] = detail
            _log(f"[foi] rewrite ok {item_id} paragraphs={len(detail.get('paragraphs') or [])}")

    # Merge successful rewrites back into detail_briefs.jsonl, keep order stable.
    merged = []
    seen = set()
    for row in read_jsonl(paths.details):
        item_id = row["item_id"]
        if item_id in rewritten:
            merged.append(rewritten[item_id])
        else:
            merged.append(row)
        seen.add(item_id)
    for item_id, detail in rewritten.items():
        if item_id not in seen:
            merged.append(detail)
    write_jsonl(paths.details, merged)
    shutil.rmtree(workstation, ignore_errors=True)

    result = {
        "date": date,
        "targets": len(targets),
        "rewritten": len(rewritten),
        "failed": len(failures),
        "failed_ids": [row["item_id"] for row in failures],
        "rewritten_ids": sorted(rewritten),
        "backup": str(backup),
    }
    _log(f"[foi] rewrite done {result}")
    return result



def _codex_disabled_skill_config_args() -> list[str]:
    """Hide selected user skills from FOI Codex workers via config overrides.

    Discovery agents kept trying `agent-reach` / Exa even though open search must
    use Codex live web search. Default-disable that skill; override with
    FOI_CODEX_DISABLED_SKILLS (comma-separated names) or set it to ``none``.
    """
    raw = (os.environ.get("FOI_CODEX_DISABLED_SKILLS") or "agent-reach").strip()
    if raw.lower() in {"", "0", "false", "none", "-", "off"}:
        return []
    names = [part.strip() for part in raw.split(",") if part.strip()]
    if not names:
        return []
    entries = ", ".join(f'{{name="{name}", enabled=false}}' for name in names)
    return ["-c", f"skills.config=[{entries}]"]


def _codex(
    workstation: Path,
    prompt: str,
    model: str | None,
    *,
    search: bool = False,
    max_attempts: int | None = None,
    timeout_seconds: int | None = None,
    persist_cli_output: bool = False,
    attempt_label: str | None = None,
) -> None:
    command = ["codex"]
    if search:
        # Codex CLI v0.141 exposes web search on the top-level command, not
        # under ``codex exec``.  Keep it before the subcommand for local smoke
        # tests and independent discovery workstations.
        command.append("--search")
    command.extend(["exec", "--ephemeral", "--cd", str(workstation), "--sandbox", "workspace-write", "--skip-git-repo-check"])
    # Optional dedicated CLI profile so FOI can use a different provider/model
    # without rewriting the desktop/global ~/.codex/config.toml.
    profile = (os.environ.get("FOI_CODEX_PROFILE") or os.environ.get("CODEX_PROFILE") or "").strip()
    if profile:
        command.extend(["--profile", profile])
    if model:
        command.extend(["--model", model])
    command.extend(_codex_disabled_skill_config_args())
    command.append(prompt)
    attempts = MAX_ATTEMPTS if max_attempts is None else max_attempts
    timeout = CODEX_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
    if attempts < 1:
        raise ValueError("max_attempts must be positive")
    if timeout < 1:
        raise ValueError("timeout_seconds must be positive")
    failures = []
    for attempt in range(1, attempts + 1):
        process = subprocess.Popen(
            command,
            text=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        stdout_text = ""
        stderr_text = ""
        timed_out = False
        try:
            stdout_text, stderr_text = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            stdout_text, stderr_text = _terminate_process_group(process)
            failures.append(f"attempt {attempt}/{attempts}: timed out after {timeout}s")
            if persist_cli_output:
                _persist_codex_cli_output(
                    workstation,
                    attempt_label or f"attempt-{attempt}",
                    stdout_text=stdout_text,
                    stderr_text=stderr_text,
                    returncode=process.returncode,
                    timed_out=True,
                    timeout_seconds=timeout,
                )
            continue
        if persist_cli_output:
            _persist_codex_cli_output(
                workstation,
                attempt_label or f"attempt-{attempt}",
                stdout_text=stdout_text,
                stderr_text=stderr_text,
                returncode=process.returncode,
                timed_out=False,
                timeout_seconds=timeout,
            )
        if process.returncode == 0:
            return
        tail = (stderr_text or "")[-1000:]
        failures.append(f"attempt {attempt}/{attempts}: {tail}")
    raise RuntimeError(f"codex {workstation.name} failed after {attempts} attempts: {' | '.join(failures)}")


def _persist_codex_cli_output(
    workstation: Path,
    attempt_label: str,
    *,
    stdout_text: str,
    stderr_text: str,
    returncode: int | None,
    timed_out: bool,
    timeout_seconds: int,
) -> None:
    """Write truncated CLI streams so empty discovery exits are diagnosable."""
    workstation.mkdir(parents=True, exist_ok=True)
    stdout_tail = _tail_text(stdout_text or "", CODEX_OUTPUT_TAIL_CHARS)
    stderr_tail = _tail_text(stderr_text or "", CODEX_OUTPUT_TAIL_CHARS)
    (workstation / f"codex_{attempt_label}.stdout.txt").write_text(stdout_tail, encoding="utf-8")
    (workstation / f"codex_{attempt_label}.stderr.txt").write_text(stderr_tail, encoding="utf-8")
    meta = {
        "attempt_label": attempt_label,
        "returncode": returncode,
        "timed_out": timed_out,
        "timeout_seconds": timeout_seconds,
        "stdout_chars": len(stdout_text or ""),
        "stderr_chars": len(stderr_text or ""),
        "stdout_tail_chars": len(stdout_tail),
        "stderr_tail_chars": len(stderr_tail),
    }
    (workstation / f"codex_{attempt_label}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _tail_text(text: str, limit: int) -> str:
    if limit < 1 or len(text) <= limit:
        return text
    return text[-limit:]


def _terminate_process_group(process: subprocess.Popen[str]) -> tuple[str, str]:
    """Stop a timed-out Codex CLI and every descendant before retrying."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        stdout_text, stderr_text = process.communicate(timeout=5)
        return stdout_text or "", stderr_text or ""
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    stdout_text, stderr_text = process.communicate()
    return stdout_text or "", stderr_text or ""


def _load_state(paths: Paths) -> dict[str, Any]:
    if paths.state.exists():
        state = json.loads(paths.state.read_text(encoding="utf-8"))
        stages = dict(state.get("stages") or {})
        for stage in STAGES:
            stages.setdefault(stage, False)
        if stages.get("publish") and not stages.get("structure"):
            stages["structure"] = paths.structures.exists()
        # Historical runs completed before dedupe stage should not re-enter it.
        if stages.get("publish") and not stages.get("dedupe"):
            stages["dedupe"] = True
        state["stages"] = stages
        return state
    return {"date": paths.date, "stages": {stage: False for stage in STAGES}}


def _save_state(paths: Paths, state: dict[str, Any]) -> None:
    paths.state.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _discovery_prompt(date: str) -> str:
    return f"""你是一名专注于全球家族办公室（Family Office）的新闻研究助手。
目标是找到发布日期严格属于 {date} 的全球家办资讯 URL（候选池）。并行搜索必须覆盖以下 11 类：
1. 人员与团队变动：家办高管任命、离职、团队扩张、投资负责人更替、顾问或专业服务团队调整。
2. 家办 / 家族企业结构变化：新设、拆分、合并、重组家办；家族控股平台、家族企业、投资实体或治理架构调整。
3. 传承与治理：代际交接、继任、家族宪章、董事会治理、家族决策机制、下一代培养。
4. 家族纠纷与继承争议：继承权、遗嘱、遗产分配、控制权争夺或家族内部纠纷。
5. 信托、税务与财富结构：信托、基金会、保险、资产持有架构、税务筹划、财富保护与传承工具。
6. 税务居民、身份与跨境规划：移居、税务居民、国籍、居留、跨境资产及司法辖区规划。
7. 慈善、基金会与影响力：家族慈善、基金会捐赠、公益项目、影响力投资。
8. 诉讼、监管与争议：监管调查、处罚、制裁、欺诈指控、商业诉讼或外部法律争议。
9. 投资与配置动向：直接投资、基金、资产配置、并购、融资、退出、地产、私募和创投。
10. 区域迁移与生态变化：家办迁址、财富中心竞争、区域政策、服务机构集聚或市场环境变化。
11. 其他家办相关资讯：仍与家办、家族财富、家族企业或超高净值人群密切相关但不属于前十类。

这是第一阶段，只收“具体新闻/公告/专业解读”页面，不返回活动注册、会议日程、课程/网络研讨会、奖项报名、营销落地页、搜索结果页、标签/分类/目录页、公司/慈善机构注册查询页、年报或账目申报截止页面、招聘页、通用首页。页面中的活动举行日、注册截止日、公司成立日、账户/年报到期日、促销期、更新时间都不能作为收录理由。

不要判断最终是否采用或写作。本阶段只建候选 URL 池：该 URL 必须指向一篇独立内容，标题或摘要能看出与家办、家族财富、家族企业或超高净值人群有实质关系；搜索结果或页面迹象显示它可能发布于 {date} 即可先收录。不要因为无法 100% 核验发布日而整批留空——日期硬核验在后续 review，本阶段宁可多收候选。不要编造 URL。每行 JSON 只能写 url、title、search_run。

搜索通道硬规则：只使用本会话已启用的 Codex live web search。禁止调用、安装、配置或依赖 agent-reach、Exa、Firecrawl Search 或其他旁路搜索 skill/CLI；它们未配置也不许尝试，失败时不得写进结果总结当理由。旁路不可用时继续用 live web search 收集候选，并边搜边落盘 discovery_urls.jsonl。
把活动/注册/目录页排除后不得收工：必须换 query 继续搜。未写满目标条数且 live search 次数不足时，禁止以“全是不合格页/没有结果”结束。"""


def _review_prompt(date: str) -> str:
    return f"""只读取 article_bodies.jsonl。对每条可用正文，只能依据输入中的 date_published、visible_date_text 和 raw_text 判断发布日期是否严格为 {date}。

日期拒绝硬规则：只要 date_published、visible_date_text 或 raw_text 中任意一处存在明确且属于当前文章的发布日期，证明其发布于 {date}，你绝对不得输出 reject_date，必须继续做相关性与分类判断。三处证据之间不需要重复印证，一处成立即通过日期门。只有三处都没有可归属给当前文章的 {date} 发布日期证据，或唯一可归属的发布日期明确是其他日期时，才可以输出 reject_date。不得把活动日期、图片日期、正文历史日期、推荐文章日期或更新时间当作发布日期。
对通过日期且与家办、家族财富、家族企业或超高净值人群有关系的文章，判断其唯一主分类：人员与团队变动、家办 / 家族企业结构变化、传承与治理、家族纠纷与继承争议、信托、税务与财富结构、税务居民、身份与跨境规划、慈善、基金会与影响力、诉讼、监管与争议、投资与配置动向、区域迁移与生态变化、其他家办相关资讯。没有实质关系的文章不输出。
只输出 reviewed_articles.jsonl。每行字段必须且只能为 item_id、source_url、source_name、title_original、published_date、date_evidence、category、region_tags、content_shape、raw_text。item_id 用 article_ 加 source_url 的稳定 hash；content_shape 只能为具体事件、趋势观察、政策解读、榜单 / 报告。不得搜索、不得补事实。"""
