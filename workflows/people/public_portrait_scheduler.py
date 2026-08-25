#!/usr/bin/env python3
"""Concurrent, headless public-web portrait enrichment for the people gallery."""

from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
BASE_TOKEN = os.environ.get("PERSON_PUBLIC_PORTRAIT_BASE_TOKEN", "")
TABLE_ID = os.environ.get("PERSON_PUBLIC_PORTRAIT_TABLE_ID", "")
COVER_FIELD = "人物封面附件"
LOG_DIR = SCRIPT_DIR / "logs" / "public_portrait_scheduler"
DEFAULT_AUDIT = SCRIPT_DIR / "images" / "public_portrait_scheduler" / "audit.jsonl"


@dataclass(frozen=True)
class PortraitTask:
    record_id: str
    name: str
    firm: str
    title: str


@dataclass
class RunningTask:
    task: PortraitTask
    process: subprocess.Popen
    log_file: object
    log_path: Path
    task_dir: Path
    started_at: float = field(default_factory=time.time)
    last_log_size: int = 0
    last_log_change_at: float = field(default_factory=time.time)


class Tee:
    def __init__(self, *streams: object):
        self.streams = streams

    def write(self, data: str) -> int:
        for stream in self.streams:
            stream.write(data)
            stream.flush()
        return len(data)

    def flush(self) -> None:
        for stream in self.streams:
            stream.flush()


def timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def command_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    return env


def lark_json(arguments: list[str]) -> dict:
    result = subprocess.run(
        ["lark-cli", *arguments], cwd=SCRIPT_DIR, env=command_env(), text=True, capture_output=True
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"lark-cli exited {result.returncode}")
    return json.loads(result.stdout)


def base_rows() -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        payload = lark_json(
            [
                "base", "+record-list", "--as", "user", "--base-token", BASE_TOKEN,
                "--table-id", TABLE_ID, "--field-id", "人物姓名", "--field-id", "关联机构",
                "--field-id", "职位", "--field-id", COVER_FIELD, "--limit", "200",
                "--offset", str(offset), "--format", "json",
            ]
        )
        data = payload["data"]
        for record_id, values in zip(data["record_id_list"], data["data"], strict=True):
            name, firm, title, attachments = (list(values) + [None] * 4)[:4]
            rows.append({
                "record_id": record_id, "name": str(name or ""), "firm": str(firm or ""),
                "title": str(title or ""), "attachments": attachments if isinstance(attachments, list) else [],
            })
        if not data.get("has_more"):
            return rows
        offset += 200


def eligible_tasks(rows: list[dict]) -> list[PortraitTask]:
    return [
        PortraitTask(row["record_id"], row["name"].strip(), row["firm"].strip(), row["title"].strip())
        for row in rows
        if row["record_id"] and row["name"].strip() and not row["attachments"]
    ]


def is_terminal_audit(entry: dict) -> bool:
    return entry.get("status") in {"uploaded", "already_has_cover", "no_verified_portrait"}


def completed_record_ids(audit_path: Path) -> set[str]:
    completed: set[str] = set()
    if not audit_path.exists():
        return completed
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if is_terminal_audit(entry) and entry.get("record_id"):
            completed.add(entry["record_id"])
    return completed


def append_audit(audit_path: Path, entry: dict) -> None:
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"timestamp": timestamp(), **entry}, ensure_ascii=False) + "\n")


def task_key(task: PortraitTask) -> str:
    digest = hashlib.sha256(task.record_id.encode("utf-8")).hexdigest()[:10]
    safe_name = "".join(ch if ch.isalnum() else "-" for ch in task.name.lower()).strip("-")[:50] or "person"
    return f"{safe_name}-{digest}"


