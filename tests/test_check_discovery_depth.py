import json
import subprocess
import sys

from tools.check_discovery_depth import REQUIRED_QUERY_SETS, check_discovery_depth
from tools.common.jsonl import write_jsonl


def _candidate_row(index: int, query_set: str, **overrides):
    row = {
        "candidate_id": f"cm_{index}",
        "status": "candidate",
        "rejection_reason": "",
        "title": f"Candidate {index}",
        "url": f"https://source{index}.example.com/item",
        "domain": f"source{index}.example.com",
        "query": f"private wealth market structure July 6 2026 {index}",
        "query_set": query_set,
        "boundary": "manual_open_web; unconfigured_source" if index <= 5 else "configured_source",
        "category": "investment_allocation",
        "score": 6,
        "date_status": "target_date",
        "date_evidence": "published_date=2026-07-06",
        "opened_url": index <= 12,
        "follow_up_queries": [f"candidate {index} official source"] if index <= 5 else [],
        "second_hop_queries": [],
        "corroboration_status": "promoted" if index <= 5 else "",
    }
    row.update(overrides)
    return row


def _rejected_row(index: int, query_set: str):
    return {
        "candidate_id": f"rej_{index}",
        "status": "rejected",
        "rejection_reason": "off date or insufficient relevance",
        "title": f"Rejected {index}",
        "url": f"https://reject{index}.example.com/item",
        "domain": f"reject{index}.example.com",
        "query": f"succession governance July 6 2026 {index}",
        "query_set": query_set,
        "boundary": "manual_open_web; unconfigured_source" if index <= 2 else "configured_source",
        "category": "",
        "score": 0,
        "date_status": "",
        "date_evidence": "",
        "opened_url": False,
        "follow_up_queries": [],
        "second_hop_queries": [],
        "corroboration_status": "",
    }


def test_check_discovery_depth_revises_shallow_research(tmp_path):
    candidate_map = tmp_path / "candidate_map.jsonl"
    out = tmp_path / "discovery_depth.json"
    write_jsonl(
        candidate_map,
        [
            _candidate_row(
                1,
                "private_wealth_macro_en",
                query='"family office" July 6 2026',
                boundary="configured_source",
                opened_url=False,
                follow_up_queries=[],
                corroboration_status="",
            )
        ],
    )

    payload = check_discovery_depth(str(candidate_map), str(out))

    assert payload["decision"] == "REVISE"
    assert payload["candidates"] == 1
    assert payload["opened_urls"] == 0
    assert any("candidate_map candidates below minimum" in error for error in payload["errors"])
    assert any("missing required query sets" in error for error in payload["errors"])
    assert any("freeform_open_sprint candidates below minimum" in error for error in payload["errors"])
    assert json.loads(out.read_text(encoding="utf-8"))["decision"] == "REVISE"


def test_check_discovery_depth_passes_when_research_is_broad_and_auditable(tmp_path):
    candidate_map = tmp_path / "candidate_map.jsonl"
    out = tmp_path / "discovery_depth.json"
    query_sets = sorted(REQUIRED_QUERY_SETS)
    rows = []
    for index in range(1, 51):
        rows.append(_candidate_row(index, query_sets[(index - 1) % len(query_sets)]))
    for index in range(1, 11):
        rows.append(_rejected_row(index, query_sets[(index - 1) % len(query_sets)]))
    write_jsonl(candidate_map, rows)

    payload = check_discovery_depth(str(candidate_map), str(out))

    assert payload["decision"] == "PASS"
    assert payload["candidates"] == 50
    assert payload["query_sets"] == len(REQUIRED_QUERY_SETS)
    assert payload["freeform_open_sprint_candidates"] >= 5
    assert payload["hard_news_candidates"] >= 3
    assert payload["research_observation_candidates"] >= 2
    assert payload["opened_urls"] == 12
    assert payload["second_hop_or_corroborated"] == 5
    assert payload["unconfigured_sources"] >= 5
    assert payload["non_literal_queries"] >= 8
    assert payload["rejected_with_reason"] == 10
    assert payload["errors"] == []


def test_check_discovery_depth_cli_outputs_json(tmp_path):
    candidate_map = tmp_path / "candidate_map.jsonl"
    out = tmp_path / "discovery_depth.json"
    write_jsonl(candidate_map, [_candidate_row(1, "private_wealth_macro_en")])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "check-discovery-depth",
            "--candidate-map",
            str(candidate_map),
            "--out",
            str(out),
            "--min-candidates",
            "1",
            "--min-query-sets",
            "1",
            "--min-opened-urls",
            "1",
            "--min-second-hop",
            "1",
            "--min-unconfigured-sources",
            "1",
            "--min-non-literal-queries",
            "1",
            "--min-rejected-with-reason",
            "0",
            "--min-hard-news-candidates",
            "0",
            "--min-research-observation-candidates",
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
    assert payload["decision"] == "REVISE"
    assert payload["out"] == str(out)
    assert "missing required query sets" in " ".join(payload["errors"])
