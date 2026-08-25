#!/usr/bin/env python3
"""
Family office key-person image enrichment scheduler.

Runs OpenCode or Codex CLI workers against already-published person reports.
Task consistency is delegated to the installed person_image_researcher.py skill
script, which atomically claims/releases/completes rows in people.db.
"""

from __future__ import annotations

import argparse
import atexit
import html
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
LOG_DIR = SCRIPT_DIR / "logs" / "person_image_scheduler"
SKILL_ROOT = Path(os.environ.get("FO_SKILL_ROOT", str(SCRIPT_DIR.parent / "skills")))
SKILL_DIR = Path(os.environ.get(
    "PERSON_IMAGE_SKILL_DIR",
    str(SKILL_ROOT / "family-office-person-image-enrichment"),
))
OPENCODE_SKILL_DIR = Path(os.environ.get("PERSON_IMAGE_OPENCODE_SKILL_DIR", str(SKILL_DIR)))
RESEARCHER = SKILL_DIR / "scripts" / "person_image_researcher.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_person_images.py"
DEFAULT_ARCHIVE_FOLDER_TOKEN = ""
DEFAULT_SCHEDULER_LOG = LOG_DIR / "scheduler.log"
DEFAULT_PID_FILE = LOG_DIR / "scheduler.pid"


class Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data: str) -> int:
        for stream in self.streams:
            stream.write(data)
            stream.flush()
        return len(data)

    def flush(self) -> None:
        for stream in self.streams:
            stream.flush()


@dataclass
class RunningTask:
    rowid: int
    name: str
    process: subprocess.Popen
    log_file: object
    log_path: Path
    task_dir: Path
    started_at: float = field(default_factory=time.time)
    last_log_size: int = 0
    last_log_change_at: float = field(default_factory=time.time)
    saw_doc_write: bool = False


@dataclass
class RunStats:
    completed: int = 0
    failed: int = 0
    released: int = 0
    system_errors: int = 0


def skill_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PERSON_IMAGE_WORKSPACE"] = str(SCRIPT_DIR)
    env["PERSON_IMAGE_DB_PATH"] = str(SCRIPT_DIR / "people.db")
    env.setdefault("OPENCODE_ENABLE_EXA", "1")
    return env


def timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def setup_scheduler_logging(args: argparse.Namespace) -> object | None:
    log_path = Path(args.scheduler_log) if args.scheduler_log else DEFAULT_SCHEDULER_LOG
    if args.no_scheduler_log:
        return None
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8", buffering=1)
    sys.stdout = Tee(sys.stdout, log_file)
    sys.stderr = Tee(sys.stderr, log_file)
    print(f"\n[{timestamp()}] [scheduler-log] path={log_path} pid={os.getpid()}")
    return log_file


def restore_scheduler_logging(log_file: object | None, original_stdout: object, original_stderr: object) -> None:
    sys.stdout = original_stdout
    sys.stderr = original_stderr
    if log_file:
        log_file.close()


def write_pid_file(args: argparse.Namespace) -> Path | None:
    pid_file = Path(args.pid_file) if args.pid_file else DEFAULT_PID_FILE
    if args.no_pid_file:
        return None
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    print(f"[pid] wrote {pid_file}")
    return pid_file


def install_signal_logging() -> None:
    def handle(signum: int, frame: object) -> None:
        print(f"[scheduler-signal] signum={signum}")
        raise SystemExit(128 + signum)

    for signum in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(signum, handle)


def remove_pid_file(pid_file: Path | None) -> None:
    if not pid_file or not pid_file.exists():
        return
    try:
        if pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
            pid_file.unlink()
            print(f"[pid] removed {pid_file}")
    except OSError as exc:
        print(f"[pid-warning] failed to remove {pid_file}: {exc}")


