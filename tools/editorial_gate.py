from __future__ import annotations

import argparse

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.text import normalize_space


MAIN_SCORE_THRESHOLD = 6
BACKGROUND_CATEGORIES = {"background_signal"}
GENERIC_VIEWPOINT_CATEGORIES = {"investment_allocation"}

LISTING_TERMS = [
    "event",
    "forum",
    "conference",
    "webinar",
    "summit",
    "awards",
    "award",
    "ranking",
    "top 50",
    "roundup",
    "digest",
    "homepage",
    "who's moving where",
    "media releases",
    "litigation releases",
    "page fetch returned 403",
    "weak background signal",
    "活动",
    "会议",
    "论坛",
    "奖项",
    "榜单",
    "汇总",
]

GENERIC_VIEWPOINT_TERMS = [
    "outlook",
    "view",
    "views",
    "commentary",
    "picks",
    "high conviction",
    "portfolio",
    "portfolios",
    "advisory push",
    "advising",
    "allocation",
    "market",
    "cio picks",
    "private bank is advising",
    "uhnw clients to consider",
    "concentration risks",
    "观点",
    "配置观点",
    "组合",
]

MARKETING_TERMS = [
    "launches tax dashboard",
    "strategic partnership",
    "product",
    "solution",
    "platform launch",
    "announces partnership",
    "营销",
    "产品",
    "合作稿",
]


def apply_editorial_gate(input_path: str, out: str) -> dict:
    records = [editorial_decision(record) for record in read_jsonl(input_path)]
    write_jsonl(out, records)
    return {
        "total": len(records),
        "editorial_main": sum(1 for record in records if record["eligible_for_daily_main"]),
        "editorial_background": sum(1 for record in records if not record["eligible_for_daily_main"]),
    }


def editorial_decision(record: dict) -> dict:
    updated = dict(record)
    date_eligible = bool(record.get("eligible_for_daily_main"))
    reasons = editorial_rejection_reasons(record, date_eligible)
    keep_main = date_eligible and not reasons
    updated["date_eligible_for_daily_main"] = date_eligible
    updated["eligible_for_daily_main"] = keep_main
    updated["editorial_gate_status"] = "main" if keep_main else "background"
    updated["editorial_gate_reason"] = "passes editorial hard gate" if keep_main else "; ".join(reasons)
    if not keep_main and not updated.get("date_mismatch_reason"):
        updated["date_mismatch_reason"] = updated["editorial_gate_reason"]
    return updated


def editorial_rejection_reasons(record: dict, date_eligible: bool) -> list[str]:
    reasons: list[str] = []
    category = record.get("category") or "background_signal"
    score = int(record.get("score") or 0)
    text = _record_text(record)
    source_url = str(record.get("source_url") or record.get("url") or "").lower()
    combined = f"{text} {source_url}"

    if not date_eligible:
        reasons.append("date gate failed")
    if category in BACKGROUND_CATEGORIES:
        reasons.append("background_signal category cannot enter main")
    if score < MAIN_SCORE_THRESHOLD:
        reasons.append(f"score below main threshold ({score} < {MAIN_SCORE_THRESHOLD})")
    if contains_any(combined, LISTING_TERMS):
        reasons.append("activity/listing page or roundup/list item")
    if contains_any(combined, GENERIC_VIEWPOINT_TERMS) and not contains_any(combined, CONCRETE_EVENT_TERMS):
        reasons.append("generic allocation/viewpoint, not concrete event")
    if contains_any(combined, MARKETING_TERMS):
        reasons.append("marketing/product/partnership item")
    return reasons


def _record_text(record: dict) -> str:
    return normalize_space(
        " ".join(
            str(record.get(key) or "")
            for key in ("title_zh", "title", "what_happened", "why_it_matters", "source_name")
        )
    ).lower()


def contains_any(text: str, terms: list[str]) -> bool:
    lowered = text.lower()
    return any(term.lower() in lowered for term in terms)


CONCRETE_EVENT_TERMS = [
    "appointed",
    "appoints",
    "joined",
    "joins",
    "hired",
    "hire",
    "acquired",
    "acquires",
    "merged",
    "opened",
    "launched office",
    "steps down",
    "resigns",
    "named",
    "任命",
    "加入",
    "收购",
    "开设",
    "辞任",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply editorial hard gate after date validation.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    stats = apply_editorial_gate(args.input, args.out)
    print(
        " ".join(
            [
                f"total={stats['total']}",
                f"editorial_main={stats['editorial_main']}",
                f"editorial_background={stats['editorial_background']}",
                f"out={args.out}",
            ]
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
