"""Safe migration tooling for FOI's cross-month article and event index.

The default command is read-only.  It creates a durable dry-run showing the
exact article rows to index and the only historical event groups eligible for
automatic merging.  Write commands are deliberately separate so a reviewable
artifact exists before any Base mutation.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.brief_publish import _iter_base_rows, _list_base_tables
from tools.brief_structure import event_fingerprint, event_is_safe_to_auto_merge
from tools.global_event_index import canonical_article_key, merge_candidate_source_urls


MONTHLY_NEWS_TABLE = re.compile(r"^资讯-\d{2}-\d{2}$")
INDEX_TABLE_NAME = "资讯索引"
GLOBAL_SOURCE_FIELD = "全局来源资讯"


def _load_env(root: Path) -> None:
    for line in (root / ".env").read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if isinstance(item, dict) and item.get("id"):
            out.append(str(item["id"]))
        elif isinstance(item, str) and item:
            out.append(item)
    return list(dict.fromkeys(out))


def _select(value: Any) -> str:
    if isinstance(value, list):
        return str(value[0] or "") if value else ""
    return str(value or "")


def _multi_select(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item]


def _event_from_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Translate Base cells into the fingerprint fields from the structure contract."""
    event_date = str(fields.get("事件日期") or "")[:10]
    return {
        "event_name": str(fields.get("事件名称") or ""),
        "event_type": _select(fields.get("事件类型")),
        "event_date": event_date,
        "action_tags": _multi_select(fields.get("动作标签")),
        "round": _select(fields.get("轮次")),
        "amount_original": fields.get("原始金额") if isinstance(fields.get("原始金额"), (int, float)) else None,
        "currency": _select(fields.get("原始币种")),
        "amount_type": _select(fields.get("金额类型")),
    }


def build_dry_run(base_token: str, event_table_id: str) -> dict[str, Any]:
    """Read every monthly news/event row and return safe index/merge candidates."""
    tables = [
        row for row in _list_base_tables(base_token)
        if MONTHLY_NEWS_TABLE.match(str(row.get("name") or ""))
    ]
    tables.sort(key=lambda row: str(row.get("name") or ""))
    articles: dict[str, dict[str, Any]] = {}
    event_sources: dict[str, list[dict[str, str]]] = defaultdict(list)
    duplicate_urls: list[dict[str, Any]] = []
    for table in tables:
        table_id = str(table.get("id") or table.get("table_id") or "")
        table_name = str(table.get("name") or "")
        for fields, record_id in _iter_base_rows(base_token, table_id):
            source_url = canonical_article_key(str(fields.get("原文URL") or ""))
            if not source_url or not record_id:
                continue
            article = {
                "source_url": source_url,
                "title": str(fields.get("标题") or ""),
                "published_at": str(fields.get("发布日期") or ""),
                "source_name": str(fields.get("来源名称") or ""),
                "detail_doc": str(fields.get("详情文档") or ""),
                "monthly_table_name": table_name,
                "monthly_table_id": table_id,
                "monthly_record_id": record_id,
            }
            old = articles.get(source_url)
            if old and old["monthly_record_id"] != record_id:
                duplicate_urls.append({"source_url": source_url, "records": [old, article]})
            else:
                articles[source_url] = article
            for event_id in _ids(fields.get("可统计事件")):
                event_sources[event_id].append({
                    "source_url": source_url,
                    "monthly_table_name": table_name,
                    "monthly_table_id": table_id,
                    "monthly_record_id": record_id,
                })

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unmergeable: list[dict[str, Any]] = []
    event_rows: list[dict[str, Any]] = []
    total_events = 0
    for fields, record_id in _iter_base_rows(base_token, event_table_id):
        total_events += 1
        event = _event_from_fields(fields)
        core_ids, object_ids = _ids(fields.get("核心主体")), _ids(fields.get("对象主体"))
        missing = [name for name, value in (
            ("核心主体", core_ids), ("事件日期", event["event_date"]),
            ("事件类型", event["event_type"]), ("动作标签", event["action_tags"]),
        ) if not value]
        row = {
            "event_record_id": record_id,
            "event_name": event["event_name"],
            "core_entity_ids": core_ids,
            "object_entity_ids": object_ids,
            "sources": event_sources.get(record_id, []),
        }
        if missing:
            unmergeable.append({**row, "reason": "缺少 " + "、".join(missing)})
            event_rows.append(row)
            continue
        if not event_is_safe_to_auto_merge(event, object_entity_ids=object_ids):
            unmergeable.append({**row, "reason": "缺少对象主体及轮次/金额等交易区分事实，不自动合并"})
            event_rows.append(row)
            continue
        row["event_fingerprint"] = event_fingerprint(
            event, core_entity_ids=core_ids, object_entity_ids=object_ids,
        )
        groups[row["event_fingerprint"]].append(row)
        event_rows.append(row)

    candidates = []
    for fingerprint, rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        rows.sort(key=lambda row: row["event_record_id"])
        candidates.append({
            "event_fingerprint": fingerprint,
            "keep_event_record_id": rows[0]["event_record_id"],
            "merge_event_record_ids": [row["event_record_id"] for row in rows[1:]],
            "events": rows,
            "source_count": len({source["source_url"] for row in rows for source in row["sources"]}),
        })
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "monthly_tables": [{"name": str(row.get("name") or ""), "id": str(row.get("id") or row.get("table_id") or "")} for row in tables],
        "article_count": len(articles),
        "duplicate_source_url_count": len(duplicate_urls),
        "duplicate_source_urls": duplicate_urls,
        "event_count": total_events,
        "event_source_link_count": sum(len(values) for values in event_sources.values()),
        "unmergeable_event_count": len(unmergeable),
        "unmergeable_events": unmergeable,
        "merge_candidate_count": len(candidates),
        "merge_candidates": candidates,
        "event_rows": event_rows,
        "articles": sorted(articles.values(), key=lambda row: (row["published_at"], row["source_url"])),
    }


