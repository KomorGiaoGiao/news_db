"""Publish rebuilt daily-brief artifacts directly to the public Feishu Base."""
from __future__ import annotations

import json
import hashlib
import os
import re
import subprocess
import time
import uuid
from html import escape
from pathlib import Path
from typing import Any

from tools.brief_cover import CoverDownloadError, download_resolved_cover
from tools.brief_dedupe import load_cover_actions, load_keep_ids
from tools.brief_structure import event_fingerprint, event_is_safe_to_auto_merge, normalize_entity_name, structure_event_key
from tools.common.jsonl import append_jsonl, read_jsonl, write_jsonl
from tools.global_event_index import canonical_article_key, event_index_key, merge_link_ids
from tools.sync_feishu_detail_docs import _load_detail_briefs, render_single_brief_xml


GALLERY_FIELDS = ["标题", "分类", "主题标签", "涉及地区", "要点", "详情文档", "来源名称", "原文URL", "发布日期"]
GALLERY_COVER_FIELD = "封面"
GLOBAL_ARTICLE_INDEX_TABLE_NAME = "资讯索引"
GLOBAL_EVENT_SOURCE_FIELD = "全局来源资讯"
GLOBAL_ARTICLE_ANALYTICS_FIELDS = frozenset({
    "分类", "主题标签", "涉及地区", "内容形态", "严格日期已核", "是否敏感",
})
NEWS_TABLE_NAME_RE = re.compile(r"^资讯-(\d{2})-(\d{2})$")
REQUIRED_NEWS_FIELDS = {
    "标题", "分类", "主题标签", "涉及地区", "要点", "详情文档", "来源名称", "原文URL",
    "发布日期", "封面", "内容形态", "严格日期已核", "是否敏感", "可统计事件",
}


def canonical_source_url(url: str) -> str:
    """Return the one shared URL identity used by month tables and the index."""
    return canonical_article_key(url)


def publish(
    run_dir: str | Path,
    *,
    refresh_existing_docs: bool = True,
    item_ids: set[str] | None = None,
) -> dict[str, int | str | bool]:
    """Create/update detail Docx, news rows, entities and quantifiable events.

    Wiki hierarchy is fixed as:

    ``资讯数据库 / YYYY.MM.DD / 单篇详情``

    ``FOI_DETAIL_PARENT_TOKEN`` must be the wiki node token of the Base
    ``资讯数据库`` itself; date folders are created or reused under it, and
    each detail Docx is created under that date folder.

    News rows go to the monthly table ``资讯-YY-MM`` resolved from the run
    date (auto-created from ``FOI_NEWS_TABLE_ID`` template when missing).
    Entity rows are deduped by normalized ``主体名称`` against the live Base
    table plus in-run cache. Events are deduped by news record + event name.
    """
    run_path = Path(run_dir)
    base_token = _env("FOI_BASE_TOKEN")
    entity_table_id = _env("FOI_ENTITY_TABLE_ID")
    event_table_id = _env("FOI_EVENT_TABLE_ID")
    database_node_token = _env("FOI_DETAIL_PARENT_TOKEN")
    reviewed = {row["item_id"]: row for row in read_jsonl(run_path / "reviewed_articles.jsonl")}
    details = _load_detail_briefs(str(run_path / "detail_briefs.jsonl"))
    structures = {row["item_id"]: row for row in read_jsonl(run_path / "event_structures.jsonl")}
    keep_ids = load_keep_ids(run_path)
    # Publish only rows that are ready end-to-end. Writing failures may leave
    # reviewed rows without detail briefs; those stay out of publish instead of
    # blocking the day. When a dedupe queue exists, it is the authoritative set.
    if keep_ids is not None:
        missing_reviewed = sorted(keep_ids - set(reviewed))
        missing_details = sorted(keep_ids - set(details))
        missing_structures = sorted(keep_ids - set(structures))
        if missing_reviewed:
            raise ValueError(f"publish queue contains unknown item_ids: {missing_reviewed}")
        if missing_details:
            raise ValueError(f"publish queue missing detail briefs: {missing_details}")
        if missing_structures:
            raise ValueError(f"publish queue missing event structures: {missing_structures}")
        target_ids = keep_ids
    else:
        target_ids = set(reviewed) & set(details) & set(structures)
        if not target_ids:
            raise ValueError("no reviewed+detail+structure items available to publish")
    if item_ids is not None:
        target_ids &= set(item_ids)
        if not target_ids:
            raise ValueError("requested item_ids contain no publishable daily-brief items")
    reviewed = {item_id: reviewed[item_id] for item_id in target_ids}
    details = {item_id: details[item_id] for item_id in target_ids}
    structures = {item_id: structures[item_id] for item_id in target_ids}
    cover_actions = load_cover_actions(run_path)
    daily_date = _single_published_date(reviewed)
    news_table = ensure_monthly_news_table(base_token, daily_date, event_table_id=event_table_id)
    table_id = str(news_table["table_id"])
    cover_field_id = resolve_cover_field_id(base_token, table_id)
    global_index_table_id = resolve_global_article_index_table(base_token)
    global_articles = _load_global_article_index(base_token, global_index_table_id)
    date_folder = ensure_daily_detail_folder(database_node_token, daily_date)
    prior = {row["item_id"]: row for row in _read_optional(run_path / "published.jsonl")}
    for row in _read_optional(run_path / "publish_receipts.jsonl"):
        prior.setdefault(row["item_id"], row)
    reconcile_daily_remote_records(
        run_path, base_token, table_id, cover_field_id, daily_date,
        expected_urls={canonical_source_url(article["source_url"]) for article in reviewed.values()},
        date_folder_node_token=str(date_folder["node_token"]),
    )
    remote = _remote_by_source_url(base_token, table_id, cover_field_id=cover_field_id)
    entity_index = _load_entity_index(base_token, entity_table_id)
    event_index = _load_event_index(base_token, event_table_id)
    output = []
    used_commons_titles = _monthly_used_commons_titles(run_path.parents[2], daily_date) | {
        str((row.get("cover") or {}).get("title") or "")
        for row in prior.values()
        if isinstance(row.get("cover"), dict) and (row.get("cover") or {}).get("strategy") == "wikimedia_commons"
    }
    created_docs = updated_docs = created_rows = updated_rows = 0
    created_entities = reused_entities = created_events = updated_events = 0
    coverless_record_ids: set[str] = set()
    for item_id, article in reviewed.items():
        detail = dict(details[item_id])
        detail["source"] = dict(detail["source"])
        detail["source"]["url"] = canonical_source_url(detail["source"]["url"])
        entry = prior.get(item_id, {})
        # A fresh rerun intentionally discards local ledgers.  The monthly
        # Base row is still the durable URL-idempotency record, so reuse its
        # existing Docx before considering a new document.
        doc_url = _detail_doc_url(
            entry.get("detail_doc_url")
            or remote.get(canonical_source_url(article["source_url"]), {}).get("detail_doc_url")
            or ""
        )
        xml = render_single_brief_xml(detail, fallback_title=detail["title_zh"])
        doc_updated = False
        if doc_url and refresh_existing_docs:
            try:
                _lark([
                    "docs", "+update", "--as", "user", "--doc", doc_url,
                    "--command", "overwrite", "--content", xml, "--format", "json",
                ])
                updated_docs += 1
                doc_updated = True
            except RuntimeError as exc:
                # Stale/deleted docs or markdown-tainted IDs should not abort the
                # day; fall through and create a replacement Docx.
                if not _is_missing_document_error(exc):
                    raise
                doc_url = ""
        if not doc_url:
            response = _lark([
                "docs", "+create", "--as", "user",
                "--parent-token", date_folder["node_token"],
                "--title", detail["title_zh"],
                "--content", xml, "--format", "json",
            ])
            doc_url = _detail_doc_url((((response.get("data") or {}).get("document") or {}).get("url") or ""))
            if not doc_url:
                raise RuntimeError(f"Feishu did not return a URL for {item_id}")
            created_docs += 1
        elif not doc_updated and not refresh_existing_docs:
            # Keep the existing doc pointer without rewriting body content.
            pass
        payload = {
            "标题": detail["title_zh"],
            "来源名称": detail["source"]["name"],
            "原文URL": detail["source"]["url"],
            "发布日期": f'{article["published_date"]} 00:00:00',
            "严格日期已核": True,
            "分类": article["category"],
            "主题标签": detail["keywords"][1:],
            "涉及地区": article["region_tags"],
            "内容形态": article["content_shape"],
            "是否敏感": article["category"] in {"家族纠纷与继承争议", "诉讼、监管与争议"},
            "要点": detail["quicklook_zh"],
            "详情文档": doc_url,
        }
        record_id = remote.get(canonical_source_url(article["source_url"]), {}).get("record_id")
        args = ["base", "+record-upsert", "--as", "user", "--base-token", base_token, "--table-id", table_id, "--json", json.dumps(payload, ensure_ascii=False)]
        if record_id:
            args.extend(["--record-id", record_id])
            updated_rows += 1
        else:
            created_rows += 1
        response = _lark(args)
        saved_id = record_id or _record_id_from_response(response)
        if not saved_id:
            raise RuntimeError(
                f"Feishu did not return a news record id for {item_id}: "
                f"{json.dumps(response, ensure_ascii=False)[:500]}"
            )
        remote[canonical_source_url(article["source_url"])] = {
            "record_id": saved_id,
            "has_cover": bool(remote.get(canonical_source_url(article["source_url"]), {}).get("has_cover")),
            "detail_doc_url": doc_url,
        }
        global_article_id = _sync_global_article(
            base_token=base_token, table_id=global_index_table_id, indexed=global_articles,
            source_url=detail["source"]["url"], title=detail["title_zh"], published_at=payload["发布日期"],
            source_name=detail["source"]["name"], detail_doc=doc_url,
            monthly_table_name=str(news_table["name"]), monthly_record_id=saved_id,
            analytics=_global_article_analytics(article, detail),
        )
        cover = _ensure_cover(
            run_path, item_id, saved_id, detail["source"]["url"], article["category"], article["region_tags"],
            _cover_anchor_queries(detail), entry.get("cover"), bool(remote.get(canonical_source_url(article["source_url"]), {}).get("has_cover")),
            base_token, table_id, used_commons_titles,
            force_regenerate=(cover_actions.get(item_id) == "regenerate"),
            cover_field_id=cover_field_id,
        )
        if isinstance(cover, dict) and cover.get("strategy") == "wikimedia_commons":
            used_commons_titles.add(str(cover.get("title") or ""))
        if isinstance(cover, dict) and cover.get("strategy") in {
            "skipped_commons_timeout", "skipped_no_usable_cover", "skipped_cover_error",
        }:
            coverless_record_ids.add(saved_id)
        structure_stats = _publish_structure_rows(
            base_token=base_token,
            entity_table_id=entity_table_id,
            event_table_id=event_table_id,
            news_table_id=table_id,
            news_record_id=saved_id,
            global_article_id=global_article_id,
            structure=structures[item_id],
            entity_index=entity_index,
            event_index=event_index,
            link_news_on_event=_event_can_link_news_table(base_token, event_table_id, table_id),
        )
        created_entities += structure_stats["created_entities"]
        reused_entities += structure_stats["reused_entities"]
        created_events += structure_stats["created_events"]
        updated_events += structure_stats["updated_events"]
        receipt = {
            "item_id": item_id,
            "source_url": detail["source"]["url"],
            "detail_doc_url": doc_url,
            "feishu_record_id": saved_id,
            "cover": cover,
            "event_record_ids": structure_stats["event_record_ids"],
            "entity_record_ids": structure_stats["entity_record_ids"],
            "status": "done",
        }
        append_jsonl(run_path / "publish_receipts.jsonl", [receipt])
        output.append(receipt)
    _validate_published_day(
        base_token, table_id, cover_field_id, daily_date,
        expected_urls={canonical_source_url(row["source_url"]) for row in output},
        allowed_missing_cover_record_ids=coverless_record_ids,
    )
    write_jsonl(run_path / "published.jsonl", output)
    gallery = ensure_daily_gallery_view(base_token, table_id, daily_date)
    return {
        "items": len(output), "created_docs": created_docs, "updated_docs": updated_docs,
        "created_rows": created_rows, "updated_rows": updated_rows,
        "created_entities": created_entities, "reused_entities": reused_entities,
        "created_events": created_events, "updated_events": updated_events,
        "gallery_view_id": gallery["view_id"], "gallery_view_name": gallery["name"],
        "news_table_id": table_id,
        "news_table_name": news_table["name"],
        "news_table_created": news_table["created"],
        "date_folder_title": date_folder["title"],
        "date_folder_node_token": date_folder["node_token"],
        "date_folder_created": date_folder["created"],
    }




