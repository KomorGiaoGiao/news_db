from tools.repair_duplicate_covers import duplicate_repair_plan


def test_duplicate_repair_plan_keeps_first_and_replaces_later_commons_cards():
    rows = [
        {"date": "2026-07-19", "record_id": "rec_old", "asset": {"strategy": "wikimedia_commons", "title": "File:Shared.jpg"}},
        {"date": "2026-07-21", "record_id": "rec_new", "asset": {"strategy": "wikimedia_commons", "title": "File:Shared.jpg"}},
        {"date": "2026-07-21", "record_id": "rec_original", "asset": {"strategy": "original_metadata", "title": "Article metadata image"}},
    ]

    plan = duplicate_repair_plan(rows)

    assert plan == [{
        "date": "2026-07-21", "record_id": "rec_new", "duplicate_title": "File:Shared.jpg",
        "keeper_record_id": "rec_old",
    }]


def test_duplicate_cover_repair_normalizes_markdown_feishu_urls_for_anchors(monkeypatch, tmp_path):
    from tools import repair_duplicate_covers

    monkeypatch.setattr(repair_duplicate_covers, "_received_commons_assets", lambda *args: {
        ("2026-07-19", "rec_duplicate"): {"strategy": "wikimedia_commons", "title": "File:Shared.jpg"},
        ("2026-07-18", "rec_keeper"): {"strategy": "wikimedia_commons", "title": "File:Shared.jpg"},
    })
    duplicate_record = {
        "record_id": "rec_duplicate", "url": "[article](https://example.com/story)",
        "category": "投资与配置动向", "regions": [], "cover": [{"file_token": "old"}],
    }
    keeper_record = {**duplicate_record, "record_id": "rec_keeper"}
    monkeypatch.setattr(repair_duplicate_covers, "_daily_records", lambda root, date: (
        {"base_token": "base", "table_id": "news", "cover_field_id": "cover"},
        [keeper_record] if date == "2026-07-18" else [duplicate_record],
    ))
    monkeypatch.setattr(repair_duplicate_covers, "_monthly_used_commons_titles", lambda *args: set())
    monkeypatch.setattr(
        repair_duplicate_covers, "_detail_anchor_queries",
        lambda path: {"https://example.com/story": ["Example Corporation"]} if "2026-07-19" in str(path) else {},
    )

    result = repair_duplicate_covers.repair_duplicate_covers(
        ["2026-07-18", "2026-07-19"], workspace=tmp_path, apply=False,
    )

    assert result[0]["content_anchors"] == ["Example Corporation"]


def test_duplicate_cover_repair_removes_only_old_token_still_present_after_upload(monkeypatch, tmp_path):
    from tools import repair_duplicate_covers
    from tools.brief_cover import CoverAsset

    initial = {
        "record_id": "rec_duplicate", "url": "https://example.com/story", "category": "投资与配置动向",
        "regions": [], "cover": [{"file_token": "old"}],
    }
    uploaded = {**initial, "cover": [{"file_token": "new"}]}
    keeper = {**initial, "record_id": "rec_keeper"}
    calls = []
    monkeypatch.setattr(repair_duplicate_covers, "_received_commons_assets", lambda *args: {
        ("2026-07-18", "rec_keeper"): {"strategy": "wikimedia_commons", "title": "File:Shared.jpg"},
        ("2026-07-19", "rec_duplicate"): {"strategy": "wikimedia_commons", "title": "File:Shared.jpg"},
    })
    responses = iter([
        ({"base_token": "base", "table_id": "news", "cover_field_id": "cover"}, [keeper]),
        ({"base_token": "base", "table_id": "news", "cover_field_id": "cover"}, [initial]),
        ({"base_token": "base", "table_id": "news", "cover_field_id": "cover"}, [uploaded]),
    ])
    monkeypatch.setattr(repair_duplicate_covers, "_daily_records", lambda *args: next(responses))
    monkeypatch.setattr(repair_duplicate_covers, "_monthly_used_commons_titles", lambda *args: set())
    monkeypatch.setattr(repair_duplicate_covers, "_detail_anchor_queries", lambda *args: {"https://example.com/story": ["Example Corporation"]})
    image = tmp_path / "cover.jpg"
    image.write_bytes(b"x" * 1000)
    monkeypatch.setattr(repair_duplicate_covers, "download_resolved_cover", lambda *args, **kwargs: (
        CoverAsset("wikimedia_commons", "https://example.com/cover.jpg", "File:Replacement.jpg"), image,
    ))
    monkeypatch.setattr(repair_duplicate_covers, "_lark", lambda args: calls.append(args) or {"ok": True})

    result = repair_duplicate_covers.repair_duplicate_covers(["2026-07-18", "2026-07-19"], workspace=tmp_path, apply=True)

    assert result[0]["outcome"] == "replaced"
    assert result[0]["removed_file_tokens"] == []
    assert not any("+record-remove-attachment" in call for call in calls)
