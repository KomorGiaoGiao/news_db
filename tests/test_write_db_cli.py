import subprocess
import sqlite3


def test_write_db_cli_records_failure_jsonl(tmp_path):
    failures_out = tmp_path / "write.failures.jsonl"
    db_path = tmp_path / "intel.db"
    missing = tmp_path / "missing.jsonl"

    completed = subprocess.run(
        [
            ".venv/bin/python",
            "tools/write_db.py",
            "--run-id",
            "write-fail",
            "--db",
            str(db_path),
            "--articles",
            str(missing),
            "--events",
            str(missing),
            "--claims",
            str(missing),
            "--failures-out",
            str(failures_out),
        ],
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 5
    assert failures_out.exists()
    assert "No such file" in failures_out.read_text(encoding="utf-8")
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM tool_failures WHERE run_id = 'write-fail'").fetchone()[0] == 1
        status, error = conn.execute(
            "SELECT status, error FROM pipeline_runs WHERE run_id = 'write-fail'"
        ).fetchone()
    assert status == "failed"
    assert "No such file" in error
