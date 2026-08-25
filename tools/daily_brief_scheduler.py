#!/usr/bin/env python3
"""Durable parent scheduler for concurrent ``foi run --date`` jobs.

The daily brief pipeline remains the only implementation of the seven daily
stages.  This module only owns date-level queueing, child-process health and
retries, so interrupted batches can resume without replaying finished dates.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import date as Date
from pathlib import Path
from typing import Any, Iterable


STAGES = ("discovery", "fetch", "review", "writing", "dedupe", "structure", "publish")
RERUNNABLE_STAGES = STAGES[2:]
SYSTEM_ERROR_PATTERNS = (
    "429", "rate limit", "quota", "credit", "billing", "too many requests",
    "temporarily unavailable", "service unavailable", "connection reset",
)


def _now() -> float:
    return time.time()


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(message: str) -> None:
    print(f"[{_timestamp()}] {message}", flush=True)


@dataclass(frozen=True)
class SchedulerPaths:
    root: Path

    @property
    def base(self) -> Path:
        return self.root / "data" / "daily_brief_scheduler"

    @property
    def db(self) -> Path:
        return self.base / "queue.sqlite3"

    @property
    def log_dir(self) -> Path:
        return self.root / "logs" / "foi_batch_scheduler"

    @property
    def pid_file(self) -> Path:
        return self.log_dir / "scheduler.pid"

    @property
    def scheduler_log(self) -> Path:
        return self.log_dir / "scheduler.log"


def connect(paths: SchedulerPaths) -> sqlite3.Connection:
    paths.base.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(paths.db, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_jobs (
            date TEXT PRIMARY KEY,
            status TEXT NOT NULL CHECK(status IN ('queued', 'running', 'retry_wait', 'completed', 'failed')),
            attempts INTEGER NOT NULL DEFAULT 0,
            available_at REAL NOT NULL DEFAULT 0,
            claimed_by TEXT,
            child_pid INTEGER,
            log_path TEXT,
            model TEXT,
            search_workers INTEGER,
            search_rounds INTEGER,
            started_at REAL,
            last_progress_at REAL,
            last_stage_fingerprint TEXT,
            completed_at REAL,
            last_error TEXT,
            rerun_stage TEXT,
            rerun_token TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(daily_jobs)").fetchall()}
    if "rerun_stage" not in columns:
        conn.execute("ALTER TABLE daily_jobs ADD COLUMN rerun_stage TEXT")
    if "rerun_token" not in columns:
        conn.execute("ALTER TABLE daily_jobs ADD COLUMN rerun_token TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_daily_jobs_runnable ON daily_jobs(status, available_at)")
    return conn


def validate_date(value: str) -> str:
    Date.fromisoformat(value)
    return value


def enqueue(conn: sqlite3.Connection, dates: Iterable[str], *, model: str, search_workers: int, search_rounds: int, reset_failed: bool = False) -> int:
    now = _now()
    added = 0
    for value in dates:
        date = validate_date(value)
        row = conn.execute("SELECT status FROM daily_jobs WHERE date = ?", (date,)).fetchone()
        if row is None:
            conn.execute(
                """INSERT INTO daily_jobs(date, status, model, search_workers, search_rounds, created_at, updated_at)
                   VALUES (?, 'queued', ?, ?, ?, ?, ?)""",
                (date, model, search_workers, search_rounds, now, now),
            )
            added += 1
        elif reset_failed and row["status"] in {"failed", "queued", "retry_wait"}:
            conn.execute(
                """UPDATE daily_jobs SET status='queued', attempts=0, available_at=0, child_pid=NULL,
                   claimed_by=NULL, last_error=NULL, completed_at=NULL, model=?, search_workers=?,
                   search_rounds=?, rerun_stage=NULL, rerun_token=NULL, updated_at=? WHERE date=?""",
                (model, search_workers, search_rounds, now, date),
            )
            added += 1
    return added


def reset_dates_for_fresh_run(
    conn: sqlite3.Connection,
    dates: Iterable[str],
    *,
    model: str,
    search_workers: int,
    search_rounds: int,
) -> None:
    """Queue selected dates for one destructive-but-explicit ``foi run --fresh``.

    This is the only scheduler-owned reset path.  It does not touch the run
    directory itself: the child FOI command receives ``--fresh`` and owns the
    deletion/recreation of that one date's artifacts.  The override is consumed
    at first launch, so normal retry logic resumes partial durable work instead
    of repeatedly discarding it.
    """
    now = _now()
    for value in dates:
        date = validate_date(value)
        if conn.execute("SELECT 1 FROM daily_jobs WHERE date = ?", (date,)).fetchone() is None:
            raise ValueError(f"cannot fresh-reset unknown queued date: {date}")
        conn.execute(
            """UPDATE daily_jobs
               SET status='queued', attempts=0, available_at=0, claimed_by=NULL,
                   child_pid=NULL, model=?, search_workers=?, search_rounds=?,
                   started_at=NULL, last_progress_at=NULL, last_stage_fingerprint=NULL,
                   completed_at=NULL, last_error=NULL, rerun_stage=NULL, rerun_token=NULL, updated_at=?
               WHERE date=?""",
            (model, search_workers, search_rounds, now, date),
        )


def reset_dates_for_stage_rerun(
    conn: sqlite3.Connection,
    requests: dict[str, str],
    *,
    model: str,
    search_workers: int,
    search_rounds: int,
) -> dict[str, str]:
    """Durably queue one stage-reset request per date."""
    now = _now()
    tokens: dict[str, str] = {}
    for value, stage in requests.items():
        date = validate_date(value)
        if stage not in RERUNNABLE_STAGES:
            raise ValueError(f"unsupported rerun stage {stage!r}")
        row = conn.execute("SELECT status FROM daily_jobs WHERE date = ?", (date,)).fetchone()
        if row is None:
            raise ValueError(f"cannot rerun unknown queued date: {date}")
        if row["status"] == "running":
            raise ValueError(f"cannot rerun running date: {date}")
        token = uuid.uuid4().hex
        conn.execute(
            """UPDATE daily_jobs
               SET status='queued', attempts=0, available_at=0, claimed_by=NULL,
                   child_pid=NULL, model=?, search_workers=?, search_rounds=?,
                   started_at=NULL, last_progress_at=NULL, last_stage_fingerprint=NULL,
                   completed_at=NULL, last_error=NULL, rerun_stage=?, rerun_token=?, updated_at=?
               WHERE date=?""",
            (model, search_workers, search_rounds, stage, token, now, date),
        )
        tokens[date] = token
    return tokens


def parse_stage_rerun_requests(values: Iterable[str]) -> dict[str, str]:
    requests: dict[str, str] = {}
    for value in values:
        date, separator, stage = value.partition(":")
        if not separator or not date or not stage:
            raise ValueError(f"invalid --rerun-date {value!r}; expected YYYY-MM-DD:STAGE")
        validate_date(date)
        if stage not in RERUNNABLE_STAGES:
            allowed = ", ".join(RERUNNABLE_STAGES)
            raise ValueError(f"unsupported rerun stage {stage!r}; choose one of: {allowed}")
        if date in requests and requests[date] != stage:
            raise ValueError(f"conflicting rerun stages for {date}")
        requests[date] = stage
    return requests


def _state_fingerprint(root: Path, date: str) -> tuple[bool, str]:
    path = root / "data" / "daily_brief" / date / "state.json"
    if not path.exists():
        return False, "missing"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        stages = state.get("stages") or {}
        fingerprint = ",".join(stage for stage in STAGES if stages.get(stage))
        return all(stages.get(stage) is True for stage in STAGES), fingerprint or "none"
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"invalid:{type(exc).__name__}"


def _rerun_token_applied(root: Path, date: str, token: str | None) -> bool:
    if not token:
        return True
    path = root / "data" / "daily_brief" / date / "state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return any(
        isinstance(row, dict) and str(row.get("request_token") or "") == token
        for row in state.get("rerun_history") or []
    )


def _pid_live(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _scheduler_pid(worker_id: str | None) -> int | None:
    if not worker_id:
        return None
    prefix = "daily-brief-scheduler-"
    if not worker_id.startswith(prefix):
        return None
    try:
        return int(worker_id.removeprefix(prefix))
    except ValueError:
        return None


def _terminate_orphan_pid(pid: int, date: str) -> None:
    _log(f"[orphan-terminate] date={date} child_pid={pid}")
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    deadline = _now() + 10
    while _pid_live(pid) and _now() < deadline:
        time.sleep(0.2)
    if _pid_live(pid):
        _log(f"[orphan-kill] date={date} child_pid={pid}")
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def recover_stale_jobs(conn: sqlite3.Connection, paths: SchedulerPaths) -> None:
    """Reconcile jobs left behind by a crashed scheduler without killing live children."""
    now = _now()
    for row in conn.execute("SELECT * FROM daily_jobs WHERE status='running'").fetchall():
        complete, fingerprint = _state_fingerprint(paths.root, row["date"])
        rerun_applied = _rerun_token_applied(paths.root, row["date"], row["rerun_token"])
        if complete and rerun_applied:
            conn.execute(
                "UPDATE daily_jobs SET status='completed', completed_at=?, updated_at=?, last_stage_fingerprint=? WHERE date=?",
                (now, now, fingerprint, row["date"]),
            )
            _log(f"[reconcile-complete] date={row['date']}")
        elif not _pid_live(row["child_pid"]):
            conn.execute(
                """UPDATE daily_jobs SET status='retry_wait', available_at=?, child_pid=NULL, claimed_by=NULL,
                   last_error=?, updated_at=?, last_stage_fingerprint=? WHERE date=?""",
                (now, "recovered orphaned job: child process not live", now, fingerprint, row["date"]),
            )
            _log(f"[reconcile-release] date={row['date']} reason=dead-child")


def reclaim_orphaned_live_jobs(conn: sqlite3.Connection, paths: SchedulerPaths) -> None:
    """Stop children whose parent scheduler is gone, then resume from state.json."""
    now = _now()
    for row in conn.execute("SELECT * FROM daily_jobs WHERE status='running'").fetchall():
        parent_pid = _scheduler_pid(row["claimed_by"])
        child_pid = row["child_pid"]
        if parent_pid is None or _pid_live(parent_pid) or not _pid_live(child_pid):
            continue
        _terminate_orphan_pid(child_pid, row["date"])
        complete, fingerprint = _state_fingerprint(paths.root, row["date"])
        rerun_applied = _rerun_token_applied(paths.root, row["date"], row["rerun_token"])
        if complete and rerun_applied:
            mark_completed(conn, row["date"], fingerprint)
            _log(f"[orphan-complete] date={row['date']}")
        else:
            conn.execute(
                """UPDATE daily_jobs SET status='queued', child_pid=NULL, claimed_by=NULL,
                   last_error=?, last_stage_fingerprint=?, updated_at=? WHERE date=?""",
                ("reclaimed after parent scheduler exited", fingerprint, now, row["date"]),
            )
            _log(f"[orphan-requeue] date={row['date']} stages={fingerprint}")


def claim_one(
    conn: sqlite3.Connection, worker_id: str, *, allowed_dates: set[str] | None = None,
) -> dict[str, Any] | None:
    now = _now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        filters = "status IN ('queued', 'retry_wait') AND available_at <= ?"
        params: list[Any] = [now]
        if allowed_dates is not None:
            if not allowed_dates:
                conn.execute("COMMIT")
                return None
            filters += f" AND date IN ({','.join('?' for _ in allowed_dates)})"
            params.extend(sorted(allowed_dates))
        row = conn.execute(
            f"SELECT * FROM daily_jobs WHERE {filters} ORDER BY created_at, date LIMIT 1",
            params,
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        conn.execute(
            """UPDATE daily_jobs SET status='running', claimed_by=?, started_at=?, last_progress_at=?,
               updated_at=?, child_pid=NULL WHERE date=? AND status IN ('queued', 'retry_wait')""",
            (worker_id, now, now, now, row["date"]),
        )
        if conn.execute("SELECT changes()").fetchone()[0] != 1:
            conn.execute("ROLLBACK")
            return None
        conn.execute("COMMIT")
        return dict(row)
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def retry_backoff(seconds: float, cap: float, attempt: int) -> float:
    return min(cap, seconds * (2 ** max(0, attempt - 1))) if seconds > 0 else 0


def classify_error(message: str) -> str:
    lower = message.lower()
    return "system" if any(pattern in lower for pattern in SYSTEM_ERROR_PATTERNS) else "task"


def log_tail(path: Path, limit: int = 8000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")[-limit:]
    except OSError:
        return ""


def mark_retry_or_failed(conn: sqlite3.Connection, date: str, *, max_retries: int, backoff_seconds: float, max_backoff_seconds: float, error: str) -> str:
    now = _now()
    row = conn.execute("SELECT attempts FROM daily_jobs WHERE date=?", (date,)).fetchone()
    if row is None:
        raise KeyError(date)
    attempt = int(row["attempts"]) + 1
    if attempt >= max_retries:
        conn.execute(
            """UPDATE daily_jobs SET status='failed', attempts=?, child_pid=NULL, claimed_by=NULL,
               last_error=?, updated_at=? WHERE date=?""",
            (attempt, error[:4000], now, date),
        )
        return "failed"
    delay = retry_backoff(backoff_seconds, max_backoff_seconds, attempt)
    conn.execute(
        """UPDATE daily_jobs SET status='retry_wait', attempts=?, available_at=?, child_pid=NULL,
           claimed_by=NULL, last_error=?, updated_at=? WHERE date=?""",
        (attempt, now + delay, error[:4000], now, date),
    )
    return "retry_wait"


def release_for_system_error(conn: sqlite3.Connection, date: str, error: str, delay_seconds: float = 300) -> None:
    """Keep provider outages out of a date's content-failure retry budget."""
    now = _now()
    conn.execute(
        """UPDATE daily_jobs SET status='retry_wait', available_at=?, child_pid=NULL, claimed_by=NULL,
           last_error=?, updated_at=? WHERE date=?""",
        (now + delay_seconds, error[:4000], now, date),
    )


