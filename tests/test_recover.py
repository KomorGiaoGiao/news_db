import sqlite3
from datetime import datetime, timedelta, timezone

from tools.init_db import init_db
from tools.recover import recover_release_locks, recover_retry_failed


def test_release_locks_marks_stale_running_tasks_failed(tmp_path):
    db_path = tmp_path / "intel.db"
    init_db(db_path)
    old_time = (datetime.now(timezone.utc) - timedelta(minutes=45)).isoformat()

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO pipeline_runs
              (run_id, pipeline_name, started_at, status, args_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("run-1", "daily", old_time, "running", "{}"),
        )
        conn.execute(
            """
            INSERT INTO pipeline_tasks
              (task_id, run_id, step_id, tool_name, status, attempts, locked_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("task-1", "run-1", "step", "tool", "running", 0, old_time, old_time, old_time),
        )

    released = recover_release_locks(db_path, "run-1", stale_minutes=30)

    assert released == 1
    with sqlite3.connect(db_path) as conn:
        status, attempts = conn.execute(
            "SELECT status, attempts FROM pipeline_tasks WHERE task_id = ?",
            ("task-1",),
        ).fetchone()
        audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    assert status == "failed"
    assert attempts == 1
    assert audit_count == 1


def test_retry_failed_reruns_failed_task_command(tmp_path):
    db_path = tmp_path / "intel.db"
    marker = tmp_path / "marker.txt"
    now = datetime.now(timezone.utc).isoformat()
    command = (
        "python -c \"from pathlib import Path; "
        f"Path(r'{marker}').write_text('retried', encoding='utf-8')\""
    )
    init_db(db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO pipeline_runs
              (run_id, pipeline_name, started_at, status, args_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("run-2", "daily", now, "failed", "{}"),
        )
        conn.execute(
            """
            INSERT INTO pipeline_tasks
              (task_id, run_id, step_id, tool_name, status, attempts, input_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("task-2", "run-2", "step", "tool", "failed", 1, command, now, now),
        )

    retried = recover_retry_failed(db_path, "run-2", max_attempts=3)

    assert retried == 1
    assert marker.read_text(encoding="utf-8") == "retried"
    with sqlite3.connect(db_path) as conn:
        status, attempts = conn.execute(
            "SELECT status, attempts FROM pipeline_tasks WHERE task_id = ?",
            ("task-2",),
        ).fetchone()
        audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    assert status == "success"
    assert attempts == 2
    assert audit_count == 1

