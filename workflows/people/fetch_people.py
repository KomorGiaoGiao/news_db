"""
从飞书 Base 同步 single family office 人物到本地 SQLite。

同步策略：
- 只保留 Office Type = Single Family Office 的记录
- 按 _record_id UPSERT，避免重复写入
- 保留处理状态、来源文档、重试次数等调度字段
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path


BASE_TOKEN = os.environ.get("PERSON_PEOPLE_BASE_TOKEN", "")
TABLE_ID = os.environ.get("PERSON_PEOPLE_TABLE_ID", "")
DB_PATH = (Path(__file__).parent / "people.db").resolve()
LIMIT = 200
OFFICE_TYPE_FIELD = "Office Type"
TARGET_OFFICE_TYPE = "Single Family Office"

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


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def normalize_value(val):
    if isinstance(val, list):
        return ", ".join(str(v) for v in val if v)
    if val is None:
        return ""
    return str(val)


def is_single_family_office(row):
    office_type = row.get(OFFICE_TYPE_FIELD, "")
    values = [v.strip().lower() for v in office_type.split(",") if v.strip()]
    return TARGET_OFFICE_TYPE.lower() in values


def run_lark(args):
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout)


def fetch_fields():
    data = run_lark([
        "lark-cli", "base", "+field-list",
        "--base-token", BASE_TOKEN,
        "--table-id", TABLE_ID,
        "--format", "json",
        "--as", "user",
    ])
    fields = data["data"]["fields"]
    return [field["id"] for field in fields], [field["name"] for field in fields]


def fetch_records(field_ids, field_names):
    all_records = []
    offset = 0
    page = 0

    while True:
        page += 1
        cmd = [
            "lark-cli", "base", "+record-list",
            "--base-token", BASE_TOKEN,
            "--table-id", TABLE_ID,
            "--format", "json",
            "--as", "user",
            f"--limit={LIMIT}",
            f"--offset={offset}",
        ]
        for field_id in field_ids:
            cmd.append(f"--field-id={field_id}")

        data = run_lark(cmd)
        records = data.get("data", {}).get("data", [])
        record_ids = data.get("data", {}).get("record_id_list", [])

        for i, rec in enumerate(records):
            row = {"_record_id": record_ids[i] if i < len(record_ids) else ""}
            for j, val in enumerate(rec):
                if j < len(field_names):
                    row[field_names[j]] = normalize_value(val)
            all_records.append(row)

        count = len(records)
        print(f"  第 {page} 页 offset={offset}: {count} 条 (累计 {len(all_records)})")
        if count < LIMIT:
            break

        offset += LIMIT
        time.sleep(0.3)

    return all_records


def ensure_schema(conn, field_names):
    existing = {row[1] for row in conn.execute("PRAGMA table_info(people)")}
    if not existing:
        cols = ["_record_id", *field_names]
        col_defs = ", ".join(f"{quote_ident(name)} TEXT" for name in cols)
        conn.execute(f"CREATE TABLE people ({col_defs})")
        existing = set(cols)

    for name in ["_record_id", *field_names]:
        if name not in existing:
            conn.execute(f"ALTER TABLE people ADD COLUMN {quote_ident(name)} TEXT")
            existing.add(name)

    for name, definition in SCHEDULER_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE people ADD COLUMN {quote_ident(name)} {definition}")
            existing.add(name)

    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_people_record_id ON people(_record_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_people_status ON people(处理状态)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_people_claimed_at ON people(正在处理)")
    conn.execute("""
        UPDATE people
        SET 处理状态 = '未处理'
        WHERE 处理状态 IS NULL OR 处理状态 = ''
    """)


def upsert_records(conn, field_names, records):
    cols = ["_record_id", *field_names]
    placeholders = ", ".join("?" for _ in cols)
    insert_cols = ", ".join(quote_ident(col) for col in cols)
    update_cols = [col for col in field_names if col != "_record_id"]
    update_clause = ", ".join(
        f"{quote_ident(col)} = excluded.{quote_ident(col)}"
        for col in update_cols
    )
    sql = f"""
        INSERT INTO people ({insert_cols})
        VALUES ({placeholders})
        ON CONFLICT(_record_id) DO UPDATE SET
          {update_clause}
    """

    for record in records:
        values = [record.get(col, "") for col in cols]
        conn.execute(sql, values)


def main():
    if not BASE_TOKEN or not TABLE_ID:
        raise RuntimeError("Set PERSON_PEOPLE_BASE_TOKEN and PERSON_PEOPLE_TABLE_ID before running.")
    field_ids, field_names = fetch_fields()
    print(f"字段数: {len(field_names)}")

    all_records = fetch_records(field_ids, field_names)
    filtered_records = [row for row in all_records if is_single_family_office(row)]
    print(f"\n共拉取 {len(all_records)} 条记录")
    print(f"筛选 {OFFICE_TYPE_FIELD}={TARGET_OFFICE_TYPE}: {len(filtered_records)} 条")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn, field_names)
        upsert_records(conn, field_names, filtered_records)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"已同步: {DB_PATH} ({len(filtered_records)} 条 single family office 记录)")


if __name__ == "__main__":
    main()