def mark_completed(conn: sqlite3.Connection, date: str, fingerprint: str) -> None:
    now = _now()
    conn.execute(
        """UPDATE daily_jobs SET status='completed', child_pid=NULL, completed_at=?, updated_at=?,
           last_progress_at=?, last_stage_fingerprint=?, last_error=NULL,
           rerun_stage=NULL, rerun_token=NULL WHERE date=?""",
        (now, now, now, fingerprint, date),
    )


def update_progress(conn: sqlite3.Connection, date: str, fingerprint: str) -> None:
    conn.execute(
        "UPDATE daily_jobs SET last_progress_at=?, last_stage_fingerprint=?, updated_at=? WHERE date=?",
        (_now(), fingerprint, _now(), date),
    )


def terminate_process(process: subprocess.Popen[str], date: str, reason: str) -> None:
    _log(f"[terminate] date={date} pid={process.pid} reason={reason}")
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        _log(f"[kill] date={date} pid={process.pid}")
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            process.kill()
        process.wait(timeout=10)


@dataclass
class RunningJob:
    date: str
    process: subprocess.Popen[str]
    log_file: Any
    log_path: Path
    started_at: float = field(default_factory=_now)
    last_log_size: int = 0
    last_log_change_at: float = field(default_factory=_now)
    last_fingerprint: str = "missing"
    last_artifact_signature: str = ""
    rerun_stage: str | None = None
    rerun_token: str | None = None


