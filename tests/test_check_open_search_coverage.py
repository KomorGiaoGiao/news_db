import json
import subprocess
import sys

from tools.check_open_search_coverage import check_open_search_coverage
from tools.common.jsonl import write_jsonl


def _row(index: int, **overrides):
    query_set = overrides.pop("query_set", "freeform_open_sprint")
    decision = overrides.pop("decision", "adopt")
    record = {
        "query": f"{query_set} query {index}",
        "query_set": query_set,
        "decision": decision,
        "url": f"https://open{index}.example.com/item",
        "title": f"Item {index}",
        "boundary": "manual_open_web; unconfigured_source",
        "opened_url": f"https://open{index}.example.com/item",
        "rejection_reason": "not relevant" if decision == "reject" else "",
    }
    record.update(overrides)
    return record


def test_check_open_search_coverage_revises_narrow_configured_source_results(tmp_path):
    input_path = tmp_path / "agent_open_search_results.jsonl"
    out = tmp_path / "open_search_coverage.json"
    write_jsonl(
        input_path,
        [
            _row(index, query_set="freeform_open_sprint", boundary="manual_open_web; configured_source", url=f"https://familywealthreport.com/{index}")
            for index in range(1, 8)
        ],
    )

    payload = check_open_search_coverage(str(input_path), str(out))

    assert payload["decision"] == "REVISE"
    assert payload["records"] == 7
    assert payload["unconfigured_domains"] == 0
    assert any("records below minimum" in error for error in payload["errors"])
    assert any("unconfigured_domains below minimum" in error for error in payload["errors"])


def test_check_open_search_coverage_passes_broad_agent_results(tmp_path):
    input_path = tmp_path / "agent_open_search_results.jsonl"
    out = tmp_path / "open_search_coverage.json"
    query_sets = [
        "hard_news_core",
        "research_observation_core",
        "freeform_open_sprint",
        "private_wealth_macro_en",
        "regional_market_structure_en",
        "estate_tax_planning_en",
        "institutional_research_en",
        "private_banking_people_moves_en",
    ]
    rows = []
    for index in range(1, 21):
        rows.append(_row(index, query_set=query_sets[(index - 1) % len(query_sets)]))
    for index in range(21, 31):
        rows.append(_row(index, query_set=query_sets[(index - 1) % len(query_sets)], decision="reject"))
    write_jsonl(input_path, rows)

    payload = check_open_search_coverage(str(input_path), str(out))

    assert payload["decision"] == "PASS"
    assert payload["records"] == 30
    assert payload["adopted"] == 20
    assert payload["rejected_with_reason"] == 10
    assert payload["query_sets"] == 8
    assert payload["unconfigured_domains"] == 30
    assert payload["hard_news"] >= 3
    assert payload["research_observation"] >= 2


def test_foi_check_open_search_coverage_cli_json(tmp_path):
    input_path = tmp_path / "agent_open_search_results.jsonl"
    out = tmp_path / "open_search_coverage.json"
    write_jsonl(input_path, [_row(1)])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "check-open-search-coverage",
            "--input",
            str(input_path),
            "--out",
            str(out),
            "--min-records",
            "1",
            "--min-adopted",
            "1",
            "--min-query-sets",
            "1",
            "--min-unconfigured-domains",
            "1",
            "--min-opened-urls",
            "1",
            "--min-rejected-with-reason",
            "0",
            "--min-hard-news",
            "0",
            "--min-research-observation",
            "0",
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["decision"] == "PASS"