def republish_details(run_dir: str | Path, item_ids: list[str]) -> dict[str, int | str | list]:
    """Overwrite Feishu detail docs + news rows for selected rewritten item_ids only.

    If a stored detail doc was deleted, recreate it under the daily wiki folder and
    point the news row at the new URL. One bad document no longer aborts the batch.
    """
    run_path = Path(run_dir)
    target_ids = list(dict.fromkeys(item_ids))
    if not target_ids:
        return {
            "items": 0, "updated_docs": 0, "created_docs": 0, "updated_rows": 0,
            "missing": 0, "failed": 0, "failed_ids": [],
        }

    base_token = _env("FOI_BASE_TOKEN")
    event_table_id = _env("FOI_EVENT_TABLE_ID")
    database_node_token = _env("FOI_DETAIL_PARENT_TOKEN")
    reviewed = {row["item_id"]: row for row in read_jsonl(run_path / "reviewed_articles.jsonl")}
    details = _load_detail_briefs(str(run_path / "detail_briefs.jsonl"))
    prior_rows = _read_optional(run_path / "published.jsonl")
    prior = {row["item_id"]: row for row in prior_rows}
    daily_date = _single_published_date({item_id: reviewed[item_id] for item_id in target_ids if item_id in reviewed})
    news_table = ensure_monthly_news_table(base_token, daily_date, event_table_id=event_table_id)
    table_id = str(news_table["table_id"])
    cover_field_id = resolve_cover_field_id(base_token, table_id)
    remote = _remote_by_source_url(base_token, table_id, cover_field_id=cover_field_id)
    date_folder = ensure_daily_detail_folder(database_node_token, daily_date)

    updated_docs = created_docs = updated_rows = missing = failed = 0
    failed_ids: list[str] = []
    for item_id in target_ids:
        article = reviewed.get(item_id)
        detail = details.get(item_id)
        entry = dict(prior.get(item_id) or {})
        if not article or not detail:
            missing += 1
            failed_ids.append(item_id)
            continue
        try:
            detail = dict(detail)
            detail["source"] = dict(detail["source"])
            detail["source"]["url"] = canonical_source_url(detail["source"]["url"])
            xml = render_single_brief_xml(detail, fallback_title=detail["title_zh"])
            doc_url = _detail_doc_url(entry.get("detail_doc_url") or "")
            if doc_url:
                try:
                    _lark([
                        "docs", "+update", "--as", "user", "--doc", doc_url,
                        "--command", "overwrite", "--content", xml, "--format", "json",
                    ])
                    updated_docs += 1
                except RuntimeError as exc:
                    message = str(exc)
                    if (
                        "deleted" not in message.lower()
                        and "no longer be edited" not in message.lower()
                        and not _is_missing_document_error(exc)
                    ):
                        raise
                    # Recreate under the same daily folder when the old page is gone
                    # or the stored document id is no longer usable.
                    response = _lark([
                        "docs", "+create", "--as", "user",
                        "--parent-token", str(date_folder["node_token"]),
                        "--title", detail["title_zh"],
                        "--content", xml, "--format", "json",
                    ])
                    doc_url = _detail_doc_url((((response.get("data") or {}).get("document") or {}).get("url") or ""))
                    if not doc_url:
                        raise RuntimeError(f"Feishu did not return a URL while recreating {item_id}")
                    created_docs += 1
            else:
                response = _lark([
                    "docs", "+create", "--as", "user",
                    "--parent-token", str(date_folder["node_token"]),
                    "--title", detail["title_zh"],
                    "--content", xml, "--format", "json",
                ])
                doc_url = _detail_doc_url((((response.get("data") or {}).get("document") or {}).get("url") or ""))
                if not doc_url:
                    raise RuntimeError(f"Feishu did not return a URL while creating {item_id}")
                created_docs += 1

            payload = {
                "标题": detail["title_zh"],
                "来源名称": detail["source"]["name"],
                "原文URL": detail["source"]["url"],
                "发布日期": f'{article["published_date"]} 00:00:00',
                "严格日期已核": True,
                "分类": article["category"],
                "主题标签": detail["keywords"][1:],
                "涉及地区": article["region_tags"],
                "内容形态": article["content_shape"],
                "是否敏感": article["category"] in {"家族纠纷与继承争议", "诉讼、监管与争议"},
                "要点": detail["quicklook_zh"],
                "详情文档": doc_url,
            }
            record_id = str(entry.get("feishu_record_id") or "") or remote.get(
                canonical_source_url(article["source_url"]), {}
            ).get("record_id")
            args = [
                "base", "+record-upsert", "--as", "user",
                "--base-token", base_token, "--table-id", table_id,
                "--json", json.dumps(payload, ensure_ascii=False),
            ]
            if record_id:
                args.extend(["--record-id", record_id])
            response = _lark(args)
            saved_id = record_id or _record_id_from_response(response)
            if saved_id:
                entry["feishu_record_id"] = saved_id
                updated_rows += 1
            entry["detail_doc_url"] = doc_url
            entry["source_url"] = detail["source"]["url"]
            entry["item_id"] = item_id
            prior[item_id] = entry
        except Exception as exc:  # noqa: BLE001 - keep batch moving; report at end
            failed += 1
            failed_ids.append(item_id)
            print(f"[foi] republish fail {item_id}: {exc}", flush=True)
            continue

    # Preserve original published order.
    output = []
    seen = set()
    for row in prior_rows:
        item_id = row["item_id"]
        output.append(prior.get(item_id, row))
        seen.add(item_id)
    for item_id, row in prior.items():
        if item_id not in seen:
            output.append(row)
    write_jsonl(run_path / "published.jsonl", output)
    return {
        "items": len(target_ids),
        "updated_docs": updated_docs,
        "created_docs": created_docs,
        "updated_rows": updated_rows,
        "missing": missing,
        "failed": failed,
        "failed_ids": failed_ids,
        "date_folder_node_token": date_folder["node_token"],
    }