def start_job(conn: sqlite3.Connection, paths: SchedulerPaths, job: dict[str, Any], args: argparse.Namespace) -> RunningJob:
    date = job["date"]
    paths.log_dir.mkdir(parents=True, exist_ok=True)
    log_path = paths.log_dir / f"{date.replace('-', '')}_{int(_now())}.log"
    log_file = open(log_path, "w", encoding="utf-8", buffering=1)
    command = [
        str(paths.root / ".venv" / "bin" / "python"), "-u", "-m", "tools.foi", "run",
        "--date", date, "--workspace", str(paths.root),
        "--model", job.get("model") or args.model,
        "--search-workers", str(job.get("search_workers") or args.search_workers),
        "--search-rounds", str(job.get("search_rounds") or args.search_rounds),
    ]
    fresh_dates = getattr(args, "fresh_dates", set())
    use_fresh = date in fresh_dates
    if use_fresh:
        command.append("--fresh")
    rerun_stage = str(job.get("rerun_stage") or "") or None
    rerun_token = str(job.get("rerun_token") or "") or None
    if rerun_stage:
        command.extend(["--rerun-stage", rerun_stage, "--rerun-token", rerun_token or ""])
    discovery_model = (os.environ.get("FOI_DISCOVERY_MODEL") or "").strip()
    if discovery_model and not rerun_stage:
        command.extend(["--discovery-model", discovery_model])
        discovery_profile = (os.environ.get("FOI_DISCOVERY_PROFILE") or "yuren").strip()
        if discovery_profile:
            command.extend(["--discovery-profile", discovery_profile])
        downstream_profile = (
            os.environ.get("FOI_DOWNSTREAM_PROFILE")
            or os.environ.get("FOI_CODEX_PROFILE")
            or ""
        ).strip()
        if downstream_profile:
            command.extend(["--downstream-profile", downstream_profile])
    if args.dry_run:
        dry_state_payload: dict[str, Any] = {
            "date": date, "stages": {stage: True for stage in STAGES},
        }
        if rerun_token:
            dry_state_payload["rerun_history"] = [{"request_token": rerun_token, "stage": rerun_stage}]
        dry_state = json.dumps(dry_state_payload)
        state_path = paths.root / "data" / "daily_brief" / date / "state.json"
        command = [
            sys.executable, "-c",
            "import pathlib,sys,time; p=pathlib.Path(sys.argv[1]); p.parent.mkdir(parents=True, exist_ok=True); "
            "p.write_text(sys.argv[2], encoding='utf-8'); print('dry run completed'); time.sleep(0.02)",
            str(state_path), dry_state,
        ]
    _log(f"[start] date={date} command={' '.join(command[:6])} ... log={log_path}")
    process = subprocess.Popen(
        command, cwd=str(paths.root), stdout=log_file, stderr=subprocess.STDOUT,
        text=True, start_new_session=True, env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONPATH": str(paths.root)},
    )
    if use_fresh:
        fresh_dates.discard(date)
    conn.execute("UPDATE daily_jobs SET child_pid=?, log_path=?, updated_at=? WHERE date=?", (process.pid, str(log_path), _now(), date))
    complete, fingerprint = _state_fingerprint(paths.root, date)
    return RunningJob(
        date=date, process=process, log_file=log_file, log_path=log_path,
        last_fingerprint=fingerprint, last_artifact_signature=artifact_signature(paths.root, date),
        rerun_stage=rerun_stage, rerun_token=rerun_token,
    )


