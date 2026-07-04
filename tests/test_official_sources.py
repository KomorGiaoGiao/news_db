from tools.common.jsonl import read_jsonl
from tools.official_sources import (
    backfill_official_sources,
    build_official_source_records,
    sec_company_search_url,
)


def test_sec_company_search_url_encodes_query():
    url = sec_company_search_url("Smith Family Office")

    assert "Smith+Family+Office" in url
    assert url.startswith("https://www.sec.gov/edgar/search/")


def test_backfill_official_sources_writes_placeholder_records(tmp_path):
    out = tmp_path / "official_sources.jsonl"
    report = tmp_path / "backfill.md"

    count = backfill_official_sources("official-test", "Smith Family Office", str(out), str(report), dry_run=True)

    records = list(read_jsonl(out))
    assert count == 5
    assert {record["source"] for record in records} == {
        "sec_edgar",
        "companies_house",
        "opencorporates",
        "exchange_announcements",
        "regulatory_notices",
    }
    assert all(record["evidence_level"] == "A" for record in records)
    assert all(record["status"] == "candidate_search" for record in records)
    assert "官方来源补证" in report.read_text(encoding="utf-8")


def test_official_source_records_include_reserved_adapters_without_unearned_upgrades(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(
        '{"run_id":"official-test","event_id":"e1","article_id":"a1","event_type":"ownership_change","title":"Smith Family Office filing","summary":"Smith Family Office changed ownership.","family_name":"Smith","family_office_name":"Smith Family Office","people":[],"companies":["Alpha Holdings"],"countries":["US"],"source_urls":["https://example.com/news"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}\n',
        encoding="utf-8",
    )

    records, upgrades = build_official_source_records("official-test", "family office", events_path=str(events), dry_run=True)

    assert {"sec_edgar", "companies_house", "opencorporates", "exchange_announcements", "regulatory_notices"} == {
        record["source"] for record in records
    }
    assert all(record["evidence_level"] == "A" for record in records)
    assert upgrades == []


def test_official_source_records_backfill_matched_documents_and_upgrade_only_on_match(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(
        '{"run_id":"official-test","event_id":"e1","article_id":"a1","event_type":"ownership_change","title":"Smith Family Office filing","summary":"Smith Family Office changed ownership.","family_name":"Smith","family_office_name":"Smith Family Office","people":[],"companies":["Alpha Holdings"],"countries":["US"],"source_urls":["https://www.sec.gov/Archives/edgar/data/1/0000000001-26-000001-index.htm"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}\n',
        encoding="utf-8",
    )

    records, upgrades = build_official_source_records("official-test", "family office", events_path=str(events), dry_run=True)

    matched = [record for record in records if record["status"] == "matched_document"]
    assert matched == [
        {
            "run_id": "official-test",
            "event_id": "e1",
            "source": "sec_edgar",
            "query": "Smith Family Office",
            "url": "https://www.sec.gov/Archives/edgar/data/1/0000000001-26-000001-index.htm",
            "evidence_level": "A",
            "status": "matched_document",
            "adapter_note": "SEC EDGAR filing document",
            "official_document": True,
            "document_type": "sec_filing",
            "created_at": matched[0]["created_at"],
        }
    ]
    assert upgrades == [
        {
            "run_id": "official-test",
            "event_id": "e1",
            "from_evidence_level": "D",
            "to_evidence_level": "A",
            "status": "matched_document",
            "official_source_count": 1,
            "reason": "matched official documents found for Smith Family Office",
        }
    ]
