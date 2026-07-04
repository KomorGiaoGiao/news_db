from tools.classify_relevance import classify, classify_article
from tools.common.jsonl import read_jsonl


RULES = {
    "high_signal_terms": ["family office", "家族办公室"],
    "compound_context_terms": ["billionaire family", "family-controlled"],
    "event_terms": ["acquisition", "lawsuit"],
    "irrelevant_without_context": ["private equity"],
}


def test_classify_article_relevant_for_explicit_family_office():
    article = {"title": "Family office acquisition", "raw_text": "A family office completed an acquisition."}

    result = classify_article(article, RULES)

    assert result["relevance_label"] == "relevant"
    assert result["relevance_score"] >= 0.7
    assert result["relevance_reasons"]


def test_classify_article_irrelevant_for_generic_private_equity():
    article = {"title": "Private equity fund closes", "raw_text": "A private equity fund closed a financing round."}

    result = classify_article(article, RULES)

    assert result["relevance_label"] == "irrelevant"
    assert result["relevance_score"] == 0.0


def test_classify_writes_rejected_articles(tmp_path):
    input_path = tmp_path / "articles.jsonl"
    out = tmp_path / "relevant.jsonl"
    rejected_out = tmp_path / "rejected.jsonl"
    input_path.write_text(
        '{"run_id":"rel","article_id":"a1","url":"https://example.com/1","title":"Family office acquisition","raw_text":"A family office completed an acquisition.","fetched_at":"2026-07-02T00:00:00Z","text_length":50,"fetch_status":"ok"}\n'
        '{"run_id":"rel","article_id":"a2","url":"https://example.com/2","title":"Private equity fund","raw_text":"A private equity fund raised capital.","fetched_at":"2026-07-02T00:00:00Z","text_length":40,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    kept, rejected = classify(str(input_path), str(out), min_score=0.55, rejected_out=str(rejected_out))

    assert kept == 1
    assert rejected == 1
    assert len(list(read_jsonl(out))) == 1
    rejected_records = list(read_jsonl(rejected_out))
    assert rejected_records[0]["article_id"] == "a2"
    assert rejected_records[0]["relevance_label"] == "irrelevant"


def test_classify_writes_false_positive_review_candidates(tmp_path):
    input_path = tmp_path / "articles.jsonl"
    out = tmp_path / "relevant.jsonl"
    false_positive_out = tmp_path / "false_positive_review.jsonl"
    input_path.write_text(
        '{"run_id":"rel","article_id":"a1","url":"https://example.com/1","title":"Family office private equity acquisition","raw_text":"A family office private equity acquisition item with overlapping generic finance terms.","fetched_at":"2026-07-02T00:00:00Z","text_length":100,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    kept, rejected = classify(
        str(input_path),
        str(out),
        min_score=0.55,
        false_positive_out=str(false_positive_out),
    )

    review_records = list(read_jsonl(false_positive_out))
    assert kept == 1
    assert rejected == 0
    assert review_records[0]["article_id"] == "a1"
    assert review_records[0]["review_reason"] == "possible_false_positive_generic_finance_context"


def test_classify_rules_llm_method_uses_rules_and_marks_llm_unavailable(tmp_path):
    input_path = tmp_path / "articles.jsonl"
    out = tmp_path / "relevant.jsonl"
    input_path.write_text(
        '{"run_id":"rel","article_id":"a1","url":"https://example.com/1","title":"Family office acquisition","raw_text":"A family office completed an acquisition.","fetched_at":"2026-07-02T00:00:00Z","text_length":50,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    kept, rejected = classify(str(input_path), str(out), min_score=0.55, method="rules,llm")

    records = list(read_jsonl(out))
    assert kept == 1
    assert rejected == 0
    assert "llm classifier not configured" in records[0]["relevance_reasons"]


def test_irrelevant_fixture_is_rejected(tmp_path):
    out = tmp_path / "relevant.jsonl"
    rejected_out = tmp_path / "rejected.jsonl"

    kept, rejected = classify(
        "tests/fixtures/irrelevant_articles.sample.jsonl",
        str(out),
        min_score=0.55,
        rejected_out=str(rejected_out),
        method="rules,llm",
    )

    assert kept == 0
    assert rejected == 1
    assert list(read_jsonl(out)) == []
    rejected_records = list(read_jsonl(rejected_out))
    assert rejected_records[0]["article_id"] == "irrelevant_1"