def refresh_log(job: RunningJob) -> bool:
    try:
        size = job.log_path.stat().st_size
    except OSError:
        return False
    if size != job.last_log_size:
        job.last_log_size = size
        job.last_log_change_at = _now()
        return True
    return False


def artifact_signature(root: Path, date: str) -> str:
    """Compact progress signal for work that is durable but not logged by the date process."""
    run_dir = root / "data" / "daily_brief" / date
    interesting = (
        "discovery_urls.jsonl", "article_bodies.jsonl", "reviewed_articles.jsonl",
        "detail_briefs.jsonl", "event_structures.jsonl", "publish_queue.jsonl", "state.json",
    )
    files = [path for name in interesting if (path := run_dir / name).exists()]
    workstation_root = run_dir / "discovery_workstations"
    if workstation_root.exists():
        files.extend(workstation_root.glob("*/discovery_urls.jsonl"))
    summary = []
    for path in files:
        try:
            stat = path.stat()
        except OSError:
            continue
        summary.append(f"{path.relative_to(run_dir)}:{stat.st_size}:{stat.st_mtime_ns}")
    return "|".join(sorted(summary))


def job_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT status, COUNT(*) AS count FROM daily_jobs GROUP BY status").fetchall()
    totals = {row["status"]: row["count"] for row in rows}
    jobs = [dict(row) for row in conn.execute("SELECT * FROM daily_jobs ORDER BY date").fetchall()]
    return {"counts": totals, "jobs": jobs}