def _lark(args: list[str], *, cwd: Path) -> dict[str, Any]:
    completed = subprocess.run(["lark-cli", *args], cwd=cwd, text=True, capture_output=True, timeout=120, check=False)
    raw = completed.stdout if completed.returncode == 0 else completed.stderr
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"lark-cli returned invalid JSON: {raw[-500:]}") from exc
    if completed.returncode or not payload.get("ok"):
        raise RuntimeError(f"lark-cli failed: {payload.get('error') or raw[-500:]}")
    return payload


def _record_id(response: dict[str, Any]) -> str:
    data = response.get("data") or {}
    record = data.get("record") or {}
    for value in (record.get("record_id"), data.get("record_id")):
        if str(value or ""):
            return str(value)
    for values in (record.get("record_id_list"), data.get("record_id_list")):
        if isinstance(values, list) and values:
            return str(values[0])
    raise RuntimeError(f"Base did not return a record id: {response}")


def _record_ids(response: dict[str, Any]) -> list[str]:
    data = response.get("data") or {}
    record = data.get("record") or {}
    for values in (record.get("record_id_list"), data.get("record_id_list")):
        if isinstance(values, list):
            return [str(value) for value in values if str(value)]
    return [_record_id(response)]


def _batches(values: list[Any], size: int = 200):
    for start in range(0, len(values), size):
        yield values[start:start + size]


def _index_rows(base_token: str, table_id: str) -> dict[str, str]:
    indexed: dict[str, str] = {}
    for fields, record_id in _iter_base_rows(base_token, table_id):
        source_url = canonical_article_key(str(fields.get("原文URL") or ""))
        if source_url and record_id:
            indexed[source_url] = record_id
    return indexed


def _event_index_links(base_token: str, event_table_id: str) -> dict[str, list[str]]:
    links: dict[str, list[str]] = {}
    for fields, record_id in _iter_base_rows(base_token, event_table_id):
        if record_id:
            links[record_id] = _ids(fields.get(GLOBAL_SOURCE_FIELD))
    return links