def ensure_daily_detail_folder(database_node_token: str, daily_date: str) -> dict[str, str | bool]:
    """Create or reuse the fixed wiki date folder under 资讯数据库.

    Expected hierarchy:

    ``家办每日资讯 / 资讯数据库 / YYYY.MM.DD / 单篇详情``
    """
    title = _date_folder_name(daily_date)
    space_id = _wiki_space_id(database_node_token)
    matches = [
        node for node in _list_wiki_children(space_id, database_node_token)
        if str(node.get("title") or "") == title
    ]
    if len(matches) > 1:
        raise RuntimeError(f"multiple date folders share the name {title!r}")
    if matches:
        node_token = str(matches[0].get("node_token") or "")
        if not node_token:
            raise RuntimeError(f"date folder {title!r} is missing node_token")
        return {"title": title, "node_token": node_token, "created": False}
    response = _lark([
        "wiki", "+node-create", "--as", "user",
        "--space-id", space_id,
        "--parent-node-token", database_node_token,
        "--title", title,
        "--obj-type", "docx",
        "--format", "json",
    ])
    node_token = _created_wiki_node_token(response)
    if not node_token:
        raise RuntimeError(f"Feishu did not return a node token for date folder {title!r}")
    return {"title": title, "node_token": node_token, "created": True}


def ensure_daily_gallery_view(base_token: str, table_id: str, daily_date: str) -> dict[str, str]:
    """Create or repair the one fixed gallery view for a published date."""
    name = _gallery_view_name(daily_date)
    aliases = set(_gallery_view_aliases(daily_date))
    existing = _list_views(base_token, table_id)
    matches = [view for view in existing if str(view.get("name") or "") in aliases]
    if len(matches) > 1:
        raise RuntimeError(f"multiple daily gallery views share the name {name!r}")
    if matches:
        view = matches[0]
        if view.get("type") != "gallery":
            raise RuntimeError(f"daily view {name!r} exists but is not a gallery")
        view_id = _view_id(view)
    else:
        response = _lark([
            "base", "+view-create", "--as", "user", "--base-token", base_token, "--table-id", table_id,
            "--json", json.dumps({"name": name, "type": "gallery"}, ensure_ascii=False),
        ])
        view_id = _created_view_id(response)
        if not view_id:
            raise RuntimeError(f"Feishu did not return a gallery view ID for {name!r}")
    _lark_idempotent([
        "base", "+view-set-filter", "--as", "user", "--base-token", base_token, "--table-id", table_id,
        "--view-id", view_id,
        "--json", json.dumps({"logic": "and", "conditions": [["发布日期", "==", f"ExactDate({daily_date})"]]}, ensure_ascii=False),
    ])
    _lark_idempotent([
        "base", "+view-set-visible-fields", "--as", "user", "--base-token", base_token, "--table-id", table_id,
        "--view-id", view_id, "--json", json.dumps({"visible_fields": GALLERY_FIELDS}, ensure_ascii=False),
    ])
    _lark_idempotent([
        "base", "+view-set-card", "--as", "user", "--base-token", base_token, "--table-id", table_id,
        "--view-id", view_id, "--json", json.dumps({"cover_field": GALLERY_COVER_FIELD}, ensure_ascii=False),
    ])
    return {"view_id": view_id, "name": name}


def _lark_idempotent(args: list[str]) -> dict[str, Any]:
    """Run a view mutation, accepting Feishu's false-positive idempotent error.

    The Base API sometimes returns ``no operation produced`` when a requested
    view configuration is already stored.  That is a successful no-op for
    filter/card/visible-field setup and must not abort an otherwise completed
    daily publication.
    """
    try:
        return _lark(args)
    except RuntimeError as exc:
        if "no operation produced" in str(exc):
            return {}
        raise



def _publish_structure_rows(
    *,
    base_token: str,
    entity_table_id: str,
    event_table_id: str,
    news_table_id: str,
    news_record_id: str,
    global_article_id: str,
    structure: dict[str, Any],
    entity_index: dict[str, dict[str, Any]],
    event_index: dict[str, dict[str, Any]],
    link_news_on_event: bool = True,
) -> dict[str, Any]:
    created_entities = reused_entities = created_events = updated_events = 0
    event_record_ids: list[str] = []
    entity_record_ids: list[str] = []
    for event in structure.get("events") or []:
        core_ids = []
        object_ids = []
        for entity in event.get("core_entities") or []:
            record_id, created = _upsert_entity(base_token, entity_table_id, entity, entity_index)
            core_ids.append(record_id)
            entity_record_ids.append(record_id)
            if created:
                created_entities += 1
            else:
                reused_entities += 1
        for entity in event.get("object_entities") or []:
            record_id, created = _upsert_entity(base_token, entity_table_id, entity, entity_index)
            object_ids.append(record_id)
            entity_record_ids.append(record_id)
            if created:
                created_entities += 1
            else:
                reused_entities += 1
        event_record_id, created = _upsert_event(
            base_token=base_token,
            event_table_id=event_table_id,
            news_record_id=news_record_id,
            global_article_id=global_article_id,
            event=event,
            core_ids=core_ids,
            object_ids=object_ids,
            event_index=event_index,
            link_news_on_event=link_news_on_event,
        )
        event_record_ids.append(event_record_id)
        if created:
            created_events += 1
        else:
            updated_events += 1
    # link news -> events
    if event_record_ids:
        _lark([
            "base", "+record-upsert", "--as", "user",
            "--base-token", base_token, "--table-id", news_table_id,
            "--record-id", news_record_id,
            "--json", json.dumps({"可统计事件": [{"id": rid} for rid in event_record_ids]}, ensure_ascii=False),
        ])
    return {
        "created_entities": created_entities,
        "reused_entities": reused_entities,
        "created_events": created_events,
        "updated_events": updated_events,
        "event_record_ids": event_record_ids,
        "entity_record_ids": sorted(set(entity_record_ids)),
    }


def _upsert_entity(
    base_token: str,
    table_id: str,
    entity: dict[str, Any],
    entity_index: dict[str, dict[str, Any]],
) -> tuple[str, bool]:
    key = normalize_entity_name(entity["name"])
    if not key:
        raise ValueError(f"entity name normalizes to empty: {entity['name']!r}")
    existing = entity_index.get(key)
    payload = {
        "主体名称": entity["name"],
        "主体类型": entity["entity_type"],
    }
    if entity.get("regions"):
        payload["主要地区"] = entity["regions"]
    if entity.get("sectors"):
        payload["行业 / 赛道"] = entity["sectors"]
    if entity.get("family"):
        payload["所属家族"] = entity["family"]
    if entity.get("note"):
        payload["备注"] = entity["note"]
    if existing:
        # only fill blanks on reuse; never rename away from stored display name
        patch = {}
        if not existing.get("entity_type") and entity.get("entity_type"):
            patch["主体类型"] = entity["entity_type"]
        if not existing.get("regions") and entity.get("regions"):
            patch["主要地区"] = entity["regions"]
        if not existing.get("sectors") and entity.get("sectors"):
            patch["行业 / 赛道"] = entity["sectors"]
        if not existing.get("family") and entity.get("family"):
            patch["所属家族"] = entity["family"]
        if not existing.get("note") and entity.get("note"):
            patch["备注"] = entity["note"]
        if patch:
            _lark([
                "base", "+record-upsert", "--as", "user",
                "--base-token", base_token, "--table-id", table_id,
                "--record-id", existing["record_id"],
                "--json", json.dumps(patch, ensure_ascii=False),
            ])
            existing.update({
                "entity_type": existing.get("entity_type") or entity.get("entity_type"),
                "regions": existing.get("regions") or entity.get("regions") or [],
                "sectors": existing.get("sectors") or entity.get("sectors") or [],
                "family": existing.get("family") or entity.get("family") or "",
                "note": existing.get("note") or entity.get("note") or "",
            })
        return existing["record_id"], False
    response = _lark([
        "base", "+record-upsert", "--as", "user",
        "--base-token", base_token, "--table-id", table_id,
        "--json", json.dumps(payload, ensure_ascii=False),
    ])
    record_id = _record_id_from_response(response)
    if not record_id:
        raise RuntimeError(f"Feishu did not return entity record id for {entity['name']}")
    entity_index[key] = {
        "record_id": record_id,
        "name": entity["name"],
        "entity_type": entity.get("entity_type"),
        "regions": entity.get("regions") or [],
        "sectors": entity.get("sectors") or [],
        "family": entity.get("family") or "",
        "note": entity.get("note") or "",
    }
    return record_id, True


