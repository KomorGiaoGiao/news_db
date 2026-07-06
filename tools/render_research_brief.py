from __future__ import annotations

import argparse
import json
import re
from datetime import datetime

from tools.common.jsonl import read_jsonl
from tools.common.paths import ensure_parent


CATEGORY_HEADINGS = {
    "personnel_change": "人员与团队变动",
    "family_office_structure": "家办 / 家族企业结构变化",
    "ownership_control_change": "家办 / 家族企业结构变化",
    "family_business_succession": "传承与治理",
    "governance": "传承与治理",
    "family_dispute_inheritance": "家族纠纷与继承争议",
    "litigation_regulatory": "诉讼、监管与争议",
    "scandal_reputation": "诉讼、监管与争议",
    "trust_estate_structure": "信托、税务与财富结构",
    "tax_residency_citizenship": "税务居民、身份与跨境规划",
    "philanthropy_foundation": "慈善、基金会与影响力",
    "investment_allocation": "投资与配置动向",
    "regional_migration": "区域迁移与生态变化",
    "industry_infrastructure": "区域迁移与生态变化",
}

HEADING_ORDER = [
    "人员与团队变动",
    "家办 / 家族企业结构变化",
    "传承与治理",
    "家族纠纷与继承争议",
    "信托、税务与财富结构",
    "税务居民、身份与跨境规划",
    "慈善、基金会与影响力",
    "诉讼、监管与争议",
    "投资与配置动向",
    "区域迁移与生态变化",
]

DATE_STATUS_LABELS = {
    "target_date": "目标日期",
    "nearby_context": "背景线索",
    "date_mismatch": "日期不匹配",
    "unclear": "日期不清",
}

DATE_BASIS_LABELS = {
    "event_date": "事件日期",
    "published_date": "发布时间",
    "url_date": "URL 日期",
    "unclear": "日期不清",
}

RISK_CATEGORIES = {"litigation_regulatory", "scandal_reputation", "family_dispute_inheritance"}


def _format_date_label(date_value: str) -> str:
    try:
        parsed = datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError:
        return date_value
    return f"{parsed.month}月{parsed.day}日"


def _format_full_date_label(date_value: str) -> str:
    try:
        parsed = datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError:
        return date_value
    return f"{parsed.year}年{parsed.month}月{parsed.day}日"


def _normalized_candidate(record: dict) -> dict:
    score = int(record.get("score") or 0)
    category = record.get("category") or "background_signal"
    risk_language_needed = bool(record.get("risk_language_needed")) or category in RISK_CATEGORIES
    what_happened = record.get("what_happened_zh") or record.get("what_happened") or record.get("summary_zh") or record.get("summary") or ""
    why_it_matters = record.get("why_it_matters_zh") or record.get("why_it_matters") or ""
    return {
        "title_zh": record.get("title_zh") or record.get("title") or "未命名线索",
        "category": category,
        "heading": CATEGORY_HEADINGS.get(category, "值得继续跟踪的线索"),
        "score": score,
        "editorial_gate_status": record.get("editorial_gate_status") or "",
        "date_status": record.get("date_status") or "unclear",
        "date_basis": record.get("date_basis") or "unclear",
        "event_date": record.get("event_date"),
        "published_date": record.get("published_date"),
        "url_date": record.get("url_date"),
        "date_confidence": record.get("date_confidence") or "low",
        "date_evidence": record.get("date_evidence") or "",
        "eligible_for_daily_main": bool(record.get("eligible_for_daily_main", record.get("date_status") == "target_date")),
        "date_mismatch_reason": record.get("date_mismatch_reason"),
        "evidence_level": record.get("evidence_level") or "D",
        "source_name": record.get("source_name") or "来源",
        "source_url": record.get("source_url") or "",
        "what_happened": what_happened,
        "why_it_matters": why_it_matters,
        "publishable_text": _is_publishable_text(what_happened) and (not why_it_matters or _is_publishable_text(why_it_matters)),
        "risk_language_needed": risk_language_needed,
    }


