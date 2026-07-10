import subprocess
import sys
import time

from tools.common.jsonl import read_jsonl
from tools.fetch_article import fetch_articles
from tools.search_news import load_queries, parse_rss_feed, run_search
from tools.source_patrol import run_source_patrol
from tools.source_sweep import build_source_queries, run_source_sweep


def test_load_queries_expands_configured_query_sets():
    queries = load_queries("broad_en,risk_en")

    query_texts = [query for _, query in queries]
    assert "family office appointment" in query_texts
    assert "family office regulatory investigation" in query_texts
    assert "tycoon family scandal" in query_texts
    assert "political dynasty corruption" in query_texts


def test_load_queries_expands_date_placeholder():
    queries = load_queries("date_anchor_en,vertical_source_sweep_en", date_value="July 2, 2026")

    query_texts = [query for _, query in queries]
    assert '"family office" "July 2, 2026"' in query_texts
    assert '"tycoon family" "July 2, 2026"' in query_texts
    assert '"family-controlled company" "July 2, 2026"' in query_texts
    assert 'site:asianprivatebanker.com "July 2, 2026"' in query_texts
    assert 'site:famcap.com "July 2, 2026"' in query_texts
    assert 'site:billionaires.africa "July 2, 2026"' in query_texts
    assert 'site:hubbis.com "July 2, 2026"' in query_texts
    assert 'site:familybusiness.org "July 2, 2026"' in query_texts
    assert 'site:familyoffices.com "July 2, 2026"' in query_texts
    assert all("{date}" not in query for query in query_texts)


def test_load_queries_includes_added_vertical_query_sets():
    queries = load_queries("family_business_verticals_en,allocation_verticals_en", date_value="July 2, 2026")

    query_texts = [query for _, query in queries]
    assert 'site:familybusinessmagazine.com "July 2, 2026" succession' in query_texts
    assert 'site:privateequityinternational.com "July 2, 2026" "family office"' in query_texts
    assert 'site:familybusiness.org "July 2, 2026" succession' in query_texts


def test_load_queries_includes_batch0_family_capital_ecosystem():
    queries = load_queries("batch0_family_capital_ecosystem_en", date_value="July 2, 2026")

    query_texts = [query for _, query in queries]
    assert '"family office" "July 2, 2026"' in query_texts
    assert '"billionaire family" "July 2, 2026"' in query_texts
    assert '"tycoon family" scandal "July 2, 2026"' in query_texts
    assert '"billionaire heir" allegation "July 2, 2026"' in query_texts
    assert '"political dynasty" corruption "July 2, 2026"' in query_texts
    assert '"family-controlled company" Africa "July 2, 2026"' in query_texts
    assert all("{date}" not in query for query in query_texts)


def test_search_rss_dedupes_urls_and_writes_failures(monkeypatch, tmp_path):
    out = tmp_path / "search.jsonl"
    calls = {"count": 0}

    def fake_search(run_id, query, limit, user_agent, request_timeout):
        calls["count"] += 1
        if calls["count"] == 1:
            return [
                {"url": "https://example.com/a", "title": "A", "published_at": "2026-07-02T00:00:00Z", "language": "en"},
                {"url": "https://example.com/a", "title": "A duplicate", "published_at": "2026-07-02T00:00:01Z", "language": "en"},
            ]
        raise RuntimeError("boom")

    monkeypatch.setattr("tools.search_news.search_rss", fake_search)

    count, failures = run_search("run-search", "broad_en", "rss", str(out), limit=2, since="24h")

    records = list(read_jsonl(out))
    failure_records = list(read_jsonl(f"{out}.failures.jsonl"))
    assert count == 1
    assert failures >= 1
    assert len(records) == 1
    assert records[0]["url"] == "https://example.com/a"
    assert len(failure_records) == failures
    assert failure_records[0]["error"] == "boom"


def test_run_search_expands_date_placeholder_into_recorded_query(monkeypatch, tmp_path):
    out = tmp_path / "search-date.jsonl"

    def fake_search(run_id, query, limit, user_agent, request_timeout):
        return [{"url": "https://example.com/date", "title": "Dated", "published_at": "2026-07-02T00:00:00Z", "language": "en"}]

    monkeypatch.setattr("tools.search_news.search_rss", fake_search)

    count, failures = run_search(
        "run-date",
        "date_anchor_en",
        "rss",
        str(out),
        limit=1,
        since="24h",
        date_value="July 2, 2026",
    )

    records = list(read_jsonl(out))
    assert count == 1
    assert failures == 0
    assert records[0]["query"] == '"family office" "July 2, 2026"'
    assert "{date}" not in records[0]["query"]