def scheduler(paths: SchedulerPaths, args: argparse.Namespace) -> int:
    conn = connect(paths)
    worker_id = f"daily-brief-scheduler-{os.getpid()}"
    running: list[RunningJob] = []
    consecutive_system_errors = 0
    recover_stale_jobs(conn, paths)
    reclaim_orphaned_live_jobs(conn, paths)
    _log(f"[scheduler] worker={worker_id} max_dates={args.max_dates} max_retries={args.max_retries}")
    try:
        while True:
            next_running: list[RunningJob] = []
            for job in running:
                changed = refresh_log(job)
                artifact = artifact_signature(paths.root, job.date)
                if artifact != job.last_artifact_signature:
                    job.last_artifact_signature = artifact
                    changed = True
                complete, fingerprint = _state_fingerprint(paths.root, job.date)
                if not _rerun_token_applied(paths.root, job.date, job.rerun_token):
                    complete = False
                    fingerprint = f"{fingerprint};rerun_pending={job.rerun_stage}"
                if changed or fingerprint != job.last_fingerprint:
                    job.last_fingerprint = fingerprint
                    update_progress(conn, job.date, fingerprint)
                    _log(f"[progress] date={job.date} stages={fingerprint}")
                returncode = job.process.poll()
                if complete:
                    if returncode is None:
                        terminate_process(job.process, job.date, "pipeline state completed")
                    job.log_file.close()
                    mark_completed(conn, job.date, fingerprint)
                    consecutive_system_errors = 0
                    _log(f"[complete] date={job.date}")
                    continue
                elapsed = (_now() - job.started_at) / 60
                idle = (_now() - job.last_log_change_at) / 60
                reason = ""
                if returncode is not None:
                    reason = (
                        f"child exited {returncode} before all stages completed; stages={fingerprint}; "
                        f"log={job.log_path}; tail={log_tail(job.log_path)}"
                    )
                elif elapsed > args.task_timeout_minutes:
                    reason = f"task timeout after {elapsed:.1f} minutes; stages={fingerprint}; log={job.log_path}"
                elif args.no_output_timeout_minutes > 0 and idle > args.no_output_timeout_minutes:
                    reason = f"no log output for {idle:.1f} minutes; stages={fingerprint}; log={job.log_path}"
                if reason:
                    if returncode is None:
                        terminate_process(job.process, job.date, reason)
                    job.log_file.close()
                    error_class = classify_error(reason)
                    if error_class == "system":
                        release_for_system_error(conn, job.date, reason)
                        outcome = "retry_wait"
                        consecutive_system_errors += 1
                    else:
                        outcome = mark_retry_or_failed(
                            conn, job.date, max_retries=args.max_retries, backoff_seconds=args.retry_backoff_seconds,
                            max_backoff_seconds=args.max_retry_backoff_seconds, error=reason,
                        )
                        consecutive_system_errors = 0
                    _log(f"[{outcome}] date={job.date} class={error_class} reason={reason}")
                    if (
                        args.max_consecutive_system_errors > 0
                        and consecutive_system_errors >= args.max_consecutive_system_errors
                    ):
                        _log(f"[circuit-open] consecutive system errors={consecutive_system_errors}; leaving dates queued for recovery")
                        return 2
                    if outcome == "failed" and args.stop_on_failure:
                        return 1
                    continue
                next_running.append(job)
            running = next_running

            while len(running) < args.max_dates:
                claimed = claim_one(conn, worker_id, allowed_dates=args.only_dates)
                if claimed is None:
                    break
                running.append(start_job(conn, paths, claimed, args))

            summary = job_summary(conn)["counts"]
            if args.only_dates:
                placeholders = ",".join("?" for _ in args.only_dates)
                runnable = conn.execute(
                    f"SELECT COUNT(*) FROM daily_jobs WHERE status IN ('queued', 'retry_wait') "
                    f"AND date IN ({placeholders})",
                    sorted(args.only_dates),
                ).fetchone()[0]
            else:
                runnable = summary.get("queued", 0) + summary.get("retry_wait", 0)
            if not running and runnable == 0:
                _log(f"[scheduler] no runnable dates remain counts={summary}")
                return 0 if not summary.get("failed", 0) else 1
            time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        _log("[scheduler] interrupted; releasing child jobs")
        for job in running:
            terminate_process(job.process, job.date, "keyboard interrupt")
            job.log_file.close()
            conn.execute("UPDATE daily_jobs SET status='queued', child_pid=NULL, claimed_by=NULL, updated_at=? WHERE date=?", (_now(), job.date))
        return 130
    finally:
        conn.close()


