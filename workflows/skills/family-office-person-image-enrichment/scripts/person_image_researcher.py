#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any


DEFAULT_WORKSPACE = Path("/Users/x/Desktop/person_db 2")
WORKSPACE = Path(os.environ.get("PERSON_IMAGE_WORKSPACE", str(DEFAULT_WORKSPACE))).expanduser()
DB_PATH = Path(os.environ.get("PERSON_IMAGE_DB_PATH", str(WORKSPACE / "people.db"))).expanduser()
LOCK_TIMEOUT_MINUTES = int(os.environ.get("PERSON_IMAGE_LOCK_TIMEOUT_MINUTES", "45"))

IMAGE_COLUMNS = {
    "人物配图状态": "TEXT DEFAULT '未配图'",
    "人物配图开始时间": "TEXT DEFAULT ''",
    "人物配图最近处理日期": "TEXT DEFAULT ''",
    "人物配图worker_id": "TEXT DEFAULT ''",
    "人物配图session_id": "TEXT DEFAULT ''",
    "人物封面图URL": "TEXT DEFAULT ''",
    "人物正文图片数": "INTEGER DEFAULT 0",
    "人物配图错误信息": "TEXT DEFAULT ''",
    "人物配图重试次数": "INTEGER DEFAULT 0",
}


def json_print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, default=str))


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(people)")}
    for name, definition in IMAGE_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE people ADD COLUMN {quote_ident(name)} {definition}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_people_person_image_status ON people(人物配图状态)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_people_person_image_started ON people(人物配图开始时间)")
    conn.execute("""
        UPDATE people
        SET 人物配图状态 = '未配图'
        WHERE (人物配图状态 IS NULL OR 人物配图状态 = '')
          AND 处理状态 = '已完成'
          AND 来源文档 IS NOT NULL
          AND 来源文档 <> ''
    """)


