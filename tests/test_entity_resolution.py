from tools.entity_resolution import (
    alias_candidate,
    build_entity_review_record,
    normalize_entity_name,
    should_auto_merge_entities,
)


def test_normalize_entity_name_collapses_case_and_punctuation():
    assert normalize_entity_name("Smith Family Office, LLC") == "smith family office llc"


def test_same_name_entities_with_country_conflict_do_not_auto_merge():
    left = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["US"], "confidence": 0.9}
    right = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["UK"], "confidence": 0.9}

    assert should_auto_merge_entities(left, right) is False


def test_same_name_entities_with_shared_country_and_confidence_can_merge():
    left = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["US"], "confidence": 0.9}
    right = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["US"], "confidence": 0.8}

    assert should_auto_merge_entities(left, right) is True


def test_alias_candidate_is_not_proof_of_same_entity():
    left = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["US"], "confidence": 0.6}
    right = {"name": "Smith FO", "entity_type": "family_office", "countries": ["US"], "confidence": 0.6}

    candidate = alias_candidate(left, right)

    assert candidate["review_status"] == "needs_review"
    assert candidate["relationship"] == "possible_alias"
    assert should_auto_merge_entities(left, right) is False


def test_high_risk_entity_conflict_routes_to_review():
    left = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["US"], "confidence": 0.9}
    right = {"name": "Smith Family Office", "entity_type": "family_office", "countries": ["UK"], "confidence": 0.9}

    review = build_entity_review_record(left, right)

    assert review["review_status"] == "needs_human_review"
    assert "country_conflict" in review["reasons"]
