import yaml


def test_tool_registry_lists_strict_daily_toolchain():
    with open("tools/registry.yaml", "r", encoding="utf-8") as handle:
        registry = yaml.safe_load(handle)

    tools = {tool["name"]: tool for tool in registry["tools"]}
    for name in [
        "source-sweep",
        "search-news",
        "research-candidates",
        "validate-dates",
        "normalize-items",
        "write-items",
        "research-brief",
        "run-strict-daily",
        "social-watchlist",
        "check-brief-quality",
    ]:
        assert name in tools
        assert tools[name]["command"]
        assert tools[name]["purpose"]

    assert "render-report" not in tools
    assert "data/run_logs/*.attempts.jsonl" in tools["source-sweep"]["outputs"]
    assert tools["social-watchlist"]["scope"] == "social_signal"
