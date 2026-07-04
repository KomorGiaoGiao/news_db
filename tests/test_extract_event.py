from tools.common.jsonl import read_jsonl
from tools.common.schema import validate_jsonl_file
from tools.extract_event import extract


def test_extract_event_outputs_claim_quotes_and_entity_candidates(tmp_path):
    input_path = tmp_path / "relevant.jsonl"
    events_out = tmp_path / "events.jsonl"
    claims_out = tmp_path / "claims.jsonl"
    entities_out = tmp_path / "entities.jsonl"
    text = (
        "Smith Family Office announced an acquisition of Alpha Holdings. "
        "A lawsuit was filed after the transaction, and the allegations remain disputed."
    )
    input_path.write_text(
        '{"run_id":"extract","article_id":"article_1","url":"https://example.com/a","title":"Smith Family Office acquisition lawsuit","raw_text":"'
        + text
        + '","relevance_score":0.9,"fetched_at":"2026-07-02T00:00:00Z","text_length":140,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    event_count, claim_count, entity_count = extract(
        "extract",
        str(input_path),
        str(events_out),
        str(claims_out),
        entities_out=str(entities_out),
    )

    assert event_count == 2
    assert claim_count >= 1
    assert entity_count >= 1
    events = list(read_jsonl(events_out))
    claims = list(read_jsonl(claims_out))
    entities = list(read_jsonl(entities_out))
    assert any("litigation_status=alleged" in event["extraction_notes"] for event in events)
    assert claims[0]["quote"]
    assert claims[0]["quote_start"] is not None
    assert claims[0]["quote_end"] is not None
    assert any(entity["name"] == "Smith Family Office" for entity in entities)
    assert validate_jsonl_file("schemas/event.schema.json", events_out).errors == []
    assert validate_jsonl_file("schemas/claim.schema.json", claims_out).errors == []


def test_extract_event_outputs_empty_for_article_without_event(tmp_path):
    input_path = tmp_path / "relevant.jsonl"
    events_out = tmp_path / "events.jsonl"
    claims_out = tmp_path / "claims.jsonl"
    input_path.write_text(
        '{"run_id":"extract","article_id":"article_2","url":"https://example.com/b","title":"Family office background","raw_text":"This article describes the history of a family office with no new transaction lawsuit investment or regulatory development.","relevance_score":0.7,"fetched_at":"2026-07-02T00:00:00Z","text_length":120,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    event_count, claim_count, entity_count = extract("extract", str(input_path), str(events_out), str(claims_out))

    assert (event_count, claim_count, entity_count) == (0, 0, 0)
    assert list(read_jsonl(events_out)) == []
    assert list(read_jsonl(claims_out)) == []


def test_extract_event_outputs_empty_when_source_url_missing(tmp_path):
    input_path = tmp_path / "relevant.jsonl"
    events_out = tmp_path / "events.jsonl"
    claims_out = tmp_path / "claims.jsonl"
    entities_out = tmp_path / "entities.jsonl"
    input_path.write_text(
        '{"run_id":"extract","article_id":"article_3","url":"","title":"Family Office acquisition","raw_text":"Smith Family Office announced an acquisition of Alpha Holdings.","relevance_score":0.9,"fetched_at":"2026-07-02T00:00:00Z","text_length":80,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    event_count, claim_count, entity_count = extract(
        "extract",
        str(input_path),
        str(events_out),
        str(claims_out),
        entities_out=str(entities_out),
    )

    assert (event_count, claim_count, entity_count) == (0, 0, 0)
    assert list(read_jsonl(events_out)) == []
    assert list(read_jsonl(claims_out)) == []
    assert list(read_jsonl(entities_out)) == []


def test_extract_event_outputs_empty_when_source_url_whitespace_or_absent(tmp_path):
    input_path = tmp_path / "relevant.jsonl"
    events_out = tmp_path / "events.jsonl"
    claims_out = tmp_path / "claims.jsonl"
    input_path.write_text(
        '{"run_id":"extract","article_id":"article_5","url":"   ","title":"Family Office acquisition","raw_text":"Smith Family Office announced an acquisition of Alpha Holdings.","relevance_score":0.9,"fetched_at":"2026-07-02T00:00:00Z","text_length":80,"fetch_status":"ok"}\n'
        '{"run_id":"extract","article_id":"article_6","title":"Family Office acquisition","raw_text":"Jones Family Office announced an acquisition of Beta Holdings.","relevance_score":0.9,"fetched_at":"2026-07-02T00:00:00Z","text_length":80,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    event_count, claim_count, entity_count = extract("extract", str(input_path), str(events_out), str(claims_out))

    assert (event_count, claim_count, entity_count) == (0, 0, 0)
    assert list(read_jsonl(events_out)) == []
    assert list(read_jsonl(claims_out)) == []


def test_extract_event_splits_multiple_event_types(tmp_path):
    input_path = tmp_path / "relevant.jsonl"
    events_out = tmp_path / "events.jsonl"
    claims_out = tmp_path / "claims.jsonl"
    text = (
        "Smith Family Office announced an acquisition of Alpha Holdings. "
        "Separately, Smith Family Office announced an investment in Beta Ventures."
    )
    input_path.write_text(
        '{"run_id":"extract","article_id":"article_4","url":"https://example.com/multi","title":"Smith Family Office deal updates","raw_text":"'
        + text
        + '","relevance_score":0.9,"fetched_at":"2026-07-02T00:00:00Z","text_length":140,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    event_count, claim_count, entity_count = extract("extract", str(input_path), str(events_out), str(claims_out))

    events = list(read_jsonl(events_out))
    assert event_count == 2
    assert claim_count == 0
    assert {event["event_type"] for event in events} == {"acquisition", "investment"}


def test_extract_event_splits_multiple_same_type_events_by_sentence(tmp_path):
    input_path = tmp_path / "relevant.jsonl"
    events_out = tmp_path / "events.jsonl"
    claims_out = tmp_path / "claims.jsonl"
    text = (
        "Smith Family Office announced an acquisition of Alpha Holdings. "
        "Jones Family Office announced an acquisition of Beta Holdings."
    )
    input_path.write_text(
        '{"run_id":"extract","article_id":"article_7","url":"https://example.com/two-acquisitions","title":"Two acquisitions","raw_text":"'
        + text
        + '","relevance_score":0.9,"fetched_at":"2026-07-02T00:00:00Z","text_length":130,"fetch_status":"ok"}\n',
        encoding="utf-8",
    )

    event_count, claim_count, entity_count = extract("extract", str(input_path), str(events_out), str(claims_out))

    events = list(read_jsonl(events_out))
    assert event_count == 2
    assert {event["event_type"] for event in events} == {"acquisition"}
    assert any("Smith Family Office" in event["summary"] for event in events)
    assert any("Jones Family Office" in event["summary"] for event in events)