def apply_backfill(root: Path, payload: dict[str, Any], *, index_table_id: str, event_table_id: str) -> dict[str, Any]:
    """Create missing global-index rows and attach every known event source.

    This never deletes or merges legacy events.  Every mutation is emitted to a
    durable receipt so the later merge stage can be reviewed/reversed.
    """
    base_token = os.environ["FOI_BASE_TOKEN"]
    indexed = _index_rows(base_token, index_table_id)
    article_to_index: dict[str, str] = {}
    created = reused = 0
    receipts: list[dict[str, Any]] = []
    pending_articles = [article for article in payload["articles"] if article["source_url"] not in indexed]
    for batch in _batches(pending_articles):
        records = [{
            "标题": article["title"], "发布日期": article["published_at"],
            "来源名称": article["source_name"], "原文URL": article["source_url"],
            "详情文档": article["detail_doc"], "原月表名": article["monthly_table_name"],
            "原月表记录ID": article["monthly_record_id"],
        } for article in batch]
        response = _lark([
            "base", "+record-batch-create", "--as", "user", "--base-token", base_token,
            "--table-id", index_table_id, "--json", json.dumps({"create_records": records}, ensure_ascii=False),
        ], cwd=root)
        record_ids = _record_ids(response)
        if len(record_ids) != len(batch):
            raise RuntimeError(f"index batch returned {len(record_ids)} IDs for {len(batch)} articles")
        for article, index_record_id in zip(batch, record_ids):
            indexed[article["source_url"]] = index_record_id
            created += 1
            receipts.append({"kind": "index_article", "outcome": "created", "source_url": article["source_url"], "index_record_id": index_record_id})
    for article in payload["articles"]:
        source_url = article["source_url"]
        index_record_id = indexed.get(source_url)
        if index_record_id:
            if article not in pending_articles:
                reused += 1
                receipts.append({"kind": "index_article", "outcome": "reused", "source_url": source_url, "index_record_id": index_record_id})
        else:
            raise RuntimeError(f"global index row missing after batch create: {source_url}")
        article_to_index[source_url] = index_record_id

    linked = missing_sources = 0
    event_updates: dict[str, dict[str, Any]] = {}
    for row in payload["event_rows"]:
        index_ids = []
        for source in row.get("sources") or []:
            index_record_id = article_to_index.get(source["source_url"])
            if index_record_id:
                index_ids.append(index_record_id)
            else:
                missing_sources += 1
        if not index_ids:
            continue
        index_ids = list(dict.fromkeys(index_ids))
        event_updates[row["event_record_id"]] = {GLOBAL_SOURCE_FIELD: [{"id": value} for value in index_ids]}
        receipts.append({"kind": "event_global_sources", "event_record_id": row["event_record_id"], "index_record_ids": index_ids})
    for batch in _batches(list(event_updates.items())):
        update_records = dict(batch)
        _lark([
            "base", "+record-batch-update", "--as", "user", "--base-token", base_token,
            "--table-id", event_table_id, "--json", json.dumps({"update_records": update_records}, ensure_ascii=False),
        ], cwd=root)
        linked += len(batch)
    return {
        "index_created": created, "index_reused": reused, "event_links_written": linked,
        "event_sources_missing_index": missing_sources, "receipts": receipts,
    }


