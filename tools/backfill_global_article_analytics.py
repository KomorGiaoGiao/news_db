"""Backfill the global article index from the authoritative monthly news rows.

The monthly tables stay the publishing source of record.  This utility only
hydrates the already-existing ``资讯索引`` records with stable analytical
dimensions so one Base dashboard can cover every month without duplicating the
news corpus.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from tools.brief_publish import (
    GLOBAL_ARTICLE_ANALYTICS_FIELDS,
    _env,
    _iter_base_rows,
    _lark,
    _list_base_tables,
    _canonical_dashboard_regions,
    canonical_source_url,
    resolve_global_article_index_table,
)
from tools.common.jsonl import write_jsonl


MONTH_TABLE_PREFIX = "资讯-"


def _as_text(value: Any) -> str:
    return str(value[0] or "") if isinstance(value, list) and value else str(value or "")


def _as_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [str(value)] if value else []
    return [str(item) for item in value if isinstance(item, str) and item]


def _analytics_from_monthly(fields: dict[str, Any]) -> dict[str, Any]:
    return {
        "分类": _as_text(fields.get("分类")),
        "主题标签": _as_list(fields.get("主题标签")),
        "涉及地区": _canonical_dashboard_regions(_as_list(fields.get("涉及地区"))),
        "内容形态": _as_text(fields.get("内容形态")),
        "严格日期已核": bool(fields.get("严格日期已核")),
        "是否敏感": bool(fields.get("是否敏感")),
    }


def backfill_global_article_analytics(*, workspace: str | Path = ".", apply: bool = False) -> list[dict[str, Any]]:
    root = Path(workspace).resolve()
    base_token = _env("FOI_BASE_TOKEN")
    index_table_id = resolve_global_article_index_table(base_token)
    index_by_url = {
        canonical_source_url(str(fields.get("原文URL") or "")): record_id
        for fields, record_id in _iter_base_rows(base_token, index_table_id)
        if record_id and canonical_source_url(str(fields.get("原文URL") or ""))
    }
    receipts: list[dict[str, Any]] = []
    updates: dict[str, dict[str, Any]] = {}
    for table in _list_base_tables(base_token):
        name = str(table.get("name") or "")
        table_id = str(table.get("id") or table.get("table_id") or "")
        if not name.startswith(MONTH_TABLE_PREFIX) or not table_id:
            continue
        for fields, monthly_record_id in _iter_base_rows(base_token, table_id):
            source_url = canonical_source_url(str(fields.get("原文URL") or ""))
            index_record_id = index_by_url.get(source_url)
            if not source_url or not index_record_id:
                receipts.append({
                    "status": "missing_index_record", "month_table": name,
                    "monthly_record_id": monthly_record_id, "source_url": source_url,
                })
                continue
            analytics = _analytics_from_monthly(fields)
            payload = {name: value for name, value in analytics.items() if name in GLOBAL_ARTICLE_ANALYTICS_FIELDS}
            receipt = {
                "status": "planned", "month_table": name, "monthly_record_id": monthly_record_id,
                "index_record_id": index_record_id, "source_url": source_url, "analytics": payload,
            }
            if apply:
                updates[index_record_id] = payload
            receipts.append(receipt)
    if apply:
        ordered = list(updates.items())
        for start in range(0, len(ordered), 200):
            batch = dict(ordered[start:start + 200])
            _lark([
                "base", "+record-batch-update", "--as", "user", "--base-token", base_token,
                "--table-id", index_table_id,
                "--json", json.dumps({"update_records": batch}, ensure_ascii=False), "--format", "json",
            ])
        for receipt in receipts:
            if receipt["status"] == "planned":
                receipt["status"] = "updated"
    write_jsonl(root / "data" / "global_article_analytics_backfill.jsonl", receipts)
    return receipts


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill analytical dimensions into 资讯索引")
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(backfill_global_article_analytics(workspace=args.workspace, apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
