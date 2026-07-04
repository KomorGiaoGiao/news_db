from tools.common.jsonl import read_jsonl
from tools.score_source import score_records


def test_score_events_uses_official_and_tier1_source_weights(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(
        '{"run_id":"score","event_id":"e1","article_id":"a1","event_type":"acquisition","title":"Official filing","summary":"Official filing.","source_urls":["https://www.sec.gov/Archives/test"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}\n'
        '{"run_id":"score","event_id":"e2","article_id":"a2","event_type":"investment","title":"Reuters item","summary":"Reuters report.","source_urls":["https://www.reuters.com/business/test"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}\n',
        encoding="utf-8",
    )

    scored = score_records(str(events), is_claim=False)

    assert scored[0]["evidence_level"] == "A"
    assert scored[0]["review_status"] == "pending_review"
    assert scored[1]["evidence_level"] == "B"


def test_score_sensitive_claim_keeps_human_review_and_allowed_wording(tmp_path):
    claims = tmp_path / "claims.jsonl"
    claims.write_text(
        '{"run_id":"score","claim_id":"c1","article_id":"a1","event_id":null,"claim_type":"lawsuit","claim_text":"A lawsuit was filed.","subject_entities":[],"source_urls":["https://www.reuters.com/world/test"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"","allowed_wording_en":"","review_status":"needs_human_review","notes":"fixture"}\n',
        encoding="utf-8",
    )

    scored = score_records(str(claims), is_claim=True)

    assert scored[0]["evidence_level"] == "B"
    assert scored[0]["review_status"] == "needs_human_review"
    assert scored[0]["allowed_wording_zh"] == "被指称，相关说法仍需复核"
    assert scored[0]["allowed_wording_en"] == "alleged, pending verification"


def test_score_lawsuit_claim_marks_allegation_or_judgment_status(tmp_path):
    claims = tmp_path / "claims.jsonl"
    claims.write_text(
        '{"run_id":"score","claim_id":"c1","article_id":"a1","event_id":null,"claim_type":"lawsuit","claim_text":"The complaint alleges asset transfer.","subject_entities":[],"source_urls":["https://example.com/a"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"","allowed_wording_en":"","review_status":"needs_human_review","notes":"fixture"}\n'
        '{"run_id":"score","claim_id":"c2","article_id":"a2","event_id":null,"claim_type":"lawsuit","claim_text":"The court entered a final judgment.","subject_entities":[],"source_urls":["https://example.com/b"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"","allowed_wording_en":"","review_status":"needs_human_review","notes":"fixture"}\n',
        encoding="utf-8",
    )

    scored = score_records(str(claims), is_claim=True)

    assert scored[0]["litigation_status"] == "alleged"
    assert scored[1]["litigation_status"] == "judgment"


def test_score_multisource_common_and_weak_sources(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(
        '{"run_id":"score","event_id":"e1","article_id":"a1","event_type":"investment","title":"Multi source","summary":"Multiple ordinary sources reported it.","source_urls":["https://example-news.com/a","https://another-news.com/b"],"evidence_level":"D","confidence":0.6,"sensitivity":"normal","is_sensitive":false,"review_status":"pending_review","extraction_notes":"fixture"}\n'
        '{"run_id":"score","event_id":"e2","article_id":"a2","event_type":"reputation_risk","title":"Social rumor","summary":"Forum rumor.","source_urls":["https://twitter.com/test/status/1"],"evidence_level":"D","confidence":0.3,"sensitivity":"high","is_sensitive":true,"review_status":"needs_human_review","extraction_notes":"fixture"}\n',
        encoding="utf-8",
    )

    scored = score_records(str(events), is_claim=False)

    assert scored[0]["evidence_level"] == "C"
    assert scored[1]["evidence_level"] == "E"
    assert scored[1]["review_status"] == "needs_human_review"