def terminate_task_process(task: RunningTask, reason: str) -> None:
    print(f"[terminate] rowid={task.rowid} reason={reason} pid={task.process.pid}")
    try:
        os.killpg(task.process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError as exc:
        print(f"[terminate-warning] killpg failed for rowid={task.rowid}: {exc}; trying process.terminate()")
        task.process.terminate()
    try:
        task.process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        print(f"[kill] rowid={task.rowid} pid={task.process.pid}")
        try:
            os.killpg(task.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError as exc:
            print(f"[kill-warning] killpg failed for rowid={task.rowid}: {exc}; trying process.kill()")
            task.process.kill()
        task.process.wait(timeout=10)


def run_researcher(*args: str) -> dict:
    result = subprocess.run(
        ["python3", str(RESEARCHER), *args],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env(),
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
    return int(status_distribution().get("已配图", 0) or 0)


def target_remaining(args: argparse.Namespace, run_completed: int) -> int:
    if args.target_mode == "total":
        return max(0, args.target_reports - current_completed_count())
    return max(0, args.target_reports - run_completed)


def refresh_log_progress(task: RunningTask) -> None:
    try:
        size = task.log_path.stat().st_size
    except FileNotFoundError:
        return
    if size != task.last_log_size:
        task.last_log_size = size
        task.last_log_change_at = time.time()


def log_has_doc_write_progress(task: RunningTask) -> bool:
    try:
        content = task.log_path.read_text(encoding="utf-8", errors="ignore")
    except FileNotFoundError:
        return False
    markers = (
        "docs +resource-update",
        "docs +media-insert",
        "block_move_after",
        "person_image_researcher.py complete",
        "人物配图完成",
        "[validator-complete]",
    )
    return any(marker in content for marker in markers)


SYSTEM_ERROR_PATTERNS = (
    "429 Too Many Requests",
    "last status: 429",
    "rate limit exceeded",
    "API rate limit exceeded",
    "insufficient_quota",
    "quota exceeded",
    "insufficient credit",
    "not enough credit",
    "credits exhausted",
    "credit balance",
    "account balance",
    "billing",
    "402",
)


def log_text_for_message(message: str, max_chars: int = 80_000) -> str:
    marker = "log="
    if marker not in message:
        return ""
    log_part = message.split(marker, 1)[1].split(";", 1)[0].strip()
    if not log_part:
        return ""
    path = Path(log_part)
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    return text[-max_chars:]


def is_system_error(message: str) -> bool:
    haystack = f"{message}\n{log_text_for_message(message)}".lower()
    return any(pattern.lower() in haystack for pattern in SYSTEM_ERROR_PATTERNS)


def claim_image_task(args: argparse.Namespace) -> dict:
    if args.rowid:
        task = run_researcher("show", str(args.rowid))
        if task.get("status") == "error":
            return task
        if task.get("人物配图状态") not in ("", None, "未配图", "配图失败", "已配图"):
            return {
                "status": "error",
                "message": f"rowid={args.rowid} 当前人物配图状态为 {task.get('人物配图状态')}，不可认领",
            }
        # The skill script has no targeted claim command. Lock the target row here by
        # using sqlite through its public state contract, then return the enriched task.
        import sqlite3

        conn = sqlite3.connect(str(SCRIPT_DIR / "people.db"))
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """
                UPDATE people
                SET 人物配图状态='配图中',
                    人物配图开始时间=datetime('now','localtime'),
                    人物配图最近处理日期=datetime('now','localtime'),
                    人物配图worker_id=?,
                    人物配图session_id='',
                    人物配图错误信息=''
                WHERE rowid=?
                  AND 处理状态='已完成'
                  AND COALESCE(NULLIF(来源文档, ''), '') != ''
                  AND COALESCE(NULLIF(人物配图状态, ''), '未配图') IN ('未配图','配图失败','已配图')
                """,
                (f"scheduler-{os.getpid()}", args.rowid),
            )
            conn.commit()
            if cur.rowcount != 1:
                return {"status": "error", "message": f"rowid={args.rowid} targeted claim failed"}
        finally:
            conn.close()
        return run_researcher("show", str(args.rowid))

    return run_researcher(
        "claim",
        "--worker-id",
        f"scheduler-{os.getpid()}",
        "--max-retries",
        str(args.max_retries),
    )


def extract_doc_urls(value: str) -> list[str]:
    return re.findall(r"https://[^,\s]+/docx/[^,\s]+", value or "")


def xml_to_plain_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip().lower()


def fetch_doc_plain_text(doc_url: str) -> tuple[bool, str]:
    result = subprocess.run(
        [
            "lark-cli",
            "docs",
            "+fetch",
            "--as",
            "user",
            "--doc",
            doc_url,
            "--detail",
            "simple",
        ],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env(),
    )
    if result.returncode != 0:
        return False, (result.stderr or result.stdout).strip() or "doc fetch failed"
    try:
        content = json.loads(result.stdout).get("data", {}).get("document", {}).get("content", "")
    except json.JSONDecodeError:
        content = result.stdout
    return True, xml_to_plain_text(content)


def resolve_task_doc(task: dict) -> tuple[bool, str]:
    doc_value = task.get("来源文档", "")
    urls = extract_doc_urls(doc_value)
    if not urls:
        return False, "missing 来源文档"

    raw_name = task.get("人物姓名") or " ".join(
        part for part in (task.get("First Name"), task.get("Last Name")) if part
    )
    name_tokens = [token.lower() for token in re.findall(r"[A-Za-zÀ-ÿ]+", raw_name) if len(token) > 1]
    accessible: list[str] = []
    errors: list[str] = []

    for url in urls:
        ok, text_or_error = fetch_doc_plain_text(url)
        if not ok:
            errors.append(f"{url}: {text_or_error}")
            continue
        accessible.append(url)
        if name_tokens and all(token in text_or_error for token in name_tokens):
            if url != doc_value:
                print(f"[doc-resolve] rowid={task.get('rowid')} selected={url} from={doc_value}")
            task["来源文档"] = url
            return True, ""

    if len(accessible) == 1 and len(urls) == 1:
        return False, f"doc/person mismatch: {accessible[0]} does not contain name tokens {name_tokens}"
    if len(accessible) == 1:
        selected = accessible[0]
        print(f"[doc-resolve-warning] rowid={task.get('rowid')} selected only accessible URL without name match: {selected}")
        task["来源文档"] = selected
        return True, ""
    return False, "no accessible matching doc URL; " + " | ".join(errors[:3])


def preflight_doc_access(task: dict) -> tuple[bool, str]:
    resolved, message = resolve_task_doc(task)
    if not resolved:
        return False, message
    doc = task.get("来源文档", "")
    result = subprocess.run(
        [
            "lark-cli",
            "docs",
            "+fetch",
            "--as",
            "user",
            "--doc",
            doc,
            "--scope",
            "outline",
            "--max-depth",
            "1",
            "--detail",
            "with-ids",
        ],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env(),
    )
    if result.returncode == 0:
        return True, ""
    return False, (result.stderr or result.stdout).strip() or "doc fetch failed"


def validate_task_doc(task: dict) -> tuple[bool, str]:
    doc = task.get("来源文档", "")
    rowid = task.get("rowid")
    manifest = SCRIPT_DIR / "images" / "person_tasks" / f"PERSON.{rowid}" / "evidence" / "images.jsonl"
    cmd = ["python3", str(VALIDATOR), "--doc", doc, "--require-cover"]
    if manifest.exists():
        cmd.extend(["--manifest", str(manifest)])
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env(),
    )
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part and part.strip()).strip()
    return result.returncode == 0, output or f"validator exited with {result.returncode}"


