import sqlite3
import sys

from tools.init_db import init_db
from tools.run_pipeline import run_pipeline


def test_pipeline_dry_run_records_successful_tasks_from_fixture_pipeline(tmp_path):
    db_path = tmp_path / "intel.db"
    pipeline_path = tmp_path / "fixture_pipeline.yaml"
    pipeline_path.write_text(
        f"""
name: fixture_pipeline
steps:
  - id: dry_step
    command: {sys.executable} -c "print('dry')"
    required: true
""",
        encoding="utf-8",
    )
    init_db(db_path)

    result = run_pipeline(
        pipeline_path=pipeline_path,
        run_id="dry-run-test",
        db_path=db_path,
        dry_run=True,
    )

    assert result.status == "success"
    assert result.step_count > 0
    with sqlite3.connect(db_path) as conn:
        statuses = [
            row[0]
            for row in conn.execute(
                "SELECT status FROM pipeline_tasks WHERE run_id = ?",
                ("dry-run-test",),
            )
        ]
    assert statuses
    assert set(statuses) == {"skipped_dry_run"}


def test_pipeline_fails_required_step_when_declared_output_missing(tmp_path):
    db_path = tmp_path / "intel.db"
    pipeline_path = tmp_path / "missing_output.yaml"
    pipeline_path.write_text(
        f"""
name: missing_output_test
steps:
  - id: no_output
    command: {sys.executable} -c "print('ok')"
    outputs:
      - {tmp_path / "not-created.jsonl"}
    required: true
""",
        encoding="utf-8",
    )
    init_db(db_path)

    result = run_pipeline(
        pipeline_path=pipeline_path,
        run_id="missing-output",
        db_path=db_path,
        dry_run=False,
    )

    assert result.status == "failed"
    assert result.failed_steps == ["no_output"]
    with sqlite3.connect(db_path) as conn:
        status, error_code = conn.execute(
            "SELECT status, error_code FROM pipeline_tasks WHERE run_id = ? AND step_id = ?",
            ("missing-output", "no_output"),
        ).fetchone()
    assert status == "failed"
    assert error_code == "missing_output"


def test_pipeline_fails_required_step_when_declared_input_missing(tmp_path):
    db_path = tmp_path / "intel.db"
    pipeline_path = tmp_path / "missing_input.yaml"
    pipeline_path.write_text(
        f"""
name: missing_input_test
steps:
  - id: needs_input
    command: {sys.executable} -c "print('should not run')"
    inputs:
      - {tmp_path / "missing.jsonl"}
    required: true
""",
        encoding="utf-8",
    )
    init_db(db_path)

    result = run_pipeline(
        pipeline_path=pipeline_path,
        run_id="missing-input",
        db_path=db_path,
        dry_run=False,
    )

    assert result.status == "failed"
    assert result.failed_steps == ["needs_input"]
    with sqlite3.connect(db_path) as conn:
        status, error_code = conn.execute(
            "SELECT status, error_code FROM pipeline_tasks WHERE run_id = ? AND step_id = ?",
            ("missing-input", "needs_input"),
        ).fetchone()
    assert status == "failed"
    assert error_code == "missing_input"


def test_pipeline_dry_run_can_execute_steps_marked_run_on_dry_run(tmp_path):
    db_path = tmp_path / "intel.db"
    output = tmp_path / "out.txt"
    pipeline_path = tmp_path / "dry_run_exec.yaml"
    pipeline_path.write_text(
        f"""
name: dry_run_exec_test
steps:
  - id: writes_output
    command: {sys.executable} -c "from pathlib import Path; Path(r'{output}').write_text('ok')"
    outputs:
      - {output}
    run_on_dry_run: true
    required: true
""",
        encoding="utf-8",
    )
    init_db(db_path)

    result = run_pipeline(
        pipeline_path=pipeline_path,
        run_id="dry-run-exec",
        db_path=db_path,
        dry_run=True,
    )

    assert result.status == "success"
    assert output.read_text(encoding="utf-8") == "ok"
    with sqlite3.connect(db_path) as conn:
        status = conn.execute(
            "SELECT status FROM pipeline_tasks WHERE run_id = ? AND step_id = ?",
            ("dry-run-exec", "writes_output"),
        ).fetchone()[0]
    assert status == "success"
