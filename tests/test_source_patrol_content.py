"""Tests: source-patrol stores markdown content in seen records for downstream reuse."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

from tools.source_patrol import (
    _record_links,
    entrypoints_for_domain,
    keywords_for_source,
    link_matches,
    patrol_source,
)


class TestSeenRecordMarkdown:
    """_record_links should accept and store a markdown field per link."""

    def _make_base_args(self):
        return {
            "run_id": "test-run",
            "date": "2026-06-16",
            "date_text": "June 16, 2026",
            "domain": "example.com",
            "source_config": {"source_type": "media"},
            "entrypoint": "https://example.com/news/",
            "keywords": ["family office", "wealth"],
            "date_texts": ["June 16, 2026"],
            "records": [],
            "seen_records": [],
            "attempt": {
                "items_seen": 0,
                "adopted_count": 0,
                "excluded_count": 0,
                "sample_seen_links": [],
            },
        }

    def test_seen_record_has_markdown_field(self):
        """seen record should contain a 'markdown' key when content is provided."""
        args = self._make_base_args()
        links = [
            {"url": "https://example.com/article-1", "title": "Family Office News"},
        ]
        content_by_url = {
            "https://example.com/article-1": "# Article Title\n\nFull content here.",
        }

        _record_links(
            **args,
            links=links,
            content_by_url=content_by_url,
            depth=1,
            parent_url="https://example.com/news/",
        )

        assert len(args["seen_records"]) == 1
        record = args["seen_records"][0]
        assert "markdown" in record
        assert record["markdown"] == "# Article Title\n\nFull content here."
        assert record["content"] == "# Article Title\n\nFull content here."
        assert record["content_format"] is None
        assert record["content_length"] == len(record["content"])

    def test_seen_record_markdown_empty_when_no_content(self):
        """seen record should have None markdown when content not provided."""
        args = self._make_base_args()
        links = [
            {"url": "https://example.com/article-1", "title": "Family Office News"},
        ]

        _record_links(
            **args,
            links=links,
            content_by_url={},
            depth=1,
            parent_url="https://example.com/news/",
        )

        record = args["seen_records"][0]
        assert "markdown" in record
        assert record["markdown"] is None

    def test_multiple_links_each_get_own_content(self):
        """Each link should get its own content from the content_by_url map."""
        args = self._make_base_args()
        links = [
            {"url": "https://example.com/a", "title": "A"},
            {"url": "https://example.com/b", "title": "B"},
        ]
        content_by_url = {
            "https://example.com/a": "Content A",
            "https://example.com/b": "Content B",
        }

        _record_links(
            **args,
            links=links,
            content_by_url=content_by_url,
            depth=1,
            parent_url="https://example.com/",
        )

        assert len(args["seen_records"]) == 2
        assert args["seen_records"][0]["markdown"] == "Content A"
        assert args["seen_records"][1]["markdown"] == "Content B"

    def test_markdown_field_none_when_not_passed(self):
        """Backward compat: content_by_url=None should not break, markdown=None."""
        args = self._make_base_args()
        links = [
            {"url": "https://example.com/a", "title": "A"},
        ]

        _record_links(
            **args,
            links=links,
            content_by_url=None,
            depth=1,
            parent_url="https://example.com/",
        )

        record = args["seen_records"][0]
        assert "markdown" in record
        assert record["markdown"] is None


class TestPatrolSourceStoresContent:
    """patrol_source should store fetched content in seen records for follow links."""

    def test_follow_link_stores_markdown_in_seen(self):
        """When patrol_source follows a link, the fetched content should be in seen."""
        # Entry page must be >500 chars to pass _html_is_empty
        entrypoint_html = """
        <html><head><title>News - Example Media</title></head>
        <body>
        <nav><a href="/">Home</a> <a href="/about">About</a></nav>
        <h1>Latest News</h1>
        <p>Welcome to Example Media, your trusted source for family office and wealth management news. We cover the latest developments in private wealth, family business governance, and ultra-high-net-worth family strategies across Asia and globally.</p>
        <article><a href="https://example.com/news/article-1">Family Office Opens New Office in Singapore</a></article>
        <article><a href="https://example.com/news/article-2">Wealth Management Trends for 2026</a></article>
        <p>Our editorial team brings decades of experience covering family office formation, trust structures, estate planning, and cross-border wealth advisory for the world's most prominent families.</p>
        <p>Subscribe to our newsletter for weekly updates on family office regulations, tax planning, and investment opportunities in the private wealth space.</p>
        </body></html>
        """
        article_html = """
        <html><head><title>Family Office Opens New Office</title></head>
        <body>
        <nav><a href="/">Home</a> <a href="/news">News</a></nav>
        <h1>Family Office Opens New Office in Singapore</h1>
        <p>A single family office has opened a new office in Singapore, expanding its Asia-Pacific presence. The move is part of a broader trend of family offices establishing hubs in the region to serve ultra-high-net-worth families across Southeast Asia.</p>
        <p>The office will provide investment advisory, wealth structuring, and governance services tailored to multi-generational family businesses looking to professionalize their capital allocation and succession planning processes.</p>
        <p>This expansion follows the family's strategic decision to diversify its geographic presence and tap into the growing pool of Asian ultra-high-net-worth families seeking sophisticated wealth management solutions.</p>
        </body></html>
        """

        def mock_get(url, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            if "article-1" in url:
                resp.text = article_html
            else:
                resp.text = entrypoint_html
            return resp

        with patch("tools.source_patrol.requests.get", side_effect=mock_get):
            records, seen_records, attempt = patrol_source(
                run_id="test-run",
                date="2026-06-16",
                date_text="June 16, 2026",
                domain="example.com",
                source_config={"source_type": "media"},
                max_items=10,
                max_entrypoints=1,
                max_follow_links=5,
                timeout=10,
                user_agent="test-agent",
            )

        # Find the seen record for the followed link (depth=1 means it was actually followed)
        follow_seen = [
            r for r in seen_records
            if "article-1" in r.get("url", "") and r.get("depth") == 1
        ]
        assert len(follow_seen) >= 1, f"Expected depth-1 seen record for article-1, got: {[(r['url'], r.get('depth')) for r in seen_records]}"
        assert follow_seen[0].get("markdown") is not None
        assert "Family Office Opens New Office" in follow_seen[0]["markdown"]


class TestLookupCachedContent:
    """Agent should be able to look up cached markdown from seen records by URL."""

    def test_lookup_returns_markdown_for_url(self):
        """lookup_cached_content should return markdown for a URL present in seen records."""
        from tools.source_patrol import lookup_cached_content

        seen_records = [
            {
                "url": "https://example.com/article-1",
                "title": "Article 1",
                "markdown": "# Article 1\n\nFull text here.",
                "matched": True,
                "candidate_link": True,
                "depth": 1,
            },
            {
                "url": "https://example.com/article-2",
                "title": "Article 2",
                "markdown": "",
                "matched": True,
                "candidate_link": False,
                "depth": 1,
            },
        ]

        result = lookup_cached_content(seen_records, "https://example.com/article-1")
        assert result == "# Article 1\n\nFull text here."

    def test_lookup_returns_none_for_unknown_url(self):
        """lookup_cached_content should return None for URL not in seen records."""
        from tools.source_patrol import lookup_cached_content

        seen_records = [
            {"url": "https://example.com/article-1", "markdown": "content"},
        ]

        result = lookup_cached_content(seen_records, "https://example.com/unknown")
        assert result is None

    def test_lookup_returns_none_when_no_markdown(self):
        """lookup_cached_content should return None when markdown is empty/None."""
        from tools.source_patrol import lookup_cached_content

        seen_records = [
            {"url": "https://example.com/a", "markdown": ""},
            {"url": "https://example.com/b", "markdown": None},
        ]

        assert lookup_cached_content(seen_records, "https://example.com/a") is None
        assert lookup_cached_content(seen_records, "https://example.com/b") is None

    def test_lookup_from_jsonl_file(self):
        """lookup_cached_content_from_file should load seen.jsonl and find content."""
        from tools.source_patrol import lookup_cached_content_from_file

        seen_file = Path("/tmp/test_seen_lookup.jsonl")
        records = [
            {"url": "https://example.com/a", "markdown": "cached content A"},
            {"url": "https://example.com/b", "markdown": ""},
        ]
        with open(seen_file, "w") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")

        try:
            result = lookup_cached_content_from_file(str(seen_file), "https://example.com/a")
            assert result == "cached content A"

            result2 = lookup_cached_content_from_file(str(seen_file), "https://example.com/b")
            assert result2 is None

            result3 = lookup_cached_content_from_file(str(seen_file), "https://example.com/missing")
            assert result3 is None
        finally:
            seen_file.unlink(missing_ok=True)