def archive_folder_token(args: argparse.Namespace) -> str:
    return args.archive_folder_token or os.environ.get("PERSON_IMAGE_ARCHIVE_FOLDER_TOKEN", DEFAULT_ARCHIVE_FOLDER_TOKEN)


def inspect_drive_doc(doc_url: str) -> tuple[bool, dict | str]:
    result = subprocess.run(
        ["lark-cli", "drive", "+inspect", "--as", "user", "--url", doc_url, "--json"],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env() | {"LARKSUITE_CLI_NO_UPDATE_NOTIFIER": "1", "LARKSUITE_CLI_NO_SKILLS_NOTIFIER": "1"},
    )
    if result.returncode != 0:
        return False, (result.stderr or result.stdout).strip()
    try:
        return True, json.loads(result.stdout).get("data", {})
    except json.JSONDecodeError:
        return False, result.stdout.strip()


def folder_has_shortcut(folder_token: str, target_token: str) -> bool:
    result = subprocess.run(
        [
            "lark-cli",
            "drive",
            "files",
            "list",
            "--as",
            "user",
            "--folder-token",
            folder_token,
            "--page-size",
            "200",
            "--json",
        ],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env() | {"LARKSUITE_CLI_NO_UPDATE_NOTIFIER": "1", "LARKSUITE_CLI_NO_SKILLS_NOTIFIER": "1"},
    )
    if result.returncode != 0:
        return False
    try:
        files = json.loads(result.stdout).get("data", {}).get("files", [])
    except json.JSONDecodeError:
        return False
    for item in files:
        shortcut_info = item.get("shortcut_info") or {}
        if shortcut_info.get("target_token") == target_token:
            return True
    return False


