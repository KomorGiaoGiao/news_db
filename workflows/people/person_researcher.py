#!/usr/bin/env python3
"""
核心人物研究协调器 — Key Person Research Coordinator

用于 OpenCode/Codex 并发池的任务认领、完成、失败和释放管理。
当前 people.db 使用新英文字段：First Name、Last Name、Firm、Title、Office Type。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
import time
from typing import Any, Callable


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.realpath(
    os.environ.get("PERSON_RESEARCHER_DB_PATH", os.path.join(SCRIPT_DIR, "people.db"))
)
REPORT_DIR = os.path.join(SCRIPT_DIR, "reports")
LOCK_TIMEOUT_MINUTES = 30
MAX_RETRIES = 5
RETRY_DELAY = 1

SCHEDULER_COLUMNS = {
    "处理状态": "TEXT DEFAULT '未处理'",
    "正在处理": "TEXT DEFAULT ''",
    "最近处理日期": "TEXT DEFAULT ''",
    "来源文档": "TEXT DEFAULT ''",
    "worker_id": "TEXT DEFAULT ''",
    "session_id": "TEXT DEFAULT ''",
    "错误信息": "TEXT DEFAULT ''",
    "重试次数": "INTEGER DEFAULT 0",
}


def json_print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, default=str))


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def with_retry(func: Callable[..., Any]) -> Callable[..., Any]:
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        last_error = ""
        for attempt in range(MAX_RETRIES):
            try:
                return func(*args, **kwargs)
            except sqlite3.OperationalError as exc:
                last_error = str(exc)
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY * (attempt + 1))
                    continue
                json_print({
                    "status": "error",
                    "message": f"DB locked after {MAX_RETRIES} retries: {last_error}",
                })
                sys.exit(1)
    return wrapper


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def ensure_scheduler_schema(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(people)")}
    for name, definition in SCHEDULER_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE people ADD COLUMN {quote_ident(name)} {definition}")

    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_people_record_id ON people(_record_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_people_status ON people(处理状态)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_people_claimed_at ON people(正在处理)")
    conn.execute("""
        UPDATE people
        SET 处理状态 = '未处理'
        WHERE 处理状态 IS NULL OR 处理状态 = ''
    """)


def sanitize_filename(name: str) -> str:
    if not name:
        return "unknown"
    safe = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in name)
    while "__" in safe:
        safe = safe.replace("__", "_")
    return safe.strip("_") or "unknown"


def first_nonempty(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def person_name(row: dict[str, Any]) -> str:
    explicit = first_nonempty(row, "人物姓名")
    if explicit:
        return explicit
    first = first_nonempty(row, "First Name")
    last = first_nonempty(row, "Last Name")
    return " ".join(part for part in (first, last) if part).strip()


def organization_name(row: dict[str, Any]) -> str:
    return first_nonempty(row, "Firm", "关联机构（文本占位）", "关联机构")


def role_title(row: dict[str, Any]) -> str:
    return first_nonempty(row, "Title", "原始职位", "标准化角色")


def location(row: dict[str, Any]) -> str:
    parts = [
        first_nonempty(row, "City"),
        first_nonempty(row, "State | Province"),
        first_nonempty(row, "Country"),
    ]
    return ", ".join(part for part in parts if part)


def build_filename(row: dict[str, Any]) -> str:
    return f"{row.get('rowid')}_{sanitize_filename(person_name(row))}_人物志.md"


def add_derived_fields(record: dict[str, Any]) -> dict[str, Any]:
    name = person_name(record)
    org = organization_name(record)
    title = role_title(record)
    family = first_nonempty(record, "Family Name")
    loc = location(record)
    report_filename = build_filename(record)

    queries = [
        " ".join(part for part in (name, org, "biography") if part),
        " ".join(part for part in (name, org, title) if part),
        " ".join(part for part in (org, family, "family office") if part),
        " ".join(part for part in (name, "family office LinkedIn") if part),
        " ".join(part for part in (name, "investment returns IRR") if part),
    ]

    record["人物姓名"] = name
    record["关联机构"] = org
    record["职位"] = title
    record["_report_filename"] = report_filename
    record["_report_path"] = os.path.join(REPORT_DIR, report_filename)
    record["_derived"] = {
        "person_name": name,
        "organization_name": org,
        "role_title": title,
        "family_name": family,
        "location": loc,
        "search_queries": [q for q in queries if q.strip()],
    }
    return record


def row_to_task(row: sqlite3.Row) -> dict[str, Any]:
    return add_derived_fields(dict(row))


def claimable_predicate(max_retries: int | None = None) -> tuple[str, list[Any]]:
    params: list[Any] = []
    failed_clause = ""
    if max_retries is not None:
        failed_clause = "OR 处理状态 = '失败'"
        params.append(max_retries)

    predicate = f"""
        (
            处理状态 = '未处理'
            {failed_clause}
            OR (
                处理状态 = '已提取'
                AND 正在处理 < datetime('now', '-{LOCK_TIMEOUT_MINUTES} minutes', 'localtime')
            )
        )
        AND (? IS NULL OR COALESCE(重试次数, 0) < ?)
    """
    if max_retries is None:
        params.extend([None, None])
    else:
        params.append(max_retries)
    return predicate, params


@with_retry
def cmd_init_schema() -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)
        conn.commit()
        json_print({"status": "ok", "message": "调度字段和索引已就绪"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_claim(worker_id: str = "", session_id: str = "", max_retries: int | None = None) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)
        predicate, params = claimable_predicate(max_retries)

        cur = conn.execute(f"""
            SELECT rowid
            FROM people
            WHERE {predicate}
            ORDER BY rowid
            LIMIT 1
        """, params)
        row = cur.fetchone()
        if not row:
            conn.commit()
            json_print({"status": "error", "message": "没有可认领的记录或全部已锁定"})
            return

        person_rowid = row["rowid"]
        cur = conn.execute(f"""
            UPDATE people
            SET 处理状态 = '已提取',
                正在处理 = datetime('now', 'localtime'),
                worker_id = ?,
                session_id = ?,
                错误信息 = ''
            WHERE rowid = ?
              AND {predicate}
        """, [worker_id, session_id, person_rowid, *params])
        if cur.rowcount != 1:
            conn.rollback()
            json_print({"status": "error", "message": "并发冲突：该记录已被其他线程认领"})
            return

        cur = conn.execute("SELECT rowid, * FROM people WHERE rowid = ?", (person_rowid,))
        claimed = cur.fetchone()
        conn.commit()

        if claimed:
            json_print(row_to_task(claimed))
        else:
            json_print({"status": "error", "message": "claim 后无法读取记录"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_complete(person_id: str, source_doc: str = "") -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 处理状态 FROM people WHERE rowid = ?", (person_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"#{person_id} 不存在"})
            return
        if row["处理状态"] != "已提取":
            conn.rollback()
            json_print({
                "status": "error",
                "message": f"#{person_id} 当前状态为 '{row['处理状态']}'，无法标记完成",
            })
            return

        cur = conn.execute("""
            UPDATE people
            SET 处理状态 = '已完成',
                正在处理 = '',
                最近处理日期 = datetime('now', 'localtime'),
                来源文档 = COALESCE(NULLIF(?, ''), 来源文档),
                worker_id = '',
                session_id = '',
                错误信息 = ''
            WHERE rowid = ? AND 处理状态 = '已提取'
        """, (source_doc, person_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"#{person_id} 标记为完成"})
        else:
            json_print({"status": "error", "message": f"#{person_id} 更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_release(person_id: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 处理状态 FROM people WHERE rowid = ?", (person_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"#{person_id} 不存在"})
            return
        if row["处理状态"] != "已提取":
            conn.rollback()
            json_print({
                "status": "error",
                "message": f"#{person_id} 当前状态为 '{row['处理状态']}'，不在已提取状态",
            })
            return

        cur = conn.execute("""
            UPDATE people
            SET 处理状态 = '未处理',
                正在处理 = '',
                worker_id = '',
                session_id = '',
                错误信息 = ''
            WHERE rowid = ? AND 处理状态 = '已提取'
        """, (person_id,))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"#{person_id} 锁定已释放"})
        else:
            json_print({"status": "error", "message": f"#{person_id} 释放失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_fail(person_id: str, message: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 处理状态 FROM people WHERE rowid = ?", (person_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"#{person_id} 不存在"})
            return

        cur = conn.execute("""
            UPDATE people
            SET 处理状态 = '失败',
                正在处理 = '',
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = '',
                session_id = '',
                错误信息 = ?,
                重试次数 = COALESCE(重试次数, 0) + 1
            WHERE rowid = ?
        """, (message, person_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"#{person_id} 标记为失败"})
        else:
            json_print({"status": "error", "message": f"#{person_id} 标记失败时更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_retry(person_id: str, message: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 处理状态 FROM people WHERE rowid = ?", (person_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"#{person_id} 不存在"})
            return

        cur = conn.execute("""
            UPDATE people
            SET 处理状态 = '未处理',
                正在处理 = '',
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = '',
                session_id = '',
                错误信息 = ?,
                重试次数 = COALESCE(重试次数, 0) + 1
            WHERE rowid = ?
        """, (message, person_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"#{person_id} 已记录重试"})
        else:
            json_print({"status": "error", "message": f"#{person_id} 记录重试失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_heartbeat(person_id: str, session_id: str = "") -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("""
            UPDATE people
            SET 正在处理 = datetime('now', 'localtime'),
                session_id = COALESCE(NULLIF(?, ''), session_id)
            WHERE rowid = ? AND 处理状态 = '已提取'
        """, (session_id, person_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"#{person_id} heartbeat 已更新"})
        else:
            json_print({"status": "error", "message": f"#{person_id} 不在已提取状态，无法 heartbeat"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_status() -> None:
    conn = get_db()
    try:
        ensure_scheduler_schema(conn)
        cur = conn.execute("""
            SELECT 处理状态, COUNT(*) AS count
            FROM people
            GROUP BY 处理状态
            ORDER BY CASE 处理状态
                WHEN '未处理' THEN 1
                WHEN '已提取' THEN 2
                WHEN '已完成' THEN 3
                WHEN '失败' THEN 4
                ELSE 5 END
        """)
        dist = {row["处理状态"]: row["count"] for row in cur.fetchall()}

        total = conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
        cur = conn.execute("""
            SELECT rowid, "First Name", "Last Name", Firm, Title, 正在处理, worker_id, session_id
            FROM people
            WHERE 处理状态 = '已提取'
            ORDER BY rowid
        """)
        in_progress = []
        for row in cur.fetchall():
            record = dict(row)
            in_progress.append({
                "rowid": record["rowid"],
                "人物姓名": person_name(record),
                "关联机构": organization_name(record),
                "职位": role_title(record),
                "开始时间": record.get("正在处理", ""),
                "worker_id": record.get("worker_id", ""),
                "session_id": record.get("session_id", ""),
            })

        json_print({"总数": total, "状态分布": dist, "进行中": in_progress})
    finally:
        conn.close()


def cmd_show(person_id: str) -> None:
    conn = get_db()
    try:
        ensure_scheduler_schema(conn)
        cur = conn.execute("SELECT rowid, * FROM people WHERE rowid = ?", (person_id,))
        row = cur.fetchone()
        if row:
            json_print(row_to_task(row))
        else:
            json_print({"status": "error", "message": f"未找到 #{person_id}"})
    finally:
        conn.close()


def cmd_pending() -> None:
    conn = get_db()
    try:
        ensure_scheduler_schema(conn)
        cur = conn.execute(f"""
            SELECT rowid, "First Name", "Last Name", Firm, Title, "Office Type", 处理状态, 正在处理, 重试次数
            FROM people
            WHERE 处理状态 = '未处理'
               OR (
                    处理状态 = '已提取'
                    AND 正在处理 < datetime('now', '-{LOCK_TIMEOUT_MINUTES} minutes', 'localtime')
                  )
            ORDER BY rowid
        """)
        fieldnames = [desc[0] for desc in cur.description] + ["人物姓名", "关联机构", "职位"]
        writer = csv.DictWriter(sys.stdout, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in cur.fetchall():
            record = dict(row)
            record["人物姓名"] = person_name(record)
            record["关联机构"] = organization_name(record)
            record["职位"] = role_title(record)
            writer.writerow(record)
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="核心人物研究协调器：并发安全 claim/complete/release/fail/status",
    )
    subparsers = parser.add_subparsers(dest="command")

    claim = subparsers.add_parser("claim", help="认领一条待处理人物，输出完整任务 JSON")
    claim.add_argument("--worker-id", default="", help="调度器 worker 标识")
    claim.add_argument("--session-id", default="", help="OpenCode session 标识")
    claim.add_argument("--max-retries", type=int, default=None, help="只认领重试次数低于该值的任务")

    complete = subparsers.add_parser("complete", help="标记任务完成")
    complete.add_argument("rowid")
    complete.add_argument("--source-doc", default="", help="发布后的飞书文档 URL")

    release = subparsers.add_parser("release", help="释放已提取任务")
    release.add_argument("rowid")

    fail = subparsers.add_parser("fail", help="标记任务失败")
    fail.add_argument("rowid")
    fail.add_argument("message")

    retry = subparsers.add_parser("retry", help="记录临时失败并释放为未处理")
    retry.add_argument("rowid")
    retry.add_argument("message")

    heartbeat = subparsers.add_parser("heartbeat", help="刷新任务心跳")
    heartbeat.add_argument("rowid")
    heartbeat.add_argument("session_id", nargs="?", default="")

    show = subparsers.add_parser("show", help="查看完整任务 JSON")
    show.add_argument("rowid")

    subparsers.add_parser("status", help="查看任务状态")
    subparsers.add_parser("pending", help="导出待处理任务 CSV")
    subparsers.add_parser("init-schema", help="初始化调度字段和索引")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    if args.command == "claim":
        cmd_claim(args.worker_id, args.session_id, args.max_retries)
    elif args.command == "complete":
        cmd_complete(args.rowid, args.source_doc)
    elif args.command == "release":
        cmd_release(args.rowid)
    elif args.command == "fail":
        cmd_fail(args.rowid, args.message)
    elif args.command == "retry":
        cmd_retry(args.rowid, args.message)
    elif args.command == "heartbeat":
        cmd_heartbeat(args.rowid, args.session_id)
    elif args.command == "show":
        cmd_show(args.rowid)
    elif args.command == "status":
        cmd_status()
    elif args.command == "pending":
        cmd_pending()
    elif args.command == "init-schema":
        cmd_init_schema()


if __name__ == "__main__":
    main()
