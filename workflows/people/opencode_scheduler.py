#!/usr/bin/env python3
"""
OpenCode/Codex CLI 并发调度器。

维持 max_workers 个 CLI 进程并发运行，直到成功完成 target_reports 篇。
任务一致性由 person_researcher.py 的 SQLite 原子 claim/complete/fail/release 保证。
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
RESEARCHER = SCRIPT_DIR / "person_researcher.py"
LOG_DIR = SCRIPT_DIR / "logs" / "opencode_scheduler"


@dataclass
class RunningTask:
    rowid: int
    name: str
    process: subprocess.Popen
    log_file: object
    log_path: Path
    started_at: float = field(default_factory=time.time)
    last_log_size: int = 0
    last_log_change_at: float = field(default_factory=time.time)


@dataclass
class RunStats:
    completed: int = 0
    failed: int = 0
    released: int = 0


def refresh_log_progress(task: RunningTask) -> None:
    """Track whether a worker is still emitting output."""
    try:
        size = task.log_path.stat().st_size
    except FileNotFoundError:
        return
    if size != task.last_log_size:
        task.last_log_size = size
        task.last_log_change_at = time.time()


def run_researcher(*args: str) -> dict:
    result = subprocess.run(
        ["python3", str(RESEARCHER), *args],
        capture_output=True,
        text=True,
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
        return {"status": "error", "message": result.stdout}


def status_distribution() -> dict:
    status = run_researcher("status")
    return status.get("状态分布", {}) if isinstance(status, dict) else {}


def current_completed_count() -> int:
    return int(status_distribution().get("已完成", 0) or 0)


def target_remaining(args: argparse.Namespace, run_completed: int) -> int:
    if args.target_mode == "total":
        return max(0, args.target_reports - current_completed_count())
    return max(0, args.target_reports - run_completed)


def retry_backoff_seconds(args: argparse.Namespace, attempt: int) -> float:
    if args.retry_backoff_seconds <= 0:
        return 0
    exponent = max(0, attempt - 1)
    return min(args.max_retry_backoff_seconds, args.retry_backoff_seconds * (2 ** exponent))


def build_prompt(task: dict, runner: str = "opencode") -> str:
    task_json = json.dumps(task, ensure_ascii=False, indent=2)
    runner_note = ""
    if runner == "codex":
        runner_note = """
你现在运行在 Codex CLI，不是 OpenCode。请使用 Codex 已安装的 family-office-key-person-research skill：
- 如果 skill 文本中提到 OpenCode 的 websearch/webfetch，请在 Codex CLI 中改用可用的 live web search/浏览工具，或用 skill 的本地 search.js fallback。
- 仍然必须打开具体网页或可访问来源核验，不要只看搜索摘要。
- 可以读写本工作区和运行 shell 命令；不要等待人工确认。
"""

    return f"""请使用 family-office-key-person-research skill 完成一篇家族办公室核心人物报告。
{runner_note}

任务 JSON 如下，必须先使用其中的完整字段作为 Phase 1 基线数据：

```json
{task_json}
```

