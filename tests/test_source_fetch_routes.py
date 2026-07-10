import yaml

from tools.build_source_fetch_routes import build_source_fetch_routes
from tools.source_patrol import load_fetch_routes, patrol_source


def test_build_source_fetch_routes_classifies_failed_sources(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    out = tmp_path / "routes.yaml"
    attempts.write_text(
        '{"domain":"readable.example","status":"success_no_relevant","pages_read":2,"created_at":"2026-07-10T00:00:00Z"}\n'
        '{"domain":"blocked.example","status":"failed","pages_read":0,"failure_reason":"HTTP 403","created_at":"2026-07-10T00:00:00Z"}\n'
        '{"domain":"paywall.example","status":"failed","pages_read":0,"failure_reason":"HTTP 401","created_at":"2026-07-10T00:00:00Z"}\n',
        encoding="utf-8",
    )

    stats = build_source_fetch_routes(str(attempts), str(out))

    routes = yaml.safe_load(out.read_text(encoding="utf-8"))["routes"]
    assert stats["mode_counts"] == {"requests": 2, "firecrawl": 1}
    assert routes["readable.example"]["mode"] == "requests"
    assert routes["blocked.example"]["mode"] == "firecrawl"
    assert routes["paywall.example"]["mode"] == "requests"
    assert load_fetch_routes(str(out))["blocked.example"]["mode"] == "firecrawl"


def test_patrol_source_uses_firecrawl_route_without_requests(monkeypatch):
    from tools.source_patrol import FirecrawlBudget

    def fail_requests(*args, **kwargs):
        raise AssertionError("requests should not run for a firecrawl-routed source")

    monkeypatch.setattr("tools.source_patrol.fetch_entrypoint", fail_requests)
    monkeypatch.setattr("tools.source_patrol.fetch_via_firecrawl", lambda url, budget: (200, "[Story](https://blocked.example/2026/07/10/story)"))
    budget = FirecrawlBudget("test-key", max_calls=1)

    _, _, attempt = patrol_source(
        run_id="route-test",
        date="2026-07-10",
        date_text="July 10, 2026",
        domain="blocked.example",
        source_config={"source_type": "media"},
        max_items=10,
        max_entrypoints=5,
        max_follow_links=0,
        timeout=5,
        user_agent="test-agent",
        firecrawl_budget=budget,
        fetch_route="firecrawl",
    )

    assert attempt["fetch_route"] == "firecrawl"
    assert attempt["requests_attempted"] is False
    assert attempt["firecrawl_used"] is True
    assert len(attempt["read_entrypoints"]) == 1
