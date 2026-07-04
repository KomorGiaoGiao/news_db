from __future__ import annotations

import argparse
import re
import sqlite3
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from tools.common.db import connect, initialize_database, record_pipeline_run
from tools.common.time import utc_now_iso


@dataclass(frozen=True)
class PipelineResult:
    status: str
    step_count: int
    failed_steps: list[str]


def _tool_name(command: str) -> str:
    match = re.search(r"tools/([A-Za-z0-9_]+)\.py", command)
    return match.group(1) if match else command.split()[0]


def _render_command(command: str, variables: dict) -> str:
    rendered = command.format(**variables)
    if rendered.startswith("python "):
        return f"{sys.executable} {rendered.removeprefix('python ')}"
    return rendered


def _missing_outputs(outputs: list[str]) -> list[str]:
    return [output for output in outputs if not Path(output).exists()]


def _missing_inputs(inputs: list[str]) -> list[str]:
    return [input_path for input_path in inputs if not Path(input_path).exists()]


def _record_task(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    step_id: str,
    tool_name: str,
    status: str,
    command: str,
    outputs: list[str],
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT OR REPLACE INTO pipeline_tasks
          (task_id, run_id, step_id, tool_name, status, attempts, locked_at, started_at,
           finished_at, input_json, output_json, error_code, error_message, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, COALESCE((SELECT attempts FROM pipeline_tasks WHERE run_id = ? AND step_id = ?), 0),
                ?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT created_at FROM pipeline_tasks WHERE run_id = ? AND step_id = ?), ?), ?)
        """,
        (
            f"{run_id}:{step_id}",
            run_id,
            step_id,
            tool_name,
            status,
            run_id,
            step_id,
            now if status == "running" else None,
            now,
            now,
            command,
            "\n".join(outputs),
            error_code,
            error_message,
            run_id,
            step_id,
            now,
            now,
        ),
    )


def run_pipeline(
    *,
    pipeline_path: str | Path,
    run_id: str,
    db_path: str | Path = "data/intel.db",
    dry_run: bool = False,
    extra_vars: dict | None = None,
) -> PipelineResult:
    initialize_database(db_path)
    variables = {
        "run_id": run_id,
        "db": str(db_path),
        "date": date.today().isoformat(),
        "since": "24h",
        "query_set": "batch0_family_capital_ecosystem_en,broad_en,personnel_en,succession_governance_en,structure_en,risk_en,vertical_sources_en,allocation_verticals_en,broad_zh",
        "limit": "200",
        "source": "rss",
        "max_queries": "1000000",
        "request_timeout": "20",
        "reports_dir": "data/reports",
    }
    if extra_vars:
        variables.update({key: value for key, value in extra_vars.items() if value is not None})

    with Path(pipeline_path).open("r", encoding="utf-8") as handle:
        pipeline = yaml.safe_load(handle)

    steps = pipeline.get("steps", [])
    failed_steps: list[str] = []
    with connect(db_path) as conn:
        record_pipeline_run(
            conn,
            run_id,
            pipeline.get("name", Path(pipeline_path).stem),
            "running",
            {"pipeline": str(pipeline_path), **variables, "dry_run": dry_run},
        )
        for step in steps:
            command = _render_command(step["command"], variables)
            inputs = [_render_command(input_path, variables) for input_path in step.get("inputs", [])]
            outputs = [_render_command(output, variables) for output in step.get("outputs", [])]
            if dry_run and not step.get("run_on_dry_run", False):
                _record_task(
                    conn,
                    run_id=run_id,
                    step_id=step["id"],
                    tool_name=_tool_name(command),
                    status="skipped_dry_run",
                    command=command,
                    outputs=outputs,
                )
                continue

            missing_inputs = _missing_inputs(inputs)
            if missing_inputs:
                failed_steps.append(step["id"])
                _record_task(
                    conn,
                    run_id=run_id,
                    step_id=step["id"],
                    tool_name=_tool_name(command),
                    status="failed",
                    command=command,
                    outputs=outputs,
                    error_code="missing_input",
                    error_message="Missing declared inputs: " + ", ".join(missing_inputs),
                )
                if step.get("required", False):
                    break
                continue

            _record_task(
                conn,
                run_id=run_id,
                step_id=step["id"],
                tool_name=_tool_name(command),
                status="running",
                command=command,
                outputs=outputs,
            )
            conn.commit()
            completed = subprocess.run(command, shell=True, text=True, capture_output=True)
            if completed.returncode == 0:
                missing_outputs = _missing_outputs(outputs)
                if missing_outputs:
                    failed_steps.append(step["id"])
                    _record_task(
                        conn,
                        run_id=run_id,
                        step_id=step["id"],
                        tool_name=_tool_name(command),
                        status="failed",
                        command=command,
                        outputs=outputs,
                        error_code="missing_output",
                        error_message="Missing declared outputs: " + ", ".join(missing_outputs),
                    )
                    if step.get("required", False):
                        break
                    continue
                _record_task(
                    conn,
                    run_id=run_id,
                    step_id=step["id"],
                    tool_name=_tool_name(command),
                    status="success",
                    command=command,
                    outputs=outputs,
                )
            else:
                failed_steps.append(step["id"])
                _record_task(
                    conn,
                    run_id=run_id,
                    step_id=step["id"],
                    tool_name=_tool_name(command),
                    status="failed",
                    command=command,
                    outputs=outputs,
                    error_code=str(completed.returncode),
                    error_message=(completed.stderr or completed.stdout)[-2000:],
                )
                if step.get("required", False):
                    break

        status = "success" if not failed_steps else "failed"
        record_pipeline_run(
            conn,
            run_id,
            pipeline.get("name", Path(pipeline_path).stem),
            status,
            {"pipeline": str(pipeline_path), **variables, "dry_run": dry_run},
            finished_at=utc_now_iso(),
            stats={"step_count": len(steps), "failed_count": len(failed_steps)},
        )

    return PipelineResult(status=status, step_count=len(steps), failed_steps=failed_steps)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a Family Office Intel pipeline.")
    parser.add_argument("--pipeline", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", default="data/intel.db")
    parser.add_argument("--since", default="24h")
    parser.add_argument("--limit")
    parser.add_argument("--source", default="rss")
    parser.add_argument("--max-queries")
    parser.add_argument("--request-timeout", default="20")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    result = run_pipeline(
        pipeline_path=args.pipeline,
        run_id=args.run_id,
        db_path=args.db,
        dry_run=args.dry_run,
        extra_vars={
            "since": args.since,
            "limit": args.limit,
            "source": args.source,
            "max_queries": args.max_queries,
            "request_timeout": args.request_timeout,
        },
    )
    print(f"status={result.status} steps={result.step_count} failed={len(result.failed_steps)}")
    return 0 if result.status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