def _upsert_event(
    *,
    base_token: str,
    event_table_id: str,
    news_record_id: str,
    global_article_id: str,
    event: dict[str, Any],
    core_ids: list[str],
    object_ids: list[str],
    event_index: dict[str, dict[str, Any]],
    link_news_on_event: bool = True,
) -> tuple[str, bool]:
    legacy_key = structure_event_key(news_record_id, event["event_name"])
    global_key = None
    if event_is_safe_to_auto_merge(event, object_entity_ids=object_ids):
        global_key = event_index_key(event_fingerprint(event, core_entity_ids=core_ids, object_entity_ids=object_ids))
    payload: dict[str, Any] = {
        "事件名称": event["event_name"],
        "事件类型": event["event_type"],
        "事件日期": f'{event["event_date"]} 00:00:00',
        "事件状态": event["event_status"],
    }
    # Event table reverse-link currently points at one news table. Skip when the
    # monthly news table is not that linked target, otherwise Feishu rejects the id.
    if link_news_on_event:
        payload["关联资讯"] = [{"id": news_record_id}]
    payload[GLOBAL_EVENT_SOURCE_FIELD] = [{"id": global_article_id}]
    if event.get("event_region"):
        payload["事件地区"] = event["event_region"]
    if event.get("theme_tags"):
        payload["主题标签"] = event["theme_tags"]
    # Feishu 动作标签 is single-select; keep only the primary action.
    action_tags = event.get("action_tags") or []
    if action_tags:
        payload["动作标签"] = action_tags[0]
    if event.get("sector"):
        payload["赛道"] = event["sector"]
    if event.get("asset_class"):
        payload["资产类别"] = event["asset_class"]
    if event.get("round"):
        payload["轮次"] = event["round"]
    if event.get("amount_original") is not None:
        payload["原始金额"] = event["amount_original"]
    if event.get("currency"):
        payload["原始币种"] = event["currency"]
    if event.get("amount_usd") is not None:
        payload["统一金额USD"] = event["amount_usd"]
    if event.get("amount_type"):
        payload["金额类型"] = event["amount_type"]
    if event.get("amount_precision"):
        payload["金额口径"] = event["amount_precision"]
    if event.get("fx_date"):
        payload["汇率日期"] = f'{event["fx_date"]} 00:00:00'
    if core_ids:
        payload["核心主体"] = [{"id": rid} for rid in core_ids]
    if object_ids:
        payload["对象主体"] = [{"id": rid} for rid in object_ids]
    existing = event_index.get(global_key) if global_key else None
    existing = existing or event_index.get(legacy_key)
    if existing and link_news_on_event:
        # Keep the legacy monthly-table reverse links intact.  ``关联资讯`` is
        # still the 7 月月表 field, while cross-month provenance belongs only in
        # ``全局来源资讯``; replacing this list would silently detach old rows.
        payload["关联资讯"] = [{"id": value} for value in merge_link_ids(
            list(existing.get("news_record_ids") or []), [news_record_id],
        )]
    if existing and existing.get("global_article_ids"):
        payload[GLOBAL_EVENT_SOURCE_FIELD] = [{"id": value} for value in merge_link_ids(
            list(existing["global_article_ids"]), [global_article_id],
        )]
    args = [
        "base", "+record-upsert", "--as", "user",
        "--base-token", base_token, "--table-id", event_table_id,
        "--json", json.dumps(payload, ensure_ascii=False),
    ]
    if existing:
        args.extend(["--record-id", existing["record_id"]])
        _lark(args)
        # The same run can contain more than one article about an event. Keep
        # the in-memory index current as well, otherwise the next upsert would
        # overwrite the source added by this one.
        existing["global_article_ids"] = merge_link_ids(
            list(existing.get("global_article_ids") or []), [global_article_id],
        )
        if link_news_on_event:
            existing["news_record_ids"] = merge_link_ids(
                list(existing.get("news_record_ids") or []), [news_record_id],
            )
        return existing["record_id"], False
    response = _lark(args)
    record_id = _record_id_from_response(response)
    if not record_id:
        raise RuntimeError(f"Feishu did not return event record id for {event['event_name']}")
    stored = {
        "record_id": record_id, "event_name": event["event_name"],
        "news_record_id": news_record_id, "news_record_ids": [news_record_id],
        "global_article_ids": [global_article_id],
    }
    event_index[legacy_key] = stored
    if global_key:
        event_index[global_key] = stored
    return record_id, True


def _record_id_from_response(response: dict[str, Any]) -> str:
    """Accept both legacy ``record_id`` and current ``record_id_list`` shapes."""
    data = response.get("data") or {}
    record = data.get("record") or {}
    if not isinstance(record, dict):
        record = {}
    candidates = [
        record.get("record_id"),
        data.get("record_id"),
    ]
    for key in ("record_id_list",):
        values = record.get(key) or data.get(key) or []
        if isinstance(values, list) and values:
            candidates.append(values[0])
    for value in candidates:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _load_entity_index(base_token: str, table_id: str) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for fields, record_id in _iter_base_rows(base_token, table_id):
        name = str(fields.get("主体名称") or fields.get("fld5dLmJcx") or "")
        key = normalize_entity_name(name)
        if not key or not record_id:
            continue
        entity_type = fields.get("主体类型") or fields.get("fldLVwh4py")
        if isinstance(entity_type, list):
            entity_type = entity_type[0] if entity_type else ""
        regions = fields.get("主要地区") or fields.get("fldN8tseNE") or []
        sectors = fields.get("行业 / 赛道") or fields.get("fld5x1J76N") or []
        family = fields.get("所属家族") or fields.get("fldDPiKabY") or ""
        note = fields.get("备注") or fields.get("fldaBoKJJd") or ""
        indexed[key] = {
            "record_id": record_id,
            "name": name,
            "entity_type": entity_type or "",
            "regions": regions if isinstance(regions, list) else [],
            "sectors": sectors if isinstance(sectors, list) else [],
            "family": family if isinstance(family, str) else "",
            "note": note if isinstance(note, str) else "",
        }
    return indexed


def _load_event_index(base_token: str, table_id: str) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for fields, record_id in _iter_base_rows(base_token, table_id):
        event_name = str(fields.get("事件名称") or fields.get("fldGiDIHR0") or "")
        core_ids = _link_ids(fields.get("核心主体"))
        object_ids = _link_ids(fields.get("对象主体"))
        global_article_ids = _link_ids(fields.get(GLOBAL_EVENT_SOURCE_FIELD))
        linked = fields.get("关联资讯") or fields.get("fldNYdwDPL") or []
        news_ids = []
        if isinstance(linked, list):
            for item in linked:
                if isinstance(item, dict) and item.get("id"):
                    news_ids.append(str(item["id"]))
                elif isinstance(item, str):
                    news_ids.append(item)
        for news_id in news_ids or [""]:
            if not event_name or not news_id:
                continue
            key = structure_event_key(news_id, event_name)
            indexed[key] = {
                "record_id": record_id, "event_name": event_name, "news_record_id": news_id,
                "news_record_ids": news_ids,
                "global_article_ids": global_article_ids,
            }
        legacy_event = _event_from_base_fields(fields)
        if record_id and core_ids and event_is_safe_to_auto_merge(legacy_event, object_entity_ids=object_ids):
            global_key = event_index_key(event_fingerprint(legacy_event, core_entity_ids=core_ids, object_entity_ids=object_ids))
            candidate = {
                "record_id": record_id, "event_name": event_name,
                "news_record_ids": news_ids,
                "global_article_ids": global_article_ids,
            }
            current = indexed.get(global_key)
            # Historical safe-merge groups deliberately keep the record with
            # the richest attached provenance (then the stable lowest ID).
            # Do not let Base pagination order choose a legacy duplicate.
            if (
                current is None
                or len(candidate["global_article_ids"]) > len(current.get("global_article_ids") or [])
                or (
                    len(candidate["global_article_ids"]) == len(current.get("global_article_ids") or [])
                    and candidate["record_id"] < str(current.get("record_id") or "")
                )
            ):
                indexed[global_key] = candidate
    return indexed


def _link_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if isinstance(item, dict) and item.get("id"):
            out.append(str(item["id"]))
        elif isinstance(item, str) and item:
            out.append(item)
    return list(dict.fromkeys(out))


def _select_text(value: Any) -> str:
    return str(value[0] or "") if isinstance(value, list) and value else str(value or "")


def _event_from_base_fields(fields: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_name": str(fields.get("事件名称") or ""),
        "event_type": _select_text(fields.get("事件类型")),
        "event_date": str(fields.get("事件日期") or "")[:10],
        "action_tags": [str(item) for item in (fields.get("动作标签") or []) if isinstance(item, str)],
        "round": _select_text(fields.get("轮次")),
        "amount_original": fields.get("原始金额") if isinstance(fields.get("原始金额"), (int, float)) else None,
        "currency": _select_text(fields.get("原始币种")),
        "amount_type": _select_text(fields.get("金额类型")),
    }


def resolve_global_article_index_table(base_token: str) -> str:
    matches = [row for row in _list_base_tables(base_token) if str(row.get("name") or "") == GLOBAL_ARTICLE_INDEX_TABLE_NAME]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one {GLOBAL_ARTICLE_INDEX_TABLE_NAME!r} table, found {len(matches)}")
    table_id = str(matches[0].get("id") or matches[0].get("table_id") or "")
    if not table_id:
        raise RuntimeError(f"{GLOBAL_ARTICLE_INDEX_TABLE_NAME!r} is missing a table id")
    return table_id


def _load_global_article_index(base_token: str, table_id: str) -> dict[str, str]:
    indexed = {}
    for fields, record_id in _iter_base_rows(base_token, table_id):
        source_url = canonical_article_key(str(fields.get("原文URL") or ""))
        if source_url and record_id:
            indexed[source_url] = record_id
    return indexed