def apply_candidate_links(root: Path, payload: dict[str, Any], *, index_table_id: str, event_table_id: str) -> dict[str, Any]:
    """Attach every reviewed duplicate group's sources to its retained event.

    Legacy duplicates are not deleted here.  The returned ``pending_delete``
    list is the explicit human-review gate before any destructive cleanup.
    """
    base_token = os.environ["FOI_BASE_TOKEN"]
    articles = _index_rows(base_token, index_table_id)
    existing_links = _event_index_links(base_token, event_table_id)
    updates: dict[str, dict[str, Any]] = {}
    receipts: list[dict[str, Any]] = []
    pending_delete: list[dict[str, Any]] = []
    for candidate in payload["merge_candidates"]:
        keep_id = candidate["keep_event_record_id"]
        source_urls = merge_candidate_source_urls(candidate)
        source_ids = [articles[url] for url in source_urls if url in articles]
        if len(source_ids) != len(source_urls):
            missing = sorted(set(source_urls) - set(articles))
            raise RuntimeError(f"merge candidate has source URLs missing from index: {missing}")
        merged_ids = list(dict.fromkeys([*(existing_links.get(keep_id) or []), *source_ids]))
        updates[keep_id] = {GLOBAL_SOURCE_FIELD: [{"id": value} for value in merged_ids]}
        receipts.append({
            "keep_event_record_id": keep_id, "merged_index_record_ids": merged_ids,
            "legacy_duplicate_event_record_ids": candidate["merge_event_record_ids"],
        })
        pending_delete.append({
            "keep_event_record_id": keep_id, "delete_after_human_review": candidate["merge_event_record_ids"],
            "event_fingerprint": candidate["event_fingerprint"], "source_urls": source_urls,
        })
    for batch in _batches(list(updates.items())):
        _lark([
            "base", "+record-batch-update", "--as", "user", "--base-token", base_token,
            "--table-id", event_table_id, "--json", json.dumps({"update_records": dict(batch)}, ensure_ascii=False),
        ], cwd=root)
    return {"merged_groups_linked": len(updates), "receipts": receipts, "pending_delete": pending_delete}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Read Base and write a local migration audit (default).")
    parser.add_argument("--apply-backfill", action="store_true", help="Create/reuse global index rows and backfill non-destructive event links.")
    parser.add_argument("--apply-candidate-links", action="store_true", help="Attach safe duplicate-group sources to their retained event; never deletes legacy events.")
    parser.add_argument("--index-table-id")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", action="store_true", help="Read and validate existing index/backfill state without writing.")
    args = parser.parse_args()
    if not args.dry_run and not args.apply_backfill and not args.apply_candidate_links and not args.verify:
        parser.error("choose --dry-run, --apply-backfill, --apply-candidate-links, or --verify")
    root = Path(__file__).resolve().parents[1]
    _load_env(root)
    payload = build_dry_run(os.environ["FOI_BASE_TOKEN"], os.environ["FOI_EVENT_TABLE_ID"])
    output = args.output or root / "data" / "event_index_migration" / "dry_run.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.apply_backfill:
        if not args.index_table_id:
            parser.error("--index-table-id is required with --apply-backfill")
        receipt = apply_backfill(root, payload, index_table_id=args.index_table_id, event_table_id=os.environ["FOI_EVENT_TABLE_ID"])
        receipt_path = output.with_name("backfill_receipts.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        payload["backfill"] = {key: value for key, value in receipt.items() if key != "receipts"}
    if args.apply_candidate_links:
        if not args.index_table_id:
            parser.error("--index-table-id is required with --apply-candidate-links")
        receipt = apply_candidate_links(root, payload, index_table_id=args.index_table_id, event_table_id=os.environ["FOI_EVENT_TABLE_ID"])
        receipt_path = output.with_name("candidate_link_receipts.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        pending_path = output.with_name("pending_event_deletions.json")
        pending_path.write_text(json.dumps(receipt["pending_delete"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        payload["candidate_links"] = {"merged_groups_linked": receipt["merged_groups_linked"], "pending_delete_count": len(receipt["pending_delete"])}
    if args.verify:
        if not args.index_table_id:
            parser.error("--index-table-id is required with --verify")
        indexed = _index_rows(os.environ["FOI_BASE_TOKEN"], args.index_table_id)
        event_links = _event_index_links(os.environ["FOI_BASE_TOKEN"], os.environ["FOI_EVENT_TABLE_ID"])
        expected_sources = {
            row["event_record_id"]: {source["source_url"] for source in row.get("sources") or []}
            for row in payload["event_rows"]
        }
        missing_index_urls = sorted({article["source_url"] for article in payload["articles"]} - set(indexed))
        missing_event_links = []
        for event_id, urls in expected_sources.items():
            expected_ids = {indexed[url] for url in urls if url in indexed}
            if not expected_ids.issubset(set(event_links.get(event_id) or [])):
                missing_event_links.append(event_id)
        payload["verification"] = {
            "global_index_rows": len(indexed), "missing_index_urls": missing_index_urls,
            "events_missing_global_source_links": missing_event_links,
        }
    # Persist only the final payload: verification and mutation summaries must
    # live in the same durable audit file as the dry-run snapshot.
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output), "article_count": payload["article_count"], "event_count": payload["event_count"],
        "merge_candidate_count": payload["merge_candidate_count"], "unmergeable_event_count": payload["unmergeable_event_count"],
        "backfill": payload.get("backfill"),
        "candidate_links": payload.get("candidate_links"),
        "verification": payload.get("verification"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
