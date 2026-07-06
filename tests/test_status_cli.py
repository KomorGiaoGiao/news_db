import json
import sqlite3
import subprocess
import sys

from tools.common.db import initialize_database


def test_foi_status_reports_runs_and_failures(tmp_path):
    db = tmp_path / "intel.db"
    initialize_database(db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            """
            INSERT INTO pipeline_runs
              (run_id, pipeline_name, started_at, finished_at, status, args_json)
            VALUES ('ok-run', 'research_daily', '2026-07-02T00:00:00Z', '2026-07-02T00:01:00Z', 'success', '{}')
            """
        )
        conn.execute(
            """
            INSERT INTO pipeline_runs
              (run_id, pipeline_name, started_at, finished_at, status, args_json)
            VALUES ('bad-run', 'research_daily', '2026-07-02T01:00:00Z', '2026-07-02T01:01:00Z', 'failed', '{}')
            """
        )
        conn.execute(
            """
            INSERT INTO pipeline_tasks
              (task_id, run_id, step_id, tool_name, status, attempts, created_at, updated_at)
            VALUES ('bad-run:fetch', 'bad-run', 'fetch', 'fetch_article', 'failed', 1,
                    '2026-07-02T01:00:00Z', '2026-07-02T01:01:00Z')
            """
        )

    completed = subprocess.run(
        [sys.executable, "-m", "tools.foi", "status", "--db", str(db), "--json"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["total_runs"] == 2
    assert payload["failed_runs"] == 1
    assert payload["failed_tasks"] == 1
    assert payload["failure_rate"] == 0.5
    assert "sensitive_claim_backlog" not in payload
