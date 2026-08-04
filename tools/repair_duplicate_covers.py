"""Replace repeated Commons gallery covers with content-anchored alternatives.

Only duplicates with a local Wikimedia receipt are eligible.  The operator must
first upload a proven replacement, then remove the old attachment token, so a
failed replacement never turns a published gallery card blank.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.brief_cover import download_resolved_cover
from tools.brief_cover_backfill import _decode_rows, _detail_anchor_queries
from tools.brief_publish import (
    _env, _lark, _monthly_used_commons_titles, canonical_source_url, ensure_monthly_news_table,
    resolve_cover_field_id,
)
from tools.common.jsonl import read_jsonl, write_jsonl


def duplicate_repair_plan(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Keep the earliest use of each Commons file; replace its later uses."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        asset = row.get("asset") or {}
        title = str(asset.get("title") or "").strip() if isinstance(asset, dict) else ""
        if isinstance(asset, dict) and asset.get("strategy") == "wikimedia_commons" and title:
            groups[title].append(row)
    plan: list[dict[str, str]] = []
    for title, members in groups.items():
        ordered = sorted(members, key=lambda item: (str(item["date"]), str(item["record_id"])))
        keeper = ordered[0]
        for target in ordered[1:]:
            plan.append({
                "date": str(target["date"]), "record_id": str(target["record_id"]),
                "duplicate_title": title, "keeper_record_id": str(keeper["record_id"]),
            })
    return sorted(plan, key=lambda item: (item["date"], item["record_id"]))


def _received_commons_assets(root: Path, dates: list[str]) -> dict[tuple[str, str], dict[str, Any]]:
    assets: dict[tuple[str, str], dict[str, Any]] = {}
    for daily_date in dates:
        for path in sorted((root / "data" / "daily_brief" / daily_date).glob("cover_backfill*.json*")):
            try:
                rows = read_jsonl(path) if path.suffix == ".jsonl" else json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            for row in rows:
                asset = row.get("cover") if isinstance(row, dict) else None
                record_id = str(row.get("record_id") or "") if isinstance(row, dict) else ""
                if isinstance(asset, dict) and asset.get("strategy") == "wikimedia_commons" and record_id:
                    assets[(daily_date, record_id)] = asset
    return assets


def _daily_records(root: Path, daily_date: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    base = _env("FOI_BASE_TOKEN")
    table = ensure_monthly_news_table(base, daily_date, event_table_id=_env("FOI_EVENT_TABLE_ID"))
    table_id = str(table["table_id"])
    cover_field_id = resolve_cover_field_id(base, table_id)
    result = _lark([
        "base", "+record-list", "--as", "user", "--base-token", base, "--table-id", table_id,
        "--filter-json", '{"logic":"and","conditions":[["发布日期","==","ExactDate(' + daily_date + ')"]]}',
        "--limit", "200", "--format", "json",
    ])
    data = result.get("data") or {}
    return {"base_token": base, "table_id": table_id, "cover_field_id": cover_field_id}, _decode_rows(
        data.get("data") or data.get("records") or [], data.get("field_id_list") or [],
        data.get("record_id_list") or [], cover_field_id=cover_field_id,
    )


def _historical_anchor_candidates(root: Path, daily_date: str, source_url: str) -> list[str]:
    """Bounded text-only candidates for the existing writing worker to verify."""
    for article in read_jsonl(root / "data" / "daily_brief" / daily_date / "reviewed_articles.jsonl"):
        if str(article.get("source_url") or "") != source_url:
            continue
        title = str(article.get("title_original") or "").strip()
        regions = [str(value).strip() for value in article.get("region_tags") or [] if str(value).strip()]
        return [value for value in [title, *regions] if 2 <= len(value) <= 120]
    return []


def repair_duplicate_covers(dates: list[str], *, workspace: str | Path = ".", apply: bool = False) -> list[dict[str, Any]]:
    root = Path(workspace).resolve()
    assets = _received_commons_assets(root, dates)
    remote: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    rows: list[dict[str, Any]] = []
    for daily_date in dates:
        connection, records = _daily_records(root, daily_date)
        for record in records:
            key = (daily_date, record["record_id"])
            asset = assets.get(key)
            if asset and record.get("cover"):
                rows.append({"date": daily_date, "record_id": record["record_id"], "asset": asset})
                remote[key] = (connection, record)
    plan = duplicate_repair_plan(rows)
    used_titles = _monthly_used_commons_titles(root, dates[0]) if dates else set()
    receipts: list[dict[str, Any]] = []
    for item in plan:
        key = (item["date"], item["record_id"])
        connection, record = remote[key]
        raw_anchors = _detail_anchor_queries(
            root / "data" / "daily_brief" / item["date"] / "detail_briefs.jsonl"
        )
        # Feishu's URL field can be returned as ``[label](url)`` while local
        # detail artifacts retain the bare canonical URL.  Use the same key
        # normalization as publication; otherwise safe historical anchors are
        # silently lost and no duplicate can be repaired.
        anchors = {
            canonical_source_url(source_url): values
            for source_url, values in raw_anchors.items()
        }
        source_url = canonical_source_url(record["url"])
        outcome: dict[str, Any] = {**item, "mode": "apply" if apply else "plan"}
        if not apply:
            outcome["content_anchors"] = anchors.get(source_url, [])
            receipts.append(outcome)
            continue
        try:
            asset, image = download_resolved_cover(
                source_url, record["category"],
                root / "data" / "daily_brief" / item["date"] / "covers" / f"replacement_{record['record_id']}",
                content_anchors=anchors.get(source_url, []), region_tags=record["regions"],
                excluded_titles=used_titles, require_content_anchor=True,
            )
            _lark([
                "base", "+record-upload-attachment", "--as", "user", "--base-token", connection["base_token"],
                "--table-id", connection["table_id"], "--record-id", record["record_id"],
                "--field-id", connection["cover_field_id"], "--file", os.path.relpath(image, Path.cwd()),
            ])
            # Do not assume the CLI's upload operation appends.  Some Base
            # fields replace their attachment list on upload; removing a token
            # which is no longer present can then empty the field.  Re-read
            # the record and remove only old tokens which still coexist with a
            # confirmed uploaded attachment.
            _, refreshed_records = _daily_records(root, item["date"])
            refreshed = next(
                (candidate for candidate in refreshed_records if candidate["record_id"] == record["record_id"]),
                None,
            )
            if not refreshed or not refreshed.get("cover"):
                raise RuntimeError("cover upload was not visible in Feishu; old attachment was retained")
            old_tokens = [str(file.get("file_token") or "") for file in record.get("cover") or [] if isinstance(file, dict)]
            current_tokens = {
                str(file.get("file_token") or "")
                for file in refreshed.get("cover") or [] if isinstance(file, dict)
            }
            removable_tokens = [token for token in old_tokens if token and token in current_tokens]
            if removable_tokens:
                _lark([
                    "base", "+record-remove-attachment", "--as", "user", "--base-token", connection["base_token"],
                    "--table-id", connection["table_id"], "--record-id", record["record_id"],
                    "--field-id", connection["cover_field_id"],
                    *sum((["--file-token", token] for token in removable_tokens), []), "--yes",
                ])
            used_titles.add(str(asset.title))
            receipts.append({
                **outcome, "outcome": "replaced", "old_file_tokens": old_tokens,
                "removed_file_tokens": removable_tokens, "new_cover": asset.ledger(),
            })
        except Exception as exc:  # noqa: BLE001 - item-level receipt is required
            receipts.append({**outcome, "outcome": "not_replaced", "error": str(exc)[:500]})
    for daily_date in dates:
        write_jsonl(root / "data" / "daily_brief" / daily_date / "duplicate_cover_repair.jsonl", [row for row in receipts if row["date"] == daily_date])
    return receipts


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan or repair duplicate Commons daily-brief covers")
    parser.add_argument("--date", action="append", required=True)
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--apply", action="store_true", help="Upload a new image before removing the known duplicate")
    args = parser.parse_args()
    print(json.dumps(repair_duplicate_covers(args.date, workspace=args.workspace, apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
