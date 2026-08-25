#!/usr/bin/env python3
"""
Family office OpenCode scheduler.

Runs up to N OpenCode workers concurrently. Task consistency is delegated to
researcher.py which atomically claims/releases/completes records in SQLite.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import shlex
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
RESEARCHER = SCRIPT_DIR / "researcher.py"
LOG_DIR = SCRIPT_DIR / "logs" / "fo_opencode_scheduler"


class Tee:
    def __init__(self, *streams: object) -> None:
        self.streams = streams

    def write(self, data: str) -> None:
        for stream in self.streams:
            try:
                stream.write(data)
                stream.flush()
            except ValueError:
                pass

    def flush(self) -> None:
        for stream in self.streams:
            try:
                stream.flush()
            except ValueError:
                pass


def default_scheduler_log_path() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR / f"scheduler_{int(time.time())}.log"


def configure_scheduler_log(path: str) -> object | None:
    if not path or os.environ.get("FO_SCHEDULER_DAEMON_CHILD"):
        return None
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8", buffering=1)
    sys.stdout = Tee(sys.stdout, log_file)  # type: ignore[assignment]
    sys.stderr = Tee(sys.stderr, log_file)  # type: ignore[assignment]
    return log_file


def daemonize(args: argparse.Namespace) -> int:
    log_path = Path(args.scheduler_log) if args.scheduler_log else default_scheduler_log_path()
    child_argv: list[str] = []
    skip_next = False
    for arg in sys.argv:
        if skip_next:
            skip_next = False
            continue
        if arg == "--daemonize":
            continue
        if arg == "--scheduler-log":
            skip_next = True
            continue
        child_argv.append(arg)
    child_argv.extend(["--scheduler-log", str(log_path)])

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8", buffering=1)
    env = os.environ.copy()
    env["FO_SCHEDULER_DAEMON_CHILD"] = "1"
    process = subprocess.Popen(
        [sys.executable, *child_argv],
        cwd=str(SCRIPT_DIR),
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        env=env,
        start_new_session=True,
        close_fds=True,
    )
    print(f"[daemon] pid={process.pid} log={log_path}")
    log_file.close()
    return 0


@dataclass
class RunningTask:
    task_id: str
    name: str
    process: subprocess.Popen
    log_file: object
    log_path: Path
    report_path: Path
    started_at: float = field(default_factory=time.time)
    last_log_size: int = 0
    last_log_change_at: float = field(default_factory=time.time)


@dataclass
class RunStats:
    completed: int = 0
    failed: int = 0
    released: int = 0


def refresh_log_progress(task: RunningTask) -> None:
    try:
        size = task.log_path.stat().st_size
    except FileNotFoundError:
        return
    if size != task.last_log_size:
        task.last_log_size = size
        task.last_log_change_at = time.time()


def is_completed_with_doc(status: dict) -> bool:
    return status.get("研究状态") == "completed" and bool(status.get("飞书云文档URL"))


def stop_process(task: RunningTask, reason: str, timeout: float = 10) -> None:
    print(f"[stop] task_id={task.task_id} reason={reason}")
    try:
        os.killpg(task.process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception as exc:
        print(f"[stop-warn] task_id={task.task_id} SIGTERM process-group failed: {exc}")
        task.process.terminate()

    try:
        task.process.wait(timeout=timeout)
        return
    except subprocess.TimeoutExpired:
        print(f"[kill] task_id={task.task_id} reason={reason} pid={task.process.pid}")

    try:
        os.killpg(task.process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except Exception as exc:
        print(f"[kill-warn] task_id={task.task_id} SIGKILL process-group failed: {exc}")
        task.process.kill()
    try:
        task.process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"[kill-error] task_id={task.task_id} process did not exit after SIGKILL")


def run_researcher(*args: str) -> dict:
    result = subprocess.run(
        ["python3", str(RESEARCHER), *args],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
    )
    if result.returncode != 0:
        return {
            "status": "error",
            "message": result.stderr.strip() or result.stdout.strip(),
            "_returncode": result.returncode,
        }
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"status": "error", "message": result.stdout.strip()}


def status_distribution() -> dict:
    status = run_researcher("status")
    return status.get("状态分布", {}) if isinstance(status, dict) else {}


def current_completed_count() -> int:
    return int(status_distribution().get("completed", 0) or 0)


def target_remaining(
    args: argparse.Namespace,
    run_completed: int,
    baseline_completed: int | None = None,
    current_completed: int | None = None,
) -> int:
    if args.target_mode == "total":
        completed = current_completed if current_completed is not None else current_completed_count()
        return max(0, args.target_reports - completed)
    if baseline_completed is None:
        return max(0, args.target_reports - run_completed)
    completed = current_completed if current_completed is not None else current_completed_count()
    database_progress = max(0, completed - baseline_completed)
    return max(0, args.target_reports - max(run_completed, database_progress))


def build_prompt(task: dict) -> str:
    task_json = json.dumps(task, ensure_ascii=False, indent=2)
    filename = task.get("_report_filename") or f"{task.get('ID', 'UNKNOWN')}_report.md"
    title = task.get("机构名称") or task.get("原始机构名称") or task.get("ID", "未知机构")
    task_id = task.get("ID", "UNKNOWN")
    return f"""请使用 $family-office-research skill 完成一篇家族办公室深度研究报告。