def _sync_global_article(
    *, base_token: str, table_id: str, indexed: dict[str, str], source_url: str, title: str,
    published_at: str, source_name: str, detail_doc: str, monthly_table_name: str, monthly_record_id: str,
    analytics: dict[str, Any] | None = None,
) -> str:
    key = canonical_article_key(source_url)
    payload = {
        "标题": title, "发布日期": published_at, "来源名称": source_name, "原文URL": key,
        "详情文档": detail_doc, "原月表名": monthly_table_name, "原月表记录ID": monthly_record_id,
    }
    if analytics:
        payload.update({name: value for name, value in analytics.items() if name in GLOBAL_ARTICLE_ANALYTICS_FIELDS})
    record_id = indexed.get(key)
    args = ["base", "+record-upsert", "--as", "user", "--base-token", base_token, "--table-id", table_id, "--json", json.dumps(payload, ensure_ascii=False)]
    if record_id:
        args.extend(["--record-id", record_id])
    response = _lark(args)
    record_id = record_id or _record_id_from_response(response)
    if not record_id:
        raise RuntimeError(f"Feishu did not return a global article index id for {key}")
    indexed[key] = record_id
    return record_id


def _global_article_analytics(article: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    """Return the cross-month analytical dimensions for one reviewed article.

    The global index is the only stable source for all-month dashboard analysis;
    these values intentionally reuse already-published, review-approved facts
    instead of asking a model to derive a second set of labels.
    """
    category = str(article.get("category") or "")
    return {
        "分类": category,
        "主题标签": [str(value) for value in (detail.get("keywords") or [])[1:] if str(value)],
        "涉及地区": _canonical_dashboard_regions(article.get("region_tags") or []),
        "内容形态": str(article.get("content_shape") or ""),
        "严格日期已核": bool(article.get("published_date")),
        "是否敏感": category in {"家族纠纷与继承争议", "诉讼、监管与争议"},
    }


_DASHBOARD_REGION_ALIASES = {
    "china": "中国内地", "中国": "中国内地", "中国大陆": "中国内地", "mainland china": "中国内地",
    "hong kong": "香港", "中国香港": "香港", "singapore": "新加坡",
    "united states": "美国", "us": "美国", "usa": "美国", "u.s.": "美国",
    "uk": "英国", "united kingdom": "英国", "england": "英国", "london": "英国",
    "uae": "阿联酋", "dubai": "阿联酋", "middle east": "中东", "gulf": "中东", "gcc": "中东",
    "asean": "东南亚", "southeast asia": "东南亚", "asia pacific": "东南亚", "apac": "东南亚",
    "north america": "美国", "western europe": "欧洲", "europe": "欧洲",
}
_DASHBOARD_REGIONS = frozenset({
    "中国内地", "香港", "新加坡", "日本", "东南亚", "美国", "加拿大", "英国", "瑞士", "欧洲",
    "中东", "阿联酋", "澳大利亚", "拉丁美洲", "全球", "跨境",
})


def _canonical_dashboard_regions(values: list[Any]) -> list[str]:
    """Collapse legacy city/English aliases into the fixed dashboard region set."""
    normalized = []
    for value in values:
        raw = " ".join(str(value).split()).strip()
        mapped = _DASHBOARD_REGION_ALIASES.get(raw.casefold(), raw)
        if mapped in _DASHBOARD_REGIONS and mapped not in normalized:
            normalized.append(mapped)
    return normalized


def _iter_base_rows(base_token: str, table_id: str):
    offset = 0
    while True:
        response = _lark([
            "base", "+record-list", "--as", "user",
            "--base-token", base_token, "--table-id", table_id,
            "--limit", "200", "--offset", str(offset), "--format", "json",
        ])
        data = response.get("data") or {}
        rows = data.get("data") or data.get("records") or []
        record_ids = data.get("record_id_list") or []
        field_ids = data.get("field_id_list") or []
        field_names = data.get("fields") or []
        for index, row in enumerate(rows):
            if isinstance(row, list):
                # prefer human field names when provided
                if field_names and len(field_names) == len(row):
                    fields = dict(zip(field_names, row))
                else:
                    fields = dict(zip(field_ids, row))
                record_id = str(record_ids[index] if index < len(record_ids) else "")
            else:
                fields = row.get("fields") or {}
                record_id = str(row.get("record_id") or row.get("_record_id") or "")
            yield fields, record_id
        if not data.get("has_more"):
            break
        if not rows:
            raise RuntimeError("Feishu Base pagination returned an empty page")
        offset += len(rows)


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required for publishing")
    return value


def _read_optional(path: Path) -> list[dict[str, Any]]:
    return list(read_jsonl(path)) if path.is_file() else []


def _single_published_date(reviewed: dict[str, dict[str, Any]]) -> str:
    dates = {str(row["published_date"]) for row in reviewed.values()}
    if len(dates) != 1:
        raise ValueError(f"a daily run must contain exactly one publication date; got {sorted(dates)}")
    return dates.pop()


def _gallery_view_name(value: str) -> str:
    """Canonical daily gallery name under a monthly news table: M/D."""
    _year, month, day = value.split("-")
    return f"{int(month)}/{int(day)}"


def _gallery_view_aliases(value: str) -> list[str]:
    """Accept both the new M/D names and the historical full-date 快览 names."""
    year, month, day = value.split("-")
    return [
        f"{int(month)}/{int(day)}",
        f"{year}.{int(month)}.{int(day)} 快览",
        f"{year}.{month}.{day} 快览",
    ]


def monthly_news_table_name(daily_date: str) -> str:
    """Map 2026-07-15 -> 资讯-26-07."""
    year, month, _day = daily_date.split("-")
    return f"资讯-{year[2:]}-{month}"


def ensure_monthly_news_table(
    base_token: str,
    daily_date: str,
    *,
    event_table_id: str | None = None,
) -> dict[str, str | bool]:
    """Resolve or create the monthly news table for a publish date.

    Tables are named ``资讯-YY-MM``. ``FOI_NEWS_TABLE_ID`` is only a schema
    template / compatibility fallback for the current month, not the sole target.
    """
    name = monthly_news_table_name(daily_date)
    tables = _list_base_tables(base_token)
    matches = [row for row in tables if str(row.get("name") or "") == name]
    if len(matches) > 1:
        raise RuntimeError(f"multiple Feishu tables share the name {name!r}")
    if matches:
        table_id = str(matches[0].get("id") or matches[0].get("table_id") or "")
        if not table_id:
            raise RuntimeError(f"monthly news table {name!r} is missing id")
        _ensure_news_table_schema(base_token, table_id, event_table_id=event_table_id or _env("FOI_EVENT_TABLE_ID"))
        return {"table_id": table_id, "name": name, "created": False}

    template_id = os.environ.get("FOI_NEWS_TABLE_ID", "").strip()
    if not template_id:
        # Prefer any existing 资讯-YY-MM table as schema donor.
        donors = [row for row in tables if NEWS_TABLE_NAME_RE.match(str(row.get("name") or ""))]
        if donors:
            template_id = str(donors[0].get("id") or donors[0].get("table_id") or "")
    if not template_id:
        raise RuntimeError(
            f"monthly news table {name!r} is missing and no FOI_NEWS_TABLE_ID template is configured"
        )
    table_id = _create_monthly_news_table(
        base_token,
        name=name,
        template_table_id=template_id,
        event_table_id=event_table_id or _env("FOI_EVENT_TABLE_ID"),
    )
    return {"table_id": table_id, "name": name, "created": True}


def _list_base_tables(base_token: str) -> list[dict[str, Any]]:
    response = _lark(["base", "+table-list", "--as", "user", "--base-token", base_token, "--format", "json"])
    data = response.get("data") or {}
    return list(data.get("tables") or data.get("items") or [])


def _list_fields(base_token: str, table_id: str) -> list[dict[str, Any]]:
    response = _lark([
        "base", "+field-list", "--as", "user",
        "--base-token", base_token, "--table-id", table_id, "--format", "json",
    ])
    data = response.get("data") or {}
    return list(data.get("fields") or data.get("items") or [])



def _field_id_by_name(base_token: str, table_id: str, field_name: str) -> str:
    for field in _list_fields(base_token, table_id):
        if str(field.get("name") or "") == field_name:
            return str(field.get("id") or field.get("field_id") or "").strip()
    return ""


def resolve_cover_field_id(base_token: str, table_id: str) -> str:
    """Look up the attachment field id for 封面 on a monthly news table."""
    for field in _list_fields(base_token, table_id):
        if str(field.get("name") or "") == GALLERY_COVER_FIELD:
            field_id = str(field.get("id") or field.get("field_id") or "").strip()
            field_type = str(field.get("type") or "").strip().lower()
            if not field_id:
                raise RuntimeError(f"cover field {GALLERY_COVER_FIELD!r} on table {table_id} has no field id")
            if field_type != "attachment":
                raise RuntimeError(
                    f"cover field {GALLERY_COVER_FIELD!r} on table {table_id} is type {field_type or '<unknown>'}, "
                    "expected attachment"
                )
            return field_id
    raise RuntimeError(
        f"monthly news table {table_id} has no {GALLERY_COVER_FIELD!r} attachment field; "
        "refusing to use a legacy field id"
    )


def _event_can_link_news_table(base_token: str, event_table_id: str, news_table_id: str) -> bool:
    """True when the event table's 关联资讯 field points at this news table."""
    for field in _list_fields(base_token, event_table_id):
        if str(field.get("name") or "") != "关联资讯":
            continue
        link_table = str(field.get("link_table") or field.get("property", {}).get("table_id") or "")
        if not link_table:
            # If we cannot detect the target, try linking and let Feishu reject.
            return True
        return link_table == news_table_id
    return False


def _ensure_news_table_schema(base_token: str, table_id: str, *, event_table_id: str) -> None:
    """Fill missing required columns on a stub monthly table."""
    fields = _list_fields(base_token, table_id)
    names = {str(field.get("name") or "") for field in fields}
    missing = [name for name in (
        "标题", "分类", "主题标签", "涉及地区", "要点", "详情文档", "来源名称",
        "原文URL", "发布日期", "封面", "内容形态", "严格日期已核", "是否敏感", "可统计事件",
    ) if name not in names]
    if not missing:
        return
    template_id = os.environ.get("FOI_NEWS_TABLE_ID", "").strip()
    if not template_id or template_id == table_id:
        donors = [
            row for row in _list_base_tables(base_token)
            if NEWS_TABLE_NAME_RE.match(str(row.get("name") or "")) and str(row.get("id") or "") != table_id
        ]
        if not donors:
            raise RuntimeError(f"news table {table_id} is missing fields {missing} and no template is available")
        template_id = str(donors[0].get("id") or "")
    template_fields = {
        str(field.get("name") or ""): field
        for field in _list_fields(base_token, template_id)
    }
    # If primary is a stub like 文本, leave it; create missing fields by name.
    for name in missing:
        source = template_fields.get(name)
        if not source:
            raise RuntimeError(f"template table lacks field {name!r}")
        payload = _field_create_payload(source, event_table_id=event_table_id)
        _lark([
            "base", "+field-create", "--as", "user",
            "--base-token", base_token, "--table-id", table_id,
            "--json", json.dumps(payload, ensure_ascii=False),
        ])


def _create_monthly_news_table(
    base_token: str,
    *,
    name: str,
    template_table_id: str,
    event_table_id: str,
) -> str:
    """Create a monthly news table using the template table's field definitions."""
    template_fields = _list_fields(base_token, template_table_id)
    by_name = {str(field.get("name") or ""): field for field in template_fields}
    ordered_names = [
        "标题", "分类", "主题标签", "涉及地区", "要点", "详情文档", "来源名称", "原文URL",
        "发布日期", "封面", "内容形态", "严格日期已核", "是否敏感", "可统计事件", "最后更新",
    ]
    create_fields = []
    for field_name in ordered_names:
        source = by_name.get(field_name)
        if not source:
            continue
        create_fields.append(_field_create_payload(source, event_table_id=event_table_id))
    if not create_fields or create_fields[0].get("name") != "标题":
        raise RuntimeError(f"cannot create monthly table {name!r}: template missing primary field 标题")
    response = _lark([
        "base", "+table-create", "--as", "user",
        "--base-token", base_token,
        "--name", name,
        "--fields", json.dumps(create_fields, ensure_ascii=False),
        "--format", "json",
    ])
    data = response.get("data") or {}
    table = data.get("table") or data
    table_id = str(table.get("table_id") or table.get("id") or data.get("table_id") or data.get("id") or "").strip()
    if not table_id:
        # Some CLI versions only return name; resolve by list.
        for row in _list_base_tables(base_token):
            if str(row.get("name") or "") == name:
                table_id = str(row.get("id") or row.get("table_id") or "")
                break
    if not table_id:
        raise RuntimeError(f"Feishu did not return table id for created table {name!r}: {json.dumps(response, ensure_ascii=False)[:500]}")
    return table_id


def _field_create_payload(source: dict[str, Any], *, event_table_id: str) -> dict[str, Any]:
    """Convert a field-list row into +field-create / +table-create field JSON."""
    name = str(source.get("name") or "")
    field_type = str(source.get("type") or "")
    payload: dict[str, Any] = {"name": name, "type": field_type}
    if field_type == "select":
        payload["multiple"] = bool(source.get("multiple"))
        options = []
        for option in source.get("options") or []:
            if isinstance(option, dict) and option.get("name"):
                item = {"name": option["name"]}
                if option.get("hue"):
                    item["hue"] = option["hue"]
                if option.get("lightness"):
                    item["lightness"] = option["lightness"]
                options.append(item)
        payload["options"] = options
    elif field_type == "link":
        # Always point monthly news.可统计事件 at the shared event table.
        payload["link_table"] = event_table_id if name == "可统计事件" else str(source.get("link_table") or event_table_id)
        if source.get("multiple") is not None:
            payload["multiple"] = bool(source.get("multiple"))
    elif field_type == "text":
        style = source.get("style") or {}
        if isinstance(style, dict) and style.get("type"):
            payload["style"] = {"type": style["type"]}
    elif field_type == "datetime":
        style = source.get("style") or {}
        if isinstance(style, dict) and style.get("format"):
            payload["style"] = {"format": style["format"]}
    return payload


def _date_folder_name(value: str) -> str:
    """Wiki date folders keep zero-padded month/day, e.g. 2026.07.08."""
    year, month, day = value.split("-")
    return f"{year}.{month}.{day}"


def _wiki_space_id(node_token: str) -> str:
    configured = os.environ.get("FOI_WIKI_SPACE_ID", "").strip()
    if configured:
        return configured
    response = _lark([
        "wiki", "+node-get", "--as", "user",
        "--node-token", node_token,
        "--format", "json",
    ])
    data = response.get("data") or {}
    # lark-cli may return either data.space_id or nested data.node.space_id.
    space_id = str(data.get("space_id") or ((data.get("node") or {}).get("space_id") or ""))
    if not space_id:
        raise RuntimeError(f"could not resolve wiki space_id for node {node_token}")
    return space_id


def _list_wiki_children(space_id: str, parent_node_token: str) -> list[dict[str, Any]]:
    response = _lark([
        "wiki", "+node-list", "--as", "user",
        "--space-id", space_id,
        "--parent-node-token", parent_node_token,
        "--page-all",
        "--page-limit", "20",
        "--format", "json",
    ])
    data = response.get("data") or {}
    return list(data.get("nodes") or data.get("items") or [])


def _created_wiki_node_token(response: dict[str, Any]) -> str | None:
    data = response.get("data") or {}
    for key in ("node", "node_info"):
        node = data.get(key) or {}
        token = str(node.get("node_token") or "")
        if token:
            return token
    token = str(data.get("node_token") or "")
    return token or None


def _remote_by_source_url(
    base_token: str,
    table_id: str,
    *,
    cover_field_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    cover_id = cover_field_id or resolve_cover_field_id(base_token, table_id)
    source_field_id = _field_id_by_name(base_token, table_id, "原文URL")
    detail_field_id = _field_id_by_name(base_token, table_id, "详情文档")
    offset = 0
    while True:
        response = _lark(["base", "+record-list", "--as", "user", "--base-token", base_token, "--table-id", table_id, "--limit", "200", "--offset", str(offset), "--format", "json"])
        data = response.get("data") or {}
        rows = data.get("data") or data.get("records") or []
        record_ids = data.get("record_id_list") or []
        field_ids = data.get("field_id_list") or []
        for index, row in enumerate(rows):
            if isinstance(row, list):
                fields = dict(zip(field_ids, row))
                source_value = fields.get(source_field_id) if source_field_id else fields.get("fldr8sT8NY")
                cover_value = fields.get(cover_id)
                detail_value = fields.get(detail_field_id)
                record_id = str(record_ids[index] if index < len(record_ids) else "")
            else:
                fields = row.get("fields") or {}
                source_value = fields.get("原文URL")
                cover_value = fields.get(GALLERY_COVER_FIELD) or fields.get(cover_id)
                detail_value = fields.get("详情文档") or fields.get(detail_field_id)
                record_id = str(row.get("record_id") or row.get("_record_id") or "")
            source = canonical_source_url(str(source_value or ""))
            if source and record_id:
                covers = _cover_attachment_rows(cover_value)
                indexed[source] = {
                    "record_id": record_id,
                    # Only a single attachment counts as a finished cover. Multiples
                    # must re-enter replace so stale appends can be cleared.
                    "has_cover": len(covers) == 1,
                    "cover_count": len(covers),
                    "detail_doc_url": _detail_doc_url(detail_value),
                }
        if not data.get("has_more"):
            break
        if not rows:
            raise RuntimeError("Feishu Base pagination returned an empty page")
        offset += len(rows)
    return indexed


def _detail_doc_url(value: Any) -> str:
    """Extract a reusable Docx URL from Base's URL/link cell variants.

    Feishu Base often returns URL cells as markdown links like
    ``[https://.../docx/xxx](https://.../docx/xxx)``.  Docs APIs only accept a
    bare URL or document token, so callers must normalize first.
    """
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return ""
        md = re.search(r"\]\((https?://[^)\s]+)\)", text)
        if md:
            return md.group(1).strip()
        md_title = re.search(r"\[(https?://[^\]\s]+)\]\(", text)
        if md_title:
            return md_title.group(1).strip()
        bare = re.search(r"(https?://[^\s\]\)]+/docx/[A-Za-z0-9]+)", text)
        if bare:
            return bare.group(1).strip()
        if text.startswith("http://") or text.startswith("https://"):
            trail = ")]}>" + '"' + "'"
            return text.split()[0].strip().rstrip(trail)
        return text
    if isinstance(value, dict):
        for key in ("url", "link", "text"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return _detail_doc_url(candidate)
        return ""
    if isinstance(value, list):
        for item in value:
            url = _detail_doc_url(item)
            if url:
                return url
    return ""


def _is_missing_document_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return "invalid document_id" in message or "document not found" in message


def _ensure_cover(
    run_path: Path, item_id: str, record_id: str, source_url: str, category: str, region_tags: list[str],
    content_anchors: list[str], prior_cover: Any, has_remote_cover: bool, base_token: str, table_id: str, used_commons_titles: set[str],
    *, force_regenerate: bool = False, cover_field_id: str | None = None,
) -> dict[str, Any] | None:
    """Upload a cover unless a non-forced existing cover already wins."""
    cached_error: Exception | None = None
    field_id = cover_field_id or "<unresolved>"
    if not force_regenerate:
        if has_remote_cover:
            return prior_cover if isinstance(prior_cover, dict) else {"strategy": "existing"}
        # A local published ledger describes the intended cover, not proof that
        # the current Base attachment cell still contains it.  In particular,
        # rebuilding a monthly table deletes every attachment.  Re-upload (or
        # regenerate) whenever the remote record has no cover.
        cached = next(
            (path for suffix in (".jpg", ".jpeg", ".png", ".webp", ".img")
             if (path := (run_path / "covers" / item_id).with_suffix(suffix)).is_file()
             and path.stat().st_size >= 1_000),
            None,
        )
        if cached is not None:
            try:
                _replace_cover_attachment(
                    base_token, table_id, record_id,
                    cover_field_id or resolve_cover_field_id(base_token, table_id), cached,
                    existing_attachments=None,
                )
                return prior_cover if isinstance(prior_cover, dict) else {"strategy": "cached"}
            except (OSError, RuntimeError) as exc:
                # A stale local image must not prevent the deterministic
                # source/Commons resolver below from trying a fresh asset.
                cached_error = exc
    try:
        field_id = cover_field_id or resolve_cover_field_id(base_token, table_id)
        asset, image = download_resolved_cover(
            source_url, category, run_path / "covers" / item_id,
            content_anchors=content_anchors, region_tags=region_tags, excluded_titles=used_commons_titles,
            skip_original=force_regenerate,
        )
        # Always let _replace_cover_attachment re-read the remote cell so stale
        # covers are cleaned even when callers thought the field was empty.
        _replace_cover_attachment(
            base_token, table_id, record_id, field_id, image,
            existing_attachments=None,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, CoverDownloadError) and str(exc).startswith("Wikimedia Commons cover resolution exceeded "):
            strategy, reason = "skipped_commons_timeout", str(exc)
        elif isinstance(exc, ValueError) and str(exc) == "no usable original or Wikimedia Commons cover":
            strategy, reason = "skipped_no_usable_cover", str(exc)
        else:
            # One image timeout/upload glitch must not abort the whole day.  Publish
            # keeps the Docx/Base row and records a cover skip for later repair.
            strategy = "skipped_cover_error"
            reason = (
                f"cover upload failed: item_id={item_id} source_url={source_url} "
                f"table_id={table_id} cover_field_id={cover_field_id or field_id}: {exc}"
            )
            if cached_error is not None:
                reason += f"; cached cover attempt also failed: {cached_error}"
            reason = reason[:800]
        # Soft-skip must not leave a stale remote cover behind: validation treats a
        # leftover attachment as real content and can fail the day on hash collisions.
        try:
            field_id = cover_field_id or resolve_cover_field_id(base_token, table_id)
            live = _record_cover_attachments(base_token, table_id, record_id, field_id)
            tokens = _cover_attachment_tokens(live)
            if tokens:
                _remove_cover_tokens(base_token, table_id, record_id, field_id, tokens)
        except (OSError, RuntimeError) as clear_exc:
            reason = f"{reason}; failed to clear stale cover: {clear_exc}"[:800]
        return {"strategy": strategy, "reason": reason}
    return asset.ledger()


def _cover_attachment_rows(value: Any) -> list[dict[str, Any]]:
    """Normalize attachment cell values into dict rows with file tokens."""
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict) and row.get("file_token")]


def _cover_attachment_tokens(rows: list[dict[str, Any]] | None) -> list[str]:
    return [
        str(row.get("file_token") or "")
        for row in (rows or [])
        if isinstance(row, dict) and row.get("file_token")
    ]


def _remove_cover_tokens(
    base_token: str, table_id: str, record_id: str, cover_field_id: str, tokens: list[str] | set[str],
) -> None:
    removable = sorted({token for token in tokens if token})
    if not removable:
        return
    _lark([
        "base", "+record-remove-attachment", "--as", "user", "--base-token", base_token,
        "--table-id", table_id, "--record-id", record_id, "--field-id", cover_field_id,
        *sum((["--file-token", token] for token in removable), []), "--yes",
    ])


def _wait_cover_attachments(
    base_token: str, table_id: str, record_id: str, cover_field_id: str,
    *, predicate, attempts: int = 6, sleep_s: float = 0.5,
) -> list[dict[str, Any]]:
    """Poll attachment cell until predicate matches or attempts are exhausted."""
    last: list[dict[str, Any]] = []
    for attempt in range(attempts):
        last = _record_cover_attachments(base_token, table_id, record_id, cover_field_id)
        if predicate(last):
            return last
        if attempt + 1 < attempts:
            time.sleep(sleep_s)
    return last


def _replace_cover_attachment(
    base_token: str, table_id: str, record_id: str, cover_field_id: str, image: Path,
    *, existing_attachments: list[dict[str, Any]] | None = None,
    poll_attempts: int = 6, poll_sleep_s: float = 0.5,
) -> None:
    """Clear the cover cell, upload one image, and prove exactly one remains.

    Feishu attachment upload is append-only. Publish used to upload first and then
    delete old tokens, but eventual consistency often left count=2 on the next
    read. Clearing first, then uploading, plus short poll/retry after delete is
    the durable path observed against live Base records.
    """
    live_before = _record_cover_attachments(base_token, table_id, record_id, cover_field_id)
    stale_tokens = set(_cover_attachment_tokens(live_before)) | set(
        _cover_attachment_tokens(list(existing_attachments or []))
    )
    if stale_tokens:
        _remove_cover_tokens(base_token, table_id, record_id, cover_field_id, stale_tokens)
        cleared = _wait_cover_attachments(
            base_token, table_id, record_id, cover_field_id,
            predicate=lambda rows: not _cover_attachment_tokens(rows),
            attempts=poll_attempts, sleep_s=poll_sleep_s,
        )
        remaining = _cover_attachment_tokens(cleared)
        if remaining:
            _remove_cover_tokens(base_token, table_id, record_id, cover_field_id, remaining)
            cleared = _wait_cover_attachments(
                base_token, table_id, record_id, cover_field_id,
                predicate=lambda rows: not _cover_attachment_tokens(rows),
                attempts=poll_attempts, sleep_s=poll_sleep_s,
            )
            remaining = _cover_attachment_tokens(cleared)
            if remaining:
                raise RuntimeError(
                    f"could not clear cover attachments before upload: record={record_id} count={len(remaining)}"
                )

    _lark([
        "base", "+record-upload-attachment", "--as", "user", "--base-token", base_token,
        "--table-id", table_id, "--record-id", record_id, "--field-id", cover_field_id,
        "--file", os.path.relpath(image, Path.cwd()),
    ])
    final = _wait_cover_attachments(
        base_token, table_id, record_id, cover_field_id,
        predicate=lambda rows: len(_cover_attachment_tokens(rows)) == 1,
        attempts=poll_attempts, sleep_s=poll_sleep_s,
    )
    tokens = _cover_attachment_tokens(final)
    if len(tokens) > 1:
        keep = tokens[-1]
        _remove_cover_tokens(
            base_token, table_id, record_id, cover_field_id,
            [token for token in tokens if token != keep],
        )
        final = _wait_cover_attachments(
            base_token, table_id, record_id, cover_field_id,
            predicate=lambda rows: len(_cover_attachment_tokens(rows)) == 1,
            attempts=poll_attempts, sleep_s=poll_sleep_s,
        )
        tokens = _cover_attachment_tokens(final)
    if not tokens:
        raise RuntimeError(f"missing cover attachment after upload: record={record_id}")
    if len(tokens) > 1:
        raise RuntimeError(
            f"multiple cover attachments after replacement: record={record_id} count={len(tokens)}"
        )


def _record_cover_attachments(
    base_token: str, table_id: str, record_id: str, cover_field_id: str,
) -> list[dict[str, Any]]:
    response = _lark([
        "base", "+record-get", "--as", "user", "--base-token", base_token,
        "--table-id", table_id, "--record-id", record_id, "--format", "json",
    ])
    data = response.get("data") or {}
    rows = data.get("data") or []
    if rows and isinstance(rows[0], list):
        fields = dict(zip(data.get("field_id_list") or [], rows[0]))
        value = fields.get(cover_field_id) or []
        return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []
    record = data.get("record") or ((data.get("records") or [{}])[0])
    fields = record.get("fields") or {}
    value = fields.get(GALLERY_COVER_FIELD) or fields.get(cover_field_id) or []
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _daily_remote_records(
    base_token: str, table_id: str, cover_field_id: str, daily_date: str,
) -> list[dict[str, Any]]:
    response = _lark([
        "base", "+record-list", "--as", "user", "--base-token", base_token,
        "--table-id", table_id,
        "--filter-json", '{"logic":"and","conditions":[["发布日期","==","ExactDate(' + daily_date + ')"]]}',
        "--limit", "200", "--format", "json",
    ])
    data = response.get("data") or {}
    rows = data.get("data") or data.get("records") or []
    record_ids = data.get("record_id_list") or []
    field_ids = data.get("field_id_list") or []
    source_field_id = _field_id_by_name(base_token, table_id, "原文URL")
    detail_field_id = _field_id_by_name(base_token, table_id, "详情文档")
    decoded = []
    for index, row in enumerate(rows):
        if isinstance(row, list):
            fields = dict(zip(field_ids, row))
            record_id = str(record_ids[index] if index < len(record_ids) else "")
            source = fields.get(source_field_id) or fields.get("原文URL")
            cover = fields.get(cover_field_id) or fields.get(GALLERY_COVER_FIELD) or []
            detail_doc = fields.get(detail_field_id) or fields.get("详情文档")
        else:
            fields = row.get("fields") or {}
            record_id = str(row.get("record_id") or row.get("_record_id") or "")
            source = fields.get("原文URL") or fields.get(source_field_id)
            cover = fields.get(GALLERY_COVER_FIELD) or fields.get(cover_field_id) or []
            detail_doc = fields.get("详情文档") or fields.get(detail_field_id)
        decoded.append({
            "record_id": record_id,
            "url": canonical_source_url(str(source or "")),
            "cover": cover,
            "detail_doc_url": _detail_doc_url(detail_doc),
        })
    return decoded


def reconcile_daily_remote_records(
    run_path: Path, base_token: str, table_id: str, cover_field_id: str, daily_date: str,
    *, expected_urls: set[str], date_folder_node_token: str | None = None,
) -> dict[str, int | str]:
    """Remove same-day remote rows outside the current publish queue.

    The snapshot is written before any deletion and updated after each delete,
    so an interrupted reconciliation remains auditable and resumable.
    """
    rows = _daily_remote_records(base_token, table_id, cover_field_id, daily_date)
    stale = [row for row in rows if row.get("url") and row["url"] not in expected_urls]
    stale_doc_nodes: dict[str, dict[str, Any]] = {}
    wiki_space_id = ""
    if date_folder_node_token:
        wiki_space_id = _wiki_space_id(date_folder_node_token)
        stale_doc_nodes = {
            str(node.get("obj_token") or ""): node
            for node in _list_wiki_children(wiki_space_id, date_folder_node_token)
            if str(node.get("obj_type") or "") == "docx"
        }
        for row in stale:
            document_token = _detail_doc_token(str(row.get("detail_doc_url") or ""))
            node = stale_doc_nodes.get(document_token)
            if node:
                row["detail_doc_node_token"] = str(node.get("node_token") or "")
    snapshot_path = run_path / "publish_reconciliation.json"
    snapshot: dict[str, Any] = {
        "date": daily_date,
        "table_id": table_id,
        "expected_urls": sorted(expected_urls),
        "stale_records": stale,
        "deleted_record_ids": [],
        "deleted_detail_doc_node_tokens": [],
        "status": "planned",
    }
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        for row in stale:
            detail_doc_node_token = str(row.get("detail_doc_node_token") or "")
            if detail_doc_node_token:
                _lark([
                    "wiki", "+node-delete", "--as", "user", "--space-id", wiki_space_id,
                    "--node-token", detail_doc_node_token, "--obj-type", "wiki", "--yes", "--format", "json",
                ])
                snapshot["deleted_detail_doc_node_tokens"].append(detail_doc_node_token)
                snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _lark([
                "base", "+record-delete", "--as", "user", "--base-token", base_token,
                "--table-id", table_id, "--record-id", str(row["record_id"]), "--yes", "--format", "json",
            ])
            snapshot["deleted_record_ids"].append(str(row["record_id"]))
            snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        snapshot["status"] = "failed"
        snapshot["error"] = str(exc)
        snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise
    snapshot["status"] = "completed"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"date": daily_date, "stale": len(stale), "deleted": len(snapshot["deleted_record_ids"])}


