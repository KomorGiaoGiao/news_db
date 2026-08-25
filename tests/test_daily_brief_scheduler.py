import threading
import argparse
import sqlite3

from tools.daily_brief_scheduler import (
    SchedulerPaths,
    claim_one,
    connect,
    enqueue,
    mark_retry_or_failed,
    reclaim_orphaned_live_jobs,
    recover_stale_jobs,
    reset_dates_for_fresh_run,
    reset_dates_for_stage_rerun,
    release_for_system_error,
    start_job,
    _rerun_token_applied,
    parse_stage_rerun_requests,
    artifact_signature,
)


def test_atomic_claim_never_returns_a_date_twice(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        dates = [f"2026-07-{day:02d}" for day in range(1, 11)]
        enqueue(conn, dates, model="test", search_workers=1, search_rounds=1)
    finally:
        conn.close()
    claimed = []
    lock = threading.Lock()

    def claim(worker: str) -> None:
        local = connect(paths)
        try:
            row = claim_one(local, worker)
            if row:
                with lock:
                    claimed.append(row["date"])
        finally:
            local.close()

    threads = [threading.Thread(target=claim, args=(f"worker-{index}",)) for index in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(claimed) == 10
    assert len(set(claimed)) == 10


def test_claim_one_can_be_limited_to_requested_dates(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-05-09", "2026-07-29"], model="test", search_workers=1, search_rounds=1)

        claimed = claim_one(conn, "only-729", allowed_dates={"2026-07-29"})

        assert claimed and claimed["date"] == "2026-07-29"
        assert conn.execute("SELECT status FROM daily_jobs WHERE date='2026-05-09'").fetchone()[0] == "queued"
    finally:
        conn.close()


def test_connect_migrates_existing_queue_with_stage_rerun_columns(tmp_path):
    paths = SchedulerPaths(tmp_path)
    paths.base.mkdir(parents=True)
    legacy = sqlite3.connect(paths.db)
    legacy.execute(
        "CREATE TABLE daily_jobs (date TEXT PRIMARY KEY, status TEXT NOT NULL, available_at REAL NOT NULL)"
    )
    legacy.close()

    conn = connect(paths)
    try:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(daily_jobs)")}
        assert {"rerun_stage", "rerun_token"} <= columns
    finally:
        conn.close()


def test_parse_stage_rerun_requests_requires_date_stage_pairs():
    assert parse_stage_rerun_requests([
        "2026-07-01:writing", "2026-07-02:publish",
    ]) == {"2026-07-01": "writing", "2026-07-02": "publish"}


def test_retry_budget_ends_in_terminal_failure(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01"], model="test", search_workers=1, search_rounds=1)
        claim_one(conn, "one")
        assert mark_retry_or_failed(conn, "2026-07-01", max_retries=3, backoff_seconds=0, max_backoff_seconds=0, error="one") == "retry_wait"
        claim_one(conn, "two")
        assert mark_retry_or_failed(conn, "2026-07-01", max_retries=3, backoff_seconds=0, max_backoff_seconds=0, error="two") == "retry_wait"
        claim_one(conn, "three")
        assert mark_retry_or_failed(conn, "2026-07-01", max_retries=3, backoff_seconds=0, max_backoff_seconds=0, error="three") == "failed"
        row = conn.execute("SELECT status, attempts FROM daily_jobs WHERE date='2026-07-01'").fetchone()
        assert tuple(row) == ("failed", 3)
    finally:
        conn.close()


def test_stale_running_job_with_dead_child_is_released(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01"], model="test", search_workers=1, search_rounds=1)
        claim_one(conn, "one")
        conn.execute("UPDATE daily_jobs SET child_pid=? WHERE date='2026-07-01'", (99999999,))
        recover_stale_jobs(conn, paths)
        assert conn.execute("SELECT status FROM daily_jobs WHERE date='2026-07-01'").fetchone()[0] == "retry_wait"
    finally:
        conn.close()


def test_system_error_releases_without_consuming_retry_budget(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01"], model="test", search_workers=1, search_rounds=1)
        claim_one(conn, "one")
        release_for_system_error(conn, "2026-07-01", "429 Too Many Requests", delay_seconds=0)
        row = conn.execute("SELECT status, attempts FROM daily_jobs WHERE date='2026-07-01'").fetchone()
        assert tuple(row) == ("retry_wait", 0)
    finally:
        conn.close()


def test_completed_state_reconciles_even_if_parent_died(tmp_path):
    paths = SchedulerPaths(tmp_path)
    run_dir = tmp_path / "data" / "daily_brief" / "2026-07-01"
    run_dir.mkdir(parents=True)
    run_dir.joinpath("state.json").write_text(
        '{"stages":{"discovery":true,"fetch":true,"review":true,"writing":true,"dedupe":true,"structure":true,"publish":true}}',
        encoding="utf-8",
    )
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01"], model="test", search_workers=1, search_rounds=1)
        claim_one(conn, "one")
        recover_stale_jobs(conn, paths)
        assert conn.execute("SELECT status FROM daily_jobs WHERE date='2026-07-01'").fetchone()[0] == "completed"
    finally:
        conn.close()


def test_artifact_signature_changes_when_worker_receipt_arrives(tmp_path):
    run_dir = tmp_path / "data" / "daily_brief" / "2026-07-01" / "discovery_workstations" / "round-1-worker-01"
    run_dir.mkdir(parents=True)
    before = artifact_signature(tmp_path, "2026-07-01")
    run_dir.joinpath("discovery_urls.jsonl").write_text('{"url":"https://example.com"}\n', encoding="utf-8")
    assert artifact_signature(tmp_path, "2026-07-01") != before


def test_fresh_reset_requeues_only_the_requested_date_with_new_search_config(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01", "2026-07-02"], model="old", search_workers=7, search_rounds=1)
        claim_one(conn, "one")
        reset_dates_for_fresh_run(
            conn, ["2026-07-01"], model="gpt-5.6-luna", search_workers=7, search_rounds=2,
        )
        first = conn.execute(
            "SELECT status, attempts, child_pid, model, search_workers, search_rounds FROM daily_jobs WHERE date='2026-07-01'"
        ).fetchone()
        second = conn.execute(
            "SELECT status, model, search_rounds FROM daily_jobs WHERE date='2026-07-02'"
        ).fetchone()
        assert tuple(first) == ("queued", 0, None, "gpt-5.6-luna", 7, 2)
        assert tuple(second) == ("queued", "old", 1)
    finally:
        conn.close()


def test_enqueue_reset_failed_refreshes_queued_job_configuration(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01"], model="old", search_workers=5, search_rounds=1)

        assert enqueue(
            conn, ["2026-07-01"], model="gpt-5.6-luna", search_workers=7,
            search_rounds=2, reset_failed=True,
        ) == 1

        row = conn.execute(
            "SELECT status, attempts, model, search_workers, search_rounds FROM daily_jobs WHERE date='2026-07-01'"
        ).fetchone()
        assert tuple(row) == ("queued", 0, "gpt-5.6-luna", 7, 2)
    finally:
        conn.close()


def test_stage_rerun_request_is_durable_and_requeues_completed_date(tmp_path):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    try:
        enqueue(conn, ["2026-07-01", "2026-07-02"], model="old", search_workers=7, search_rounds=1)
        conn.execute(
            "UPDATE daily_jobs SET status='completed', attempts=3, completed_at=1 WHERE date='2026-07-01'"
        )

        tokens = reset_dates_for_stage_rerun(
            conn, {"2026-07-01": "writing"}, model="gpt-5.6-luna",
            search_workers=7, search_rounds=2,
        )

        first = conn.execute(
            "SELECT status, attempts, model, search_rounds, rerun_stage, rerun_token, completed_at "
            "FROM daily_jobs WHERE date='2026-07-01'"
        ).fetchone()
        second = conn.execute(
            "SELECT status, rerun_stage, rerun_token FROM daily_jobs WHERE date='2026-07-02'"
        ).fetchone()
        assert tuple(first[:5]) == ("queued", 0, "gpt-5.6-luna", 2, "writing")
        assert first[5] == tokens["2026-07-01"]
        assert first[6] is None
        assert tuple(second) == ("queued", None, None)
    finally:
        conn.close()


def test_start_job_passes_durable_stage_rerun_to_child(tmp_path, monkeypatch):
    paths = SchedulerPaths(tmp_path)
    conn = connect(paths)
    commands = []

    class Process:
        pid = 12345

        def poll(self):
            return None

    monkeypatch.setattr(
        "tools.daily_brief_scheduler.subprocess.Popen",
        lambda command, **_kwargs: commands.append(command) or Process(),
    )
    try:
        enqueue(conn, ["2026-07-01"], model="test", search_workers=1, search_rounds=1)
        conn.execute(
            "UPDATE daily_jobs SET status='running', rerun_stage='dedupe', rerun_token='token-1' "
            "WHERE date='2026-07-01'"
        )
        job = dict(conn.execute("SELECT * FROM daily_jobs WHERE date='2026-07-01'").fetchone())
        args = argparse.Namespace(
            model="test", search_workers=1, search_rounds=1, dry_run=False, fresh_dates=set(),
        )

        running = start_job(conn, paths, job, args)
        running.log_file.close()

        assert commands[0][-4:] == ["--rerun-stage", "dedupe", "--rerun-token", "token-1"]
    finally:
        conn.close()


def test_rerun_token_is_pending_until_pipeline_records_it(tmp_path):
    run = tmp_path / "data" / "daily_brief" / "2026-07-01"
    run.mkdir(parents=True)
    run.joinpath("state.json").write_text(
        '{"stages":{"discovery":true,"fetch":true,"review":true,"writing":true,'
        '"dedupe":true,"structure":true,"publish":true}}',
        encoding="utf-8",
    )

    assert not _rerun_token_applied(tmp_path, "2026-07-01", "token-1")

    run.joinpath("state.json").write_text(
        '{"stages":{},"rerun_history":[{"request_token":"token-1","stage":"dedupe"}]}',
        encoding="utf-8",
    )
    assert _rerun_token_applied(tmp_path, "2026-07-01", "token-1")