任务 JSON 如下，必须先使用其中的完整字段作为 Phase 1 基线数据：

```json
{task_json}
```

要求：
- 严格按 skill 的 Phase 1-4 工作流执行。
- 报告必须写入 /Users/x/Desktop/family_offices_db/reports/{filename}。
- researcher.py 统一使用 /Users/x/Desktop/family_offices_db/researcher.py。
- 任务已经由调度器 claim 好；禁止再次 claim 其它任务。
- 长任务执行中请定期运行 python3 researcher.py heartbeat {task_id} 刷新锁定。
- 必须运行 validate.py，并在验证通过后运行 publish.sh 发布到飞书。
- 发布命令：bash scripts/publish.sh reports/{filename} "{title}" {task_id}
- 只有确认 researcher.py show {task_id} 返回 completed 且 飞书云文档URL 非空，任务才算完成。
- 如果流程失败，请保留日志，调度器会自动执行 retry 或 fail。
"""


def start_task(task: dict, args: argparse.Namespace) -> RunningTask:
    task_id = task["ID"]
    name = task.get("机构名称") or task.get("原始机构名称") or task_id
    report_filename = task.get("_report_filename") or f"{task_id}_{name}_深度研究.md"
    report_path = SCRIPT_DIR / "reports" / report_filename
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{task_id}_{int(time.time())}.log"
    log_file = open(log_path, "w", encoding="utf-8")

    if args.dry_run:
        cmd = [
            sys.executable,
            "-c",
            (
                "import sys,time; "
                "print('DRY RUN', sys.argv[1]); "
                "time.sleep(0.1)"
            ),
            task_id,
        ]
    else:
        prompt = build_prompt(task)
        cmd = ["opencode", "run", "--title", f"fo-{task_id}", prompt]
        if args.model:
            cmd[2:2] = ["--model", args.model]

    print(f"[start] task_id={task_id} name={name} cmd={shlex.join(cmd[:4])}{' ...' if len(cmd) > 4 else ''}")
    env = os.environ.copy()
    env.setdefault("OPENCODE_ENABLE_EXA", "1")
    process = subprocess.Popen(
        cmd,
        cwd=str(SCRIPT_DIR),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
        preexec_fn=os.setpgrp,
    )
    return RunningTask(
        task_id=task_id,
        name=name,
        process=process,
        log_file=log_file,
        log_path=log_path,
        report_path=report_path,
    )


def release_task(task: RunningTask, message: str) -> str:
    result = run_researcher("release", task.task_id)
    print(f"[release] task_id={task.task_id} reason={message} result={result}")
    return "released" if result.get("status") == "ok" else "failed"


def retry_task(task: RunningTask, args: argparse.Namespace, message: str) -> str:
    status = run_researcher("show", task.task_id)
    attempt = int(status.get("重试次数", 0) or 0) + 1
    if args.max_retries > 0 and attempt >= args.max_retries:
        result = run_researcher("fail", task.task_id, f"{message}; attempts={attempt}/{args.max_retries}")
        print(f"[final-fail] task_id={task.task_id} attempts={attempt}/{args.max_retries} result={result}")
        return "failed"

    retry = run_researcher("retry", task.task_id, message)
    print(f"[retry] task_id={task.task_id} next_attempt={attempt + 1} reason={message} result={retry}")
    return "released" if retry.get("status") == "ok" else "failed"


def publish_report(task: RunningTask) -> bool:
    cmd = [
        "bash",
        str(SCRIPT_DIR / "scripts" / "publish.sh"),
        str(task.report_path),
        task.name,
        task.task_id,
    ]
    with open(task.log_path, "a", encoding="utf-8") as log:
        log.write("\n[scheduler-publish] " + shlex.join(cmd) + "\n")
        log.flush()
        result = subprocess.run(
            cmd,
            cwd=str(SCRIPT_DIR),
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
        )
        log.write(f"\n[scheduler-publish] returncode={result.returncode}\n")
    return result.returncode == 0


def finish_task(task: RunningTask, args: argparse.Namespace) -> str:
    task.log_file.close()
    returncode = task.process.returncode

    status = run_researcher("show", task.task_id)
    if is_completed_with_doc(status):
        print(f"[complete] task_id={task.task_id} name={task.name} returncode={returncode}")
        return "completed"

    if args.dry_run and returncode == 0:
        result = run_researcher("release", task.task_id)
        print(f"[dry-run-release] task_id={task.task_id} result={result}")
        return "completed" if result.get("status") == "ok" else "failed"

    report_exists = task.report_path.exists() and task.report_path.stat().st_size > 0
    if getattr(args, "publish_on_valid_report", False) and report_exists:
        if publish_report(task):
            status = run_researcher("show", task.task_id)
            if is_completed_with_doc(status):
                print(f"[complete-after-publish] task_id={task.task_id} name={task.name} returncode={returncode}")
                return "completed"

    if returncode != 0:
        return retry_task(task, args, f"worker exited with {returncode}; log={task.log_path}")

    if not report_exists:
        return retry_task(task, args, f"report missing or empty: {task.report_path}")

    return retry_task(
        task,
        args,
        "worker exited 0 but publish/complete was not confirmed; "
        f"status={status.get('研究状态')}; doc={status.get('飞书云文档URL', '')}",
    )


def scheduler(args: argparse.Namespace) -> int:
    stats = RunStats()
    running: list[RunningTask] = []
    baseline_completed = current_completed_count()

    print(
        f"[scheduler] max_workers={args.max_workers} "
        f"target_reports={args.target_reports} target_mode={args.target_mode} "
        f"baseline_completed={baseline_completed} dry_run={args.dry_run}"
    )

    try:
        while target_remaining(args, stats.completed, baseline_completed) > 0 or running:
            still_running: list[RunningTask] = []
            for task in running:
                returncode = task.process.poll()
                if returncode is None:
                    refresh_log_progress(task)
                    elapsed = (time.time() - task.started_at) / 60
                    if elapsed > args.task_timeout_minutes:
                        stop_process(task, f"timeout after {elapsed:.1f} minutes")
                        result = retry_task(task, args, f"timeout after {elapsed:.1f} minutes")
                        task.log_file.close()
                        if result == "released":
                            stats.released += 1
                        else:
                            stats.failed += 1
                    elif (
                        args.no_output_timeout_minutes > 0
                        and (time.time() - task.last_log_change_at) / 60 > args.no_output_timeout_minutes
                    ):
                        idle = (time.time() - task.last_log_change_at) / 60
                        stop_process(task, f"no log output for {idle:.1f} minutes")
                        result = retry_task(task, args, f"no log output for {idle:.1f} minutes; log={task.log_path}")
                        task.log_file.close()
                        if result == "released":
                            stats.released += 1
                        else:
                            stats.failed += 1
                    else:
                        still_running.append(task)
                else:
                    result = finish_task(task, args)
                    if result == "completed":
                        stats.completed += 1
                    elif result == "released":
                        stats.released += 1
                    else:
                        stats.failed += 1
                        if args.stop_on_failure:
                            print("[scheduler] stopping after failure")
                            return 1
            running = still_running

            remaining = target_remaining(args, stats.completed, baseline_completed)
            desired_running = min(args.max_workers, remaining)
            slots = max(0, desired_running - len(running))
            claimed_any = False
            for _ in range(slots):
                if target_remaining(args, stats.completed, baseline_completed) <= len(running):
                    break
                claim = run_researcher("claim", "--worker-id", f"scheduler-{os.getpid()}", "--max-retries", str(args.max_retries))
                if claim.get("status") == "error":
                    print(f"[claim-stop] {claim.get('message')}")
                    break
                claimed_any = True
                running.append(start_task(claim, args))

            if slots > 0 and not claimed_any and not running:
                print("[scheduler] no claimable tasks and no running workers; stopping")
                break

            if target_remaining(args, stats.completed, baseline_completed) <= 0 and not running:
                break
            time.sleep(args.poll_interval)

    except KeyboardInterrupt:
        print("\n[scheduler] interrupted, terminating running tasks...")
        for task in running:
            stop_process(task, "keyboard interrupt")
            task.log_file.close()
            run_researcher("release", task.task_id)
        return 130
    except Exception:
        print("[scheduler-error] unhandled exception")
        traceback.print_exc()
        for task in running:
            try:
                stop_process(task, "scheduler exception")
                task.log_file.close()
                run_researcher("release", task.task_id)
            except Exception:
                traceback.print_exc()
        return 1

    print(
        f"[scheduler] finished completed={stats.completed} "
        f"failed={stats.failed} released={stats.released} target={args.target_reports}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Family office OpenCode scheduler")
    parser.add_argument("--max-workers", type=int, required=True)
    parser.add_argument("--target-reports", type=int, required=True)
    parser.add_argument("--model", default="", help="Pass-through model for opencode run")
    parser.add_argument(
        "--target-mode",
        choices=("incremental", "total"),
        default="incremental",
        help="incremental = complete N reports this run; total = database completed reaches N",
    )
    parser.add_argument("--poll-interval", type=float, default=10)
    parser.add_argument("--task-timeout-minutes", type=float, default=120)
    parser.add_argument(
        "--no-output-timeout-minutes",
        type=float,
        default=10,
        help="Release worker when log is idle longer than this; 0 disables",
    )
    parser.add_argument("--dry-run", action="store_true", help="Do not invoke opencode; only validate the control loop")
    parser.add_argument("--stop-on-failure", action="store_true", help="Stop scheduler on the first hard failure")
    parser.add_argument("--max-retries", type=int, default=3, help="Retry limit before marking a task failed")
    parser.add_argument(
        "--publish-on-valid-report",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="If a worker exits after writing a report, run publish.sh from the scheduler before retrying",
    )
    parser.add_argument("--scheduler-log", default="", help="Tee scheduler stdout/stderr to this file")
    parser.add_argument("--daemonize", action="store_true", help="Start a detached scheduler child and exit")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.daemonize:
        raise SystemExit(daemonize(args))
    log_file = configure_scheduler_log(args.scheduler_log)
    if args.max_workers < 1:
        raise SystemExit("--max-workers must be >= 1")
    if args.target_reports < 1:
        raise SystemExit("--target-reports must be >= 1")
    try:
        raise SystemExit(scheduler(args))
    finally:
        if log_file:
            log_file.close()


if __name__ == "__main__":
    main()