def _detail_doc_token(value: str) -> str:
    match = re.search(r"/docx/([A-Za-z0-9]+)", _detail_doc_url(value))
    return match.group(1) if match else ""


def _attachment_sha256(
    base_token: str, table_id: str, record_id: str, *, file_token: str,
) -> str:
    temp_root = Path("tmp") / "foi_publish_validation" / uuid.uuid4().hex
    temp_root.mkdir(parents=True, exist_ok=False)
    output = temp_root / "cover.bin"
    try:
        _lark([
            "base", "+record-download-attachment", "--as", "user", "--base-token", base_token,
            "--table-id", table_id, "--record-id", record_id, "--file-token", file_token,
            "--output", str(output), "--overwrite", "--format", "json",
        ])
        return hashlib.sha256(output.read_bytes()).hexdigest()
    finally:
        if output.exists():
            output.unlink()
        if temp_root.exists():
            temp_root.rmdir()


def _validate_published_day(
    base_token: str, table_id: str, cover_field_id: str, daily_date: str,
    *, expected_urls: set[str], allowed_missing_cover_record_ids: set[str] | None = None,
) -> None:
    """Fail publish unless the live daily gallery exactly matches its canonical queue."""
    rows = _daily_remote_records(base_token, table_id, cover_field_id, daily_date)
    allowed_missing_cover_record_ids = allowed_missing_cover_record_ids or set()
    errors = []
    actual_urls = {row["url"] for row in rows if row.get("url")}
    unexpected = sorted(actual_urls - expected_urls)
    missing = sorted(expected_urls - actual_urls)
    if unexpected:
        errors.append(f"unexpected records: {unexpected}")
    if missing:
        errors.append(f"missing records: {missing}")
    hashes: dict[str, list[str]] = {}
    for row in rows:
        covers = [cover for cover in (row.get("cover") or []) if isinstance(cover, dict)]
        if len(covers) != 1:
            if not covers:
                if row["record_id"] not in allowed_missing_cover_record_ids:
                    errors.append(f"missing cover attachment: record={row['record_id']} count=0")
            else:
                errors.append(f"multiple cover attachments: record={row['record_id']} count={len(covers)}")
            continue
        token = str(covers[0].get("file_token") or "")
        if not token:
            errors.append(f"missing cover token: record={row['record_id']}")
            continue
        digest = _attachment_sha256(base_token, table_id, row["record_id"], file_token=token)
        hashes.setdefault(digest, []).append(row["record_id"])
    collisions = [record_ids for record_ids in hashes.values() if len(record_ids) > 1]
    if collisions:
        errors.append(f"duplicate cover content: {collisions}")
    if errors:
        raise ValueError("daily publish validation failed: " + "; ".join(errors))


