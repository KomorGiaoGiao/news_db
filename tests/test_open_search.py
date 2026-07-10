import json

from tools.common.jsonl import read_jsonl


def test_firecrawl_search_normalizes_web_results(monkeypatch):
    from tools.firecrawl import firecrawl_search

    captured = {}

    class Response:
        ok = True
        status_code = 200

        def json(self):
            return {
                "success": True,
                "data": {
                    "web": [
                        {
                            "url": "https://example.com/a",
                            "title": "Family office appoints CIO",
                            "description": "A same-day leadership move.",
                            "position": 2,
                        }
                    ]
                },
            }

    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr("tools.firecrawl.requests.post", fake_post)

    rows = firecrawl_search('"family office" "July 8, 2026"', api_key="key", limit=3)

    assert captured["url"] == "https://api.firecrawl.dev/v2/search"
    assert captured["json"]["query"] == '"family office" "July 8, 2026"'
    assert captured["json"]["limit"] == 3
    assert captured["headers"]["Authorization"] == "Bearer key"
    assert rows == [
        {
            "url": "https://example.com/a",
            "title": "Family office appoints CIO",
            "snippet": "A same-day leadership move.",
            "published_at": None,
            "rank": 2,
            "source": "firecrawl_search",
        }
    ]


def test_open_search_without_provider_writes_pending_query_rows_without_firecrawl(tmp_path, monkeypatch):
    from tools.open_search import run_open_search

    config = tmp_path / "discovery_queries.yaml"
    out = tmp_path / "agent_open_search_results.jsonl"
    failures = tmp_path / "open_search.failures.jsonl"
    config.write_text(
        """
query_sets:
  hard_news_core:
    queries:
      - '"family office" "{date_text}" appointment'
  research_observation_core:
    queries:
      - '"family office governance" "{date_text_alt}"'
""",
        encoding="utf-8",
    )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("default open-search must not call Firecrawl")

    monkeypatch.setattr("tools.open_search.firecrawl_search", fail_if_called)
    monkeypatch.setattr("tools.open_search.read_url_with_fallback", fail_if_called)

    stats = run_open_search(
        run_id="open-search-test",
        date="2026-07-08",
        date_text="July 8, 2026",
        out=str(out),
        config=str(config),
        query_sets=["hard_news_core", "research_observation_core"],
        date_text_alt="8 July 2026",
        failures_out=str(failures),
    )

    rows = list(read_jsonl(out))
    failure_rows = list(read_jsonl(failures))
    assert stats["queries"] == 2
    assert stats["records"] == 2
    assert stats["adopted"] == 0
    assert stats["rejected"] == 0
    assert stats["pending_manual_search"] == 2
    assert rows[0]["run_id"] == "open-search-test"
    assert rows[0]["query"] == '"family office" "July 8, 2026" appointment'
    assert rows[0]["query_set"] == "hard_news_core"
    assert rows[0]["status"] == "pending_manual_search"
    assert rows[0]["tool_source"] == "codex_builtin_search_required"
    assert rows[0]["notes"] == "Use Codex built-in search for this query and replace this row with adopted/rejected URL records."
    assert failure_rows == []


