from tools.global_event_index import canonical_article_key, event_index_key, merge_link_ids, merge_candidate_source_urls
from tools.brief_publish import _upsert_event


def test_canonical_article_key_uses_normalized_source_url_not_month_record_id():
    assert canonical_article_key("https://EXAMPLE.com/story?utm_source=brief&keep=1#section") == "https://example.com/story?keep=1"


def test_merge_link_ids_preserves_existing_and_adds_new_sources():
    assert merge_link_ids(["rec_july"], ["rec_june", "rec_july"]) == ["rec_july", "rec_june"]


def test_merge_candidate_source_urls_combines_all_legacy_event_sources():
    candidate = {"events": [{"sources": [{"source_url": "https://example.com/june"}]}, {"sources": [{"source_url": "https://example.com/july"}]}]}
    assert merge_candidate_source_urls(candidate) == ["https://example.com/june", "https://example.com/july"]


def test_event_index_key_uses_global_fingerprint_not_news_record_id():
    assert event_index_key("abc123") == "global:abc123"


def test_global_event_match_reuses_event_and_appends_second_article(monkeypatch):
    calls = []
    monkeypatch.setattr("tools.brief_publish._lark", lambda args: calls.append(args) or {"data": {"record": {"record_id": "evt_unused"}}})
    event = {
        "event_name": "甲资本领投乙公司 A 轮融资", "event_type": "投资 / 融资", "event_date": "2026-07-23",
        "event_status": "已宣布", "event_region": [], "theme_tags": [], "action_tags": ["投资"],
        "sector": [], "asset_class": [], "round": "A轮", "amount_original": 20_000_000, "currency": "USD",
        "amount_usd": 20_000_000, "amount_type": "融资额", "amount_precision": "确切金额", "fx_date": None,
    }
    from tools.brief_structure import event_fingerprint
    key = event_index_key(event_fingerprint(event, core_entity_ids=["ent_alpha"], object_entity_ids=["ent_beta"]))
    index = {
        key: {
            "record_id": "evt_existing", "news_record_ids": ["news_june"],
            "global_article_ids": ["idx_june"],
        }
    }

    record_id, created = _upsert_event(
        base_token="base", event_table_id="events", news_record_id="news_july", global_article_id="idx_july",
        event=event, core_ids=["ent_alpha"], object_ids=["ent_beta"], event_index=index, link_news_on_event=True,
    )

    assert (record_id, created) == ("evt_existing", False)
    payload = __import__("json").loads(calls[0][calls[0].index("--json") + 1])
    assert payload["全局来源资讯"] == [{"id": "idx_june"}, {"id": "idx_july"}]
    assert payload["关联资讯"] == [{"id": "news_june"}, {"id": "news_july"}]


def test_second_reuse_in_same_run_keeps_every_global_source(monkeypatch):
    calls = []
    monkeypatch.setattr("tools.brief_publish._lark", lambda args: calls.append(args) or {"data": {"record": {"record_id": "evt_unused"}}})
    event = {
        "event_name": "甲资本领投乙公司 A 轮融资", "event_type": "投资 / 融资", "event_date": "2026-07-23",
        "event_status": "已宣布", "event_region": [], "theme_tags": [], "action_tags": ["投资"],
        "sector": [], "asset_class": [], "round": "A轮", "amount_original": 20_000_000, "currency": "USD",
        "amount_usd": 20_000_000, "amount_type": "融资额", "amount_precision": "确切金额", "fx_date": None,
    }
    from tools.brief_structure import event_fingerprint
    key = event_index_key(event_fingerprint(event, core_entity_ids=["ent_alpha"], object_entity_ids=["ent_beta"]))
    index = {key: {"record_id": "evt_existing", "news_record_ids": ["news_old"], "global_article_ids": ["idx_old"]}}

    for news_id, index_id in [("news_1", "idx_1"), ("news_2", "idx_2")]:
        _upsert_event(
            base_token="base", event_table_id="events", news_record_id=news_id, global_article_id=index_id,
            event=event, core_ids=["ent_alpha"], object_ids=["ent_beta"], event_index=index, link_news_on_event=True,
        )

    second = __import__("json").loads(calls[1][calls[1].index("--json") + 1])
    assert second["全局来源资讯"] == [{"id": "idx_old"}, {"id": "idx_1"}, {"id": "idx_2"}]
    assert second["关联资讯"] == [{"id": "news_old"}, {"id": "news_1"}, {"id": "news_2"}]
