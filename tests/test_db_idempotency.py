import sqlite3

from tools.init_db import init_db
from tools.write_db import write_db


def test_write_db_is_idempotent_for_articles_events_claims(tmp_path):
    db_path = tmp_path / "intel.db"
    articles = tmp_path / "articles.jsonl"
    events = tmp_path / "events.jsonl"
    claims = tmp_path / "claims.jsonl"
    entities = tmp_path / "entities.jsonl"
    articles.write_text(
        '{"run_id":"write-test","article_id":"article_1","url":"https://example.com/a","canonical_url":"https://example.com/a","title":"Family office acquisition","source_name":"example.com","domain":"example.com","published_at":"2026-07-02T00:00:00Z","fetched_at":"2026-07-02T01:00:00Z","language":"en","html_path":null,"raw_text":"Family office acquisition text","text_hash":"hash1","text_length":31,"search_queries":["family office acquisition"],"fetch_status":"ok","error":null}\n',
        encoding="utf-8",
    )
    events.write_text(
        '{"run_id":"write-test","event_id":"event_1","article_id":"article_1","event_type":"acquisition","event_date":"2026-07-02T00:00:00Z","title":"Family office acquisition","summary":"A family office acquisition was reported.","family_name":null,"family_office_name":null,"people":[],"companies":[],"countries":[],"source_urls":["https://example.com/a"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}\n',
        encoding="utf-8",
    )
    claims.write_text(
        '{"run_id":"write-test","claim_id":"claim_1","article_id":"article_1","event_id":"event_1","claim_type":"lawsuit","claim_text":"A lawsuit was mentioned.","subject_entities":[],"source_urls":["https://example.com/a"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"据报道，尚未获得独立确认","allowed_wording_en":"reportedly, not independently confirmed","review_status":"needs_human_review","notes":"fixture","quote":"lawsuit quote","quote_start":10,"quote_end":23}\n',
        encoding="utf-8",
    )
    entities.write_text(
        '{"run_id":"write-test","article_id":"article_1","entity_id":"entity_1","name":"Smith Family Office","entity_type":"family_office","aliases":[],"countries":["US"],"first_seen_at":"2026-07-02T01:00:00Z","last_seen_at":"2026-07-02T01:00:00Z","source_event_ids":["event_1"],"confidence":0.8}\n',
        encoding="utf-8",
    )
    init_db(db_path)

    write_db("write-test", str(db_path), str(articles), str(events), str(claims), entities=str(entities))
    write_db("write-test", str(db_path), str(articles), str(events), str(claims), entities=str(entities))

    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM event_sources").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM claim_sources").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM event_entities").fetchone()[0] == 1
        quote, quote_start, quote_end = conn.execute(
            "SELECT quote, quote_start, quote_end FROM claim_sources WHERE claim_id = 'claim_1'"
        ).fetchone()
    assert (quote, quote_start, quote_end) == ("lawsuit quote", 10, 23)


def test_write_db_is_idempotent_for_same_url_across_runs(tmp_path):
    db_path = tmp_path / "intel.db"
    init_db(db_path)

    def write_fixture(run_id, article_id, event_id, claim_id):
        articles = tmp_path / f"{run_id}.articles.jsonl"
        events = tmp_path / f"{run_id}.events.jsonl"
        claims = tmp_path / f"{run_id}.claims.jsonl"
        articles.write_text(
            f'{{"run_id":"{run_id}","article_id":"{article_id}","url":"https://example.com/same","canonical_url":"https://example.com/same","title":"Same URL","source_name":"example.com","domain":"example.com","published_at":"2026-07-02T00:00:00Z","fetched_at":"2026-07-02T01:00:00Z","language":"en","html_path":null,"raw_text":"text","text_hash":"hash","text_length":4,"search_queries":[],"fetch_status":"ok","error":null}}\n',
            encoding="utf-8",
        )
        events.write_text(
            f'{{"run_id":"{run_id}","event_id":"{event_id}","article_id":"{article_id}","event_type":"investment","event_date":"2026-07-02T00:00:00Z","title":"Event","summary":"Summary","family_name":null,"family_office_name":null,"people":[],"companies":[],"countries":[],"source_urls":["https://example.com/same"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}}\n',
            encoding="utf-8",
        )
        claims.write_text(
            f'{{"run_id":"{run_id}","claim_id":"{claim_id}","article_id":"{article_id}","event_id":"{event_id}","claim_type":"lawsuit","claim_text":"Claim","subject_entities":[],"source_urls":["https://example.com/same"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"据报道，尚未获得独立确认","allowed_wording_en":"reportedly, not independently confirmed","review_status":"needs_human_review","notes":"fixture"}}\n',
            encoding="utf-8",
        )
        write_db(run_id, str(db_path), str(articles), str(events), str(claims))

    write_fixture("run-a", "article_a", "event_a", "claim_a")
    write_fixture("run-b", "article_b", "event_b", "claim_b")

    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 2
