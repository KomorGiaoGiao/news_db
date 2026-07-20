"""Strict file contracts for the rebuilt family-office daily brief.

Every stage consumes and produces one of these records.  The contracts are
intentionally small: discovery finds URLs, fetching proves usable article
bodies, review proves the date and category, writing only edits approved
article text, structure extraction emits closed-vocabulary events/entities, and dedupe reviews day-level semantic/cover collisions.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


CATEGORIES = frozenset({
    "人员与团队变动", "家办 / 家族企业结构变化", "传承与治理", "家族纠纷与继承争议",
    "信托、税务与财富结构", "税务居民、身份与跨境规划", "慈善、基金会与影响力",
    "诉讼、监管与争议", "投资与配置动向", "区域迁移与生态变化", "其他家办相关资讯",
})


class ContractError(ValueError):
    """A record cannot proceed to the next daily-brief stage."""


def _required_text(row: dict[str, Any], name: str) -> str:
    value = row.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value.strip()


def _exact_fields(row: dict[str, Any], fields: set[str], label: str) -> None:
    if set(row) != fields:
        raise ContractError(f"{label} fields must be exactly {sorted(fields)}; got {sorted(row)}")


def _url(value: str, name: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ContractError(f"{name} must be an absolute http(s) URL")
    return value


def validate_discovery_url(row: dict[str, Any]) -> dict[str, Any]:
    """A raw URL discovered by one open-search worker."""
    _exact_fields(row, {"url", "title", "search_run"}, "discovery URL")
    _url(_required_text(row, "url"), "url")
    _required_text(row, "title")
    _required_text(row, "search_run")
    return row


def validate_article_body(row: dict[str, Any]) -> dict[str, Any]:
    """The fetch stage output, including a program-owned usability decision."""
    fields = {
        "url", "canonical_url", "source_name", "fetch_method", "raw_text", "body_status", "body_reason",
        "visible_date_text", "date_published", "date_evidence_type", "title_original",
    }
    _exact_fields(row, fields, "article body")
    _url(_required_text(row, "url"), "url")
    _url(_required_text(row, "canonical_url"), "canonical_url")
    for name in ("source_name", "fetch_method", "body_status", "body_reason", "title_original"):
        _required_text(row, name)
    if not isinstance(row["raw_text"], str):
        raise ContractError("raw_text must be a string")
    if row["body_status"] not in {"usable", "unusable"}:
        raise ContractError("body_status must be usable or unusable")
    if row["body_status"] == "usable" and not row["raw_text"].strip():
        raise ContractError("usable article body requires raw_text")
    if row["body_reason"] not in {
        "ok", "body_missing", "paywall_before_body", "body_mixed_with_recommendations", "not_an_article_body",
    }:
        raise ContractError("unknown body_reason")
    if row["body_status"] == "usable" and row["body_reason"] != "ok":
        raise ContractError("usable article body must have body_reason=ok")
    if row["body_status"] == "unusable" and row["body_reason"] == "ok":
        raise ContractError("unusable article body needs a rejection reason")
    for name in ("visible_date_text", "date_published", "date_evidence_type"):
        if row[name] is not None and not isinstance(row[name], str):
            raise ContractError(f"{name} must be string or null")
    return row


def validate_reviewed_article(row: dict[str, Any]) -> dict[str, Any]:
    """An article that is both usable and strictly published on the target date."""
    fields = {
        "item_id", "source_url", "source_name", "title_original", "published_date", "date_evidence",
        "category", "region_tags", "content_shape", "raw_text",
    }
    _exact_fields(row, fields, "reviewed article")
    for name in ("item_id", "source_name", "title_original", "published_date", "date_evidence", "content_shape", "raw_text"):
        _required_text(row, name)
    _url(_required_text(row, "source_url"), "source_url")
    if row["category"] not in CATEGORIES:
        raise ContractError("category is not in the 11-category taxonomy")
    if not isinstance(row["region_tags"], list) or not all(isinstance(value, str) and value for value in row["region_tags"]):
        raise ContractError("region_tags must be a non-empty string list")
    if row["content_shape"] not in {"具体事件", "趋势观察", "政策解读", "榜单 / 报告"}:
        raise ContractError("invalid content_shape")
    if len(row["published_date"]) != 10:
        raise ContractError("published_date must be YYYY-MM-DD")
    return row


ENTITY_TYPES = {
    "家族", "家族办公室", "家族企业", "投资机构", "被投公司", "财富管理机构", "专业服务机构",
    "人物", "基金会", "监管机构", "法院", "司法辖区", "政策 / 项目",
}
EVENT_TYPES = {
    "投资 / 融资", "人事任命 / 离职", "并购 / 整合", "设立 / 扩张", "服务 / 产品上线",
    "治理 / 传承安排", "信托 / 税务安排", "身份 / 跨境迁移", "慈善 / 影响力行动",
    "监管措施", "诉讼 / 争议程序", "区域生态变化",
}
EVENT_STATUSES = {"已宣布", "已完成", "进行中", "待确认"}
REGION_OPTIONS = {"中国内地", "香港", "新加坡", "美国", "英国", "瑞士", "欧洲", "中东", "阿联酋", "全球", "跨境"}
THEME_TAGS = {
    "家办治理", "传承", "信托", "税务", "跨境", "慈善", "监管合规", "诉讼争议", "投资配置",
    "私募股权", "风险投资", "房地产", "AI", "财富管理", "家办生态",
}
ACTION_TAGS = {
    "投资", "融资", "任命", "离职", "收购", "合并", "设立", "扩张", "推出", "迁移", "捐赠",
    "发布政策", "调查", "起诉", "和解", "判决", "上市", "退出",
}
SECTOR_OPTIONS = {
    "金融服务", "财富管理", "私募股权", "风险投资", "金融科技", "AI", "房地产", "医疗健康",
    "能源", "消费", "航天", "专业服务", "企业服务",
}
ASSET_CLASSES = {"私募股权", "风险投资", "公开市场", "基金", "私募信贷", "房地产", "对冲基金", "基础设施", "另类资产"}
ROUND_OPTIONS = {"Pre-seed", "Seed", "A轮", "B轮", "C轮及以后", "Growth", "战略投资", "基金募集", "未披露"}
CURRENCY_OPTIONS = {"USD", "CNY", "HKD", "SGD", "GBP", "EUR", "JPY", "AED", "CHF", "其他"}
AMOUNT_TYPES = {"投资额", "融资额", "基金规模", "估值", "管理规模", "捐赠额", "罚款 / 和解额", "其他"}
AMOUNT_PRECISIONS = {"确切金额", "约数", "区间", "未披露"}


def _optional_enum(value: Any, allowed: set[str], name: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ContractError(f"{name} must be string or null")
    text = value.strip()
    if text not in allowed:
        raise ContractError(f"invalid {name}: {text}")
    return text


def _string_list(value: Any, name: str, allowed: set[str] | None = None, *, allow_empty: bool = True) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ContractError(f"{name} must be a string list")
    items = [item.strip() for item in value]
    if not allow_empty and not items:
        raise ContractError(f"{name} must not be empty")
    if allowed is not None:
        bad = [item for item in items if item not in allowed]
        if bad:
            raise ContractError(f"invalid {name} values: {bad}")
    return items


def validate_entity(row: dict[str, Any]) -> dict[str, Any]:
    _exact_fields(row, {"name", "entity_type", "regions", "sectors", "family", "note"}, "entity")
    entity_type = _required_text(row, "entity_type")
    if entity_type not in ENTITY_TYPES:
        raise ContractError(f"invalid entity_type: {entity_type}")
    family = row.get("family")
    note = row.get("note")
    if family is None:
        family = ""
    if note is None:
        note = ""
    if not isinstance(family, str) or not isinstance(note, str):
        raise ContractError("family and note must be strings")
    return {
        "name": _required_text(row, "name"),
        "entity_type": entity_type,
        "regions": _string_list(row.get("regions"), "regions", REGION_OPTIONS, allow_empty=True),
        "sectors": _string_list(row.get("sectors"), "sectors", SECTOR_OPTIONS, allow_empty=True),
        "family": family.strip(),
        "note": note.strip(),
    }


def validate_event(row: dict[str, Any]) -> dict[str, Any]:
    fields = {
        "event_name", "event_type", "event_date", "event_status", "event_region", "theme_tags",
        "action_tags", "sector", "asset_class", "round", "amount_original", "currency", "amount_usd",
        "amount_type", "amount_precision", "fx_date", "core_entities", "object_entities",
    }
    _exact_fields(row, fields, "event")
    event_type = _required_text(row, "event_type")
    if event_type not in EVENT_TYPES:
        raise ContractError(f"invalid event_type: {event_type}")
    event_date = _required_text(row, "event_date")
    if len(event_date) != 10:
        raise ContractError("event_date must be YYYY-MM-DD")
    event_status = _required_text(row, "event_status")
    if event_status not in EVENT_STATUSES:
        raise ContractError(f"invalid event_status: {event_status}")
    core = row.get("core_entities")
    objects = row.get("object_entities")
    if not isinstance(core, list) or not core:
        raise ContractError("core_entities must be a non-empty list")
    if not isinstance(objects, list):
        raise ContractError("object_entities must be a list")
    amount_original = row.get("amount_original")
    amount_usd = row.get("amount_usd")
    for amount_name, amount in (("amount_original", amount_original), ("amount_usd", amount_usd)):
        if amount is not None and not isinstance(amount, (int, float)):
            raise ContractError(f"{amount_name} must be number or null")
    fx_date = row.get("fx_date")
    if fx_date not in (None, "") and (not isinstance(fx_date, str) or len(fx_date) != 10):
        raise ContractError("fx_date must be YYYY-MM-DD or null")
    return {
        "event_name": _required_text(row, "event_name"),
        "event_type": event_type,
        "event_date": event_date,
        "event_status": event_status,
        "event_region": _string_list(row.get("event_region"), "event_region", REGION_OPTIONS, allow_empty=True),
        "theme_tags": _string_list(row.get("theme_tags"), "theme_tags", THEME_TAGS, allow_empty=True),
        "action_tags": _string_list(row.get("action_tags"), "action_tags", ACTION_TAGS, allow_empty=True),
        "sector": _string_list(row.get("sector"), "sector", SECTOR_OPTIONS, allow_empty=True),
        "asset_class": _string_list(row.get("asset_class"), "asset_class", ASSET_CLASSES, allow_empty=True),
        "round": _optional_enum(row.get("round"), ROUND_OPTIONS, "round"),
        "amount_original": amount_original,
        "currency": _optional_enum(row.get("currency"), CURRENCY_OPTIONS, "currency"),
        "amount_usd": amount_usd,
        "amount_type": _optional_enum(row.get("amount_type"), AMOUNT_TYPES, "amount_type"),
        "amount_precision": _optional_enum(row.get("amount_precision"), AMOUNT_PRECISIONS, "amount_precision"),
        "fx_date": None if fx_date in (None, "") else fx_date,
        "core_entities": [validate_entity(item) for item in core],
        "object_entities": [validate_entity(item) for item in objects],
    }



DEDUPE_DECISIONS = frozenset({"keep", "suppress_semantic_duplicate"})
COVER_ACTIONS = frozenset({"keep", "regenerate"})


def validate_dedupe_decisions(payload: dict[str, Any], *, expected_date: str | None = None) -> dict[str, Any]:
    """Day-level semantic/cover dedupe decisions for one FOI run."""
    if not isinstance(payload, dict):
        raise ContractError("dedupe decisions must be a JSON object")
    _exact_fields(payload, {"date", "items"}, "dedupe decisions")
    date = _required_text(payload, "date")
    if expected_date is not None and date != expected_date:
        raise ContractError(f"dedupe date must equal run date {expected_date}")
    items = payload.get("items")
    if not isinstance(items, list):
        raise ContractError("dedupe items must be a list")
    seen: set[str] = set()
    keep_ids: set[str] = set()
    normalized_items: list[dict[str, Any]] = []
    for row in items:
        if not isinstance(row, dict):
            raise ContractError("each dedupe item must be an object")
        _exact_fields(
            row,
            {"item_id", "decision", "primary_item_id", "semantic_reason", "cover_action", "cover_reason"},
            "dedupe item",
        )
        item_id = _required_text(row, "item_id")
        if item_id in seen:
            raise ContractError(f"duplicate dedupe item_id: {item_id}")
        seen.add(item_id)
        decision = _required_text(row, "decision")
        if decision not in DEDUPE_DECISIONS:
            raise ContractError(f"invalid dedupe decision: {decision}")
        cover_action = _required_text(row, "cover_action")
        if cover_action not in COVER_ACTIONS:
            raise ContractError(f"invalid cover_action: {cover_action}")
        _required_text(row, "semantic_reason")
        _required_text(row, "cover_reason")
        primary = row.get("primary_item_id")
        if decision == "keep":
            if primary is not None:
                raise ContractError("keep item primary_item_id must be null")
            keep_ids.add(item_id)
            primary_out = None
        else:
            if not isinstance(primary, str) or not primary.strip():
                raise ContractError("suppress_semantic_duplicate requires primary_item_id")
            primary_out = primary.strip()
            if primary_out == item_id:
                raise ContractError("primary_item_id cannot equal item_id")
        normalized_items.append({
            "item_id": item_id,
            "decision": decision,
            "primary_item_id": primary_out,
            "semantic_reason": row["semantic_reason"].strip(),
            "cover_action": cover_action,
            "cover_reason": row["cover_reason"].strip(),
        })
    for row in normalized_items:
        if row["decision"] == "suppress_semantic_duplicate" and row["primary_item_id"] not in keep_ids:
            raise ContractError(
                f"primary_item_id {row['primary_item_id']!r} must reference a keep item"
            )
    return {"date": date, "items": normalized_items}


def validate_dedupe_against_slate(payload: dict[str, Any], slate: dict[str, Any]) -> dict[str, Any]:
    """Ensure decisions cover exactly the slate item ids for the day."""
    validated = validate_dedupe_decisions(payload, expected_date=str(slate.get("date") or ""))
    slate_ids = [str(row.get("item_id") or "") for row in slate.get("items") or []]
    if not all(slate_ids):
        raise ContractError("slate items require item_id")
    decision_ids = [row["item_id"] for row in validated["items"]]
    if sorted(decision_ids) != sorted(slate_ids):
        raise ContractError(
            "dedupe decisions must cover exactly the slate item_ids; "
            f"missing={sorted(set(slate_ids) - set(decision_ids))} "
            f"extra={sorted(set(decision_ids) - set(slate_ids))}"
        )
    return validated


def validate_event_structure(row: dict[str, Any]) -> dict[str, Any]:
    """Per-article structure extraction output."""
    _exact_fields(row, {"item_id", "source_url", "events"}, "event structure")
    events = row.get("events")
    if not isinstance(events, list):
        raise ContractError("events must be a list")
    if len(events) > 3:
        raise ContractError("events must contain at most 3 items")
    return {
        "item_id": _required_text(row, "item_id"),
        "source_url": _url(row["source_url"], "source_url"),
        "events": [validate_event(event) for event in events],
    }
