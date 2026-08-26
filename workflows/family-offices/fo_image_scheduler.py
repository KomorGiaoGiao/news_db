#!/usr/bin/env python3
"""
Family office image enrichment OpenCode scheduler.

Runs up to N OpenCode workers concurrently. Task consistency is delegated to
researcher.py which atomically claims/releases/completes records in SQLite.
"""

from __future__ import annotations

import argparse
import atexit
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
RESEARCHER = SCRIPT_DIR / "researcher.py"
LOG_DIR = SCRIPT_DIR / "logs" / "fo_image_scheduler"
SKILL_ROOT = Path(os.environ.get("FO_SKILL_ROOT", str(SCRIPT_DIR.parent / "skills")))
OPENCODE_SKILL_VALIDATOR = Path(os.environ.get(
    "FO_OPENCODE_IMAGE_SKILL_VALIDATOR",
    str(SKILL_ROOT / "family-office-image-enrichment" / "scripts" / "validate_article_images.py"),
))
CODEX_CLI_SKILL = Path(os.environ.get(
    "FO_CODEX_IMAGE_SKILL",
    str(SKILL_ROOT / "family-office-image-enrichment-codex-cli" / "SKILL.md"),
))
CODEX_CLI_SKILL_VALIDATOR = Path(os.environ.get(
    "FO_CODEX_IMAGE_SKILL_VALIDATOR",
    str(SKILL_ROOT / "family-office-image-enrichment-codex-cli" / "scripts" / "validate_article_images.py"),
))
DEFAULT_SCHEDULER_LOG = LOG_DIR / "scheduler.log"
DEFAULT_PID_FILE = LOG_DIR / "scheduler.pid"
# Every scheduler invocation gets an isolated, fresh asset workspace.  Existing
# files under images/tasks (the historical local asset cache) must never be
# read or reused for a new enrichment run.
FRESH_RUN_ID = os.environ.get("FO_IMAGE_RUN_ID") or f"run_{int(time.time())}_{os.getpid()}"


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
    saw_doc_write: bool = False


@dataclass
class RunStats:
    completed: int = 0
    failed: int = 0
    released: int = 0
    system_errors: int = 0