def first_nonempty(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def person_name(row: dict[str, Any]) -> str:
    first = first_nonempty(row, "First Name")
    last = first_nonempty(row, "Last Name")
    return " ".join(part for part in (first, last) if part).strip() or "unknown"


def task_dir(rowid: int | str) -> str:
    return str(WORKSPACE / "images" / "person_tasks" / f"PERSON.{rowid}")


def add_derived(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    record = dict(row)
    rowid = record.get("rowid")
    record["人物姓名"] = person_name(record)
    record["所属机构"] = first_nonempty(record, "Firm")
    record["职位"] = first_nonempty(record, "Title")
    record["_image_task_dir"] = task_dir(rowid)
    record["_image_subdirs"] = {
        "source": str(Path(task_dir(rowid)) / "source"),
        "ready": str(Path(task_dir(rowid)) / "ready"),
        "generated": str(Path(task_dir(rowid)) / "generated"),
        "evidence": str(Path(task_dir(rowid)) / "evidence"),
    }
    return record


def make_dirs(rowid: int | str) -> None:
    base = Path(task_dir(rowid))
    for name in ("source", "ready", "generated", "evidence"):
        (base / name).mkdir(parents=True, exist_ok=True)


def claim_predicate(max_retries: int | None) -> tuple[str, list[Any]]:
    params: list[Any] = []
    retry_clause = ""
    if max_retries is not None:
        retry_clause = "OR (人物配图状态 = '配图失败' AND COALESCE(人物配图重试次数, 0) < ?)"
        params.append(max_retries)
    return f"""
        处理状态 = '已完成'
        AND 来源文档 IS NOT NULL
        AND 来源文档 <> ''
        AND (
            人物配图状态 IS NULL
            OR 人物配图状态 = ''
            OR 人物配图状态 = '未配图'
            {retry_clause}
            OR (
                人物配图状态 = '配图中'
                AND 人物配图开始时间 < datetime('now', '-{LOCK_TIMEOUT_MINUTES} minutes', 'localtime')
            )
        )
    """, params


def cmd_init_schema(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        conn.commit()
        json_print({"status": "ok", "db": str(DB_PATH), "message": "人物配图字段已就绪"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_claim(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        predicate, params = claim_predicate(args.max_retries)
        row = conn.execute(f"""
            SELECT rowid
            FROM people
            WHERE {predicate}
            ORDER BY rowid
            LIMIT 1
        """, params).fetchone()
        if not row:
            conn.commit()
            json_print({"status": "error", "message": "没有可认领的人物配图任务"})
            return

        rowid = row["rowid"]
        cur = conn.execute(f"""
            UPDATE people
            SET 人物配图状态 = '配图中',
                人物配图开始时间 = datetime('now', 'localtime'),
                人物配图最近处理日期 = datetime('now', 'localtime'),
                人物配图worker_id = ?,
                人物配图session_id = ?,
                人物配图错误信息 = ''
            WHERE rowid = ?
              AND {predicate}
        """, [args.worker_id, args.session_id, rowid, *params])
        if cur.rowcount != 1:
            conn.rollback()
            json_print({"status": "error", "message": "并发冲突：人物配图任务已被认领"})
            return

        claimed = conn.execute("SELECT rowid, * FROM people WHERE rowid = ?", (rowid,)).fetchone()
        conn.commit()
        make_dirs(rowid)
        json_print(add_derived(claimed))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_show(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        ensure_schema(conn)
        row = conn.execute("SELECT rowid, * FROM people WHERE rowid = ?", (args.rowid,)).fetchone()
        if not row:
            json_print({"status": "error", "message": f"未找到 #{args.rowid}"})
            return
        make_dirs(args.rowid)
        json_print(add_derived(row))
    finally:
        conn.close()


def cmd_heartbeat(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        cur = conn.execute("""
            UPDATE people
            SET 人物配图最近处理日期 = datetime('now', 'localtime'),
                人物配图session_id = COALESCE(NULLIF(?, ''), 人物配图session_id)
            WHERE rowid = ? AND 人物配图状态 = '配图中'
        """, (args.session_id, args.rowid))
        conn.commit()
        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"#{args.rowid} 人物配图 heartbeat 已更新"})
        else:
            json_print({"status": "error", "message": f"#{args.rowid} 不在配图中"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_complete(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        row = conn.execute("SELECT 人物配图状态 FROM people WHERE rowid = ?", (args.rowid,)).fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"未找到 #{args.rowid}"})
            return
        if row["人物配图状态"] != "配图中" and not args.force:
            conn.rollback()
            json_print({"status": "error", "message": f"#{args.rowid} 当前不是配图中，使用 --force 才能完成"})
            return
        cur = conn.execute("""
            UPDATE people
            SET 人物配图状态 = '已配图',
                人物配图最近处理日期 = datetime('now', 'localtime'),
                人物配图worker_id = '',
                人物配图session_id = '',
                人物封面图URL = COALESCE(NULLIF(?, ''), 人物封面图URL),
                人物正文图片数 = ?,
                人物配图错误信息 = ''
            WHERE rowid = ?
        """, (args.cover_url, args.image_count, args.rowid))
        conn.commit()
        json_print({"status": "ok" if cur.rowcount == 1 else "error", "message": f"#{args.rowid} 人物配图完成"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_fail(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        cur = conn.execute("""
            UPDATE people
            SET 人物配图状态 = '配图失败',
                人物配图最近处理日期 = datetime('now', 'localtime'),
                人物配图worker_id = '',
                人物配图session_id = '',
                人物配图错误信息 = ?,
                人物配图重试次数 = COALESCE(人物配图重试次数, 0) + 1
            WHERE rowid = ?
        """, (args.message, args.rowid))
        conn.commit()
        json_print({"status": "ok" if cur.rowcount == 1 else "error", "message": f"#{args.rowid} 人物配图失败已记录"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_release(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        cur = conn.execute("""
            UPDATE people
            SET 人物配图状态 = '未配图',
                人物配图开始时间 = '',
                人物配图worker_id = '',
                人物配图session_id = '',
                人物配图错误信息 = ''
            WHERE rowid = ? AND 人物配图状态 = '配图中'
        """, (args.rowid,))
        conn.commit()
        json_print({"status": "ok" if cur.rowcount == 1 else "error", "message": f"#{args.rowid} 人物配图锁已释放"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_status(args: argparse.Namespace) -> None:
    conn = get_db()
    try:
        ensure_schema(conn)
        dist = {
            row["人物配图状态"] or "未配图": row["count"]
            for row in conn.execute("""
                SELECT COALESCE(NULLIF(人物配图状态, ''), '未配图') AS 人物配图状态,
                       COUNT(*) AS count
                FROM people
                WHERE 处理状态 = '已完成' AND 来源文档 IS NOT NULL AND 来源文档 <> ''
                GROUP BY COALESCE(NULLIF(人物配图状态, ''), '未配图')
            """)
        }
        running = [
            add_derived(row)
            for row in conn.execute("""
                SELECT rowid, * FROM people
                WHERE 人物配图状态 = '配图中'
                ORDER BY 人物配图开始时间
            """)
        ]
        json_print({"db": str(DB_PATH), "状态分布": dist, "进行中": running})
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="家办人物志配图协调器")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-schema")

    claim = sub.add_parser("claim")
    claim.add_argument("--worker-id", default="")
    claim.add_argument("--session-id", default="")
    claim.add_argument("--max-retries", type=int, default=3)

    show = sub.add_parser("show")
    show.add_argument("rowid")

    heartbeat = sub.add_parser("heartbeat")
    heartbeat.add_argument("rowid")
    heartbeat.add_argument("session_id", nargs="?", default="")

    complete = sub.add_parser("complete")
    complete.add_argument("rowid")
    complete.add_argument("--cover-url", default="")
    complete.add_argument("--image-count", type=int, required=True)
    complete.add_argument("--force", action="store_true")

    fail = sub.add_parser("fail")
    fail.add_argument("rowid")
    fail.add_argument("message")

    release = sub.add_parser("release")
    release.add_argument("rowid")

    sub.add_parser("status")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    globals()[f"cmd_{args.command.replace('-', '_')}"](args)


if __name__ == "__main__":
    main()
