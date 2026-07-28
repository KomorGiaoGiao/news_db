"""Safely rebuild legacy monthly news tables from the current schema and artifacts.

This is a one-off schema migration for the 2026-05 / 2026-06 legacy tables.
It snapshots live table responses before deletion, recreates the tables in the
canonical field order, restores any non-empty legacy scalar rows, then uses the
authoritative daily-brief artifacts to republish structured June records.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from tools.brief_publish import _create_monthly_news_table, _field_create_payload, _list_fields, _list_base_tables, publish


ROOT = Path(__file__).resolve().parents[1]
BACKUP_ROOT = ROOT / "data" / "monthly_table_backups"
MONTHS = {
    "2026-05": "资讯-26-05",
    "2026-06": "资讯-26-06",
}
CANONICAL_FIELDS = [
    "标题", "分类", "主题标签", "涉及地区", "要点", "详情文档", "来源名称", "原文URL",
    "发布日期", "封面", "内容形态", "严格日期已核", "是否敏感", "可统计事件", "最后更新",
]


def _load_env() -> None:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _run(args: list[str]) -> dict[str, Any]:
    completed = subprocess.run(args, cwd=ROOT, text=True, capture_output=True)
    raw = completed.stdout.strip() or completed.stderr.strip()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"non-JSON lark-cli result: {raw[:800]}") from exc
    if completed.returncode != 0 or not payload.get("ok"):
        raise RuntimeError(f"lark-cli failed: {json.dumps(payload, ensure_ascii=False)[:1200]}")
    return payload


def _list_records(base_token: str, table_id: str) -> list[dict[str, Any]]:
    pages: list[dict[str, Any]] = []
    offset = 0
    while True:
        response = _run([
            "lark-cli", "base", "+record-list", "--as", "user", "--base-token", base_token,
            "--table-id", table_id, "--limit", "200", "--offset", str(offset), "--format", "json",
        ])
        pages.append(response)
        data = response.get("data") or {}
        if not data.get("has_more"):
            break
        rows = data.get("data") or data.get("records") or []
        if not rows:
            break
        offset += len(rows)
    return pages


def _backup(base_token: str, table_id: str, name: str, destination: Path) -> dict[str, Any]:
    payload = {
        "table_id": table_id,
        "table_name": name,
        "fields": _run([
            "lark-cli", "base", "+field-list", "--as", "user", "--base-token", base_token,
            "--table-id", table_id, "--format", "json",
        ]),
        "views": _run([
            "lark-cli", "base", "+view-list", "--as", "user", "--base-token", base_token,
            "--table-id", table_id, "--format", "json",
        ]),
        "record_pages": _list_records(base_token, table_id),
    }
    (destination / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def _scalar_legacy_rows(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep only nonempty writable values; links/attachments cannot survive table deletion."""
    field_defs = (snapshot["fields"].get("data") or {}).get("fields") or []
    field_by_id = {str(item.get("field_id") or item.get("id")): str(item.get("name") or "") for item in field_defs}
    writable = set(CANONICAL_FIELDS) - {"封面", "可统计事件", "最后更新"}
    rows: list[dict[str, Any]] = []
    for page in snapshot["record_pages"]:
        data = page.get("data") or {}
        fields = data.get("fields") or []
        ids = data.get("field_id_list") or []
        names = [field_by_id.get(str(field_id), str(label)) for field_id, label in zip(ids, fields)]
        for values in data.get("data") or []:
            row = {name: value for name, value in zip(names, values) if name in writable and value not in (None, "", [], {})}
            if row:
                rows.append(row)
    return rows


def _restore_scalars(base_token: str, table_id: str, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    fields = [name for name in CANONICAL_FIELDS if name not in {"封面", "可统计事件", "最后更新"}]
    count = 0
    for start in range(0, len(rows), 200):
        chunk = rows[start:start + 200]
        payload = {"fields": fields, "rows": [[row.get(name) for name in fields] for row in chunk]}
        _run([
            "lark-cli", "base", "+record-batch-create", "--as", "user", "--base-token", base_token,
            "--table-id", table_id, "--json", json.dumps(payload, ensure_ascii=False), "--format", "json",
        ])
        count += len(chunk)
    return count


def _table_id(base_token: str, name: str) -> str:
    matches = [row for row in _list_base_tables(base_token) if str(row.get("name") or "") == name]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one table named {name!r}, got {len(matches)}")
    return str(matches[0].get("id") or matches[0].get("table_id") or "")


def _create(base_token: str, name: str, template_id: str, event_table_id: str) -> str:
    # The helper preserves field types/options and the canonical order in brief_publish.
    return _create_monthly_news_table(
        base_token, name=name, template_table_id=template_id, event_table_id=event_table_id,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="perform destructive delete/rebuild after snapshots")
    args = parser.parse_args()
    _load_env()
    base_token = os.environ["FOI_BASE_TOKEN"]
    event_table_id = os.environ["FOI_EVENT_TABLE_ID"]
    template_id = os.environ["FOI_NEWS_TABLE_ID"]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = BACKUP_ROOT / f"rebuild_{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=False)

    snapshots: dict[str, dict[str, Any]] = {}
    for key, name in MONTHS.items():
        table_id = _table_id(base_token, name)
        snapshots[key] = _backup(base_token, table_id, name, backup_dir)

    report: dict[str, Any] = {
        "backup_dir": str(backup_dir),
        "tables": {key: {"name": name, "legacy_rows": len(_scalar_legacy_rows(snapshots[key]))} for key, name in MONTHS.items()},
        "canonical_fields": CANONICAL_FIELDS,
    }
    if not args.apply:
        print(json.dumps({"dry_run": True, **report}, ensure_ascii=False, indent=2))
        return 0

    for name in MONTHS.values():
        _run([
            "lark-cli", "base", "+table-delete", "--as", "user", "--base-token", base_token,
            "--table-id", _table_id(base_token, name), "--yes", "--format", "json",
        ])

    new_ids = {key: _create(base_token, name, template_id, event_table_id) for key, name in MONTHS.items()}
    # Restore pre-existing scalar legacy rows first. Structured republish below upserts its authoritative June rows.
    restored = {key: _restore_scalars(base_token, new_ids[key], _scalar_legacy_rows(snapshots[key])) for key in MONTHS}
    june_results = [publish(ROOT / "data" / "daily_brief" / date) for date in ("2026-06-15", "2026-06-16")]

    verified = {
        key: [str(item.get("name") or "") for item in _list_fields(base_token, table_id)]
        for key, table_id in new_ids.items()
    }
    print(json.dumps({**report, "new_table_ids": new_ids, "legacy_scalar_rows_restored": restored,
                      "june_republish": june_results, "verified_field_order": verified}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