def create_archive_shortcut(task: dict, args: argparse.Namespace) -> None:
    folder_token = archive_folder_token(args)
    if args.no_archive_shortcut or not folder_token:
        return
    doc_url = task.get("来源文档", "")
    if not doc_url:
        print(f"[archive-skip] rowid={task.get('rowid')} missing doc url")
        return

    ok, inspected = inspect_drive_doc(doc_url)
    if not ok:
        print(f"[archive-fail] rowid={task.get('rowid')} inspect failed: {inspected}")
        return
    assert isinstance(inspected, dict)
    file_token = inspected.get("token")
    file_type = inspected.get("type", "docx")
    if not file_token:
        print(f"[archive-fail] rowid={task.get('rowid')} inspect returned no token")
        return
    if folder_has_shortcut(folder_token, file_token):
        print(f"[archive-skip] rowid={task.get('rowid')} shortcut already exists")
        return

    result = subprocess.run(
        [
            "lark-cli",
            "drive",
            "+create-shortcut",
            "--as",
            "user",
            "--file-token",
            file_token,
            "--type",
            file_type,
            "--folder-token",
            folder_token,
            "--json",
        ],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=skill_env() | {"LARKSUITE_CLI_NO_UPDATE_NOTIFIER": "1", "LARKSUITE_CLI_NO_SKILLS_NOTIFIER": "1"},
    )
    if result.returncode != 0:
        print(f"[archive-fail] rowid={task.get('rowid')} shortcut failed: {(result.stderr or result.stdout).strip()}")
        return
    print(f"[archive-ok] rowid={task.get('rowid')} folder={folder_token}")