def test_open_search_firecrawl_provider_writes_agent_results_and_failures(tmp_path, monkeypatch):
    from tools.open_search import run_open_search

    config = tmp_path / "discovery_queries.yaml"
    out = tmp_path / "agent_open_search_results.jsonl"
    failures = tmp_path / "open_search.failures.jsonl"
    config.write_text(
        """
query_sets:
  hard_news_core:
    queries:
      - '"family office" "{date_text}" appointment'
  research_observation_core:
    queries:
      - '"family office governance" "{date_text_alt}"'
""",
        encoding="utf-8",
    )

    def fake_search(query, **kwargs):
        if "governance" in query:
            return []
        return [
            {
                "url": "https://example.com/a",
                "title": "Family office appoints CIO",
                "snippet": "A same-day leadership move.",
                "rank": 1,
                "source": "firecrawl_search",
            }
        ]

    monkeypatch.setattr("tools.open_search.firecrawl_search", fake_search)
    monkeypatch.setattr(
        "tools.open_search.read_url_with_fallback",
        lambda url, **kwargs: {
            "fetch_status": "ok",
            "fetch_method": "requests",
            "content_format": "html",
            "status_code": 200,
            "error": None,
        },
    )

    stats = run_open_search(
        run_id="open-search-test",
        date="2026-07-08",
        date_text="July 8, 2026",
        out=str(out),
        config=str(config),
        query_sets=["hard_news_core", "research_observation_core"],
        date_text_alt="8 July 2026",
        provider="firecrawl",
        api_key="key",
        failures_out=str(failures),
    )

    rows = list(read_jsonl(out))
    failure_rows = list(read_jsonl(failures))
    assert stats["queries"] == 2
    assert stats["records"] == 2
    assert stats["adopted"] == 1
    assert stats["rejected"] == 1
    assert rows[0]["run_id"] == "open-search-test"
    assert rows[0]["query"] == '"family office" "July 8, 2026" appointment'
    assert rows[0]["query_set"] == "hard_news_core"
    assert rows[0]["decision"] == "adopt"
    assert rows[0]["opened_url"] == "https://example.com/a"
    assert rows[0]["fetch_status"] == "ok"
    assert rows[0]["fetch_method"] == "requests"
    assert rows[0]["tool_source"] == "firecrawl_search"
    assert rows[0]["boundary"] == "firecrawl_search; open_web; unconfigured_source"
    assert rows[1]["decision"] == "reject"
    assert rows[1]["result_count"] == 0
    assert rows[1]["rejection_reason"] == "Firecrawl Search returned no results"
    assert failure_rows == []


def test_open_search_firecrawl_provider_does_not_mark_opened_url_when_url_read_fails(tmp_path, monkeypatch):
    from tools.open_search import run_open_search

    config = tmp_path / "discovery_queries.yaml"
    out = tmp_path / "agent_open_search_results.jsonl"
    config.write_text(
        """
query_sets:
  hard_news_core:
    queries:
      - '"family office" "{date_text}" appointment'
""",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "tools.open_search.firecrawl_search",
        lambda query, **kwargs: [
            {
                "url": "https://example.com/a",
                "title": "Family office appoints CIO",
                "snippet": "A same-day leadership move.",
                "rank": 1,
                "source": "firecrawl_search",
            }
        ],
    )
    monkeypatch.setattr(
        "tools.open_search.read_url_with_fallback",
        lambda url, **kwargs: {"fetch_status": "failed", "fetch_method": "firecrawl", "content_format": "markdown", "status_code": 403, "error": "blocked"},
    )

    run_open_search(
        run_id="open-search-test",
        date="2026-07-08",
        date_text="July 8, 2026",
        out=str(out),
        config=str(config),
        query_sets=["hard_news_core"],
        provider="firecrawl",
        api_key="key",
    )

    row = list(read_jsonl(out))[0]
    assert row["decision"] == "adopt"
    assert row["opened_url"] == ""
    assert row["fetch_status"] == "failed"
    assert row["read_error"] == "blocked"


def test_foi_open_search_parser_exposes_repo_native_open_search(tmp_path):
    from tools import foi

    args = foi.build_parser().parse_args(
        [
            "open-search",
            "--run-id",
            "open-search-cli",
            "--date",
            "2026-07-08",
            "--date-text",
            "July 8, 2026",
            "--out",
            str(tmp_path / "open.jsonl"),
            "--query-set",
            "hard_news_core",
            "--limit-per-query",
            "4",
            "--max-queries",
            "2",
        ]
    )

    assert args.command == "open-search"
    assert args.query_set == ["hard_news_core"]
    assert args.limit_per_query == 4
    assert args.max_queries == 2
    assert args.read_adopted_limit == 25
    assert args.provider == "codex"