def setup_scheduler_logging(args: argparse.Namespace) -> object | None:
    if args.no_scheduler_log:
        return None
    log_path = Path(args.scheduler_log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8", buffering=1)
    sys.stdout = Tee(sys.stdout, log_file)
    sys.stderr = Tee(sys.stderr, log_file)
    print(f"[scheduler-log] path={log_path} pid={os.getpid()}")
    return log_file


def write_pid_file(args: argparse.Namespace) -> Path | None:
    if args.no_pid_file:
        return None
    pid_file = Path(args.pid_file)
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(f"{os.getpid()}\n", encoding="utf-8")
    print(f"[pid] wrote {pid_file}")
    return pid_file


def remove_pid_file(pid_file: Path | None) -> None:
    if not pid_file or not pid_file.exists():
        return
    try:
        if pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
            pid_file.unlink()
            print(f"[pid] removed {pid_file}")
    except OSError as exc:
        print(f"[pid-warning] failed to remove {pid_file}: {exc}")


def install_signal_logging() -> None:
    def handle(signum: int, frame: object) -> None:
        print(f"[scheduler-signal] signum={signum}")
        raise SystemExit(128 + signum)

    for signum in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(signum, handle)


def terminate_task_process(task: RunningTask, reason: str) -> None:
    print(f"[terminate] task_id={task.task_id} reason={reason} pid={task.process.pid}")
    try:
        os.killpg(task.process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        task.process.terminate()
    try:
        task.process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(task.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            task.process.kill()
        task.process.wait(timeout=10)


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
        "image-complete",
        "[validator-complete]",
    )
    return any(marker in content for marker in markers)


SYSTEM_ERROR_PATTERNS = (
    "429 too many requests",
    "rate limit exceeded",
    "api rate limit exceeded",
    "insufficient_quota",
    "quota exceeded",
    "insufficient credit",
    "not enough credit",
    "credits exhausted",
    "credit balance",
    "account balance",
    "402 payment required",
    "503 service unavailable",
    "服务暂时不可用",
    "ssl error",
    "certificate verify failed",
    "plugin sync",
    "plugins.git",
    "connection reset",
    "network is unreachable",
    '"type": "network"',
    '"subtype": "transport"',
    " eof",
)


def log_text_for_message(message: str, max_chars: int = 80_000) -> str:
    if "log=" not in message:
        return ""
    path_text = message.split("log=", 1)[1].split(";", 1)[0].strip()
    try:
        return Path(path_text).read_text(encoding="utf-8", errors="ignore")[-max_chars:]
    except OSError:
        return ""


def is_system_error(message: str) -> bool:
    haystack = f"{message}\n{log_text_for_message(message)}".lower()
    return any(pattern in haystack for pattern in SYSTEM_ERROR_PATTERNS)


def record_result(stats: RunStats, result: str) -> None:
    if result == "completed":
        stats.completed += 1
    elif result == "released":
        stats.released += 1
    elif result == "system_error":
        stats.system_errors += 1
    else:
        stats.failed += 1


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


def claim_image_task(args: argparse.Namespace) -> dict:
    if getattr(args, "failed_only", False):
        target_id = getattr(args, "task_id", None) or next_failed_image_task_id(
            args.max_retries,
            getattr(args, "failed_reason_regex", ""),
        )
        if not target_id:
            return {"status": "error", "message": "没有可认领的配图失败记录或全部超过重试上限"}
    else:
        target_id = getattr(args, "task_id", None)

    if target_id:
        status = run_researcher("show", target_id)
        if status.get("status") == "error":
            return status
        allowed_statuses = {"未配图"}
        if getattr(args, "failed_only", False):
            allowed_statuses.add("配图失败")
        if status.get("图片处理状态") not in allowed_statuses:
            return {
                "status": "error",
                "message": f"task {target_id} 当前图片状态为 {status.get('图片处理状态')}，不可认领",
            }
        if not status.get("飞书云文档URL"):
            return {
                "status": "error",
                "message": f"task {target_id} 缺少飞书云文档URL，不能配图",
            }
        return run_researcher(
            "image-claim",
            target_id,
            "--worker-id",
            f"scheduler-{os.getpid()}",
            "--max-retries",
            str(args.max_retries),
        )
    return run_researcher(
        "image-claim",
        "--worker-id",
        f"scheduler-{os.getpid()}",
        "--max-retries",
        str(args.max_retries),
    )


def status_distribution() -> dict:
    status = run_researcher("status")
    return status.get("状态分布", {}) if isinstance(status, dict) else {}


def current_completed_count() -> int:
    return int(status_distribution().get("completed", 0) or 0)


def next_failed_image_task_id(max_retries: int, failed_reason_regex: str = "") -> str | None:
    import sqlite3

    pattern = re.compile(failed_reason_regex, re.I) if failed_reason_regex else None
    conn = sqlite3.connect(str(SCRIPT_DIR / "family_offices.db"))
    try:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT ID, 错误信息
            FROM family_offices
            WHERE "图片处理状态" = '配图失败'
              AND COALESCE(NULLIF("飞书云文档URL", ''), '') != ''
              AND (? <= 0 OR COALESCE("重试次数", 0) < ?)
            ORDER BY ID
            """,
            (max_retries, max_retries),
        ).fetchall()
        for row in rows:
            if pattern and not pattern.search(row["错误信息"] or ""):
                continue
            return row["ID"]
        return None
    finally:
        conn.close()


def target_remaining(args: argparse.Namespace, run_completed: int) -> int:
    if args.target_mode == "total":
        return max(0, args.target_reports - current_completed_count())
    return max(0, args.target_reports - run_completed)


def preflight_doc_access(task: dict) -> tuple[bool, str]:
    doc = task.get("飞书云文档URL", "")
    if not doc:
        return False, "missing 飞书云文档URL"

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
        env=os.environ.copy(),
    )
    if result.returncode == 0:
        return True, ""

    message = (result.stderr or result.stdout).strip()
    return False, message or "doc fetch failed"


def validator_for_backend(backend: str) -> Path:
    return CODEX_CLI_SKILL_VALIDATOR if backend == "codex" else OPENCODE_SKILL_VALIDATOR


def validate_task_doc(doc_url: str, backend: str = "opencode") -> tuple[bool, str]:
    if not doc_url:
        return False, "missing 飞书云文档URL"

    validator = validator_for_backend(backend)
    result = subprocess.run(
        [
            "python3",
            str(validator),
            "--doc",
            doc_url,
            "--require-cover",
        ],
        capture_output=True,
        text=True,
        cwd=str(SCRIPT_DIR),
        env=os.environ.copy(),
    )
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part and part.strip()).strip()
    if result.returncode == 0:
        return True, output or "validator passed"
    return False, output or f"validator exited with {result.returncode}"


CODEX_NO_VISION_RULES = """Codex CLI / 文本接口硬限制：
- 当前批量 worker 按文本接口运行；不要把任何图片作为模型图片输入、附件或视觉内容发送给模型。
- 禁止使用 `view_image` 或任何需要模型看图的流程。
- 图片判断只能基于 `file`、`sips` 尺寸、文件名、来源 URL、网页 alt/context、sha256、pHash 和 validator。
- 无法靠来源语义和本地元数据确认内容时，换更明确的公开真实来源图，不得生图。
"""


def build_prompt(task: dict, backend: str = "opencode") -> str:
    task_json = json.dumps(task, ensure_ascii=False, indent=2)
    # A task can legitimately have stale database metadata while its existing
    # Feishu document is the user-authoritative target.  Let the worker read
    # the document title/body and use that as the source of truth for research
    # and image selection, while preserving the row only for lifecycle state.
    document_identity_note = ""
    if task.get("ID") == "NO.1642" and "X9VLdnGcjof2KAxswqgcGGzXnDf" in task.get("飞书云文档URL", ""):
        document_identity_note = """
- **身份纠偏（最高优先级）**：此条数据库元数据写成 Kirkbi AG，但目标飞书原文实际是
  `Duquesne Family Office LLC（Druckenmiller 家族办公室）`。本次只给该 Duquesne 原文配图：
  先读取文档标题、目录和正文，以它为唯一内容和选图依据；严禁使用 Kirkbi / LEGO 相关素材。
  数据库行 ID NO.1642 只用于状态锁、素材目录和完成回写。
- **本次素材执行约束**：只使用公开真实来源图；不得调用任何生图服务或接口。素材不足时按失败处理。
"""
    filename = task.get("_report_filename") or f"{task.get('ID', 'UNKNOWN')}_report.md"
    title = task.get("机构名称") or task.get("原始机构名称") or task.get("ID", "未知机构")
    task_id = task.get("ID", "UNKNOWN")
    doc_url = task.get("飞书云文档URL", "")
    image_workdir = SCRIPT_DIR / "images" / "fresh_runs" / FRESH_RUN_ID / task_id
    if backend == "codex":
        skill_text = CODEX_CLI_SKILL.read_text(encoding="utf-8")
        validator_path = CODEX_CLI_SKILL_VALIDATOR
        opener = f"""你是由 `fo_image_scheduler.py --backend codex` 启动的 Codex CLI 非交互配图 worker。

下面是本任务必须遵守的 Codex CLI 专用 skill 规范。该规范已经内联到 prompt 中，不要依赖 OpenCode 的 `$family-office-image-enrichment` skill 触发机制。

{CODEX_NO_VISION_RULES}

<family-office-image-enrichment-codex-cli-skill>
{skill_text}
</family-office-image-enrichment-codex-cli-skill>

请严格按以上规范完成一篇家族办公室深度研究文章的补封面图与正文配图任务。
"""
    else:
        validator_path = OPENCODE_SKILL_VALIDATOR
        opener = "请使用 $family-office-image-enrichment skill 完成一篇家族办公室深度研究文章的补封面图与正文配图任务。\n"

    return f"""{opener}

任务 JSON 如下，必须先使用其中的完整字段作为 Phase 1 基线数据：

```json
{task_json}
```

要求：
- 严格按 skill 的 Phase 1-4 工作流执行。
- 这是原文档修改任务，禁止新建飞书文档。
- 目标飞书文档：{doc_url}
{document_identity_note}- researcher.py 统一使用 /Users/x/Desktop/family_offices_db/researcher.py。
- 本任务图片工作目录固定为：{image_workdir}
- **全新素材硬规则（最高优先级）**：本次必须从零获取公开真实图片。严禁读取、复制、复用或引用任何历史本地素材，包括 `images/tasks/`、`article_images/`、`images/temp/`、旧的 `images/fresh_runs/` 运行目录，以及任务目录中本次启动前已经存在的任何文件。
- 只能把本次新下载的公开真实图片写入上述全新运行目录；如果发现该目录不是空目录，必须停止并报错，不能从中挑图继续。
- 不得用本地素材 hash、旧图片文件名或旧 Feishu 图片 URL 作为新图；每个封面和正文图都必须是本次新获取的公开真实素材。
- 开始前先执行：mkdir -p "{image_workdir}/source" "{image_workdir}/ready"
- 禁止使用 /tmp、/var/folders 或工作区外目录作为图片暂存目录；下载、裁剪、待上传图片都必须放在上述工作目录中。
- 禁止使用共享目录 /Users/x/Desktop/family_offices_db/images/temp；那是旧实验目录，多任务会互相污染文件。
- 禁止使用任何本地历史素材库；即使任务目录里已有“可用图片”，也必须忽略并重新获取公开真实图片，不能复用。
- 开始新插图前，先检查文档里现有图片，而不是默认在旧结果上继续叠图。
- 现有图片如果重复、错位、弱相关，先删除或替换，再继续新增；不要把脏文档直接越改越花。
- 严禁在同一篇文档里重复插入同一张图片；同一文件、同一来源图、同一人物图换个章节重复出现，都算失败。
- 封面图不得和任何一张正文图片重复；封面候选一旦设为封面，就禁止再作为正文图插入。
- 正文已使用过的图片也禁止再拿来设为封面；封面和正文图片池必须互斥。
- 如果文档里已经存在重复图，完成前必须删除或替换到不重复状态，不能把“后面又补了几张图”当作完成。
- `十、🔍 信息来源` 以及它之后的章节不需要配图，也不要为了凑数量给参考资料、风险尾注、适用人群或会员招募区插图。
- 章节覆盖和正文图片基线只计算 `十、🔍 信息来源` 之前的正文主章节。
- 每张图都必须和目标章节标题有明确语义关联：人物/创始人/团队章节放人物图；家族背景/总部/演变/资产配置章节优先放总部、建筑、场景、产品、图表、资产相关图。
- 如果一张图只是“看起来高级”但和章节信息无关，默认不准插入；宁可少插一张，也不要拿无关氛围图滥竽充数。
- 调用 lark-cli 时，`--file` 一律使用相对路径；必要时先 `cd /Users/x/Desktop/family_offices_db`，再传本次运行目录下的 `./images/fresh_runs/{FRESH_RUN_ID}/{task_id}/...`，不要传绝对路径。
- 正文插图优先使用 `lark-cli docs +media-insert --doc ... --file ./relative/path --width ... --height ...`，不要先走 `+media-upload` 再自己拼底层步骤，除非你明确知道为什么必须这样做。
- 不要为了补齐所有章节才开始第一次插图；拿到 4 张可用图片后，必须立即开始首批插图（封面 + 2 个 h2 + 1 个关键 h3），再边补素材边继续插图。
- 如果某张候选图下载后不是有效图片文件（例如 HTML、403 页面、尺寸读不到），立刻丢弃，不要把它算作可用素材。
- Codex CLI worker 禁止进行图片输入或模型视觉检查；只能用命令行元数据、来源语义、hash/pHash 和 validator 判断图片。
- 任务已经由调度器 image-claim 好；禁止再次执行 claim 或 image-claim。
- 长任务执行中请定期运行 python3 researcher.py image-heartbeat {task_id} 刷新配图锁定。
- 必须运行 family-office-image-enrichment skill 自带的硬编码校验器。
- 默认校验命令：python3 {validator_path} --doc "{doc_url}" --require-cover
- 严禁调用或引用任何生图服务、生成接口、模型或生成提示词。
- 配图完成后，必须运行 python3 researcher.py image-complete {task_id} [COVER_URL]。
- 如果流程失败，运行 python3 researcher.py image-fail {task_id} "<失败原因>"，或让调度器接管重试。
- 只有确认 researcher.py show {task_id} 返回 图片处理状态=已配图，且 飞书云文档URL 非空，任务才算完成。
- 如果流程失败，请保留日志，调度器会自动执行 retry 或 fail。
"""


def build_worker_command(task: dict, args: argparse.Namespace) -> list[str]:
    task_id = task["ID"]
    backend = getattr(args, "backend", "opencode")
    prompt = build_prompt(task, backend=backend)

    if backend == "opencode":
        cmd = ["opencode", "run", "--title", f"fo-image-{task_id}", prompt]
        if args.model:
            cmd[2:2] = ["--model", args.model]
        return cmd

    if backend == "codex":
        cmd = [
            getattr(args, "codex_command", "") or "codex",
            "exec",
        ]
        profile = getattr(args, "profile", "")
        if profile:
            cmd.extend(["--profile", profile])
        cmd.extend([
            "--cd",
            str(SCRIPT_DIR),
            "--sandbox",
            "danger-full-access",
            "--dangerously-bypass-approvals-and-sandbox",
        ])
        if args.model:
            cmd.extend(["--model", args.model])
        cmd.append(prompt)
        return cmd

    raise ValueError(f"unsupported worker backend: {backend}")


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
        cmd = build_worker_command(task, args)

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
        start_new_session=True,
    )
    return RunningTask(
        task_id=task_id,
        name=name,
        process=process,
        log_file=log_file,
        log_path=log_path,
        report_path=report_path,
    )


def preflight_or_reject(task: dict) -> tuple[bool, str]:
    ok, message = preflight_doc_access(task)
    if ok:
        return True, ""

    if is_system_error(message):
        result = run_researcher("image-system-retry", task["ID"], f"doc preflight system error: {message}")
        print(f"[preflight-system-retry] task_id={task['ID']} result={result} reason={message}")
        return False, "system-error"

    result = run_researcher("image-fail", task["ID"], f"doc preflight failed: {message}")
    print(f"[preflight-fail] task_id={task['ID']} result={result} reason={message}")
    return False, message


def release_task(task: RunningTask, message: str) -> str:
    result = run_researcher("image-release", task.task_id)
    print(f"[release] task_id={task.task_id} reason={message} result={result}")
    return "released" if result.get("status") == "ok" else "failed"


def retry_task(task: RunningTask, args: argparse.Namespace, message: str) -> str:
    if is_system_error(message):
        result = run_researcher("image-system-retry", task.task_id, message)
        print(f"[system-retry] task_id={task.task_id} reason={message} result={result}")
        return "system_error" if result.get("status") == "ok" else "failed"

    status = run_researcher("show", task.task_id)
    attempt = int(status.get("重试次数", 0) or 0) + 1
    if args.max_retries > 0 and attempt >= args.max_retries:
        result = run_researcher("image-fail", task.task_id, f"{message}; attempts={attempt}/{args.max_retries}")
        print(f"[final-fail] task_id={task.task_id} attempts={attempt}/{args.max_retries} result={result}")
        return "failed"

    release = run_researcher("image-release", task.task_id)
    print(f"[retry-release] task_id={task.task_id} next_attempt={attempt + 1} reason={message} result={release}")
    return "released" if release.get("status") == "ok" else "failed"


def finish_task(task: RunningTask, args: argparse.Namespace) -> str:
    task.log_file.close()
    returncode = task.process.returncode

    if args.dry_run and returncode == 0:
        result = run_researcher("image-release", task.task_id)
        print(f"[dry-run-release] task_id={task.task_id} result={result}")
        return "completed" if result.get("status") == "ok" else "failed"

    if returncode != 0:
        return retry_task(task, args, f"worker exited with {returncode}; log={task.log_path}")

    status = run_researcher("show", task.task_id)
    if status.get("图片处理状态") == "已配图" and status.get("飞书云文档URL"):
        print(f"[complete] task_id={task.task_id} name={task.name}")
        return "completed"

    doc_url = status.get("飞书云文档URL", "")
    valid, validation_message = validate_task_doc(doc_url, backend=getattr(args, "backend", "opencode"))
    if valid:
        complete = run_researcher("image-complete", task.task_id)
        if complete.get("status") == "ok":
            print(
                f"[validator-complete] task_id={task.task_id} "
                f"name={task.name} image_status={status.get('图片处理状态')} "
                f"message={validation_message}"
            )
            return "completed"
        return retry_task(
            task,
            args,
            "validator passed but image-complete failed; "
            f"doc={doc_url}; result={complete}",
        )

    return retry_task(
        task,
        args,
        "worker exited 0 but image enrichment was not confirmed; "
        f"image_status={status.get('图片处理状态')}; doc={doc_url}; validator={validation_message}",
    )


def scheduler(args: argparse.Namespace) -> int:
    stats = RunStats()
    running: list[RunningTask] = []
    consecutive_system_errors = 0

    print(
        f"[scheduler] max_workers={args.max_workers} "
        f"target_reports={args.target_reports} target_mode={args.target_mode} dry_run={args.dry_run}"
    )

    try:
        while target_remaining(args, stats.completed) > 0 or running:
            made_progress = False
            still_running: list[RunningTask] = []
            for task in running:
                returncode = task.process.poll()
                if returncode is None:
                    refresh_log_progress(task)
                    if not getattr(task, "saw_doc_write", False) and log_has_doc_write_progress(task):
                        task.saw_doc_write = True
                    elapsed = (time.time() - task.started_at) / 60
                    if elapsed > args.task_timeout_minutes:
                        terminate_task_process(task, f"timeout after {elapsed:.1f} minutes")
                        result = retry_task(task, args, f"timeout after {elapsed:.1f} minutes")
                        task.log_file.close()
                        made_progress = True
                        record_result(stats, result)
                        consecutive_system_errors = consecutive_system_errors + 1 if result == "system_error" else 0
                        continue
                    elif (
                        args.first_write_timeout_minutes > 0
                        and not getattr(task, "saw_doc_write", False)
                        and elapsed > args.first_write_timeout_minutes
                    ):
                        terminate_task_process(task, f"no doc write progress for {elapsed:.1f} minutes")
                        result = retry_task(
                            task,
                            args,
                            f"no doc write progress for {elapsed:.1f} minutes; log={task.log_path}",
                        )
                        task.log_file.close()
                        made_progress = True
                        record_result(stats, result)
                        consecutive_system_errors = consecutive_system_errors + 1 if result == "system_error" else 0
                        continue
                    elif (
                        args.no_output_timeout_minutes > 0
                        and (time.time() - task.last_log_change_at) / 60 > args.no_output_timeout_minutes
                    ):
                        idle = (time.time() - task.last_log_change_at) / 60
                        terminate_task_process(task, f"no log output for {idle:.1f} minutes")
                        result = retry_task(task, args, f"no log output for {idle:.1f} minutes; log={task.log_path}")
                        task.log_file.close()
                        made_progress = True
                        record_result(stats, result)
                        consecutive_system_errors = consecutive_system_errors + 1 if result == "system_error" else 0
                        continue
                    else:
                        still_running.append(task)
                else:
                    result = finish_task(task, args)
                    made_progress = True
                    record_result(stats, result)
                    if result in ("completed", "released"):
                        consecutive_system_errors = 0
                    elif result == "system_error":
                        consecutive_system_errors += 1
                    else:
                        consecutive_system_errors = 0
                        if args.stop_on_failure:
                            print("[scheduler] stopping after failure")
                            return 1
            running = still_running

            if (
                args.max_consecutive_system_errors > 0
                and consecutive_system_errors >= args.max_consecutive_system_errors
            ):
                print(
                    "[scheduler] stopping after consecutive system errors "
                    f"count={consecutive_system_errors} threshold={args.max_consecutive_system_errors}"
                )
                for task in running:
                    terminate_task_process(task, "system error fail-fast")
                    task.log_file.close()
                    run_researcher("image-release", task.task_id)
                return 2

            remaining = target_remaining(args, stats.completed)
            desired_running = min(args.max_workers, remaining)
            slots = max(0, desired_running - len(running))
            claimed_any = False
            for _ in range(slots):
                if (
                    args.max_consecutive_system_errors > 0
                    and consecutive_system_errors >= args.max_consecutive_system_errors
                ):
                    print("[claim-stop] consecutive system errors reached")
                    break
                if target_remaining(args, stats.completed) <= len(running):
                    break
                claim = claim_image_task(args)
                if claim.get("status") == "error":
                    print(f"[claim-stop] {claim.get('message')}")
                    break
                claimed_any = True
                made_progress = True
                ok, _ = preflight_or_reject(claim)
                if not ok:
                    made_progress = True
                    if _ == "system-error":
                        stats.system_errors += 1
                        consecutive_system_errors += 1
                    else:
                        stats.failed += 1
                        consecutive_system_errors = 0
                    if args.stop_on_failure:
                        print("[scheduler] stopping after preflight failure")
                        return 1
                    continue
                running.append(start_task(claim, args))

            if target_remaining(args, stats.completed) <= 0 and not running:
                break
            if not running and not claimed_any and not made_progress:
                print("[scheduler] no runnable image tasks remain, exiting")
                break
            time.sleep(args.poll_interval)

    except KeyboardInterrupt:
        print("\n[scheduler] interrupted, terminating running tasks...")
        for task in running:
            terminate_task_process(task, "keyboard interrupt")
            task.log_file.close()
            run_researcher("image-release", task.task_id)
        return 130

    except BaseException as exc:
        print(f"[scheduler-error] {type(exc).__name__}: {exc}")
        traceback.print_exc()
        for task in running:
            try:
                terminate_task_process(task, f"scheduler error: {type(exc).__name__}")
                task.log_file.close()
                run_researcher("image-release", task.task_id)
            except Exception as cleanup_exc:
                print(f"[cleanup-error] task_id={task.task_id} {type(cleanup_exc).__name__}: {cleanup_exc}")
        return 1

    print(
        f"[scheduler] finished completed={stats.completed} "
        f"failed={stats.failed} released={stats.released} system_errors={stats.system_errors} "
        f"target={args.target_reports}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Family office image enrichment scheduler")
    parser.add_argument("--max-workers", type=int, required=True)
    parser.add_argument("--target-reports", type=int, required=True)
    parser.add_argument(
        "--backend",
        choices=("opencode", "codex"),
        default="opencode",
        help="Worker runtime used for each image task",
    )
    parser.add_argument("--model", default="", help="Pass-through model for the selected worker backend")
    parser.add_argument("--profile", default="", help="Pass-through Codex profile, e.g. mimo")
    parser.add_argument("--codex-command", default="", help="Codex executable/wrapper to use when --backend codex")
    parser.add_argument("--task-id", default=None, help="Only process a specific image task ID")
    parser.add_argument("--failed-only", action="store_true", help="Only claim records whose 图片处理状态 is 配图失败")
    parser.add_argument("--failed-reason-regex", default="", help="When --failed-only is set, only retry failures whose 错误信息 matches this regex")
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
    parser.add_argument(
        "--first-write-timeout-minutes",
        type=float,
        default=6,
        help="Release worker if it keeps logging but does not show any doc write progress within this many minutes; 0 disables",
    )
    parser.add_argument("--dry-run", action="store_true", help="Do not invoke a worker; only validate the control loop")
    parser.add_argument("--stop-on-failure", action="store_true", help="Stop scheduler on the first hard failure")
    parser.add_argument("--max-retries", type=int, default=3, help="Retry limit before marking a task failed")
    parser.add_argument(
        "--max-consecutive-system-errors",
        type=int,
        default=3,
        help="Stop after this many consecutive provider/network errors; 0 disables",
    )
    parser.add_argument("--scheduler-log", default=str(DEFAULT_SCHEDULER_LOG), help="Parent scheduler lifecycle log path")
    parser.add_argument("--no-scheduler-log", action="store_true", help="Do not tee parent scheduler output to scheduler.log")
    parser.add_argument("--pid-file", default=str(DEFAULT_PID_FILE), help="PID file for the parent scheduler process")
    parser.add_argument("--no-pid-file", action="store_true", help="Do not write a parent scheduler PID file")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    install_signal_logging()
    original_stdout, original_stderr = sys.stdout, sys.stderr
    log_file = setup_scheduler_logging(args)
    pid_file = write_pid_file(args)
    atexit.register(remove_pid_file, pid_file)
    try:
        if args.max_workers < 1:
            raise SystemExit("--max-workers must be >= 1")
        if args.target_reports < 1:
            raise SystemExit("--target-reports must be >= 1")
        rc = scheduler(args)
        print(f"[scheduler-exit] rc={rc}")
        raise SystemExit(rc)
    finally:
        remove_pid_file(pid_file)
        sys.stdout, sys.stderr = original_stdout, original_stderr
        if log_file:
            log_file.close()


if __name__ == "__main__":
    main()
