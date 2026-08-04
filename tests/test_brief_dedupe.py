import json
import http.client
import hashlib

from tools.brief_cover import CoverAsset
from tools.brief_dedupe import build_slate, enforce_cover_collisions, write_dedupe_artifacts
from tools.brief_dedupe import fingerprint_cover
from tools.common.jsonl import write_jsonl
from tools.daily_brief_contract import ContractError
import pytest


def test_enforce_cover_collisions_forces_regenerate_for_shared_hash(tmp_path):
    slate = {
        "date": "2026-07-16",
        "items": [
            {
                "item_id": "a1",
                "cover_status": "original_ready",
                "cover_image_url": "https://example.com/a.jpg",
                "cover_content_md5": "samehash",
            },
            {
                "item_id": "a2",
                "cover_status": "original_ready",
                "cover_image_url": "https://example.com/b.jpg",
                "cover_content_md5": "samehash",
            },
            {
                "item_id": "a3",
                "cover_status": "no_metadata",
                "cover_image_url": None,
                "cover_content_md5": None,
            },
        ],
    }
    decisions = {
        "date": "2026-07-16",
        "items": [
            {
                "item_id": "a1",
                "decision": "keep",
                "primary_item_id": None,
                "semantic_reason": "主稿",
                "cover_action": "keep",
                "cover_reason": "ok",
            },
            {
                "item_id": "a2",
                "decision": "keep",
                "primary_item_id": None,
                "semantic_reason": "另一来源但独立保留测试",
                "cover_action": "keep",
                "cover_reason": "ok",
            },
            {
                "item_id": "a3",
                "decision": "keep",
                "primary_item_id": None,
                "semantic_reason": "无图",
                "cover_action": "keep",
                "cover_reason": "ok",
            },
        ],
    }
    out = enforce_cover_collisions(decisions, slate)
    by_id = {row["item_id"]: row for row in out["items"]}
    assert by_id["a1"]["cover_action"] == "keep"
    assert by_id["a2"]["cover_action"] == "regenerate"
    assert by_id["a3"]["cover_action"] == "regenerate"

    run = tmp_path / "2026-07-16"
    run.mkdir()
    report = write_dedupe_artifacts(run, out)
    assert report["keep"] == ["a1", "a2", "a3"]
    assert "a2" in report["regenerate_cover"]
    assert (run / "publish_queue.jsonl").exists()


def test_build_slate_uses_intersection_of_reviewed_and_details(tmp_path, monkeypatch):
    run = tmp_path / "2026-07-15"
    run.mkdir()
    write_jsonl(run / "reviewed_articles.jsonl", [
        {
            "item_id": "a1", "source_url": "https://example.com/a1", "source_name": "example.com",
            "title_original": "A1", "published_date": "2026-07-15", "date_evidence": "2026-07-15",
            "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件",
            "raw_text": "A" * 100,
        },
        {
            "item_id": "a2", "source_url": "https://example.com/a2", "source_name": "example.com",
            "title_original": "A2", "published_date": "2026-07-15", "date_evidence": "2026-07-15",
            "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件",
            "raw_text": "B" * 100,
        },
    ])
    write_jsonl(run / "detail_briefs.jsonl", [{
        "status": "ok", "item_id": "a1", "title_zh": "标题标题标题标题标题标题标题标题标题",
        "quicklook_zh": "快" * 160,
        "keywords": ["投资与配置动向", "私募"],
        "paragraphs": [{"zh": "中文", "original": "English"}],
        "commentary_zh": ["评" * 120, "论" * 120],
        "source": {"name": "example.com", "url": "https://example.com/a1"},
    }])
    monkeypatch.setattr("tools.brief_dedupe.fingerprint_cover", lambda *_a, **_k: {
        "cover_status": "no_metadata", "cover_image_url": None, "cover_content_md5": None,
    })
    slate = build_slate(run)
    assert [row["item_id"] for row in slate["items"]] == ["a1"]
    skipped = json.loads((run / "dedupe_skipped_without_detail.json").read_text(encoding="utf-8"))
    assert skipped["skipped_item_ids"] == ["a2"]


def test_build_slate_rejects_detail_without_reviewed(tmp_path, monkeypatch):
    run = tmp_path / "2026-07-15"
    run.mkdir()
    write_jsonl(run / "reviewed_articles.jsonl", [])
    write_jsonl(run / "detail_briefs.jsonl", [{
        "status": "ok", "item_id": "orphan", "title_zh": "标题标题标题标题标题标题标题标题标题",
        "quicklook_zh": "快" * 160,
        "keywords": ["投资与配置动向", "私募"],
        "paragraphs": [{"zh": "中文", "original": "English"}],
        "commentary_zh": ["评" * 120, "论" * 120],
        "source": {"name": "example.com", "url": "https://example.com/orphan"},
    }])
    monkeypatch.setattr("tools.brief_dedupe.fingerprint_cover", lambda *_a, **_k: {
        "cover_status": "no_metadata", "cover_image_url": None, "cover_content_md5": None,
    })
    with pytest.raises(ContractError, match="without matching reviewed"):
        build_slate(run)


def test_fingerprint_cover_treats_truncated_image_as_unusable(monkeypatch):
    asset = CoverAsset("original_metadata", "https://example.com/broken.jpg", "Article metadata image")
    monkeypatch.setattr("tools.brief_dedupe.original_metadata_cover", lambda *_a, **_k: asset)

    def broken_urlopen(*_args, **_kwargs):
        raise http.client.IncompleteRead(b"partial", 100)

    monkeypatch.setattr("tools.brief_cover.urlopen", broken_urlopen)

    result = fingerprint_cover("https://example.com/article")

    assert result == {
        "cover_status": "metadata_unusable",
        "cover_image_url": asset.image_url,
        "cover_content_md5": None,
    }


def test_fingerprint_cover_caches_valid_image_for_publish(monkeypatch, tmp_path):
    asset = CoverAsset("original_metadata", "https://example.com/cover.jpg", "Article metadata image")
    data = b"image-bytes" * 200
    monkeypatch.setattr("tools.brief_dedupe.original_metadata_cover", lambda *_a, **_k: asset)

    class Response:
        headers = type("Headers", (), {"get_content_type": lambda _self: "image/jpeg"})()

        def __init__(self):
            self.chunks = [data, b""]

        def read(self, _size):
            return self.chunks.pop(0)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("tools.brief_cover.urlopen", lambda *_args, **_kwargs: Response())

    cache_target = tmp_path / "covers" / "article"
    result = fingerprint_cover("https://example.com/article", cache_target=cache_target)

    assert result["cover_content_md5"] == hashlib.md5(data).hexdigest()
    assert cache_target.with_suffix(".jpg").read_bytes() == data
