import pytest

from tools.daily_brief_contract import ContractError, validate_article_body, validate_reviewed_article


def test_usable_body_cannot_be_empty_or_a_paywall_result():
    row = {
        "url": "https://example.com/a", "canonical_url": "https://example.com/a", "source_name": "example.com",
        "fetch_method": "firecrawl", "raw_text": "", "body_status": "usable", "body_reason": "ok",
        "visible_date_text": "July 8, 2026", "date_published": "2026-07-08", "date_evidence_type": "json_ld_datePublished", "title_original": "A story",
    }
    with pytest.raises(ContractError, match="requires raw_text"):
        validate_article_body(row)


def test_reviewed_article_has_no_score_or_legacy_evidence_fields():
    row = {
        "item_id": "a", "source_url": "https://example.com/a", "source_name": "example.com", "title_original": "A story",
        "published_date": "2026-07-08", "date_evidence": "Published July 8, 2026", "category": "投资与配置动向",
        "region_tags": ["美国"], "content_shape": "具体事件", "raw_text": "Full article body.", "score": 10,
    }
    with pytest.raises(ContractError, match="fields must be exactly"):
        validate_reviewed_article(row)


def test_validate_dedupe_decisions_and_slate_coverage():
    from tools.daily_brief_contract import ContractError, validate_dedupe_against_slate, validate_dedupe_decisions

    payload = {
        "date": "2026-07-16",
        "items": [
            {
                "item_id": "a1",
                "decision": "keep",
                "primary_item_id": None,
                "semantic_reason": "主稿",
                "cover_action": "keep",
                "cover_reason": "独立封面",
            },
            {
                "item_id": "a2",
                "decision": "suppress_semantic_duplicate",
                "primary_item_id": "a1",
                "semantic_reason": "同题转载",
                "cover_action": "keep",
                "cover_reason": "不发布",
            },
        ],
    }
    validated = validate_dedupe_decisions(payload, expected_date="2026-07-16")
    assert validated["items"][1]["primary_item_id"] == "a1"
    slate = {"date": "2026-07-16", "items": [{"item_id": "a1"}, {"item_id": "a2"}]}
    assert validate_dedupe_against_slate(payload, slate)["date"] == "2026-07-16"
    try:
        validate_dedupe_against_slate(payload, {"date": "2026-07-16", "items": [{"item_id": "a1"}]})
        assert False, "expected missing coverage error"
    except ContractError:
        pass
