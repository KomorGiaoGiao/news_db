from __future__ import annotations

import argparse
from datetime import datetime
from urllib.parse import urlparse

from tools.common.jsonl import read_jsonl, write_jsonl


DATE_BASIS_EVENT = "event_date"
DATE_BASIS_PUBLISHED = "published_date"
DATE_BASIS_URL = "url_date"
DATE_BASIS_UNCLEAR = "unclear"


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y%m%dT%H%M%SZ", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def iso_date(value: str | None) -> str | None:
    parsed = parse_date(value)
    return parsed.date().isoformat() if parsed else None


def date_status(date_value: str | None, target_date: str) -> str:
    parsed = parse_date(date_value)
    target = parse_date(target_date)
    if not parsed or not target:
        return "unclear"
    delta_days = (parsed.date() - target.date()).days
    if delta_days == 0:
        return "target_date"
    if abs(delta_days) <= 3:
        return "nearby_context"
    return "date_mismatch"


def url_date(url: str | None) -> str | None:
    if not url:
        return None
    path = urlparse(url).path
    parts = [part for part in path.split("/") if part]
    for index in range(len(parts) - 2):
        year, month, day = parts[index : index + 3]
        if len(year) == 4 and len(month) in {1, 2} and len(day) in {1, 2}:
            parsed = parse_date(f"{year}-{month.zfill(2)}-{day.zfill(2)}")
            if parsed:
                return parsed.date().isoformat()
    return None


def source_dates(record: dict) -> dict:
    event_date = record.get("event_date") or record.get("occurred_at") or record.get("happened_at")
    published_date = record.get("published_date") or record.get("published_at") or record.get("created_at")
    url_seen_date = record.get("url_date") or url_date(record.get("source_url") or record.get("url"))
    return {
        "event_date": iso_date(event_date),
        "published_date": iso_date(published_date),
        "url_date": iso_date(url_seen_date),
    }


def validate_candidate_date(record: dict, target_date: str) -> dict:
    dates = source_dates(record)
    if dates["event_date"]:
        basis = DATE_BASIS_EVENT
        basis_date = dates["event_date"]
    elif dates["published_date"]:
        basis = DATE_BASIS_PUBLISHED
        basis_date = dates["published_date"]
    elif dates["url_date"]:
        basis = DATE_BASIS_URL
        basis_date = dates["url_date"]
    else:
        basis = DATE_BASIS_UNCLEAR
        basis_date = None

    status = date_status(basis_date, target_date)
    eligible = status == "target_date" and basis in {DATE_BASIS_EVENT, DATE_BASIS_PUBLISHED}
    confidence = "high" if basis == DATE_BASIS_EVENT and eligible else "medium" if basis == DATE_BASIS_PUBLISHED and eligible else "low"
    evidence = date_evidence(basis, basis_date)
    mismatch_reason = None
    if status == "nearby_context":
        mismatch_reason = f"{basis_label(basis)}接近目标日期，但不是目标日期"
    elif status == "date_mismatch":
        mismatch_reason = f"{basis_label(basis)}不是目标日期"
    elif status == "unclear":
        mismatch_reason = "没有可解析的事件日期、发布日期或 URL 日期"

    updated = dict(record)
    updated.update(
        {
            "target_date": target_date,
            "event_date": dates["event_date"],
            "published_date": dates["published_date"],
            "url_date": dates["url_date"],
            "date_basis": basis,
            "date_status": status,
            "date_confidence": confidence,
            "date_evidence": evidence,
            "eligible_for_daily_main": eligible,
            "date_mismatch_reason": mismatch_reason,
        }
    )
    return updated


def date_evidence(basis: str, value: str | None) -> str:
    if basis == DATE_BASIS_EVENT and value:
        return f"event_date={value}"
    if basis == DATE_BASIS_PUBLISHED and value:
        return f"published_date={value}"
    if basis == DATE_BASIS_URL and value:
        return f"url_date={value}"
    return "no date evidence"


def basis_label(basis: str) -> str:
    labels = {
        DATE_BASIS_EVENT: "事件日期",
        DATE_BASIS_PUBLISHED: "发布时间",
        DATE_BASIS_URL: "URL 日期",
        DATE_BASIS_UNCLEAR: "日期依据",
    }
    return labels.get(basis, basis)


def validate_research_dates(input_path: str, target_date: str, out: str) -> dict:
    records = [validate_candidate_date(record, target_date) for record in read_jsonl(input_path)]
    write_jsonl(out, records)
    return {
        "total": len(records),
        "eligible_for_daily_main": sum(1 for record in records if record["eligible_for_daily_main"]),
        "background_or_mismatch": sum(1 for record in records if not record["eligible_for_daily_main"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate research candidate dates for a strict daily brief.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    stats = validate_research_dates(args.input, args.date, args.out)
    print(
        " ".join(
            [
                f"total={stats['total']}",
                f"eligible_for_daily_main={stats['eligible_for_daily_main']}",
                f"background_or_mismatch={stats['background_or_mismatch']}",
                f"out={args.out}",
            ]
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