def build_worker_prompt(task: PortraitTask, task_dir: Path) -> str:
    result_path = task_dir / "result.json"
    evidence_path = task_dir / "evidence.jsonl"
    return f"""You are a non-interactive public-web portrait research worker. Do not use LinkedIn, do not control any visible browser, and do not connect to the user's browser session.

Task:
- Base record_id: {task.record_id}
- Person: {task.name}
- Firm/context: {task.firm}
- Role/context: {task.title}

Find one clear frontal public photograph of this exact person. Search broadly using public sources: official websites, board or portfolio-company pages, conferences, filings, universities, nonprofits, reputable news, photo agencies with editorial context, and public video/podcast pages. Search results and image thumbnails are discovery-only: open the actual source page before accepting a photograph.

Acceptance requires source-page text proving the name and either the firm or role. Reject uncertain same-name matches, logos, group photos where identity is unclear, illustrations, watermarked imagery, and non-frontal or tiny photos. Never fabricate or AI-generate a person image.

Use only headless terminal tools or HTTP requests. Store everything under {task_dir}; create that directory first. Download an accepted image to {task_dir}/portrait.<ext>. Validate that it is an actual image, at least 300 by 300 pixels, and record sha256 plus dimensions.

Write one JSON object per candidate to {evidence_path} with source_page_url, direct_image_url, source_type, name_evidence, firm_or_role_evidence, file, sha256, dimensions, and decision (accepted or rejected).

Before uploading, re-read Base record {task.record_id} with lark-cli. If {COVER_FIELD} already has a file, do not overwrite it. Only for an accepted candidate and still-empty attachment, upload with:
lark-cli base +record-upload-attachment --as user --base-token {BASE_TOKEN} --table-id {TABLE_ID} --record-id {task.record_id} --field-id {COVER_FIELD} --file <workspace-relative-path>

Finally write {result_path} as exactly one JSON object. For upload success use {{"status":"uploaded","record_id":"{task.record_id}","source_page_url":"...","file":"...","sha256":"..."}}. If there is no verified portrait use {{"status":"no_verified_portrait","record_id":"{task.record_id}","reason":"..."}}. If the record already had a cover use {{"status":"already_has_cover","record_id":"{task.record_id}"}}. For any operational failure use {{"status":"error","record_id":"{task.record_id}","reason":"..."}}.
"""


def build_worker_command(task: PortraitTask, args: argparse.Namespace) -> list[str]:
    task_dir = SCRIPT_DIR / "images" / "public_portrait_scheduler" / "tasks" / task_key(task)
    command = [
        args.codex_bin, "exec", "--cd", str(SCRIPT_DIR), "--sandbox", "danger-full-access",
        "--dangerously-bypass-approvals-and-sandbox", "--model", args.model,
        build_worker_prompt(task, task_dir),
    ]
    return command


def start_task(task: PortraitTask, args: argparse.Namespace) -> RunningTask:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    task_dir = SCRIPT_DIR / "images" / "public_portrait_scheduler" / "tasks" / task_key(task)
    task_dir.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{task_key(task)}_{int(time.time())}.log"
    log_file = log_path.open("w", encoding="utf-8")
    command = build_worker_command(task, args)
    print(f"[start] record_id={task.record_id} name={task.name} cmd={shlex.join(command[:4])} ...")
    process = subprocess.Popen(
        command, cwd=SCRIPT_DIR, env=command_env(), stdout=log_file, stderr=subprocess.STDOUT,
        text=True, start_new_session=True,
    )
    return RunningTask(task, process, log_file, log_path, task_dir)


def terminate_task(task: RunningTask, reason: str) -> None:
    print(f"[terminate] record_id={task.task.record_id} reason={reason}")
    try:
        os.killpg(task.process.pid, signal.SIGTERM)
        task.process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(task.process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def refresh_progress(task: RunningTask) -> None:
    try:
        size = task.log_path.stat().st_size
    except FileNotFoundError:
        return
    if size != task.last_log_size:
        task.last_log_size = size
        task.last_log_change_at = time.time()


def record_has_cover(record_id: str) -> bool:
    payload = lark_json([
        "base", "+record-get", "--as", "user", "--base-token", BASE_TOKEN,
        "--table-id", TABLE_ID, "--record-id", record_id, "--format", "json",
    ])
    data = payload.get("data", {})
    fields = data.get("fields", [])
    rows = data.get("data", [])
    if not isinstance(fields, list) or not rows or not isinstance(rows[0], list):
        return False
    try:
        value = rows[0][fields.index(COVER_FIELD)]
    except (ValueError, IndexError):
        return False
    return isinstance(value, list) and bool(value)


def read_result(task: RunningTask) -> dict:
    result_path = task.task_dir / "result.json"
    if not result_path.exists():
        return {"status": "error", "record_id": task.task.record_id, "reason": "worker did not write result.json"}
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"status": "error", "record_id": task.task.record_id, "reason": f"invalid result.json: {exc}"}
    if result.get("record_id") != task.task.record_id:
        return {"status": "error", "record_id": task.task.record_id, "reason": "result record_id mismatch"}
    return result


def has_accepted_evidence(entries: list[dict], result: dict) -> bool:
    required_result_fields = ("source_page_url", "file", "sha256")
    if any(not result.get(field) for field in required_result_fields):
        return False
    for entry in entries:
        if (
            entry.get("decision") == "accepted"
            and entry.get("source_page_url") == result["source_page_url"]
            and entry.get("file") == result["file"]
            and entry.get("sha256") == result["sha256"]
            and entry.get("direct_image_url")
            and entry.get("name_evidence")
            and entry.get("firm_or_role_evidence")
        ):
            return True
    return False