def _cover_anchor_queries(detail: dict[str, Any]) -> list[str]:
    """Read evidence-backed image retrieval anchors from a detail artifact."""
    return [
        str(anchor.get("query") or "")
        for anchor in detail.get("cover_anchors") or []
        if isinstance(anchor, dict) and str(anchor.get("query") or "").strip()
    ]


def _monthly_used_commons_titles(workspace: Path, daily_date: str) -> set[str]:
    """Collect all locally receipted Commons titles already used in this month."""
    month = daily_date[:7]
    root = workspace / "data" / "daily_brief"
    used: set[str] = set()
    for day_dir in root.glob(f"{month}-*"):
        for path in [day_dir / "published.jsonl", *day_dir.glob("cover_backfill*.json"), *day_dir.glob("cover_backfill*.jsonl")]:
            if not path.is_file():
                continue
            try:
                rows = read_jsonl(path) if path.suffix == ".jsonl" else json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            for row in rows:
                cover = row.get("cover") if isinstance(row, dict) else None
                if isinstance(cover, dict) and cover.get("strategy") == "wikimedia_commons":
                    title = str(cover.get("title") or "").strip()
                    if title:
                        used.add(title)
    return used


def _list_views(base_token: str, table_id: str) -> list[dict[str, Any]]:
    response = _lark(["base", "+view-list", "--as", "user", "--base-token", base_token, "--table-id", table_id, "--limit", "200", "--format", "json"])
    return list((response.get("data") or {}).get("views") or [])


