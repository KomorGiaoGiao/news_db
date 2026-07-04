from tools.common.jsonl import read_jsonl
from tools.init_db import init_db
from tools.dedupe_events import dedupe
import sqlite3


def test_dedupe_merges_similar_events_and_preserves_sources(tmp_path):
    input_path = tmp_path / "events.jsonl"
    out = tmp_path / "deduped.jsonl"
    input_path.write_text(
        '{"run_id":"dedupe","event_id":"e1","article_id":"a1","event_type":"acquisition","event_date":"2026-07-01","title":"Smith family office acquires Alpha","summary":"Smith Family Office acquired Alpha Holdings.","family_name":null,"family_office_name":"Smith Family Office","people":[],"companies":["Alpha Holdings"],"countries":[],"source_urls":["https://example.com/a"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"first"}\n'
        '{"run_id":"dedupe","event_id":"e2","article_id":"a2","event_type":"acquisition","event_date":"2026-07-03","title":"Smith family office acquired Alpha Holdings","summary":"Smith Family Office acquired Alpha Holdings in a reported deal.","family_name":null,"family_office_name":"Smith Family Office","people":[],"companies":["Alpha Holdings"],"countries":[],"source_urls":["https://example.com/b"],"evidence_level":"D","confidence":0.7,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"second"}\n',
        encoding="utf-8",
    )

    db_path = tmp_path / "intel.db"
    init_db(db_path)

    count, duplicates = dedupe(str(input_path), str(out), merge_window_days=14, db_path=str(db_path), run_id="dedupe")

    records = list(read_jsonl(out))
    assert count == 1
    assert duplicates == 1
    assert records[0]["source_urls"] == ["https://example.com/a", "https://example.com/b"]
    assert "Merged 2 source events" in records[0]["extraction_notes"]
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'dedupe-events'").fetchone()[0] == 1


def test_dedupe_uses_text_hash_and_respects_date_window(tmp_path):
    input_path = tmp_path / "events.jsonl"
    out = tmp_path / "deduped.jsonl"
    input_path.write_text(
        '{"run_id":"dedupe","event_id":"e1","article_id":"a1","event_type":"investment","event_date":"2026-07-01","title":"Investment one","summary":"Same body.","text_hash":"hash-same","family_name":null,"family_office_name":null,"people":[],"companies":[],"countries":[],"source_urls":["https://example.com/a"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"first"}\n'
        '{"run_id":"dedupe","event_id":"e2","article_id":"a2","event_type":"investment","event_date":"2026-07-02","title":"Different title","summary":"Same body copy.","text_hash":"hash-same","family_name":null,"family_office_name":null,"people":[],"companies":[],"countries":[],"source_urls":["https://example.com/b"],"evidence_level":"D","confidence":0.7,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"second"}\n'
        '{"run_id":"dedupe","event_id":"e3","article_id":"a3","event_type":"investment","event_date":"2026-09-01","title":"Investment one","summary":"Same body.","text_hash":"hash-same","family_name":null,"family_office_name":null,"people":[],"companies":[],"countries":[],"source_urls":["https://example.com/c"],"evidence_level":"D","confidence":0.7,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"outside window"}\n',
        encoding="utf-8",
    )

    count, duplicates = dedupe(str(input_path), str(out), merge_window_days=14)

    records = list(read_jsonl(out))
    assert count == 2
    assert duplicates == 1
    assert any(record["event_id"] == "e3" for record in records)


def test_dedupe_outputs_entity_alias_and_review_records(tmp_path):
    input_path = tmp_path / "events.jsonl"
    out = tmp_path / "deduped.jsonl"
    candidates_out = tmp_path / "entity_candidates.jsonl"
    review_out = tmp_path / "entity_review.jsonl"
    input_path.write_text(
        '{"run_id":"dedupe","event_id":"e1","article_id":"a1","event_type":"investment","event_date":"2026-07-01","title":"Smith FO invests","summary":"Smith FO invested.","family_name":null,"family_office_name":"Smith Family Office, LLC","people":[],"companies":["Alpha Holdings"],"countries":["US"],"source_urls":["https://example.com/a"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"first"}\n'
        '{"run_id":"dedupe","event_id":"e2","article_id":"a2","event_type":"investment","event_date":"2026-07-02","title":"Smith family office investment","summary":"Smith family office invested.","family_name":null,"family_office_name":"smith family office llc","people":[],"companies":["Alpha Holdings"],"countries":["US"],"source_urls":["https://example.com/b"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"second"}\n'
        '{"run_id":"dedupe","event_id":"e3","article_id":"a3","event_type":"investment","event_date":"2026-07-03","title":"Smith family office UK investment","summary":"Smith family office invested in UK asset.","family_name":null,"family_office_name":"Smith Family Office, LLC","people":[],"companies":["Beta Holdings"],"countries":["UK"],"source_urls":["https://example.com/c"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"third"}\n',
        encoding="utf-8",
    )

    dedupe(
        str(input_path),
        str(out),
        merge_window_days=14,
        entity_candidates_out=str(candidates_out),
        entity_review_out=str(review_out),
    )

    candidates = list(read_jsonl(candidates_out))
    reviews = list(read_jsonl(review_out))
    assert any(candidate.get("relationship") == "possible_alias" for candidate in candidates)
    assert any("country_conflict" in review.get("reasons", []) for review in reviews)