def load_candidates(input_path: str) -> list[dict]:
    return sorted(
        (_normalized_candidate(record) for record in read_jsonl(input_path)),
        key=lambda item: (item["score"], item["evidence_level"]),
        reverse=True,
    )


def render_markdown(candidates: list[dict], date_value: str) -> str:
    main_items = [
        item for item in candidates
        if item["score"] >= 7 and item["eligible_for_daily_main"] and item["publishable_text"]
    ]
    follow_items = [
        item for item in candidates
        if 5 <= item["score"] < 7 and item["eligible_for_daily_main"] and item["publishable_text"]
    ]
    background_items = [
        item for item in candidates
        if _should_render_background(item)
    ]
    excluded_count = max(0, len(candidates) - len(main_items) - len(follow_items) - len(background_items))
    full_date_label = _format_full_date_label(date_value)
    lines = [
        f"# 全球家办情报日报｜{full_date_label}",
        "",
        "## 执行摘要",
        "",
    ]
    if main_items:
        categories = sorted({item["heading"] for item in main_items})
        lines.append(f"- 本期保留 {len(main_items)} 条可进入对外正文的严格日期资讯，主要集中在{'、'.join(categories)}。")
        if follow_items:
            lines.append(f"- 另有 {len(follow_items)} 条达到跟踪价值但尚不足以作为主文的线索，放入观察池。")
        if excluded_count:
            lines.append(f"- {excluded_count} 条候选因日期、来源、正文质量或确认程度不足，仅保留在审计文件中，不进入日报正文。")
    else:
        lines.append("- 未形成可对外发布的正式主文；本文件只保留可追溯的搜索记录、背景线索和后续观察方向。")
        if excluded_count:
            lines.append(f"- 发现 {excluded_count} 条候选未满足目标日期、证据或中文正文要求，已留在审计文件中。")
    lines.append("")

    if main_items:
        lines.extend(["## 今日重点", ""])
        for index, item in enumerate(main_items, start=1):
            lines.extend(_render_item(item, index=index, compact=True))

    lines.extend(["## 分类观察", ""])
    has_category_section = False
    for heading in HEADING_ORDER:
        section_items = [item for item in main_items if item["heading"] == heading]
        if not section_items:
            continue
        has_category_section = True
        lines.extend([f"## {heading}", ""])
        for item in section_items:
            lines.extend(_render_item(item))
    if not has_category_section:
        lines.append("本期没有达到对外主文标准的分类资讯。")
        lines.append("")
    if follow_items:
        lines.extend(["## 值得继续跟踪的线索", ""])
        for item in follow_items:
            lines.extend(_render_item(item, background=True))
    if background_items:
        lines.extend(["## 精选背景观察", ""])
        for item in background_items:
            lines.extend(_render_item(item, background=True))
    sources = []
    seen_urls = set()
    for item in [*main_items, *follow_items, *background_items]:
        url = item["source_url"]
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        sources.append((item["source_name"], url))
    lines.extend(["## 来源与证据说明", ""])
    lines.append("证据等级沿用内部研究口径：A 为官方、法院或监管文件；B 为高可信媒体或权威行业源；C 为多源交叉佐证；D 为单一未确认报道；E 为社交或匿名线索。")
    lines.append("")
    if sources:
        for name, url in sources:
            lines.append(f"- [{name}]({url})")
    else:
        lines.append("暂无可追溯来源。")
    return "\n".join(lines).rstrip() + "\n"