def _view_id(view: dict[str, Any]) -> str:
    value = str(view.get("id") or view.get("view_id") or "")
    if not value:
        raise RuntimeError("Feishu view is missing an ID")
    return value


def _created_view_id(response: dict[str, Any]) -> str | None:
    data = response.get("data") or {}
    views = data.get("views") or data.get("view_list") or []
    if views:
        return str((views[0] or {}).get("id") or (views[0] or {}).get("view_id") or "") or None
    view = data.get("view") or {}
    return str(view.get("id") or view.get("view_id") or "") or None


def _lark(args: list[str]) -> dict[str, Any]:
    failures = []
    for attempt in range(1, 4):
        try:
            completed = subprocess.run(["lark-cli", *args], text=True, capture_output=True, timeout=120, check=False)
        except subprocess.TimeoutExpired:
            failures.append(f"attempt {attempt}/3: timed out after 120s")
            continue
        raw = completed.stdout if completed.returncode == 0 else completed.stderr
        try:
            result = json.loads(raw)
        except json.JSONDecodeError:
            failures.append(f"attempt {attempt}/3: invalid JSON: {raw[-500:]}")
            continue
        if not completed.returncode and result.get("ok"):
            return result
        failures.append(f"attempt {attempt}/3: {(result.get('error') or {}).get('message') or raw[-500:]}")
    raise RuntimeError(f"lark-cli failed after 3 attempts: {' | '.join(failures)}")