def test_search_news_cli_accepts_date_placeholder(tmp_path):
    out = tmp_path / "dry-search.jsonl"

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.search_news",
            "--run-id",
            "dry-search",
            "--query-set",
            "date_anchor_en",
            "--date",
            "July 2, 2026",
            "--out",
            str(out),
            "--dry-run",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert out.exists()


def test_search_news_cli_defaults_to_rss(monkeypatch, tmp_path):
    import tools.search_news as search_news

    out = tmp_path / "default-source.jsonl"
    seen = {}

    def fake_run_search(
        run_id,
        query_set,
        source,
        out,
        limit,
        failures_out=None,
        since=None,
        user_agent=None,
        rate_limit_seconds=0.0,
        request_timeout=20,
        max_queries=None,
        date_value=None,
    ):
        seen["source"] = source
        return 0, 0

    monkeypatch.setattr(search_news, "run_search", fake_run_search)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "search_news",
            "--run-id",
            "default-source",
            "--query-set",
            "broad_en",
            "--out",
            str(out),
        ],
    )

    assert search_news.main() == 0
    assert seen["source"] == "rss"


def test_source_sweep_defaults_to_all_configured_sources(tmp_path):
    config = tmp_path / "source_weights.yaml"
    config.write_text(
        """
source_weights:
  familywealthreport.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.86
  sec.gov:
    source_type: official_regulatory
    base_evidence_level: A
    reliability_score: 1.0
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    queries = build_source_queries("July 1, 2026", str(config))

    assert queries == [
        {
            "domain": "familywealthreport.com",
            "query": 'site:familywealthreport.com "July 1, 2026"',
            "source_type": "family_office_vertical_media",
            "reliability_score": 0.86,
        },
        {
            "domain": "sec.gov",
            "query": 'site:sec.gov "July 1, 2026"',
            "source_type": "official_regulatory",
            "reliability_score": 1.0,
        },
    ]


def test_source_sweep_vertical_only_filters_non_vertical_sources(tmp_path):
    config = tmp_path / "source_weights.yaml"
    config.write_text(
        """
source_weights:
  familywealthreport.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.86
  sec.gov:
    source_type: official_regulatory
    base_evidence_level: A
    reliability_score: 1.0
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    queries = build_source_queries("July 1, 2026", str(config), include_official=False)

    assert [query["domain"] for query in queries] == ["familywealthreport.com"]


def test_source_patrol_attempts_every_configured_source(monkeypatch, tmp_path):
    config = tmp_path / "source_weights.yaml"
    out = tmp_path / "source-patrol.jsonl"
    seen = tmp_path / "source-patrol.seen.jsonl"
    attempts = tmp_path / "source-patrol.attempts.jsonl"
    config.write_text(
        """
source_weights:
  caproasia.com:
    source_type: private_wealth_vertical_media
    base_evidence_level: B
    reliability_score: 0.82
    entrypoints:
      - https://www.caproasia.com/
    keywords:
      - offshore CNY
  blocked.example:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.7
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    def fake_fetch(url, user_agent, timeout):
        if "blocked" in url:
            raise RuntimeError("blocked")
        if "private-wealth-news" in url:
            return (
                200,
                """
                <html><body>
                  <a href="/2026/07/05/china-brokerage-guotai-haitong-securities-receives-china-regulatory-approval-to-trade-offshore-cny-effective-6-7-26/">Offshore CNY approval effective 6/7/26</a>
                  <a href="/about/">About</a>
                </body></html>
                """,
            )
        return (
            200,
            """
            <html><body>
              <a href="/category/news/private-wealth-news/">Private Banking / Private Wealth</a>
              <a href="/about/">About</a>
            </body></html>
            """,
        )

    monkeypatch.setattr("tools.source_patrol.fetch_entrypoint", fake_fetch)

    stats = run_source_patrol(
        "patrol-test",
        "2026-07-06",
        "July 6, 2026",
        str(out),
        str(attempts),
        seen_out=str(seen),
        config_path=str(config),
        max_items_per_source=10,
        max_follow_links_per_source=2,
        workers=2,
    )

    records = list(read_jsonl(out))
    seen_rows = list(read_jsonl(seen))
    attempt_rows = list(read_jsonl(attempts))
    assert stats["sources"] == 2
    assert stats["attempted"] == 2
    assert stats["records"] == 1
    assert stats["workers"] == 2
    assert stats["seen_records"] >= 2
    assert any(row["matched"] for row in seen_rows)
    assert any(row["matched"] and not row["candidate_link"] for row in seen_rows)
    assert any(row["candidate_link"] for row in seen_rows)
    assert any(not row["matched"] for row in seen_rows)
    assert any(row["depth"] == 1 for row in seen_rows)
    assert {row["domain"] for row in attempt_rows} == {"caproasia.com", "blocked.example"}
    assert {row["status"] for row in attempt_rows} == {"success_relevant", "failed"}
    assert next(row for row in attempt_rows if row["domain"] == "caproasia.com")["pages_read"] == 2
    assert next(row for row in attempt_rows if row["domain"] == "caproasia.com")["followed_links"] == 1
    assert attempt_rows[0]["sample_seen_links"]
    assert records[0]["source"] == "source_patrol"
    assert records[0]["domain"] == "caproasia.com"


def test_source_patrol_deadline_writes_failed_attempts(monkeypatch, tmp_path):
    config = tmp_path / "source_weights.yaml"
    out = tmp_path / "source-patrol.jsonl"
    seen = tmp_path / "source-patrol.seen.jsonl"
    attempts = tmp_path / "source-patrol.attempts.jsonl"
    config.write_text(
        """
source_weights:
  slow-one.example:
    source_type: family_office_vertical_media
  slow-two.example:
    source_type: family_office_vertical_media
""",
        encoding="utf-8",
    )

    def slow_fetch(url, user_agent, timeout):
        time.sleep(0.2)
        return (200, "<html><body><a href='/x'>Family Office Article</a></body></html>")

    monkeypatch.setattr("tools.source_patrol.fetch_entrypoint", slow_fetch)

    stats = run_source_patrol(
        "patrol-deadline-test",
        "2026-07-06",
        "July 6, 2026",
        str(out),
        str(attempts),
        seen_out=str(seen),
        config_path=str(config),
        workers=2,
        deadline_seconds=0,
    )

    rows = list(read_jsonl(attempts))
    assert stats["sources"] == 2
    assert len(rows) == 2
    assert {row["status"] for row in rows} == {"failed"}
    assert all(row["failure_reason"] == "source patrol deadline exceeded" for row in rows)


def test_source_patrol_prioritizes_dated_articles_over_category_links():
    from tools.source_patrol import extract_links

    html = """
    <html><body>
      <a href="/category/news/">Breaking</a>
      <a href="/category/news/private-wealth-news/">Private Banking / Private Wealth</a>
      <a href="/category/news/family-office-news/">Family Office</a>
      <a href="/2026/07/05/france-billionaire-lvmh-chairman-ceo-bernard-arnault-tax-ruling/">France Billionaire LVMH Chairman & CEO Bernard Arnault Tax Ruling</a>
    </body></html>
    """

    links = extract_links("https://www.caproasia.com/category/news/private-wealth-news/", html, 1)

    assert links[0]["url"].endswith("/2026/07/05/france-billionaire-lvmh-chairman-ceo-bernard-arnault-tax-ruling/")


def test_source_patrol_keeps_old_or_undated_matches_in_seen_only(monkeypatch, tmp_path):
    config = tmp_path / "source_weights.yaml"
    out = tmp_path / "source-patrol.jsonl"
    seen = tmp_path / "source-patrol.seen.jsonl"
    attempts = tmp_path / "source-patrol.attempts.jsonl"
    config.write_text(
        """
source_weights:
  famcap.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.8
    entrypoints:
      - https://www.famcap.com/
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    def fake_fetch(url, user_agent, timeout):
        return (
            200,
            """
            <html><body>
              <a href="/2021/05/the-new-multi-family-office-the-family-backed-investment-fund/">The new multi-family office – the family-backed investment fund</a>
              <a href="/family-office/">Family Office</a>
            </body></html>
            """,
        )

    monkeypatch.setattr("tools.source_patrol.fetch_entrypoint", fake_fetch)

    stats = run_source_patrol(
        "patrol-noise-test",
        "2026-07-01",
        "July 1, 2026",
        str(out),
        str(attempts),
        seen_out=str(seen),
        config_path=str(config),
        max_items_per_source=10,
        max_follow_links_per_source=0,
        workers=1,
    )

    records = list(read_jsonl(out))
    seen_rows = list(read_jsonl(seen))
    assert stats["records"] == 0
    assert records == []
    assert any(row["matched"] for row in seen_rows)
    assert all(not row["candidate_link"] for row in seen_rows)
    assert any(row["date_status"] in {"other_date", "unclear"} for row in seen_rows)


def test_source_weights_include_expanded_family_office_sources():
    queries = build_source_queries("July 1, 2026")
    domains = {query["domain"] for query in queries}

    expected_domains = {
        "andsimple.co",
        "familyoffice.com",
        "familyofficeassociation.us",
        "swfinstitute.org",
        "agreusgroup.com",
        "eqs-news.com",
        "globenewswire.com",
        "prnewswire.com",
        "businesswire.com",
        "justia.com",
        "law360.com",
        "linkedin.com",
        "philanthropy.com",
        "philanthropynewsdigest.org",
        "insidephilanthropy.com",
        "foundationcenter.org",
        "conference-board.org",
        "familyofficenetworks.com",
    }
    assert expected_domains <= domains
    assert len(domains) >= 60


def test_discovery_queries_include_high_value_source_type_sweeps():
    import yaml

    with open("configs/discovery_queries.yaml", "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    query_sets = config["query_sets"]

    for name in [
        "press_release_sources_en",
        "legal_sources_en",
        "philanthropy_foundation_sources_en",
        "conference_agenda_sources_en",
        "linkedin_people_moves_en",
    ]:
        assert name in query_sets

    all_queries = "\n".join(
        query
        for query_set in query_sets.values()
        for query in query_set.get("queries", [])
    )
    for expected in [
        "site:eqs-news.com",
        "site:globenewswire.com",
        "site:prnewswire.com",
        "site:justia.com",
        "site:law360.com",
        "site:linkedin.com",
        "site:philanthropy.com",
        "site:insidephilanthropy.com",
        "site:conference-board.org",
    ]:
        assert expected in all_queries


def test_source_sweep_includes_new_vertical_source_types(tmp_path):
    config = tmp_path / "source_weights.yaml"
    config.write_text(
        """
source_weights:
  hubbis.com:
    source_type: private_wealth_vertical_media
    base_evidence_level: B
    reliability_score: 0.8
  familybusiness.org:
    source_type: family_business_vertical_media
    base_evidence_level: B
    reliability_score: 0.76
  familyoffices.com:
    source_type: family_office_community_media
    base_evidence_level: C
    reliability_score: 0.62
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    queries = build_source_queries("July 1, 2026", str(config), include_official=False)

    assert {"domain": "hubbis.com", "query": 'site:hubbis.com "July 1, 2026"', "source_type": "private_wealth_vertical_media", "reliability_score": 0.8} in queries
    assert {"domain": "familybusiness.org", "query": 'site:familybusiness.org "July 1, 2026"', "source_type": "family_business_vertical_media", "reliability_score": 0.76} in queries
    assert all(query["domain"] != "familyoffices.com" for query in queries)


def test_source_sweep_imports_manual_results_as_search_results(tmp_path):
    config = tmp_path / "source_weights.yaml"
    manual = tmp_path / "manual.jsonl"
    out = tmp_path / "source-sweep.jsonl"
    attempts = tmp_path / "source-sweep.attempts.jsonl"
    log = tmp_path / "source-sweep.run_log.md"
    config.write_text(
        """
source_weights:
  asianprivatebanker.com:
    source_type: private_wealth_vertical_media
    base_evidence_level: B
    reliability_score: 0.84
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )
    manual.write_text(
        '{"domain":"asianprivatebanker.com","url":"https://asianprivatebanker.com/a","title":"A","snippet":"Seen on July 1","published_at":"2026-07-01"}\n',
        encoding="utf-8",
    )

    stats = run_source_sweep(
        "source-sweep-test",
        "July 1, 2026",
        str(out),
        str(config),
        manual_results=str(manual),
        run_log=str(log),
        attempts_out=str(attempts),
    )

    records = list(read_jsonl(out))
    attempt_records = list(read_jsonl(attempts))
    assert stats == {"queries": 1, "records": 1, "failures": 0}
    assert records[0]["run_id"] == "source-sweep-test"
    assert records[0]["source"] == "source_sweep_manual"
    assert records[0]["query"] == 'site:asianprivatebanker.com "July 1, 2026"'
    assert records[0]["boundary"] == "source_sweep_manual; configured_source"
    assert attempt_records == [
        {
            "run_id": "source-sweep-test",
            "date_text": "July 1, 2026",
            "domain": "asianprivatebanker.com",
            "query": 'site:asianprivatebanker.com "July 1, 2026"',
            "source_type": "private_wealth_vertical_media",
            "attempted": True,
            "tool_source": "manual_open_web",
            "status": "success",
            "result_count": 1,
            "adopted_count": 1,
            "excluded_count": 0,
            "failure_reason": "",
        }
    ]
    log_text = log.read_text(encoding="utf-8")
    assert "asianprivatebanker.com" in log_text
    assert "attempted" in log_text
    assert "result_count" in log_text
    assert "adopted_count" in log_text


def test_source_sweep_records_success_no_relevant_manual_attempts(tmp_path):
    config = tmp_path / "source_weights.yaml"
    manual = tmp_path / "manual.jsonl"
    out = tmp_path / "source-sweep.jsonl"
    attempts = tmp_path / "source-sweep.attempts.jsonl"
    config.write_text(
        """
source_weights:
  sec.gov:
    source_type: official_regulatory
    base_evidence_level: A
    reliability_score: 1.0
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )
    manual.write_text(
        '{"domain":"sec.gov","status":"success_no_relevant","result_count":3,"adopted_count":0,"excluded_count":3,"failure_reason":"searched live web; no relevant family-office item"}\n',
        encoding="utf-8",
    )

    stats = run_source_sweep(
        "source-sweep-no-relevant",
        "July 1, 2026",
        str(out),
        str(config),
        manual_results=str(manual),
        attempts_out=str(attempts),
        include_official=True,
    )

    assert stats == {"queries": 1, "records": 0, "failures": 0}
    assert list(read_jsonl(out)) == []
    attempt = list(read_jsonl(attempts))[0]
    assert attempt["attempted"] is True
    assert attempt["status"] == "success_no_relevant"
    assert attempt["result_count"] == 3
    assert attempt["adopted_count"] == 0
    assert attempt["excluded_count"] == 3
    assert attempt["failure_reason"] == "searched live web; no relevant family-office item"


def test_parse_rss_feed_extracts_items():
    xml = """<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Family office investment</title>
        <link>https://example.com/rss-a</link>
        <description>Family office invested.</description>
        <pubDate>Thu, 02 Jul 2026 00:00:00 GMT</pubDate>
      </item>
    </channel></rss>
    """

    records = parse_rss_feed("run-rss", "family office", xml)

    assert records == [
        {
            "run_id": "run-rss",
            "query": "family office",
            "source": "rss",
            "url": "https://example.com/rss-a",
            "title": "Family office investment",
            "snippet": "Family office invested.",
            "published_at": "Thu, 02 Jul 2026 00:00:00 GMT",
            "language": None,
            "rank": 1,
        }
    ]


def test_search_passes_user_agent_and_rate_limits(monkeypatch, tmp_path):
    out = tmp_path / "search.jsonl"
    seen = {"user_agent": None, "sleep": 0}

    def fake_search(run_id, query, limit, user_agent, request_timeout):
        seen["user_agent"] = user_agent
        seen["request_timeout"] = request_timeout
        return [{"url": "https://example.com/a", "title": "A", "published_at": "2026-07-02T00:00:00Z", "language": "en"}]

    def fake_sleep(seconds):
        seen["sleep"] += seconds

    monkeypatch.setattr("tools.search_news.search_rss", fake_search)
    monkeypatch.setattr("tools.search_news.time.sleep", fake_sleep)

    count, failures = run_search(
        "run-search",
        "broad_en",
        "rss",
        str(out),
        limit=1,
        since="24h",
        user_agent="CustomAgent/1.0",
        rate_limit_seconds=0.25,
        request_timeout=7,
    )

    assert count == 1
    assert failures == 0
    assert seen["user_agent"] == "CustomAgent/1.0"
    assert seen["request_timeout"] == 7
    assert seen["sleep"] >= 0.25


def test_search_api_placeholder_records_failure(tmp_path):
    out = tmp_path / "search-api.jsonl"

    count, failures = run_search("run-api", "broad_en", "search_api", str(out), limit=1, since="24h")

    assert count == 0
    assert failures >= 1
    failure_records = list(read_jsonl(f"{out}.failures.jsonl"))
    assert "not configured" in failure_records[0]["error"]


def test_search_respects_max_queries(monkeypatch, tmp_path):
    out = tmp_path / "max-queries.jsonl"
    calls = {"count": 0}

    def fake_search(run_id, query, limit, user_agent, request_timeout):
        calls["count"] += 1
        return []

    monkeypatch.setattr("tools.search_news.search_rss", fake_search)

    run_search("run-max", "broad_en", "rss", str(out), limit=50, since="24h", max_queries=2)

    assert calls["count"] == 2


def test_fetch_articles_writes_html_and_metadata(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    html_dir = tmp_path / "html"
    input_path.write_text(
        '{"run_id":"run-fetch","query":"family office","source":"fixture","url":"https://example.com/a","title":"A","created_at":"2026-07-02T00:00:00Z"}\n'
        '{"run_id":"run-fetch","query":"family office","source":"fixture","url":"https://example.com/b","title":"B","created_at":"2026-07-02T00:00:00Z"}\n',
        encoding="utf-8",
    )

    class Response:
        def __init__(self, status_code, text, content_type):
            self.status_code = status_code
            self.text = text
            self.headers = {"content-type": content_type}

    def fake_get(url, timeout, headers):
        if url.endswith("/a"):
            return Response(200, "<html><body><p>ok</p></body></html>", "text/html")
        return Response(403, "", "text/html")

    monkeypatch.setattr("tools.fetch_article.requests.get", fake_get)

    count, failures = fetch_articles("run-fetch", str(input_path), str(out), str(html_dir), timeout=5, limit=None)

    records = list(read_jsonl(out))
    assert count == 2
    assert failures == 1
    assert records[0]["fetch_status"] == "ok"
    assert records[1]["fetch_status"] == "failed"
    assert records[1]["status_code"] == 403
    assert (html_dir / records[0]["html_path"].split("/")[-1]).exists()


def test_fetch_articles_passes_user_agent_and_rate_limits(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    html_dir = tmp_path / "html"
    seen = {"user_agent": None, "sleep": 0}
    input_path.write_text(
        '{"run_id":"run-fetch","query":"family office","source":"fixture","url":"https://example.com/a","title":"A","created_at":"2026-07-02T00:00:00Z"}\n',
        encoding="utf-8",
    )

    class Response:
        status_code = 200
        text = "<html><body><p>ok</p></body></html>"
        headers = {"content-type": "text/html"}

    def fake_get(url, timeout, headers):
        seen["user_agent"] = headers["User-Agent"]
        return Response()

    def fake_sleep(seconds):
        seen["sleep"] += seconds

    monkeypatch.setattr("tools.fetch_article.requests.get", fake_get)
    monkeypatch.setattr("tools.fetch_article.time.sleep", fake_sleep)

    fetch_articles(
        "run-fetch",
        str(input_path),
        str(out),
        str(html_dir),
        timeout=5,
        limit=None,
        user_agent="FetchAgent/1.0",
        rate_limit_seconds=0.2,
    )

    assert seen["user_agent"] == "FetchAgent/1.0"
    assert seen["sleep"] >= 0.2


def test_fetch_articles_writes_failure_jsonl(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    failures_out = tmp_path / "fetch.failures.jsonl"
    html_dir = tmp_path / "html"
    input_path.write_text(
        '{"run_id":"run-fetch","query":"family office","source":"fixture","url":"https://example.com/fail","title":"Fail","created_at":"2026-07-02T00:00:00Z"}\n',
        encoding="utf-8",
    )

    def fake_get(url, timeout, headers):
        raise TimeoutError("timeout")

    monkeypatch.setattr("tools.fetch_article.requests.get", fake_get)

    count, failures = fetch_articles(
        "run-fetch",
        str(input_path),
        str(out),
        str(html_dir),
        timeout=5,
        limit=None,
        failures_out=str(failures_out),
    )

    assert count == 1
    assert failures == 1
    failure_records = list(read_jsonl(failures_out))
    assert failure_records[0]["url"] == "https://example.com/fail"
    assert "timeout" in failure_records[0]["error"]


def test_fetch_articles_reuses_cached_source_patrol_content(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    html_dir = tmp_path / "html"
    seen_path = tmp_path / "source_patrol.seen.jsonl"
    input_path.write_text(
        '{"run_id":"run-fetch","query":"source_patrol:example.com","source":"source_patrol","url":"https://example.com/a","title":"A","created_at":"2026-07-02T00:00:00Z"}\n',
        encoding="utf-8",
    )
    seen_path.write_text(
        '{"url":"https://example.com/a","markdown":"# A\\n\\nFamily office article body from source patrol cache."}\n',
        encoding="utf-8",
    )

    count, failures = fetch_articles(
        "run-fetch",
        str(input_path),
        str(out),
        str(html_dir),
        timeout=5,
        limit=None,
        cached_content_path=str(seen_path),
    )

    records = list(read_jsonl(out))
    cached_path = html_dir / records[0]["html_path"].split("/")[-1]
    assert count == 1
    assert failures == 0
    assert records[0]["fetch_status"] == "ok"
    assert records[0]["fetch_method"] == "cached_source_patrol"
    assert records[0]["content_format"] == "markdown"
    assert cached_path.read_text(encoding="utf-8").startswith("# A")


def test_fetch_articles_rejects_pdf_and_oversized_responses(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    failures_out = tmp_path / "failures.jsonl"
    html_dir = tmp_path / "html"
    input_path.write_text(
        '{"run_id":"run-fetch","url":"https://example.com/report.pdf","title":"PDF"}\n'
        '{"run_id":"run-fetch","url":"https://example.com/article","title":"Large"}\n',
        encoding="utf-8",
    )
    class Response:
        def __init__(self, text, content_type):
            self.status_code = 200
            self.text = text
            self.headers = {"content-type": content_type}

    def fake_get(url, timeout, headers):
        if url.endswith(".pdf"):
            return Response("%PDF-1.6 binary", "application/pdf")
        return Response("<html><body>" + ("x" * 200) + "</body></html>", "text/html")

    monkeypatch.setattr("tools.fetch_article.requests.get", fake_get)

    count, failures = fetch_articles(
        "run-fetch",
        str(input_path),
        str(out),
        str(html_dir),
        timeout=5,
        limit=None,
        max_content_chars=100,
        firecrawl_api_key=None,
        failures_out=str(failures_out),
    )

    records = list(read_jsonl(out))
    assert count == 2
    assert failures == 2
    assert {record["error"] for record in records} == {"non_html_url", "body_too_large"}
    assert all(record["fetch_status"] == "failed" for record in records)


def test_fetch_articles_rejects_homepage_cache(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    html_dir = tmp_path / "html"
    seen_path = tmp_path / "source_patrol.seen.jsonl"
    input_path.write_text('{"run_id":"run-fetch","url":"https://example.com/","title":"Home"}\n', encoding="utf-8")
    seen_path.write_text(
        '{"url":"https://example.com/","content":"<html><body>Long listing page</body></html>","content_format":"html","content_type":"text/html"}\n',
        encoding="utf-8",
    )
    class Response:
        status_code = 200
        text = "<html><body>Long listing page</body></html>"
        headers = {"content-type": "text/html"}

    monkeypatch.setattr("tools.fetch_article.requests.get", lambda *args, **kwargs: Response())

    count, failures = fetch_articles(
        "run-fetch", str(input_path), str(out), str(html_dir), timeout=5, limit=None,
        cached_content_path=str(seen_path), firecrawl_api_key=None,
    )

    assert count == 1
    assert failures == 1
    record = list(read_jsonl(out))[0]
    assert record["error"] == "non_article_page"
    assert record["page_type"] == "homepage"


def test_fetch_articles_does_not_use_firecrawl_for_pdf(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    html_dir = tmp_path / "html"
    input_path.write_text('{"run_id":"run-fetch","url":"https://example.com/report.pdf","title":"PDF"}\n', encoding="utf-8")

    class Response:
        status_code = 200
        text = "%PDF-1.6 binary"
        headers = {"content-type": "application/pdf"}

    monkeypatch.setattr("tools.fetch_article.requests.get", lambda *args, **kwargs: Response())
    monkeypatch.setattr(
        "tools.firecrawl.firecrawl_scrape",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Firecrawl must not scrape PDFs")),
    )

    _, failures = fetch_articles(
        "run-fetch", str(input_path), str(out), str(html_dir), timeout=5, limit=None, firecrawl_api_key="test-key"
    )

    assert failures == 1
    assert list(read_jsonl(out))[0]["error"] == "non_html_url"


def test_fetch_articles_falls_back_to_firecrawl(monkeypatch, tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "fetch.jsonl"
    html_dir = tmp_path / "html"
    input_path.write_text(
        '{"run_id":"run-fetch","query":"family office","source":"fixture","url":"https://example.com/a","title":"A","created_at":"2026-07-02T00:00:00Z"}\n',
        encoding="utf-8",
    )

    class Response:
        status_code = 403
        text = ""
        headers = {"content-type": "text/html"}

    def fake_get(url, timeout, headers):
        return Response()

    def fake_firecrawl(url, api_key, timeout_ms=30000, only_main_content=True):
        return {
            "ok": True,
            "http_status": 200,
            "markdown": "# A\n\nFamily office article body from Firecrawl.",
        }

    monkeypatch.setattr("tools.fetch_article.requests.get", fake_get)
    monkeypatch.setattr("tools.firecrawl.firecrawl_scrape", fake_firecrawl)

    count, failures = fetch_articles(
        "run-fetch",
        str(input_path),
        str(out),
        str(html_dir),
        timeout=5,
        limit=None,
        firecrawl_api_key="test-key",
    )

    records = list(read_jsonl(out))
    assert count == 1
    assert failures == 0
    assert records[0]["fetch_status"] == "ok"
    assert records[0]["fetch_method"] == "firecrawl"
    assert records[0]["content_format"] == "markdown"


def test_failed_source_patrol_attempt_includes_firecrawl_fields():
    from tools.source_patrol import failed_attempt

    attempt = failed_attempt(
        "run",
        "2026-07-08",
        "July 8, 2026",
        "example.com",
        {"source_type": "media"},
        ["https://example.com/"],
        "source patrol deadline exceeded",
    )

    assert attempt["status"] == "failed"
    assert attempt["firecrawl_used"] is False
    assert attempt["firecrawl_fallback_count"] == 0


def test_source_patrol_streams_attempts_as_each_parallel_source_finishes(monkeypatch, tmp_path):
    from tools.source_patrol import run_source_patrol

    config = tmp_path / "sources.yaml"
    out = tmp_path / "patrol.jsonl"
    seen = tmp_path / "seen.jsonl"
    attempts = tmp_path / "attempts.jsonl"
    snapshots: list[int] = []
    config.write_text(
        """
source_weights:
  a.example:
    source_type: media
  b.example:
    source_type: media
""",
        encoding="utf-8",
    )

    def fake_patrol(run_id, date, date_text, domain, source_config, *args, **kwargs):
        if attempts.exists():
            snapshots.append(sum(1 for _ in attempts.open(encoding="utf-8")))
        return (
            [{"run_id": run_id, "query": f"source_patrol:{domain}", "url": f"https://{domain}/a", "title": domain}],
            [{"run_id": run_id, "domain": domain, "url": f"https://{domain}/a", "title": domain}],
            {
                "run_id": run_id,
                "domain": domain,
                "attempted": True,
                "status": "success_relevant",
                "items_seen": 1,
                "pages_read": 1,
                "followed_links": 0,
                "adopted_count": 1,
                "excluded_count": 0,
                "failure_reason": "",
            },
        )

    monkeypatch.setattr("tools.source_patrol.patrol_source", fake_patrol)

    stats = run_source_patrol(
        "stream-test",
        "2026-07-10",
        "July 10, 2026",
        str(out),
        str(attempts),
        str(seen),
        str(config),
        workers=2,
    )

    assert stats["sources"] == 2
    assert sum(1 for _ in attempts.open(encoding="utf-8")) == 2
    assert sum(1 for _ in seen.open(encoding="utf-8")) == 2
    assert sum(1 for _ in out.open(encoding="utf-8")) == 2
    assert snapshots and min(snapshots) < 2


def test_extract_links_skips_invalid_href_without_crashing():
    from tools.source_patrol import extract_links

    links = extract_links(
        "https://example.com/",
        '<a href="http://[bad">Bad</a><a href="/news/2026/07/10/family-office">Good family office link</a>',
        10,
    )

    assert [link["url"] for link in links] == ["https://example.com/news/2026/07/10/family-office"]


def test_source_patrol_records_worker_exception_as_failed_attempt(monkeypatch, tmp_path):
    from tools.source_patrol import run_source_patrol

    config = tmp_path / "sources.yaml"
    out = tmp_path / "patrol.jsonl"
    seen = tmp_path / "seen.jsonl"
    attempts = tmp_path / "attempts.jsonl"
    config.write_text(
        """
source_weights:
  broken.example:
    source_type: media
""",
        encoding="utf-8",
    )

    def broken_patrol(*args, **kwargs):
        raise ValueError("Invalid IPv6 URL")

    monkeypatch.setattr("tools.source_patrol.patrol_source", broken_patrol)

    stats = run_source_patrol(
        "worker-exception-test",
        "2026-07-10",
        "July 10, 2026",
        str(out),
        str(attempts),
        str(seen),
        str(config),
        workers=2,
    )

    rows = list(read_jsonl(attempts))
    assert stats["sources"] == 1
    assert rows[0]["domain"] == "broken.example"
    assert rows[0]["status"] == "failed"
    assert "Invalid IPv6 URL" in rows[0]["failure_reason"]


def test_source_patrol_caches_requests_page_content_in_seen_records(monkeypatch, tmp_path):
    from tools.source_patrol import run_source_patrol

    config = tmp_path / "sources.yaml"
    out = tmp_path / "patrol.jsonl"
    seen = tmp_path / "seen.jsonl"
    attempts = tmp_path / "attempts.jsonl"
    config.write_text(
        """
source_weights:
  example.com:
    source_type: media
    entrypoints:
      - https://example.com/
    keywords:
      - family office
""",
        encoding="utf-8",
    )

    html = """
<html><body>
  <a href="https://example.com/2026/07/10/family-office-news">Family office news July 10 2026</a>
</body></html>
"""

    class Response:
        status_code = 200
        text = html
        headers = {"content-type": "text/html"}

    monkeypatch.setattr("tools.source_patrol.requests.get", lambda *args, **kwargs: Response())

    run_source_patrol(
        "cache-test",
        "2026-07-10",
        "July 10, 2026",
        str(out),
        str(attempts),
        str(seen),
        str(config),
        workers=1,
        max_follow_links_per_source=0,
        no_firecrawl=True,
    )

    rows = list(read_jsonl(seen))
    assert rows[0]["markdown"].strip().startswith("<html>")
    assert rows[0]["content_format"] == "html"