def _render_item(item: dict, index: int | None = None, compact: bool = False, background: bool = False) -> list[str]:
    title_prefix = f"{index}. " if index is not None else ""
    heading_level = "###"
    date_status = DATE_STATUS_LABELS.get(item["date_status"], item["date_status"])
    lines = [
        f"{heading_level} {title_prefix}{item['title_zh']}",
        "",
        f"**要点**：{_zh_body_text(item['what_happened'], '事件摘要')}",
        "",
    ]
    if item["why_it_matters"]:
        lines.extend([f"**为什么值得关注**：{_zh_body_text(item['why_it_matters'], '情报意义')}", ""])
    if item["risk_language_needed"]:
        lines.extend(["敏感表述：据报道，相关说法仍需以法院、监管或官方文件确认为准。", ""])
    if background:
        lines.append(f"**处理口径**：{_background_disposition(item)}。")
    else:
        lines.append(f"**证据与日期**：{_evidence_date_sentence(item, date_status)}。")
    lines.append("")
    lines.append(f"**来源**：[{item['source_name']}]({item['source_url']})" if item["source_url"] else f"**来源**：{item['source_name']}")
    lines.append("")
    return lines


def _zh_body_text(text: str, field_label: str) -> str:
    if not text:
        return "暂无事件摘要。" if field_label == "事件摘要" else ""
    if _looks_like_english_body(text):
        return f"{field_label}：英文摘要未进入正式正文；请补写中文表述后再作为正式日报发布。"
    return text


def _is_publishable_text(text: str) -> bool:
    if not text:
        return False
    if "英文摘要未进入正式正文" in text or "请补写中文表述" in text:
        return False
    return not _looks_like_english_body(text)


def _should_render_background(item: dict) -> bool:
    if not item["publishable_text"]:
        return False
    if item["eligible_for_daily_main"]:
        return False
    if item["date_status"] == "unclear":
        return False
    status = str(item["editorial_gate_status"] or "").lower()
    if status in {"background_curated", "observe_curated", "research_observation_curated"}:
        return True
    return status == "background" and item["score"] >= 5


def _looks_like_english_body(text: str) -> bool:
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = re.findall(r"[A-Za-z]{3,}", text)
    if cjk_count >= 6:
        return False
    return len(latin_words) >= 6


def _date_detail(item: dict) -> str:
    if item.get("date_basis") == "event_date" and item.get("event_date"):
        return f"事件日期 {item['event_date']}"
    if item.get("date_basis") == "published_date" and item.get("published_date"):
        return f"发布时间 {item['published_date']}"
    if item.get("date_basis") == "url_date" and item.get("url_date"):
        return f"URL 日期 {item['url_date']}"
    return DATE_BASIS_LABELS.get(item.get("date_basis"), item.get("date_basis") or "日期不清")


def _evidence_date_sentence(item: dict, date_status: str) -> str:
    parts = [f"证据等级 {item['evidence_level']}", date_status, _date_detail(item)]
    if item["date_evidence"]:
        parts.append(item["date_evidence"])
    return "；".join(part for part in parts if part)


def _background_disposition(item: dict) -> str:
    parts = [DATE_STATUS_LABELS.get(item["date_status"], item["date_status"]), _date_detail(item)]
    if item["date_evidence"]:
        parts.append(item["date_evidence"])
    if item["date_mismatch_reason"]:
        parts.append(item["date_mismatch_reason"])
    else:
        parts.append(f"证据等级 {item['evidence_level']}，暂不进入正式主文")
    return "；".join(part for part in parts if part)


def render_research_brief(input_path: str, date_value: str, out: str, output_format: str = "markdown") -> dict:
    candidates = load_candidates(input_path)
    kept_count = len(
        [
            item for item in candidates
            if item["publishable_text"] and (item["eligible_for_daily_main"] or _should_render_background(item))
        ]
    )
    payload = {"date": date_value, "candidate_count": len(candidates), "kept_count": kept_count}
    if output_format == "json":
        content = json.dumps({"metadata": payload, "candidates": candidates}, ensure_ascii=False, indent=2)
    else:
        content = render_markdown(candidates, date_value)
    ensure_parent(out).write_text(content, encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Chinese research brief from candidate JSONL.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    args = parser.parse_args()
    payload = render_research_brief(args.input, args.date, args.out, args.format)
    print(f"brief={args.out} candidates={payload['candidate_count']} kept={payload['kept_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
