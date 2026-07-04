from tools.score_source import score_records


def test_allegation_claim_uses_allegation_wording(tmp_path):
    claims = tmp_path / "claims.jsonl"
    claims.write_text(
        '{"run_id":"sensitive","claim_id":"c1","article_id":"a1","event_id":null,"claim_type":"lawsuit","claim_text":"The complaint alleges improper transfers.","subject_entities":[],"source_urls":["https://example.com/a"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"","allowed_wording_en":"","review_status":"needs_human_review","notes":"fixture"}\n',
        encoding="utf-8",
    )

    scored = score_records(str(claims), is_claim=True)

    assert scored[0]["litigation_status"] == "alleged"
    assert scored[0]["allowed_wording_zh"] == "被指称，相关说法仍需复核"
    assert scored[0]["allowed_wording_en"] == "alleged, pending verification"


def test_sensitive_topic_claim_remains_human_review_even_with_tier1_source(tmp_path):
    claims = tmp_path / "claims.jsonl"
    claims.write_text(
        '{"run_id":"sensitive","claim_id":"c2","article_id":"a2","event_id":null,"claim_type":"fraud","claim_text":"Fraud allegation was reported.","subject_entities":[],"source_urls":["https://www.reuters.com/world/test"],"evidence_level":"D","verification_status":"unverified","allowed_wording_zh":"","allowed_wording_en":"","review_status":"needs_human_review","notes":"fixture"}\n',
        encoding="utf-8",
    )

    scored = score_records(str(claims), is_claim=True)

    assert scored[0]["evidence_level"] == "B"
    assert scored[0]["review_status"] == "needs_human_review"
    assert scored[0]["verification_status"] == "unverified"