要求：
- 按 skill 的 Phase 1-4 工作流执行。
- 报告写入任务 JSON 的 _report_path。
- 不要用文件读取工具访问 /Users/x/Documents/person_db 2/*；people.db 只能通过 sqlite3 命令查询。
- 不要写入 /Users/x/Documents/person_db 2/reports；报告只能写入 _report_path。
- person_researcher.py 统一使用 /Users/x/Desktop/person_db 2/person_researcher.py。
- 任务已经由调度器 claim 好；禁止调用 person_researcher.py claim/retry/release/fail，也禁止处理其它 rowid。
- 报告必须通过 skill 的 validate 脚本。
- 验证通过后必须运行 publish.sh 发布到飞书，并确保 people.db 的 来源文档 写入飞书 URL。
- 只有确认 来源文档 非空后，才可以调用 person_researcher.py complete {task["rowid"]}。
- 禁止跳过发布，也不要在未发布成功时手动 complete。
- 如果无法完成，清楚说明失败原因。
"""


def build_cli_command(task: dict, args: argparse.Namespace, title: str) -> list[str]:
    prompt = build_prompt(task, args.runner)
    if args.runner == "codex":
        cmd = [
            "codex",
            "exec",
            "--dangerously-bypass-approvals-and-sandbox",
            "--search",
            "-C",
            str(SCRIPT_DIR),
        ]
        if args.model:
            cmd.extend(["--model", args.model])
        cmd.append(prompt)
        return cmd

    cmd = ["opencode", "run", "--title", title, prompt]
    if args.model:
        cmd[2:2] = ["--model", args.model]
    return cmd


def start_task(task: dict, args: argparse.Namespace) -> RunningTask:
    rowid = int(task["rowid"])
    name = task.get("人物姓名") or task.get("_derived", {}).get("person_name") or f"row-{rowid}"
    title = f"person-{rowid}-{name}".replace(" ", "-")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{rowid}_{int(time.time())}.log"
    log_file = open(log_path, "w", encoding="utf-8")

    if args.dry_run:
        cmd = [
            sys.executable,
            "-c",
            (
                "import json,sys,time; "
                "task=json.loads(sys.argv[1]); "
                "print('DRY RUN task', task['rowid'], task.get('人物姓名')); "
                "time.sleep(0.1)"
            ),
            json.dumps(task, ensure_ascii=False),
        ]
    else:
        cmd = build_cli_command(task, args, title)

    print(f"[start] rowid={rowid} name={name} cmd={shlex.join(cmd[:4])}{' ...' if len(cmd) > 4 else ''}")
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
    return RunningTask(rowid=rowid, name=name, process=process, log_file=log_file, log_path=log_path)


def temporary_fail(task: RunningTask, args: argparse.Namespace, message: str) -> str:
    status = run_researcher("show", str(task.rowid))
    attempt = int(status.get("重试次数", 0) or 0) + 1
    if args.max_retries > 0 and attempt >= args.max_retries:
        result = run_researcher("fail", str(task.rowid), f"{message}; attempts={attempt}/{args.max_retries}")
        print(f"[final-fail] rowid={task.rowid} attempts={attempt}/{args.max_retries} result={result}")
        return "failed"

    retry = run_researcher("retry", str(task.rowid), message)
    print(f"[retry] rowid={task.rowid} next_attempt={attempt + 1} reason={message} result={retry}")
    backoff = retry_backoff_seconds(args, attempt)
    if backoff:
        time.sleep(backoff)
    return "released"


def finish_task(task: RunningTask, args: argparse.Namespace) -> str:
    task.log_file.close()
    returncode = task.process.returncode
    if returncode == 0:
        report_path = SCRIPT_DIR / "reports" / f"{task.rowid}_{task.name.replace(' ', '_')}_人物志.md"
        if args.dry_run:
            result = run_researcher("release", str(task.rowid))
            if result.get("status") == "ok":
                print(f"[dry-run-release] rowid={task.rowid} name={task.name}")
                return "completed"
            print(f"[dry-run-release-error] rowid={task.rowid} result={result}")
            return "failed"
        else:
            if not report_path.exists() or report_path.stat().st_size == 0:
                message = f"OpenCode exited 0 but report missing or empty: {report_path}; log={task.log_path}"
                return temporary_fail(task, args, message)

            status = run_researcher("show", str(task.rowid))
            if status.get("处理状态") == "已完成" and status.get("来源文档"):
                result = {"status": "ok", "message": "worker already completed"}
            elif status.get("处理状态") == "已完成":
                message = (
                    "OpenCode marked complete but 来源文档 is empty; "
                    f"report={report_path}; log={task.log_path}"
                )
                result = run_researcher("fail", str(task.rowid), message)
                print(f"[missing-source-doc] rowid={task.rowid} result={result}")
                return "failed"
            else:
                message = (
                    "OpenCode exited 0 but did not publish and complete task; "
                    f"status={status.get('处理状态')}; report={report_path}; log={task.log_path}"
                )
                return temporary_fail(task, args, message)
        if result.get("status") == "ok":
            print(f"[complete] rowid={task.rowid} name={task.name}")
            return "completed"

        print(f"[complete-error] rowid={task.rowid} result={result}")
        return "failed"

    message = f"CLI process exited with {returncode}; log={task.log_path}"
    return temporary_fail(task, args, message)


def scheduler(args: argparse.Namespace) -> int:
    stats = RunStats()
    running: list[RunningTask] = []

    print(
        f"[scheduler] max_workers={args.max_workers} "
        f"target_reports={args.target_reports} target_mode={args.target_mode} "
        f"runner={args.runner} dry_run={args.dry_run}"
    )

    try:
        while target_remaining(args, stats.completed) > 0 or running:
            still_running: list[RunningTask] = []
            for task in running:
                returncode = task.process.poll()
                if returncode is None:
                    refresh_log_progress(task)
                    elapsed = (time.time() - task.started_at) / 60
                    if elapsed > args.task_timeout_minutes:
                        task.process.terminate()
                        task.process.wait(timeout=10)
                        result = temporary_fail(task, args, f"timeout after {elapsed:.1f} minutes")
                        task.log_file.close()
                        print(f"[timeout] rowid={task.rowid}")
                        if result == "failed":
                            stats.failed += 1
                        elif result == "released":
                            stats.released += 1
                    elif (
                        args.no_output_timeout_minutes > 0
                        and (time.time() - task.last_log_change_at) / 60
                        > args.no_output_timeout_minutes
                    ):
                        idle = (time.time() - task.last_log_change_at) / 60
                        task.process.terminate()
                        task.process.wait(timeout=10)
                        result = temporary_fail(task, args, f"no log output for {idle:.1f} minutes; log={task.log_path}")
                        task.log_file.close()
                        print(f"[no-output-timeout] rowid={task.rowid} idle={idle:.1f}m")
                        if result == "failed":
                            stats.failed += 1
                        elif result == "released":
                            stats.released += 1
                    else:
                        still_running.append(task)
                else:
                    result = finish_task(task, args)
                    if result == "completed":
                        stats.completed += 1
                    elif result == "failed":
                        stats.failed += 1
                        if args.stop_on_failure:
                            print("[scheduler] stopping after failure")
                            return 1
                    elif result == "released":
                        stats.released += 1
                    else:
                        if args.stop_on_failure:
                            print("[scheduler] stopping after failure")
                            return 1
            running = still_running

            remaining = target_remaining(args, stats.completed)
            desired_running = min(args.max_workers, remaining)
            slots = max(0, desired_running - len(running))
            for _ in range(slots):
                if target_remaining(args, stats.completed) <= len(running):
                    break
                worker_id = f"scheduler-{os.getpid()}"
                claim = run_researcher("claim", "--worker-id", worker_id, "--max-retries", str(args.max_retries))
                if claim.get("status") == "error":
                    print(f"[claim-stop] {claim.get('message')}")
                    break
                running.append(start_task(claim, args))

            if target_remaining(args, stats.completed) <= 0 and not running:
                break
            time.sleep(args.poll_interval)

    except KeyboardInterrupt:
        print("\n[scheduler] interrupted, terminating running tasks...")
        for task in running:
            task.process.terminate()
            task.log_file.close()
            run_researcher("release", str(task.rowid))
        return 130

    print(
        f"[scheduler] finished completed={stats.completed} "
        f"failed={stats.failed} released={stats.released} target={args.target_reports}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="OpenCode/Codex CLI 并发调度器")
    parser.add_argument("--max-workers", type=int, required=True)
    parser.add_argument("--target-reports", type=int, required=True)
    parser.add_argument("--runner", choices=("opencode", "codex"), default="opencode")
    parser.add_argument("--model", default="", help="传给 CLI 的模型，例如 agnes/agnes-2.0-flash 或 gpt-5")
    parser.add_argument(
        "--target-mode",
        choices=("incremental", "total"),
        default="incremental",
        help="incremental=本轮新增 target_reports 篇；total=数据库已完成总数达到 target_reports 篇",
    )
    parser.add_argument("--poll-interval", type=float, default=10)
    parser.add_argument("--task-timeout-minutes", type=float, default=90)
    parser.add_argument(
        "--no-output-timeout-minutes",
        type=float,
        default=8,
        help="worker 日志无变化超过该分钟数则判定卡住；0 表示禁用",
    )
    parser.add_argument("--max-retries", type=int, default=3, help="临时失败重试上限，达到后标记最终失败")
    parser.add_argument("--retry-backoff-seconds", type=float, default=15, help="临时失败后的基础退避秒数")
    parser.add_argument("--max-retry-backoff-seconds", type=float, default=120, help="临时失败退避上限秒数")
    parser.add_argument("--dry-run", action="store_true", help="不调用 opencode，仅验证调度闭环")
    parser.add_argument("--stop-on-failure", action="store_true", help="任一任务失败后停止调度器")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.max_workers < 1:
        raise SystemExit("--max-workers must be >= 1")
    if args.target_reports < 1:
        raise SystemExit("--target-reports must be >= 1")
    raise SystemExit(scheduler(args))


if __name__ == "__main__":
    main()