def accepted_evidence_for(task: RunningTask, result: dict) -> bool:
    evidence_path = task.task_dir / "evidence.jsonl"
    if not evidence_path.exists():
        return False
    entries: list[dict] = []
    for line in evidence_path.read_text(encoding="utf-8").splitlines():
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return has_accepted_evidence(entries, result)


def finish_task(task: RunningTask, audit_path: Path) -> str:
    task.log_file.close()
    if task.process.returncode != 0:
        append_audit(audit_path, {"record_id": task.task.record_id, "name": task.task.name, "status": "error", "reason": f"worker exit={task.process.returncode}", "log": str(task.log_path)})
        return "error"
    result = read_result(task)
    status = result.get("status")
    if status == "uploaded" and not accepted_evidence_for(task, result):
        result = {"status": "error", "record_id": task.task.record_id, "reason": "missing accepted source evidence"}
        status = "error"
    if status == "uploaded" and not record_has_cover(task.task.record_id):
        result = {"status": "error", "record_id": task.task.record_id, "reason": "worker claimed upload but Base attachment is empty"}
        status = "error"
    if status == "already_has_cover" and not record_has_cover(task.task.record_id):
        result = {"status": "error", "record_id": task.task.record_id, "reason": "worker claimed existing cover but Base attachment is empty"}
        status = "error"
    append_audit(audit_path, {"record_id": task.task.record_id, "name": task.task.name, "firm": task.task.firm, **result, "log": str(task.log_path)})
    return str(status)


def scheduler(args: argparse.Namespace) -> int:
    audit_path = Path(args.audit_file)
    completed = completed_record_ids(audit_path)
    tasks = [task for task in eligible_tasks(base_rows()) if task.record_id not in completed][:args.target_records]
    print(f"[scheduler] max_workers={args.max_workers} target_records={args.target_records} selected={len(tasks)} model={args.model}")
    running: list[RunningTask] = []
    next_task = 0
    try:
        while next_task < len(tasks) or running:
            while next_task < len(tasks) and len(running) < args.max_workers:
                running.append(start_task(tasks[next_task], args))
                next_task += 1
            remaining: list[RunningTask] = []
            for task in running:
                if task.process.poll() is not None:
                    status = finish_task(task, audit_path)
                    print(f"[finish] record_id={task.task.record_id} status={status}")
                    continue
                refresh_progress(task)
                elapsed = (time.time() - task.started_at) / 60
                idle = (time.time() - task.last_log_change_at) / 60
                if elapsed > args.task_timeout_minutes:
                    terminate_task(task, f"task timeout {elapsed:.1f}m")
                    task.log_file.close()
                    append_audit(audit_path, {"record_id": task.task.record_id, "name": task.task.name, "status": "error", "reason": "task_timeout", "log": str(task.log_path)})
                elif args.no_output_timeout_minutes and idle > args.no_output_timeout_minutes:
                    terminate_task(task, f"no output {idle:.1f}m")
                    task.log_file.close()
                    append_audit(audit_path, {"record_id": task.task.record_id, "name": task.task.name, "status": "error", "reason": "no_output_timeout", "log": str(task.log_path)})
                else:
                    remaining.append(task)
            running = remaining
            if running or next_task < len(tasks):
                time.sleep(args.poll_interval)
    except BaseException:
        for task in running:
            terminate_task(task, "scheduler shutdown")
            task.log_file.close()
        raise
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Headless public-web portrait scheduler for the gallery")
    parser.add_argument("--max-workers", type=int, required=True)
    parser.add_argument("--target-records", type=int, required=True)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--codex-bin", default="/Users/x/.codex/bin/codex-gpt56-luna")
    parser.add_argument("--poll-interval", type=float, default=5)
    parser.add_argument("--task-timeout-minutes", type=float, default=45)
    parser.add_argument("--no-output-timeout-minutes", type=float, default=10)
    parser.add_argument("--audit-file", default=str(DEFAULT_AUDIT))
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if not BASE_TOKEN or not TABLE_ID:
        raise SystemExit(
            "Set PERSON_PUBLIC_PORTRAIT_BASE_TOKEN and PERSON_PUBLIC_PORTRAIT_TABLE_ID before running."
        )
    if args.max_workers < 1 or args.target_records < 1:
        raise SystemExit("--max-workers and --target-records must be >= 1")
    raise SystemExit(scheduler(args))


if __name__ == "__main__":
    main()
