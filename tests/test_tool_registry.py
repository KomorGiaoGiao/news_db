import yaml


def test_tool_registry_lists_strict_daily_toolchain():
    with open("tools/registry.yaml", "r", encoding="utf-8") as handle:
        registry = yaml.safe_load(handle)

    tools = {tool["name"]: tool for tool in registry["tools"]}
    for name in [
        "discovery-attempts",
        "candidate-map",
        "check-discovery-depth",
        "source-patrol",
        "source-sweep",
        "search-news",
        "research-candidates",
        "validate-dates",
        "normalize-items",
        "write-items",
        "research-brief",
        "social-watchlist",
        "check-brief-quality",
    ]:
        assert name in tools
        assert tools[name]["command"]
        assert tools[name]["purpose"]

    assert "render-report" not in tools
    assert "run-strict-daily" not in tools
    assert "data/run_logs/*.discovery.attempts.jsonl" in tools["discovery-attempts"]["outputs"]
    assert "data/run_logs/*.candidate_map.jsonl" in tools["candidate-map"]["outputs"]
    assert "data/run_logs/*.discovery_depth.json" in tools["check-discovery-depth"]["outputs"]
    assert "data/run_logs/*.attempts.jsonl" in tools["source-sweep"]["outputs"]
    assert "data/run_logs/*.source_patrol.seen.jsonl" in tools["source-patrol"]["outputs"]
    assert "data/run_logs/*.source_patrol.attempts.jsonl" in tools["source-patrol"]["outputs"]
    assert tools["social-watchlist"]["scope"] == "social_signal"
