from __future__ import annotations

import argparse
import urllib.parse
from pathlib import Path

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import domain_from_url
from tools.common.time import utc_now_iso


def sec_company_search_url(query: str) -> str:
    return "https://www.sec.gov/edgar/search/?" + urllib.parse.urlencode({"q": query})


def companies_house_search_url(query: str) -> str:
    return "https://find-and-update.company-information.service.gov.uk/search?q=" + urllib.parse.quote_plus(query)


def opencorporates_search_url(query: str) -> str:
    return "https://opencorporates.com/companies?q=" + urllib.parse.quote_plus(query)


def exchange_announcements_search_url(query: str) -> str:
    return "https://www.google.com/search?" + urllib.parse.urlencode({"q": f"{query} exchange announcement filing"})


def regulatory_notices_search_url(query: str) -> str:
    return "https://www.google.com/search?" + urllib.parse.urlencode({"q": f"{query} regulator notice enforcement"})


def parse_official_document(url: str) -> dict | None:
    domain = domain_from_url(url)
    if domain.endswith("sec.gov") and ("/Archives/" in url or "/ixviewer/" in url):
        return {
            "source": "sec_edgar",
            "document_type": "sec_filing",
            "adapter_note": "SEC EDGAR filing document",
        }
    if domain == "find-and-update.company-information.service.gov.uk" and "/company/" in url:
        return {
            "source": "companies_house",
            "document_type": "companies_house_filing",
            "adapter_note": "Companies House company filing",
        }
    if domain.endswith("opencorporates.com") and "/companies/" in url:
        return {
            "source": "opencorporates",
            "document_type": "opencorporates_company_record",
            "adapter_note": "OpenCorporates company record",
        }
    if "exchange" in domain and ("/announcements/" in url or "/filings/" in url):
        return {
            "source": "exchange_announcements",
            "document_type": "exchange_announcement",
            "adapter_note": "Reserved exchange announcement document",
        }
    if domain.endswith(".gov") and any(part in url.lower() for part in ("enforcement", "notice", "sanction", "penalty")):
        return {
            "source": "regulatory_notices",
            "document_type": "regulatory_notice",
            "adapter_note": "Reserved regulator notice document",
        }
    return None


ADAPTERS = [
    ("sec_edgar", sec_company_search_url, "SEC EDGAR company and filing search"),
    ("companies_house", companies_house_search_url, "UK Companies House search"),
    ("opencorporates", opencorporates_search_url, "OpenCorporates company search"),
    ("exchange_announcements", exchange_announcements_search_url, "Reserved exchange announcement search"),
    ("regulatory_notices", regulatory_notices_search_url, "Reserved regulator notice search"),
]


def _event_query(event: dict, fallback: str) -> str:
    for key in ("family_office_name", "family_name", "title"):
        value = event.get(key)
        if value:
            return str(value)
    companies = event.get("companies") or []
    if companies:
        return str(companies[0])
    return fallback


def build_official_source_records(
    run_id: str,
    query: str,
    *,
    events_path: str | None = None,
    dry_run: bool = False,
) -> tuple[list[dict], list[dict]]:
    now = utc_now_iso()
    events = list(read_jsonl(events_path)) if events_path and Path(events_path).exists() else []
    query_items = [(None, query)] + [(event, _event_query(event, query)) for event in events]
    records: list[dict] = []
    for event, item_query in query_items:
        for source, url_builder, adapter_note in ADAPTERS:
            records.append(
                {
                    "run_id": run_id,
                    "event_id": event.get("event_id") if event else None,
                    "source": source,
                    "query": item_query,
                    "url": url_builder(item_query),
                    "evidence_level": "A",
                    "status": "candidate_search",
                    "adapter_note": adapter_note,
                    "official_document": False,
                    "document_type": None,
                    "created_at": now,
                }
            )
        if event:
            for url in event.get("source_urls", []):
                parsed = parse_official_document(url)
                if not parsed:
                    continue
                records.append(
                    {
                        "run_id": run_id,
                        "event_id": event.get("event_id"),
                        "source": parsed["source"],
                        "query": item_query,
                        "url": url,
                        "evidence_level": "A",
                        "status": "matched_document",
                        "adapter_note": parsed["adapter_note"],
                        "official_document": True,
                        "document_type": parsed["document_type"],
                        "created_at": now,
                    }
                )
    upgrades: list[dict] = []
    for event in events:
        event_records = [
            record
            for record in records
            if record.get("event_id") == event.get("event_id") and record.get("status") == "matched_document"
        ]
        if event_records and event.get("evidence_level") != "A":
            upgrades.append(
                {
                    "run_id": run_id,
                    "event_id": event.get("event_id"),
                    "from_evidence_level": event.get("evidence_level"),
                    "to_evidence_level": "A",
                    "status": "matched_document",
                    "official_source_count": len(event_records),
                    "reason": f"matched official documents found for {_event_query(event, query)}",
                }
            )
    return records, upgrades


def backfill_official_sources(
    run_id: str,
    query: str,
    out: str,
    report_out: str,
    dry_run: bool = False,
    events_path: str | None = None,
    upgrades_out: str | None = None,
) -> int:
    records, upgrades = build_official_source_records(run_id, query, events_path=events_path, dry_run=dry_run)
    write_jsonl(out, records)
    if upgrades_out:
        write_jsonl(upgrades_out, upgrades)
    lines = [
        f"# 官方来源补证 - {run_id}",
        "",
        f"查询词：{query}",
        "",
        f"候选来源数：{len(records)}",
        f"证据升级候选数：{len(upgrades)}",
        "",
    ]
    for record in records:
        event_suffix = f" for `{record['event_id']}`" if record.get("event_id") else ""
        lines.append(f"- [{record['source']}]{event_suffix} {record['url']}")
    if upgrades:
        lines.extend(["", "## 证据升级候选", ""])
        for upgrade in upgrades:
            lines.append(
                f"- `{upgrade['event_id']}` {upgrade['from_evidence_level']} -> {upgrade['to_evidence_level']}: {upgrade['reason']}"
            )
    ensure_parent(report_out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(records)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate official source backfill candidates.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--report-out", required=True)
    parser.add_argument("--events")
    parser.add_argument("--upgrades-out")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    count = backfill_official_sources(
        args.run_id,
        args.query,
        args.out,
        args.report_out,
        args.dry_run,
        events_path=args.events,
        upgrades_out=args.upgrades_out,
    )
    print(f"official_sources={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