def build_prompt(task: dict, backend: str) -> str:
    task_json = json.dumps(task, ensure_ascii=False, indent=2)
    rowid = task["rowid"]
    name = task.get("人物姓名") or f"rowid {rowid}"
    doc_url = task.get("来源文档", "")
    task_dir = SCRIPT_DIR / "images" / "person_tasks" / f"PERSON.{rowid}"
    manifest = task_dir / "evidence" / "images.jsonl"

    if backend == "codex":
        skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        opener = f"""你是由 `person_image_scheduler.py --backend codex` 启动的 Codex CLI 非交互人物志配图 worker。

下面是本任务必须遵守的 skill 规范。该规范已经内联到 prompt 中，不要依赖自动触发机制。

<family-office-person-image-enrichment-skill>
{skill_text}
</family-office-person-image-enrichment-skill>

请严格按以上规范完成一篇家族办公室核心人物志的补封面图与正文配图任务。
"""
    else:
        opener = "请使用 $family-office-person-image-enrichment skill 完成一篇家族办公室核心人物志的补封面图与正文配图任务。\n"

    return f"""{opener}

任务 JSON 如下，必须先使用其中的完整字段作为 Phase 1 基线数据：

```json
{task_json}
```

要求：
- 这是原飞书人物志修改任务，禁止新建飞书文档。
- 目标人物：{name}
- 目标飞书文档：{doc_url}
- 本任务图片工作目录固定为：{task_dir}
- 必须先做真人肖像专项搜索，再决定是否使用机构/业务/场景图兜底。至少检查：机构官网团队页/董事页、人物公开 profile、LinkedIn 公开页、Market Index/Equilar/ASX/公司公告、公开新闻或会议页。
- 肖像专项搜索必须写入 {task_dir}/evidence/portrait_search.json，字段至少包含 searched_sources、found_portrait、accepted_file、rejection_reasons。若未找到可追溯真人肖像，必须在该文件中明确写 found_portrait=false 和每个来源的失败原因。
- 如果找到可信真人肖像，优先用于核心人物信息卡或职业经历章节，并在 manifest 中标为 "type":"真人公开图"、"role":"body"。禁止用无来源缩略图或疑似同名人物头像。
- 当前 Codex CLI 可能使用 MiMo 纯文本模型，禁止调用任何图片视觉输入、图片查看、截图识别或多模态验证能力；不要让模型“看图”。图片真实性只能用来源页面上下文、文件类型、尺寸、URL/alt/caption、manifest 和可追溯证据判断。需要验证图片文件时只运行 file、sips、identify、curl/head 等命令。
- 开始前先执行：mkdir -p "{task_dir}/source" "{task_dir}/generated" "{task_dir}/ready" "{task_dir}/evidence"
- 所有下载、生成、裁剪、待上传图片都必须放在上述任务目录中。
- 调用 lark-cli 时，先 cd "{SCRIPT_DIR}"，`--file` 一律使用相对路径，例如 ./images/person_tasks/PERSON.{rowid}/ready/cover.jpg。
- 任务已经由调度器 claim 好；禁止再次执行 claim 或处理其它 rowid。
- 长任务执行中请定期运行：python3 {RESEARCHER} heartbeat {rowid}
- 必须写 evidence manifest：{manifest}
- 必须运行硬编码校验器：python3 {VALIDATOR} --doc "{doc_url}" --require-cover --manifest "{manifest}"
- 校验通过后必须运行：python3 {RESEARCHER} complete {rowid} --cover-url "<cover-url-or-file>" --image-count <正文图片数>
- 如果失败，运行：python3 {RESEARCHER} fail {rowid} "<失败原因>"
- 只有确认 person_image_researcher.py show {rowid} 返回 人物配图状态=已配图，任务才算完成。
"""


def build_worker_command(task: dict, args: argparse.Namespace) -> list[str]:
    prompt = build_prompt(task, args.backend)
    title = f"person-image-{task['rowid']}-{task.get('人物姓名', 'unknown')}".replace(" ", "-")
    if args.backend == "opencode":
        cmd = ["opencode", "run", "--title", title, prompt]
        if args.model:
            cmd[2:2] = ["--model", args.model]
        return cmd
    if args.backend == "codex":
        cmd = [
            getattr(args, "codex_bin", "codex"),
            "exec",
            "--cd",
            str(SCRIPT_DIR),
            "--sandbox",
            "danger-full-access",
            "--dangerously-bypass-approvals-and-sandbox",
        ]
        if args.model:
            cmd.extend(["--model", args.model])
        cmd.append(prompt)
        return cmd
    raise ValueError(f"unsupported backend: {args.backend}")


