import threading
import argparse

from tools.daily_brief_scheduler import (
    SchedulerPaths,
    claim_one,
    connect,
    enqueue,
    mark_retry_or_failed,
    reclaim_orphaned_live_jobs,
    recover_stale_jobs,
    release_for_system_error,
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
