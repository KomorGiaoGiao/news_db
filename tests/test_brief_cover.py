import http.client

from tools.brief_cover import CoverAsset, CoverDownloadError, _usable, commons_cover, download_cover, download_resolved_cover
from tools.brief_cover_backfill import _decode_rows


def test_commons_candidate_must_be_landscape_and_reusable():
    page = {"title": "File:Courthouse.jpg", "imageinfo": [{"width": 1600, "height": 1000, "thumburl": "https://example.com/a.jpg", "extmetadata": {"LicenseShortName": {"value": "CC BY 4.0"}}}]}
    assert _usable(page)
    page["imageinfo"][0]["height"] = 1800
    assert not _usable(page)


def test_sensitive_category_uses_neutral_fixed_query(monkeypatch):
    queries = []
    monkeypatch.setattr("tools.brief_cover._commons_search", lambda query: queries.append(query) or [])
    assert commons_cover("诉讼、监管与争议") is None
    assert queries == ["courthouse building", "government building"]


def test_commons_skips_a_used_file_title(monkeypatch):
    pages = [
        {"title": "File:Used.jpg", "imageinfo": [{"width": 1600, "height": 1000, "thumburl": "https://example.com/a.jpg", "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]},
        {"title": "File:Fresh.jpg", "imageinfo": [{"width": 1600, "height": 1000, "thumburl": "https://example.com/b.jpg", "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]},
    ]
    monkeypatch.setattr("tools.brief_cover._commons_search", lambda query: pages)
    assert commons_cover("投资与配置动向", excluded_titles={"File:Used.jpg"}).title == "File:Fresh.jpg"


def test_commons_prefers_a_content_entity_before_category_stock_image(monkeypatch):
    queries = []
    entity_page = {
        "title": "File:Example Capital headquarters.jpg",
        "imageinfo": [{"width": 1600, "height": 1000, "thumburl": "https://example.com/entity.jpg",
                       "extmetadata": {"LicenseShortName": {"value": "CC0"}}}],
    }

    def search(query):
        queries.append(query)
        return [entity_page] if query == "Example Capital" else []

    monkeypatch.setattr("tools.brief_cover._commons_search", search)

    asset = commons_cover("投资与配置动向", content_anchors=["Example Capital"], region_tags=["美国"])

    assert asset is not None
    assert asset.title == "File:Example Capital headquarters.jpg"
    assert queries == ["Example Capital"]


def test_commons_can_require_a_content_anchor_without_category_fallback(monkeypatch):
    queries = []
    monkeypatch.setattr("tools.brief_cover._commons_search", lambda query: queries.append(query) or [])

    assert commons_cover("投资与配置动向", require_content_anchor=True) is None
    assert queries == []


def test_commons_required_anchor_never_falls_back_to_category_query(monkeypatch):
    queries = []
    monkeypatch.setattr("tools.brief_cover._commons_search", lambda query: queries.append(query) or [])

    assert commons_cover("投资与配置动向", content_anchors=["Specific Institution"], require_content_anchor=True) is None
    assert queries == ["Specific Institution"]


def test_backfill_decodes_current_lark_columnar_records():
    fields = ["fldvJ6Nbod", "fldDJJFNVc", "fldO81wZkw", "fldPHHBPsx", "fldkYkm543", "fldr8sT8NY"]
    rows = [["标题", ["投资与配置动向"], "2026-07-08 00:00:00", ["美国"], None, "https://example.com/story"]]
    decoded = _decode_rows(rows, fields, ["rec_1"])
    assert decoded == [{"record_id": "rec_1", "title": "标题", "category": "投资与配置动向", "regions": ["美国"], "cover": None, "url": "https://example.com/story"}]


def test_bad_original_image_falls_back_to_commons(tmp_path, monkeypatch):
    original = CoverAsset("original_metadata", "https://example.com/bad.bin", "Article metadata image")
    fallback = CoverAsset("wikimedia_commons", "https://example.com/fallback.jpg", "File:Fallback.jpg")
    monkeypatch.setattr("tools.brief_cover.original_metadata_cover", lambda _url: original)
    monkeypatch.setattr("tools.brief_cover.commons_cover", lambda *_args, **_kwargs: fallback)
    def fake_download(asset, target):
        if asset is original:
            raise ValueError("cover download did not return a usable image")
        return target.with_suffix(".jpg")
    monkeypatch.setattr("tools.brief_cover.download_cover", fake_download)
    asset, path = download_resolved_cover("https://example.com/article", "传承与治理", tmp_path / "cover")
    assert asset is fallback and path.name == "cover.jpg"


def test_truncated_original_cover_falls_back_to_commons(tmp_path, monkeypatch):
    original = CoverAsset("original_metadata", "https://example.com/broken.jpg", "Article metadata image")
    fallback = CoverAsset("wikimedia_commons", "https://example.com/fallback.jpg", "File:Fallback.jpg")
    monkeypatch.setattr("tools.brief_cover.original_metadata_cover", lambda _url: original)
    monkeypatch.setattr("tools.brief_cover.commons_cover", lambda *_args, **_kwargs: fallback)

    def fake_download(asset, target):
        if asset is original:
            raise http.client.IncompleteRead(b"partial", 100)
        return target.with_suffix(".jpg")

    monkeypatch.setattr("tools.brief_cover.download_cover", fake_download)
    asset, path = download_resolved_cover("https://example.com/article", "传承与治理", tmp_path / "cover")
    assert asset is fallback and path.name == "cover.jpg"


def test_download_cover_converts_incomplete_read_to_bounded_download_error(tmp_path, monkeypatch):
    class BrokenResponse:
        headers = type("Headers", (), {"get_content_type": lambda _self: "image/jpeg"})()

        def read(self, _size):
            raise http.client.IncompleteRead(b"partial", 100)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("tools.brief_cover.urlopen", lambda *_args, **_kwargs: BrokenResponse())
    asset = CoverAsset("original_metadata", "https://example.com/broken.jpg", "Article metadata image")
    try:
        download_cover(asset, tmp_path / "cover")
    except CoverDownloadError as exc:
        assert "cover download failed" in str(exc)
    else:
        raise AssertionError("expected bounded cover download failure")
