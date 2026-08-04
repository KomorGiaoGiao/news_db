"""Backfill empty Feishu gallery covers for one already-published daily brief."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tools.brief_cover import download_resolved_cover
from tools.brief_publish import (
    GALLERY_COVER_FIELD,
    _env,
    _lark,
    canonical_source_url,
    ensure_monthly_news_table,
    _monthly_used_commons_titles,
    resolve_cover_field_id,
)
from tools.common.jsonl import write_jsonl


def _select_text(value: Any) -> str:
    """Decode Base select cells without turning ``['分类']`` into a fake name."""
    if isinstance(value, list):
        return str(value[0] or "") if value else ""
    return str(value or "")


def backfill_daily_covers(daily_date: str, *, workspace: str | Path = ".") -> list[dict[str, Any]]:
    """Fill only blank cover cells for exactly one publication date."""
    base_token = _env("FOI_BASE_TOKEN")
    event_table_id = _env("FOI_EVENT_TABLE_ID")
    news_table = ensure_monthly_news_table(base_token, daily_date, event_table_id=event_table_id)
    table_id = str(news_table["table_id"])
    cover_field_id = resolve_cover_field_id(base_token, table_id)
    root = Path(workspace).resolve()
    response = _lark([
        "base", "+record-list", "--as", "user", "--base-token", base_token, "--table-id", table_id,
        "--filter-json", '{"logic":"and","conditions":[["发布日期","==","ExactDate(' + daily_date + ')"]]}',
        "--limit", "200", "--format", "json",
    ])
    data = response.get("data") or {}
    rows = data.get("data") or data.get("records") or []
    records = _decode_rows(
        rows,
        data.get("field_id_list") or [],
        data.get("record_id_list") or [],
        cover_field_id=cover_field_id,
    )
    ledger: list[dict[str, Any]] = []
    used_commons_titles = _monthly_used_commons_titles(root, daily_date)
    anchors_by_url = {
        canonical_source_url(source_url): values
        for source_url, values in _detail_anchor_queries(
            root / "data" / "daily_brief" / daily_date / "detail_briefs.jsonl"
        ).items()
    }
    for record in records:
        if record["cover"]:
            ledger.append({"record_id": record["record_id"], "title": record["title"], "status": "already_has_cover"})
            continue
        try:
            asset, image = download_resolved_cover(
                record["url"],
                record["category"],
                root / "data" / "daily_brief" / daily_date / "covers" / record["record_id"],
                content_anchors=anchors_by_url.get(canonical_source_url(record["url"]), []),
                region_tags=record["regions"],
                excluded_titles=used_commons_titles,
            )
            _lark([
                "base", "+record-upload-attachment", "--as", "user",
                "--base-token", base_token, "--table-id", table_id,
                "--record-id", record["record_id"], "--field-id", cover_field_id,
                "--file", os.path.relpath(image, Path.cwd()),
            ])
            cover = asset.ledger()
            if cover.get("strategy") == "wikimedia_commons" and cover.get("title"):
                used_commons_titles.add(str(cover["title"]))
            ledger.append({
                "record_id": record["record_id"],
                "title": record["title"],
                "status": "uploaded",
                "strategy": cover.get("strategy"),
                "cover": cover,
                "news_table_id": table_id,
                "news_table_name": news_table["name"],
            })
        except Exception as exc:  # noqa: BLE001
            ledger.append({
                "record_id": record["record_id"],
                "title": record["title"],
                "status": "failed",
                "error": str(exc)[:500],
            })
    out = root / "data" / "daily_brief" / daily_date / "cover_backfill.jsonl"
    write_jsonl(out, ledger)
    return ledger


def _detail_anchor_queries(path: Path) -> dict[str, list[str]]:
    """Read content anchors from the local approved detail brief when available."""
    if not path.is_file():
        return {}
    from tools.common.jsonl import read_jsonl

    anchors: dict[str, list[str]] = {}
    for detail in read_jsonl(path):
        source = detail.get("source") if isinstance(detail, dict) else None
        url = str((source or {}).get("url") or "")
        if not url:
            continue
        anchors[url] = [
            str(item.get("query") or "")
            for item in detail.get("cover_anchors") or []
            if isinstance(item, dict) and str(item.get("query") or "").strip()
        ]
    return anchors


def _decode_rows(
    rows: list[Any],
    field_ids: list[str],
    record_ids: list[str],
    *,
    cover_field_id: str = GALLERY_COVER_FIELD,
) -> list[dict[str, Any]]:
    decoded: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if isinstance(row, list):
            fields = dict(zip(field_ids, row))
            # Prefer names when present; fall back to known July ids only as last resort.
            record = {
                "record_id": str(record_ids[index] if index < len(record_ids) else ""),
                "title": str(fields.get("标题") or fields.get("fldvJ6Nbod") or ""),
                "category": _select_text(fields.get("分类") or fields.get("fldDJJFNVc")),
                "url": str(fields.get("原文URL") or fields.get("fldr8sT8NY") or ""),
                "regions": fields.get("涉及地区") or fields.get("fldPHHBPsx") or [],
                "cover": fields.get(GALLERY_COVER_FIELD) or fields.get(cover_field_id),
            }
        else:
            fields = row.get("fields") or {}
            record = {
                "record_id": str(row.get("record_id") or row.get("_record_id") or ""),
                "title": str(fields.get("标题") or ""),
                "category": _select_text(fields.get("分类")),
                "url": str(fields.get("原文URL") or ""),
                "regions": fields.get("涉及地区") or [],
                "cover": fields.get(GALLERY_COVER_FIELD) or fields.get(cover_field_id),
            }
        if isinstance(record["regions"], str):
            record["regions"] = [record["regions"]]
        decoded.append(record)
    return decoded


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Backfill blank Feishu covers for one day")
    parser.add_argument("--date", required=True)
    parser.add_argument("--workspace", default=".")
    args = parser.parse_args()
    print(json.dumps(backfill_daily_covers(args.date, workspace=args.workspace), ensure_ascii=False, indent=2))
