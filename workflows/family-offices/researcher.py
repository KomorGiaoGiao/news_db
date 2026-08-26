#!/usr/bin/env python3
"""
家办研究协调器 — Family Office Research Coordinator

用于 OpenCode/Codex 并发池的任务认领、完成、失败、重试和释放管理。
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
import time
from typing import Any, Callable


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.realpath(
    os.environ.get(
        "FO_RESEARCHER_DB_PATH",
        os.path.join(SCRIPT_DIR, "family_offices.db"),
    )
)
REPORT_DIR = os.path.join(SCRIPT_DIR, "reports")
LOCK_TIMEOUT_MINUTES = 30
MAX_RETRIES = 5
RETRY_DELAY = 1

SCHEDULER_COLUMNS = {
    "封面图URL": "TEXT DEFAULT ''",
    "图片处理状态": "TEXT DEFAULT '未配图'",
    "最近处理日期": "TEXT DEFAULT ''",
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
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(family_offices)")}
    for name, definition in SCHEDULER_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE family_offices ADD COLUMN {quote_ident(name)} {definition}")

    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_family_offices_id ON family_offices(ID)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_family_offices_status ON family_offices(研究状态)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_family_offices_claimed_at ON family_offices(正在处理)")
    conn.execute("""
        UPDATE family_offices
        SET 研究状态 = 'pending'
        WHERE 研究状态 IS NULL OR 研究状态 = ''
    """)
    conn.execute("""
        UPDATE family_offices
        SET 图片处理状态 = '未配图'
        WHERE 图片处理状态 IS NULL OR 图片处理状态 = ''
    """)


def sanitize_filename(name: str) -> str:
    safe = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in name)
    while "__" in safe:
        safe = safe.replace("__", "_")
    return safe.strip("_")


def build_filename(row: dict[str, Any]) -> str:
    name = row.get("机构名称") or row.get("原始机构名称") or ""
    return f"{row['ID']}_{sanitize_filename(name)}_深度研究.md"


def row_to_task(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["_report_filename"] = build_filename(record)
    record["_report_path"] = os.path.join(REPORT_DIR, record["_report_filename"])
    return record


def claimable_predicate(max_retries: int | None = None) -> tuple[str, list[Any]]:
    params: list[Any] = []
    retry_clause = ""
    if max_retries is not None:
        retry_clause = "OR 研究状态 = 'failed'"
        params.append(max_retries)

    predicate = f"""
        (
            研究状态 = 'pending'
            {retry_clause}
            OR (
                研究状态 = 'in_progress'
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


def image_claimable_predicate(max_retries: int | None = None) -> tuple[str, list[Any]]:
    params: list[Any] = []
    retry_clause = ""
    if max_retries is not None:
        retry_clause = "OR 图片处理状态 = '配图失败'"
        params.append(max_retries)

    predicate = f"""
        (
            (
                研究状态 = 'completed'
                AND (图片处理状态 = '未配图' OR 图片处理状态 = '')
            )
            {retry_clause}
            OR (
                图片处理状态 = '配图中'
                AND 正在处理 < datetime('now', '-{LOCK_TIMEOUT_MINUTES} minutes', 'localtime')
            )
        )
        AND COALESCE(NULLIF(飞书云文档URL, ''), '') != ''
        AND NOT (
            图片处理状态 = '配图失败'
            AND 错误信息 LIKE '%Document page has been deleted%'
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
            SELECT ID
            FROM family_offices
            WHERE {predicate}
            ORDER BY ID
            LIMIT 1
        """, params)
        row = cur.fetchone()
        if not row:
            conn.commit()
            json_print({"status": "error", "message": "没有可认领的记录或全部已锁定"})
            return

        fo_id = row["ID"]
        cur = conn.execute(f"""
            UPDATE family_offices
            SET 研究状态 = 'in_progress',
                正在处理 = datetime('now', 'localtime'),
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = ?,
                session_id = ?,
                错误信息 = ''
            WHERE ID = ?
              AND {predicate}
        """, [worker_id, session_id, fo_id, *params])
        if cur.rowcount != 1:
            conn.rollback()
            json_print({"status": "error", "message": "并发冲突：该记录已被其他线程认领"})
            return

        cur = conn.execute("SELECT * FROM family_offices WHERE ID = ?", (fo_id,))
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
def cmd_image_claim(target_id: str | None = None, worker_id: str = "", session_id: str = "", max_retries: int | None = None) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)
        predicate, params = image_claimable_predicate(max_retries)

        where_clause = predicate
        query_params: list[Any] = list(params)
        if target_id:
            where_clause = f"ID = ? AND ({predicate})"
            query_params = [target_id, *params]

        cur = conn.execute(f"""
            SELECT ID
            FROM family_offices
            WHERE {where_clause}
            ORDER BY ID
            LIMIT 1
        """, query_params)
        row = cur.fetchone()
        if not row:
            conn.commit()
            json_print({"status": "error", "message": "没有可认领的配图记录或全部已锁定"})
            return

        fo_id = row["ID"]
        cur = conn.execute(f"""
            UPDATE family_offices
            SET 图片处理状态 = '配图中',
                正在处理 = datetime('now', 'localtime'),
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = ?,
                session_id = ?,
                错误信息 = ''
            WHERE ID = ?
              AND ({predicate})
        """, [worker_id, session_id, fo_id, *params])
        if cur.rowcount != 1:
            conn.rollback()
            json_print({"status": "error", "message": "并发冲突：该配图记录已被其他线程认领"})
            return

        cur = conn.execute("SELECT * FROM family_offices WHERE ID = ?", (fo_id,))
        claimed = cur.fetchone()
        conn.commit()

        if claimed:
            json_print(row_to_task(claimed))
        else:
            json_print({"status": "error", "message": "image-claim 后无法读取记录"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_complete(fo_id: str, source_doc: str = "") -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 研究状态, 飞书云文档URL FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return
        if row["研究状态"] != "in_progress":
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 当前状态为 '{row['研究状态']}'，无法标记完成"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 研究状态 = 'completed',
                正在处理 = NULL,
                最近处理日期 = datetime('now', 'localtime'),
                飞书云文档URL = COALESCE(NULLIF(?, ''), 飞书云文档URL),
                worker_id = '',
                session_id = '',
                错误信息 = ''
            WHERE ID = ? AND 研究状态 = 'in_progress'
        """, (source_doc, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 标记为完成"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_image_complete(fo_id: str, cover_url: str = "") -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute('SELECT "图片处理状态" FROM family_offices WHERE ID = ?', (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return
        if row["图片处理状态"] != "配图中":
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 当前图片状态为 '{row['图片处理状态']}'，无法标记配图完成"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET "图片处理状态" = '已配图',
                "正在处理" = NULL,
                "最近处理日期" = datetime('now', 'localtime'),
                "封面图URL" = COALESCE(NULLIF(?, ''), "封面图URL"),
                worker_id = '',
                session_id = '',
                "错误信息" = ''
            WHERE ID = ? AND "图片处理状态" = '配图中'
        """, (cover_url, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 标记为已配图"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 配图完成更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_release(fo_id: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 研究状态 FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return
        if row["研究状态"] != "in_progress":
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不在 in_progress 状态"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 研究状态 = 'pending',
                正在处理 = NULL,
                worker_id = '',
                session_id = '',
                错误信息 = ''
            WHERE ID = ? AND 研究状态 = 'in_progress'
        """, (fo_id,))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 锁定已释放"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 释放失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_image_release(fo_id: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute('SELECT "图片处理状态" FROM family_offices WHERE ID = ?', (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return
        if row["图片处理状态"] != "配图中":
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不在 配图中 状态"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 图片处理状态 = '未配图',
                正在处理 = NULL,
                worker_id = '',
                session_id = '',
                错误信息 = ''
            WHERE ID = ? AND 图片处理状态 = '配图中'
        """, (fo_id,))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 配图锁定已释放"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 配图释放失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_fail(fo_id: str, message: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 研究状态 FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 研究状态 = 'failed',
                正在处理 = NULL,
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = '',
                session_id = '',
                错误信息 = ?,
                重试次数 = COALESCE(重试次数, 0) + 1
            WHERE ID = ?
        """, (message, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 标记为失败"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 标记失败时更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_image_fail(fo_id: str, message: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT ID FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 图片处理状态 = '配图失败',
                正在处理 = NULL,
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = '',
                session_id = '',
                错误信息 = ?,
                重试次数 = COALESCE(重试次数, 0) + 1
            WHERE ID = ?
        """, (message, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 标记为配图失败"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 配图失败时更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_image_system_retry(fo_id: str, message: str) -> None:
    """Return an infrastructure failure to the image queue without spending retries."""
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)
        cur = conn.execute("SELECT ID FROM family_offices WHERE ID = ?", (fo_id,))
        if not cur.fetchone():
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 图片处理状态 = '配图失败',
                正在处理 = NULL,
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = '',
                session_id = '',
                错误信息 = ?
            WHERE ID = ?
        """, (message, fo_id))
        conn.commit()
        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 已记录系统性配图重试"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 系统性配图重试更新失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_retry(fo_id: str, message: str) -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("SELECT 研究状态 FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            json_print({"status": "error", "message": f"{fo_id} 不存在"})
            return

        cur = conn.execute("""
            UPDATE family_offices
            SET 研究状态 = 'pending',
                正在处理 = NULL,
                最近处理日期 = datetime('now', 'localtime'),
                worker_id = '',
                session_id = '',
                错误信息 = ?,
                重试次数 = COALESCE(重试次数, 0) + 1
            WHERE ID = ?
        """, (message, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} 已记录重试"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 记录重试失败"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_heartbeat(fo_id: str, session_id: str = "") -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("""
            UPDATE family_offices
            SET 正在处理 = datetime('now', 'localtime'),
                session_id = COALESCE(NULLIF(?, ''), session_id)
            WHERE ID = ? AND 研究状态 = 'in_progress'
        """, (session_id, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} heartbeat 已更新"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 不在 in_progress 状态，无法 heartbeat"})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@with_retry
def cmd_image_heartbeat(fo_id: str, session_id: str = "") -> None:
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_scheduler_schema(conn)

        cur = conn.execute("""
            UPDATE family_offices
            SET 正在处理 = datetime('now', 'localtime'),
                session_id = COALESCE(NULLIF(?, ''), session_id)
            WHERE ID = ? AND 图片处理状态 = '配图中'
        """, (session_id, fo_id))
        conn.commit()

        if cur.rowcount == 1:
            json_print({"status": "ok", "message": f"{fo_id} image-heartbeat 已更新"})
        else:
            json_print({"status": "error", "message": f"{fo_id} 不在 配图中 状态，无法 image-heartbeat"})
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
            SELECT 研究状态, COUNT(*) AS count
            FROM family_offices
            GROUP BY 研究状态
            ORDER BY CASE 研究状态
                WHEN 'pending' THEN 1
                WHEN 'in_progress' THEN 2
                WHEN 'completed' THEN 3
                WHEN 'failed' THEN 4
                ELSE 5 END
        """)
        dist = {row["研究状态"]: row["count"] for row in cur.fetchall()}

        total = conn.execute("SELECT COUNT(*) FROM family_offices").fetchone()[0]
        cur = conn.execute("""
            SELECT ID, 机构名称, 正在处理, worker_id, session_id
            FROM family_offices
            WHERE 研究状态 = 'in_progress'
            ORDER BY ID
        """)
        in_progress = []
        for row in cur.fetchall():
            record = dict(row)
            in_progress.append({
                "ID": record["ID"],
                "机构名称": record.get("机构名称", ""),
                "开始时间": record.get("正在处理", ""),
                "worker_id": record.get("worker_id", ""),
                "session_id": record.get("session_id", ""),
            })

        json_print({"总数": total, "状态分布": dist, "进行中": in_progress})
    finally:
        conn.close()


def cmd_show(fo_id: str) -> None:
    conn = get_db()
    try:
        ensure_scheduler_schema(conn)
        cur = conn.execute("SELECT * FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
        if row:
            json_print(row_to_task(row))
        else:
            json_print({"status": "error", "message": f"未找到 {fo_id}"})
    finally:
        conn.close()


def cmd_pending() -> None:
    conn = get_db()
    try:
        ensure_scheduler_schema(conn)
        cur = conn.execute(f"""
            SELECT ID, 机构名称, "国家/地区", "AUM/资产规模", 成立时间, 机构类型, 研究状态, 正在处理, 重试次数
            FROM family_offices
            WHERE 研究状态 = 'pending'
               OR 研究状态 = 'failed'
               OR (
                    研究状态 = 'in_progress'
                    AND 正在处理 < datetime('now', '-{LOCK_TIMEOUT_MINUTES} minutes', 'localtime')
               )
            ORDER BY ID
        """)
        rows = cur.fetchall()
        writer = csv.DictWriter(sys.stdout, fieldnames=[d[0] for d in cur.description], extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))
    finally:
        conn.close()


USAGE = f"""\
家办研究协调器 — Family Office Research Coordinator

用法:

  init-schema                初始化调度字段和索引
  claim                      认领一条待处理的家办（输出 JSON）
  claim --worker-id WID --session-id SID --max-retries 3
  image-claim                认领一条待配图的已完成文章（输出 JSON）
  image-claim --worker-id WID --session-id SID --max-retries 3
  complete ID [DOC_URL]      标记为已完成
  image-complete ID [COVER_URL]  标记为已配图
  fail ID MESSAGE            标记为失败
  image-fail ID MESSAGE      标记为配图失败
  image-system-retry ID MESSAGE  记录系统性失败，不消耗配图重试次数
  retry ID MESSAGE           记录失败并放回 pending
  release ID                 强制释放卡住的锁定
  image-release ID           强制释放卡住的配图锁定
  heartbeat ID [SESSION_ID]  刷新锁定时间
  image-heartbeat ID [SESSION_ID]  刷新配图锁定时间
  status                     查看全局进度（JSON）
  show ID                    查看某记录的完整信息（JSON）
  pending                    导出待处理列表（CSV 到 stdout）

状态流转:
  pending -> in_progress -> completed
  in_progress -> pending     (release / retry)
  in_progress -> failed      (fail)
  failed -> in_progress      (claim with max-retries)

锁:
  claim 后记录变为 in_progress，{LOCK_TIMEOUT_MINUTES} 分钟内无 heartbeat/complete 自动视为超时可回收

数据库:
  {DB_PATH}
"""


def parse_claim_args(argv: list[str]) -> tuple[str, str, int | None]:
    worker_id = ""
    session_id = ""
    max_retries = None
    i = 0
    while i < len(argv):
        token = argv[i]
        if token == "--worker-id" and i + 1 < len(argv):
            worker_id = argv[i + 1]
            i += 2
        elif token == "--session-id" and i + 1 < len(argv):
            session_id = argv[i + 1]
            i += 2
        elif token == "--max-retries" and i + 1 < len(argv):
            max_retries = int(argv[i + 1])
            i += 2
        else:
            raise ValueError(f"未知参数: {token}")
    return worker_id, session_id, max_retries


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("--help", "-h", "help"):
        print(USAGE)
        return

    cmd = sys.argv[1]

    if cmd == "init-schema":
        cmd_init_schema()
        return

    if cmd == "claim":
        try:
            worker_id, session_id, max_retries = parse_claim_args(sys.argv[2:])
        except ValueError as exc:
            json_print({"status": "error", "message": str(exc)})
            return
        cmd_claim(worker_id=worker_id, session_id=session_id, max_retries=max_retries)
        return

    if cmd == "image-claim":
        try:
            target_id = None
            claim_args = sys.argv[2:]
            if claim_args and not claim_args[0].startswith("--"):
                target_id = claim_args[0]
                claim_args = claim_args[1:]
            worker_id, session_id, max_retries = parse_claim_args(claim_args)
        except ValueError as exc:
            json_print({"status": "error", "message": str(exc)})
            return
        cmd_image_claim(target_id=target_id, worker_id=worker_id, session_id=session_id, max_retries=max_retries)
        return

    if cmd == "status":
        cmd_status()
        return

    if cmd == "pending":
        cmd_pending()
        return

    if cmd == "show":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py show <ID>"})
            return
        cmd_show(sys.argv[2])
        return

    if cmd == "complete":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py complete <ID> [DOC_URL]"})
            return
        cmd_complete(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        return

    if cmd == "image-complete":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py image-complete <ID> [COVER_URL]"})
            return
        cmd_image_complete(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        return

    if cmd == "release":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py release <ID>"})
            return
        cmd_release(sys.argv[2])
        return

    if cmd == "image-release":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py image-release <ID>"})
            return
        cmd_image_release(sys.argv[2])
        return

    if cmd == "fail":
        if len(sys.argv) < 4:
            json_print({"status": "error", "message": "用法: python3 researcher.py fail <ID> <MESSAGE>"})
            return
        cmd_fail(sys.argv[2], " ".join(sys.argv[3:]))
        return

    if cmd == "image-fail":
        if len(sys.argv) < 4:
            json_print({"status": "error", "message": "用法: python3 researcher.py image-fail <ID> <MESSAGE>"})
            return
        cmd_image_fail(sys.argv[2], " ".join(sys.argv[3:]))
        return

    if cmd == "image-system-retry":
        if len(sys.argv) < 4:
            json_print({"status": "error", "message": "用法: python3 researcher.py image-system-retry <ID> <MESSAGE>"})
            return
        cmd_image_system_retry(sys.argv[2], " ".join(sys.argv[3:]))
        return

    if cmd == "retry":
        if len(sys.argv) < 4:
            json_print({"status": "error", "message": "用法: python3 researcher.py retry <ID> <MESSAGE>"})
            return
        cmd_retry(sys.argv[2], " ".join(sys.argv[3:]))
        return

    if cmd == "heartbeat":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py heartbeat <ID> [SESSION_ID]"})
            return
        cmd_heartbeat(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        return

    if cmd == "image-heartbeat":
        if len(sys.argv) < 3:
            json_print({"status": "error", "message": "用法: python3 researcher.py image-heartbeat <ID> [SESSION_ID]"})
            return
        cmd_image_heartbeat(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        return

    print(f"未知命令: {cmd}\n")
    print(USAGE)


if __name__ == "__main__":
    main()
