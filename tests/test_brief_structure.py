from tools.brief_structure import event_fingerprint, event_is_safe_to_auto_merge


def _event(**overrides):
    event = {
        "event_name": "甲资本领投乙公司 A 轮融资",
        "event_type": "投资 / 融资",
        "event_date": "2026-07-23",
        "action_tags": ["投资"],
        "round": "A轮",
        "amount_original": 20_000_000,
        "currency": "USD",
        "amount_type": "融资额",
    }
    event.update(overrides)
    return event


def test_event_fingerprint_ignores_editorial_title_but_keeps_event_facts():
    first = _event()
    second = _event(event_name="乙公司宣布获得甲资本 2,000 万美元 A 轮融资")

    assert event_fingerprint(first, core_entity_ids=["ent_alpha"], object_entity_ids=["ent_beta"]) == event_fingerprint(
        second, core_entity_ids=["ent_alpha"], object_entity_ids=["ent_beta"]
    )


def test_event_fingerprint_keeps_same_parties_different_transactions_separate():
    first = _event()
    later_round = _event(event_date="2026-08-01", round="B轮", amount_original=50_000_000)

    assert event_fingerprint(first, core_entity_ids=["ent_alpha"], object_entity_ids=["ent_beta"]) != event_fingerprint(
        later_round, core_entity_ids=["ent_alpha"], object_entity_ids=["ent_beta"]
    )


def test_event_without_object_or_transaction_fact_is_not_safe_to_auto_merge():
    assert not event_is_safe_to_auto_merge(_event(amount_original=None, currency=None, round=None), object_entity_ids=[])


def test_event_with_object_entity_is_safe_to_auto_merge():
    assert event_is_safe_to_auto_merge(_event(), object_entity_ids=["ent_beta"])