def start_task(task: dict, args: argparse.Namespace) -> RunningTask:
    rowid = int(task["rowid"])
    name = task.get("人物姓名") or f"row-{rowid}"
    task_dir_path = SCRIPT_DIR / "images" / "person_tasks" / f"PERSON.{rowid}"
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{rowid}_{int(time.time())}.log"
    log_file = open(log_path, "w", encoding="utf-8")
    if args.dry_run:
        cmd = [sys.executable, "-c", "import sys,time; print('DRY RUN', sys.argv[1]); time.sleep(0.1)", str(rowid)]
    else:
        cmd = build_worker_command(task, args)
    print(f"[start] rowid={rowid} name={name} cmd={shlex.join(cmd[:4])}{' ...' if len(cmd) > 4 else ''}")
    process = subprocess.Popen(
        cmd,
        cwd=str(SCRIPT_DIR),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        env=skill_env(),
        start_new_session=True,
    )
    return RunningTask(rowid=rowid, name=name, process=process, log_file=log_file, log_path=log_path, task_dir=task_dir_path)


def retry_task(task: RunningTask, args: argparse.Namespace, message: str) -> str:
    if is_system_error(message):
        result = run_researcher("release", str(task.rowid))
        print(f"[system-release] rowid={task.rowid} reason={message} result={result}")
        return "system_error" if result.get("status") == "ok" else "failed"

    status = run_researcher("show", str(task.rowid))
    attempt = int(status.get("人物配图重试次数", 0) or 0) + 1
    if args.max_retries > 0 and attempt >= args.max_retries:
        result = run_researcher("fail", str(task.rowid), f"{message}; attempts={attempt}/{args.max_retries}")
        print(f"[final-fail] rowid={task.rowid} attempts={attempt}/{args.max_retries} result={result}")
        return "failed"
    result = run_researcher("fail", str(task.rowid), message)
    print(f"[retry-fail] rowid={task.rowid} next_attempt={attempt + 1} reason={message} result={result}")
    return "released" if result.get("status") == "ok" else "failed"


def finish_task(task: RunningTask, args: argparse.Namespace) -> str:
    task.log_file.close()
    returncode = task.process.returncode
    if args.dry_run and returncode == 0:
        result = run_researcher("release", str(task.rowid))
        print(f"[dry-run-release] rowid={task.rowid} result={result}")
        return "completed" if result.get("status") == "ok" else "failed"
    if returncode != 0:
        return retry_task(task, args, f"worker exited with {returncode}; log={task.log_path}")

    status = run_researcher("show", str(task.rowid))
    if status.get("人物配图状态") == "已配图":
        create_archive_shortcut(status, args)
        print(f"[complete] rowid={task.rowid} name={task.name}")
        return "completed"

    valid, validation_message = validate_task_doc(status)
    if valid:
        manifest = task.task_dir / "evidence" / "images.jsonl"
        image_count = 5
        if manifest.exists():
            image_count = sum(1 for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip() and '"role":"body"' in line.replace(" ", ""))
        complete = run_researcher("complete", str(task.rowid), "--image-count", str(max(1, image_count)), "--force")
        if complete.get("status") == "ok":
            refreshed = run_researcher("show", str(task.rowid))
            create_archive_shortcut(refreshed, args)
            print(f"[validator-complete] rowid={task.rowid} name={task.name} message={validation_message}")
            return "completed"
        return retry_task(task, args, f"validator passed but complete failed: {complete}")

    return retry_task(
        task,
        args,
        "worker exited 0 but image enrichment was not confirmed; "
        f"status={status.get('人物配图状态')}; validator={validation_message}",
    )


def preflight_or_reject(task: dict) -> bool:
    ok, message = preflight_doc_access(task)
    if ok:
        return True
    result = run_researcher("fail", str(task["rowid"]), f"doc preflight failed: {message}")
    print(f"[preflight-fail] rowid={task['rowid']} result={result} reason={message}")
    return False