def write_pid_file(paths: SchedulerPaths) -> None:
    paths.log_dir.mkdir(parents=True, exist_ok=True)
    paths.pid_file.write_text(f"{os.getpid()}\n", encoding="utf-8")
    _log(f"[pid] wrote {paths.pid_file}")


def remove_pid_file(paths: SchedulerPaths) -> None:
    try:
        if paths.pid_file.exists() and paths.pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
            paths.pid_file.unlink()
            _log(f"[pid] removed {paths.pid_file}")
    except OSError as exc:
        _log(f"[pid-warning] {exc}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Concurrent parent scheduler for foi daily brief dates")
    parser.add_argument("--workspace", default=".")
    commands = parser.add_subparsers(dest="command", required=True)
    enqueue_parser = commands.add_parser("enqueue", help="Add dates to the durable queue")
    enqueue_parser.add_argument("--date", action="append", required=True)
    enqueue_parser.add_argument("--model", default="grok-4.5")
    enqueue_parser.add_argument("--search-workers", type=int, default=7)
    enqueue_parser.add_argument("--search-rounds", type=int, default=1)
    enqueue_parser.add_argument("--reset-failed", action="store_true")
    run_parser = commands.add_parser("run", help="Run queued dates concurrently until no runnable date remains")
    run_parser.add_argument("--date", action="append", default=[], help="Optionally enqueue dates before starting")
    run_parser.add_argument(
        "--only-date", action="append", default=[],
        help="Claim only these dates from the shared queue; leave all other jobs untouched",
    )
    run_parser.add_argument(
        "--fresh-date", action="append", default=[],
        help="Explicitly discard one queued date's local run artifacts once, then rerun it from discovery",
    )
    run_parser.add_argument(
        "--rerun-date", action="append", default=[], metavar="YYYY-MM-DD:STAGE",
        help="Requeue one date from writing, dedupe, structure, or publish while retaining upstream artifacts",
    )
    run_parser.add_argument("--model", default="grok-4.5")
    run_parser.add_argument("--search-workers", type=int, default=7)
    run_parser.add_argument("--search-rounds", type=int, default=1)
    run_parser.add_argument("--max-dates", type=int, default=2)
    run_parser.add_argument("--poll-interval", type=float, default=10)
    run_parser.add_argument("--task-timeout-minutes", type=float, default=180)
    run_parser.add_argument("--no-output-timeout-minutes", type=float, default=30)
    run_parser.add_argument("--max-retries", type=int, default=3)
    run_parser.add_argument("--retry-backoff-seconds", type=float, default=30)
    run_parser.add_argument("--max-retry-backoff-seconds", type=float, default=300)
    run_parser.add_argument("--stop-on-failure", action="store_true")
    run_parser.add_argument(
        "--max-consecutive-system-errors", type=int, default=3,
        help="Stop claiming after this many consecutive provider/quota failures; dates remain retry_wait",
    )
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument(
        "--detach-session", action="store_true",
        help="Create a dedicated session so a launcher shell cannot reap the parent scheduler",
    )
    commands.add_parser("status", help="Show durable queue status")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    paths = SchedulerPaths(Path(args.workspace).resolve())
    if args.command == "enqueue":
        conn = connect(paths)
        try:
            added = enqueue(conn, args.date, model=args.model, search_workers=args.search_workers, search_rounds=args.search_rounds, reset_failed=args.reset_failed)
            print(json.dumps({"enqueued": added, **job_summary(conn)}, ensure_ascii=False, indent=2))
        finally:
            conn.close()
        return 0
    if args.command == "status":
        conn = connect(paths)
        try:
            recover_stale_jobs(conn, paths)
            print(json.dumps(job_summary(conn), ensure_ascii=False, indent=2))
        finally:
            conn.close()
        return 0
    if args.max_dates < 1 or args.max_retries < 1:
        raise SystemExit("--max-dates and --max-retries must be >= 1")
    conn = connect(paths)
    try:
        if args.date:
            enqueue(conn, args.date, model=args.model, search_workers=args.search_workers, search_rounds=args.search_rounds)
        args.fresh_dates = set(args.fresh_date)
        rerun_requests = parse_stage_rerun_requests(args.rerun_date)
        overlap = args.fresh_dates & set(rerun_requests)
        if overlap:
            raise ValueError(f"dates cannot be both fresh and stage-rerun: {sorted(overlap)}")
        if args.fresh_dates:
            reset_dates_for_fresh_run(
                conn, args.fresh_dates, model=args.model,
                search_workers=args.search_workers, search_rounds=args.search_rounds,
            )
        if rerun_requests:
            reset_dates_for_stage_rerun(
                conn, rerun_requests, model=args.model,
                search_workers=args.search_workers, search_rounds=args.search_rounds,
            )
    finally:
        conn.close()

    # Empty --only-date must mean unrestricted; empty set would claim nothing forever.
    args.only_dates = {validate_date(value) for value in args.only_date} if args.only_date else None

    if args.detach_session:
        try:
            os.setsid()
            _log(f"[session] detached sid={os.getsid(0)} pgid={os.getpgrp()}")
        except OSError as exc:
            raise SystemExit(f"failed to detach scheduler session: {exc}") from exc

    def _interrupt(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    # Do not replace nohup's ignored SIGHUP handler.  The parent scheduler is
    # intentionally launched detached, while SIGTERM remains a graceful stop.
    signal.signal(signal.SIGTERM, _interrupt)
    write_pid_file(paths)
    atexit.register(remove_pid_file, paths)
    return scheduler(paths, args)


if __name__ == "__main__":
    raise SystemExit(main())
