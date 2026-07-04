import sqlite3

from tools.common.db import initialize_database
from tools.verify_claim import verify_claims


def _insert_claim(conn, *, claim_id, run_id="claim-review-test", evidence="D", urls=None):
    urls = urls or ["https://example.com/a"]
    conn.execute(
        """
        INSERT INTO claims
          (claim_id, run_id, article_id, claim_type, claim_text, source_urls_json,
           evidence_level, verification_status, allowed_wording_zh, allowed_wording_en,
           review_status, notes, created_at, updated_at)
        VALUES (?, ?, ?, 'fraud', ?, ?, ?, 'unverified', '据报道，尚未获得独立确认',
                'reportedly, not independently confirmed', 'needs_human_review', 'fixture',
                '2026-07-02T00:00:00Z', '2026-07-02T00:00:00Z')
        """,
        (claim_id, run_id, f"article-{claim_id}", f"Claim {claim_id}", str(urls).replace("'", '"'), evidence),
    )
    for index, url in enumerate(urls):
        conn.execute(
            """
            INSERT INTO claim_sources
              (claim_id, article_id, url, support_type, quote, quote_start, quote_end, created_at)
            VALUES (?, ?, ?, 'mentions', 'quoted support', 1, 15, '2026-07-02T00:00:00Z')
            """,
            (claim_id, f"article-{claim_id}", url),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO articles
              (article_id, run_id, url, title, fetched_at, raw_text, text_length, fetch_status)
            VALUES (?, ?, ?, ?, '2026-07-02T00:00:00Z', 'text', 4, 'ok')
            """,
            (f"article-{claim_id}-{index}", run_id, url, "source"),
        )


def test_verify_claim_updates_statuses_do_not_publish_and_audit(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "review.md"
    initialize_database(db)
    with sqlite3.connect(db) as conn:
        _insert_claim(conn, claim_id="official", evidence="D", urls=["https://www.sec.gov/Archives/test"])
        _insert_claim(conn, claim_id="two_sources", urls=["https://news-a.com/a", "https://news-b.com/b"])
        _insert_claim(conn, claim_id="single_source", urls=["https://news-a.com/a"])
        _insert_claim(conn, claim_id="contradicted", urls=["https://news-a.com/a"])
        conn.execute(
            """
            INSERT INTO claim_sources
              (claim_id, article_id, url, support_type, quote, quote_start, quote_end, created_at)
            VALUES ('contradicted', 'article-contradicted', 'https://news-c.com/c', 'contradicts',
                    'quoted contradiction', 2, 22, '2026-07-02T00:00:00Z')
            """
        )

    count = verify_claims("claim-review-test", str(db), "needs_human_review", str(out))

    assert count == 4
    with sqlite3.connect(db) as conn:
        rows = {
            row[0]: row[1:]
            for row in conn.execute(
                "SELECT claim_id, verification_status, review_status, do_not_publish, evidence_level FROM claims"
            )
        }
        assert rows["official"] == ("confirmed", "reviewed", 0, "A")
        assert rows["two_sources"] == ("partially_supported", "needs_human_review", 0, "C")
        assert rows["single_source"] == ("unverified", "needs_human_review", 1, "D")
        assert rows["contradicted"] == ("contradicted", "needs_human_review", 1, "D")
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'verify-claim'").fetchone()[0] == 4

    text = out.read_text(encoding="utf-8")
    assert "是否禁止发布：`是`" in text
    assert "核验状态：`confirmed`" in text
    assert "建议中文措辞：经官方来源确认" in text


def test_verify_claim_generates_second_source_and_official_source_candidates(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "review.md"
    initialize_database(db)
    with sqlite3.connect(db) as conn:
        _insert_claim(
            conn,
            claim_id="needs_search",
            urls=["https://news-a.com/a"],
        )

    count = verify_claims("claim-review-test", str(db), "needs_human_review", str(out))

    assert count == 1
    with sqlite3.connect(db) as conn:
        support_types = {
            row[0]
            for row in conn.execute(
                "SELECT support_type FROM claim_sources WHERE claim_id = 'needs_search'"
            )
        }
        wording_zh, wording_en = conn.execute(
            "SELECT allowed_wording_zh, allowed_wording_en FROM claims WHERE claim_id = 'needs_search'"
        ).fetchone()
    assert {"second_source_search", "official_source_search"}.issubset(support_types)
    assert wording_zh == "据报道，尚未获得独立确认"
    assert wording_en == "reported by one source; not independently confirmed"


def test_verify_claim_filters_by_run_id(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "review.md"
    initialize_database(db)
    with sqlite3.connect(db) as conn:
        _insert_claim(conn, claim_id="wanted", run_id="claim-review-test")
        _insert_claim(conn, claim_id="other", run_id="other-run")

    count = verify_claims("claim-review-test", str(db), "needs_human_review", str(out))

    assert count == 1
    assert "wanted" in out.read_text(encoding="utf-8")
    assert "other" not in out.read_text(encoding="utf-8")