def scheduler(args: argparse.Namespace) -> int:
    stats = RunStats()
    running: list[RunningTask] = []
    consecutive_system_errors = 0
    print(
        f"[scheduler] max_workers={args.max_workers} target_reports={args.target_reports} "
        f"target_mode={args.target_mode} backend={args.backend} dry_run={args.dry_run}"
    )
    run_researcher("init-schema")
    try:
        while target_remaining(args, stats.completed) > 0 or running:
            still_running: list[RunningTask] = []
            made_progress = False
            for task in running:
                returncode = task.process.poll()
                if returncode is None:
                    refresh_log_progress(task)
                    if not task.saw_doc_write and log_has_doc_write_progress(task):
                        task.saw_doc_write = True
                    elapsed = (time.time() - task.started_at) / 60
                    if elapsed > args.task_timeout_minutes:
                        terminate_task_process(task, f"timeout after {elapsed:.1f} minutes")
                        result = retry_task(task, args, f"timeout after {elapsed:.1f} minutes")
                        task.log_file.close()
                        stats.released += result == "released"
                        stats.failed += result == "failed"
                        stats.system_errors += result == "system_error"
                        if result == "system_error":
                            consecutive_system_errors += 1
                        made_progress = True
                    elif args.first_write_timeout_minutes > 0 and not task.saw_doc_write and elapsed > args.first_write_timeout_minutes:
                        terminate_task_process(task, f"no doc write progress for {elapsed:.1f} minutes")
                        result = retry_task(task, args, f"no doc write progress for {elapsed:.1f} minutes; log={task.log_path}")
                        task.log_file.close()
                        stats.released += result == "released"
                        stats.failed += result == "failed"
                        stats.system_errors += result == "system_error"
                        if result == "system_error":
                            consecutive_system_errors += 1
                        made_progress = True
                    elif args.no_output_timeout_minutes > 0 and (time.time() - task.last_log_change_at) / 60 > args.no_output_timeout_minutes:
                        idle = (time.time() - task.last_log_change_at) / 60
                        terminate_task_process(task, f"no log output for {idle:.1f} minutes")
                        result = retry_task(task, args, f"no log output for {idle:.1f} minutes; log={task.log_path}")
                        task.log_file.close()
                        stats.released += result == "released"
                        stats.failed += result == "failed"
                        stats.system_errors += result == "system_error"
                        if result == "system_error":
                            consecutive_system_errors += 1
                        made_progress = True
                    else:
                        still_running.append(task)
                else:
                    result = finish_task(task, args)
                    made_progress = True
                    if result == "completed":
                        stats.completed += 1
                        consecutive_system_errors = 0
                    elif result == "released":
                        stats.released += 1
                        consecutive_system_errors = 0
                    elif result == "system_error":
                        stats.system_errors += 1
                        consecutive_system_errors += 1
                    else:
                        stats.failed += 1
                        consecutive_system_errors = 0
                        if args.stop_on_failure:
                            print("[scheduler] stopping after failure")
                            return 1

                    if (
                        args.max_consecutive_system_errors > 0
                        and consecutive_system_errors >= args.max_consecutive_system_errors
                    ):
                        print(
                            "[scheduler] stopping after consecutive system errors "
                            f"count={consecutive_system_errors} threshold={args.max_consecutive_system_errors}"
                        )
                        for live_task in still_running:
                            terminate_task_process(live_task, "system error fail-fast")
                            live_task.log_file.close()
                            run_researcher("release", str(live_task.rowid))
                        return 2
            running = still_running

            remaining = target_remaining(args, stats.completed)
            desired_running = min(args.max_workers, remaining)
            slots = max(0, desired_running - len(running))
            claimed_any = False
            for _ in range(slots):
                if (
                    args.max_consecutive_system_errors > 0
                    and consecutive_system_errors >= args.max_consecutive_system_errors
                ):
                    print(
                        "[claim-stop] consecutive system errors reached "
                        f"{consecutive_system_errors}/{args.max_consecutive_system_errors}"
                    )
                    break
                if target_remaining(args, stats.completed) <= len(running):
                    break
                claim = claim_image_task(args)
                if claim.get("status") == "error":
                    print(f"[claim-stop] {claim.get('message')}")
                    break
                claimed_any = True
                made_progress = True
                if not preflight_or_reject(claim):
                    stats.failed += 1
                    continue
                running.append(start_task(claim, args))

            if target_remaining(args, stats.completed) <= 0 and not running:
                break
            if not running and not claimed_any and not made_progress:
                print("[scheduler] no runnable person image tasks remain, exiting")
                break
            time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        print("\n[scheduler] interrupted, terminating running tasks...")
        for task in running:
            terminate_task_process(task, "keyboard interrupt")
            task.log_file.close()
            run_researcher("release", str(task.rowid))
        return 130
    except BaseException as exc:
        print(f"[scheduler-error] {type(exc).__name__}: {exc}")
        traceback.print_exc()
        for task in running:
            try:
                terminate_task_process(task, f"scheduler error: {type(exc).__name__}")
                task.log_file.close()
                run_researcher("release", str(task.rowid))
            except Exception as cleanup_exc:
                print(f"[cleanup-error] rowid={task.rowid} {type(cleanup_exc).__name__}: {cleanup_exc}")
        return 1

    print(
        f"[scheduler] finished completed={stats.completed} failed={stats.failed} "
        f"released={stats.released} system_errors={stats.system_errors} target={args.target_reports}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Key-person report image enrichment scheduler")
    parser.add_argument("--max-workers", type=int, required=True)
    parser.add_argument("--target-reports", type=int, required=True)
    parser.add_argument("--backend", choices=("opencode", "codex"), default="opencode")
    parser.add_argument("--model", default="")
    parser.add_argument("--codex-bin", default="codex", help="Codex executable to use when --backend codex")
    parser.add_argument("--rowid", type=int, default=None, help="Only process a specific person rowid")
    parser.add_argument("--target-mode", choices=("incremental", "total"), default="incremental")
    parser.add_argument("--poll-interval", type=float, default=10)
    parser.add_argument("--task-timeout-minutes", type=float, default=120)
    parser.add_argument("--no-output-timeout-minutes", type=float, default=10)
    parser.add_argument("--first-write-timeout-minutes", type=float, default=8)
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--archive-folder-token", default="", help="Drive folder token for completed report shortcuts")
    parser.add_argument("--no-archive-shortcut", action="store_true", help="Do not create Drive shortcuts for completed reports")
    parser.add_argument("--scheduler-log", default=str(DEFAULT_SCHEDULER_LOG), help="Parent scheduler lifecycle log path")
    parser.add_argument("--no-scheduler-log", action="store_true", help="Do not tee parent scheduler output to scheduler.log")
    parser.add_argument("--pid-file", default=str(DEFAULT_PID_FILE), help="PID file path for the parent scheduler process")
    parser.add_argument("--no-pid-file", action="store_true", help="Do not write a parent scheduler PID file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--stop-on-failure", action="store_true")
    parser.add_argument(
        "--max-consecutive-system-errors",
        type=int,
        default=3,
        help="Stop after this many consecutive provider/quota/rate-limit errors; 0 disables",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    install_signal_logging()
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    log_file = setup_scheduler_logging(args)
    pid_file = write_pid_file(args)
    atexit.register(remove_pid_file, pid_file)
    try:
        if args.max_workers < 1:
            raise SystemExit("--max-workers must be >= 1")
        if args.target_reports < 1:
            raise SystemExit("--target-reports must be >= 1")
        if args.rowid and args.target_reports != 1:
            raise SystemExit("--rowid requires --target-reports 1")
        rc = scheduler(args)
        print(f"[scheduler-exit] rc={rc}")
        raise SystemExit(rc)
    finally:
        remove_pid_file(pid_file)
        restore_scheduler_logging(log_file, original_stdout, original_stderr)


if __name__ == "__main__":
    main()
