from __future__ import annotations

import argparse
import json

from tools.common.db import connect, initialize_database
from tools.common.paths import ensure_parent


SENSITIVE_MODES = {"none", "reviewed_only", "all_with_warnings"}
RISK_TYPES = {"lawsuit", "regulatory_action", "sanction", "reputation_risk", "scandal_allegation", "fraud"}
INVESTMENT_TYPES = {"investment", "acquisition", "disposal", "financing", "ownership_change"}


def _loads(value: str | None) -> list:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _include_event(event: dict, include_sensitive: str) -> bool:
    if not event["is_sensitive"]:
        return True
    if include_sensitive == "none":
        return False
    if include_sensitive == "reviewed_only":
        return event["review_status"] in {"reviewed", "auto_accepted"}
    return True


def build_profile_data(entity_id: str, db: str, include_sensitive: str) -> dict:
    initialize_database(db)
    with connect(db) as conn:
        entity = conn.execute(
            """
            SELECT entity_id, name, entity_type, aliases_json, countries_json, first_seen_at,
                   last_seen_at, confidence
            FROM entities
            WHERE entity_id = ?
            """,
            (entity_id,),
        ).fetchone()
        if not entity:
            raise ValueError(f"entity not found: {entity_id}")
        rows = conn.execute(
            """
            SELECT e.event_id, e.event_type, e.event_date, e.title, e.summary, e.evidence_level,
                   e.confidence, e.sensitivity, e.is_sensitive, e.review_status, ee.role
            FROM events e
            JOIN event_entities ee ON ee.event_id = e.event_id
            WHERE ee.entity_id = ?
            ORDER BY COALESCE(e.event_date, e.created_at), e.event_id
            """,
            (entity_id,),
        ).fetchall()
        included_event_ids: set[str] = set()
        events: list[dict] = []
        for row in rows:
            event = {
                "event_id": row[0],
                "event_type": row[1],
                "event_date": row[2],
                "title": row[3],
                "summary": row[4],
                "evidence_level": row[5],
                "confidence": row[6],
                "sensitivity": row[7],
                "is_sensitive": bool(row[8]),
                "review_status": row[9],
                "role": row[10],
                "source_urls": [url_row[0] for url_row in conn.execute("SELECT url FROM event_sources WHERE event_id = ?", (row[0],))],
            }
            if _include_event(event, include_sensitive):
                events.append(event)
                included_event_ids.add(event["event_id"])
        people_rows = conn.execute(
            """
            SELECT p.entity_id, p.name, ee.role, ee.event_id
            FROM event_entities target
            JOIN event_entities ee ON ee.event_id = target.event_id
            JOIN entities p ON p.entity_id = ee.entity_id
            WHERE target.entity_id = ?
              AND p.entity_type = 'person'
              AND p.entity_id != ?
            ORDER BY p.name, ee.role, ee.event_id
            """,
            (entity_id, entity_id),
        ).fetchall()
    investment_events = [event for event in events if event["event_type"] in INVESTMENT_TYPES]
    risk_events = [event for event in events if event["event_type"] in RISK_TYPES or event["sensitivity"] == "high"]
    people_map: dict[tuple[str, str], dict] = {}
    for person_id, name, role, event_id in people_rows:
        if event_id not in included_event_ids:
            continue
        key = (person_id, role)
        item = people_map.setdefault(
            key,
            {"entity_id": person_id, "name": name, "role": role, "event_ids": []},
        )
        item["event_ids"].append(event_id)
    people = list(people_map.values())
    source_urls = []
    for event in events:
        source_urls.extend(event["source_urls"])
    return {
        "entity": {
            "entity_id": entity[0],
            "name": entity[1],
            "entity_type": entity[2],
            "aliases": _loads(entity[3]),
            "countries": _loads(entity[4]),
            "first_seen_at": entity[5],
            "last_seen_at": entity[6],
            "confidence": entity[7],
        },
        "include_sensitive": include_sensitive,
        "people_summary": people,
        "events": events,
        "investment_timeline": investment_events,
        "risk_events": risk_events,
        "source_appendix": list(dict.fromkeys(source_urls)),
    }


def render_markdown(data: dict) -> str:
    entity = data["entity"]
    lines = [
        f"# {entity['name']}",
        "",
        "## 实体概览",
        "",
        f"- 类型：`{entity['entity_type']}`",
        f"- 国家/地区：{', '.join(entity['countries']) if entity['countries'] else '未知'}",
        f"- 别名：{', '.join(entity['aliases']) if entity['aliases'] else '暂无记录'}",
        f"- 置信度：{entity['confidence']:.2f}",
        "",
        "## 人物 / 关系摘要",
        "",
    ]
    if data["people_summary"]:
        for person in data["people_summary"]:
            lines.append(
                f"- **{person['name']}** 以 `{person['role']}` 身份出现在 {len(person['event_ids'])} 个事件中："
                + ", ".join(person["event_ids"])
            )
    else:
        lines.append("暂无已关联的人物关系记录。")
    lines.extend(["", "## 投资事件时间线", ""])
    if data["investment_timeline"]:
        for event in data["investment_timeline"]:
            lines.append(f"- {event['event_date'] or '未注明日期'}：**{event['title']}** [{event['evidence_level']}]")
            lines.append(f"  {event['summary']}")
    else:
        lines.append("暂无投资事件记录。")
    lines.extend(["", "## 诉讼 / 监管风险", ""])
    if data["risk_events"]:
        for event in data["risk_events"]:
            warning = " 敏感信息，对外使用前必须人工复核。" if event["is_sensitive"] else ""
            lines.append(f"- {event['event_date'] or '未注明日期'}：**{event['title']}** [{event['evidence_level']}]。{warning}")
            lines.append(f"  {event['summary']}")
    else:
        lines.append("当前敏感信息模式下，暂无纳入的诉讼或监管风险事件。")
    lines.extend(["", "## 来源附录", ""])
    if data["source_appendix"]:
        for index, url in enumerate(data["source_appendix"], start=1):
            lines.append(f"{index}. {url}")
    else:
        lines.append("暂无来源 URL。")
    return "\n".join(lines) + "\n"


def build_profile(entity_id: str, db: str, include_sensitive: str, output_format: str, output: str) -> dict:
    if include_sensitive not in SENSITIVE_MODES:
        raise ValueError(f"invalid include_sensitive: {include_sensitive}")
    data = build_profile_data(entity_id, db, include_sensitive)
    content = json.dumps(data, ensure_ascii=False, indent=2) if output_format == "json" else render_markdown(data)
    ensure_parent(output).write_text(content, encoding="utf-8")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an entity profile report.")
    parser.add_argument("--entity-id", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--include-sensitive", choices=sorted(SENSITIVE_MODES), default="reviewed_only")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    build_profile(args.entity_id, args.db, args.include_sensitive, args.format, args.output)
    print(f"profile={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
