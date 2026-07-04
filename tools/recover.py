from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tools.common.db import connect, initialize_database, insert_audit_log
from tools.common.time import utc_now_iso


def _command_for_current_python(command: str) -> str:
    if command.startswith("python "):
        return f"{sys.executable} {command.removeprefix('python ')}"
    return command


def recover_release_locks(db_path: str | Path, run_id: str, stale_minutes: int = 30) -> int:
    initialize_database(db_path)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)
    released = 0
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT task_id, status, attempts, locked_at
            FROM pipeline_tasks
            WHERE run_id = ? AND status = 'running' AND locked_at IS NOT NULL
            """,
            (run_id,),
        ).fetchall()
        for task_id, status, attempts, locked_at in rows:
            try:
                locked_dt = datetime.fromisoformat(locked_at)
            except ValueError:
                locked_dt = datetime.min.replace(tzinfo=timezone.utc)
            if locked_dt > cutoff:
                continue
            now = utc_now_iso()
            before = {"status": status, "attempts": attempts, "locked_at": locked_at}
            after = {"status": "failed", "attempts": attempts + 1, "locked_at": None}
            conn.execute(
                """
                UPDATE pipeline_tasks
                SET status = 'failed',
                    attempts = attempts + 1,
                    locked_at = NULL,
                    finished_at = ?,
                    error_code = 'stale_lock',
                    error_message = ?,
                    updated_at = ?
                WHERE task_id = ?
                """,
                (now, f"Released stale lock older than {stale_minutes} minutes", now, task_id),
            )
            insert_audit_log(
                conn,
                run_id=run_id,
                action="release-locks",
                object_type="pipeline_task",
                object_id=task_id,
                before=before,
                after=after,
                reason=f"Task locked for more than {stale_minutes} minutes",
            )
            released += 1
    return released


def recover_retry_failed(db_path: str | Path, run_id: str, max_attempts: int = 3) -> int:
    initialize_database(db_path)
    retried = 0
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT task_id, step_id, tool_name, attempts, input_json
            FROM pipeline_tasks
            WHERE run_id = ? AND status = 'failed' AND attempts < ?
            ORDER BY updated_at
            """,
            (run_id, max_attempts),
        ).fetchall()
        for task_id, step_id, tool_name, attempts, command in rows:
            if not command:
                continue
            now = utc_now_iso()
            before = {"status": "failed", "attempts": attempts}
            conn.execute(
                """
                UPDATE pipeline_tasks
                SET status = 'running',
                    attempts = attempts + 1,
                    locked_at = ?,
                    started_at = ?,
                    updated_at = ?
                WHERE task_id = ?
                """,
                (now, now, now, task_id),
            )
            completed = subprocess.run(_command_for_current_python(command), shell=True, text=True, capture_output=True)
            finished_at = utc_now_iso()
            if completed.returncode == 0:
                status = "success"
                error_code = None
                error_message = None
            else:
                status = "failed"
                error_code = str(completed.returncode)
                error_message = (completed.stderr or completed.stdout)[-2000:]
            conn.execute(
                """
                UPDATE pipeline_tasks
                SET status = ?,
                    locked_at = NULL,
                    finished_at = ?,
                    error_code = ?,
                    error_message = ?,
                    updated_at = ?
                WHERE task_id = ?
                """,
                (status, finished_at, error_code, error_message, finished_at, task_id),
            )
            insert_audit_log(
                conn,
                run_id=run_id,
                action="retry-failed",
                object_type="pipeline_task",
                object_id=task_id,
                before=before,
                after={"status": status, "attempts": attempts + 1},
                reason=f"Retried failed task {step_id} via {tool_name}",
            )
            retried += 1
    return retried


def main() -> int:
    parser = argparse.ArgumentParser(description="Recover failed or stale Family Office Intel tasks.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--mode", required=True, choices=["retry-failed", "release-locks", "rebuild-index"])
    parser.add_argument("--stale-minutes", type=int, default=30)
    args = parser.parse_args()

    if args.mode == "release-locks":
        released = recover_release_locks(args.db, args.run_id, args.stale_minutes)
        print(f"released={released}")
        return 0
    if args.mode == "retry-failed":
        retried = recover_retry_failed(args.db, args.run_id)
        print(f"retried={retried}")
        return 0
    print(f"mode {args.mode} is reserved for a later implementation phase")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
