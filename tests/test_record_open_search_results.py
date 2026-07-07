import json
import subprocess
import sys

import pytest

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.record_open_search_results import record_open_search_results


def test_record_open_search_results_writes_raw_results_and_resolutions(tmp_path):
    input_path = tmp_path / "agent_open_search.jsonl"
    results = tmp_path / "open_search_results.jsonl"
    resolutions = tmp_path / "discovery.resolutions.jsonl"
    config = tmp_path / "source_weights.yaml"
    config.write_text(
        """
source_weights:
  familywealthreport.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.86
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )
    write_jsonl(
        input_path,
        [
            {
                "query": '"family office" "July 6, 2026" appointment',
                "query_set": "hard_news_core",
                "decision": "adopt",
                "result_count": 3,
                "url": "https://example.com/family-office-appoints-cio",
                "title": "Family office appoints new CIO",
                "snippet": "A family office appointed a CIO on July 6, 2026.",
                "published_at": "2026-07-06T00:00:00Z",
                "opened_url": "https://example.com/family-office-appoints-cio",
                "follow_up_queries": ["Family office appoints CIO official"],
                "corroboration_status": "promoted",
            },
            {
                "query": '"family office" "July 6, 2026" appointment',
                "query_set": "hard_news_core",
                "decision": "reject",
                "result_count": 3,
                "url": "https://example.com/old-item",
                "title": "Old family office item",
                "rejection_reason": "published outside target date",
            },
            {
                "query": '"family office governance" "July 6, 2026"',
                "query_set": "research_observation_core",
                "decision": "adopt",
                "result_count": 1,
                "url": "https://www.familywealthreport.com/article.php/governance",
                "title": "Family office governance framework",
                "snippet": "A same-day framework article for family offices.",
                "published_at": "2026-07-06T00:00:00Z",
            },
        ],
    )

    stats = record_open_search_results(str(input_path), "record-test", str(results), str(resolutions), str(config))

    raw_rows = list(read_jsonl(results))
    resolution_rows = list(read_jsonl(resolutions))
    assert stats["records"] == 2
    assert stats["resolutions"] == 2
    assert raw_rows[0]["run_id"] == "record-test"
    assert raw_rows[0]["boundary"] == "manual_open_web; unconfigured_source"
    assert raw_rows[0]["query_set"] == "hard_news_core"
    assert raw_rows[0]["opened_url"] == "https://example.com/family-office-appoints-cio"
    assert raw_rows[1]["boundary"] == "manual_open_web; configured_source"
    first_resolution = next(row for row in resolution_rows if row["query"].endswith("appointment"))
    assert first_resolution["status"] == "success_relevant"
    assert first_resolution["adopted_count"] == 1
    assert first_resolution["excluded_count"] == 1
    assert first_resolution["adopted_urls"] == ["https://example.com/family-office-appoints-cio"]


def test_record_open_search_results_rejects_empty_adopted_shells(tmp_path):
    input_path = tmp_path / "agent_open_search.jsonl"
    write_jsonl(input_path, [{"query": "q", "decision": "adopt", "url": "https://example.com/no-title"}])

    with pytest.raises(ValueError, match="title is required"):
        record_open_search_results(
            str(input_path),
            "record-test",
            str(tmp_path / "open.jsonl"),
            str(tmp_path / "resolutions.jsonl"),
        )


def test_foi_record_open_search_results_cli_json(tmp_path):
    input_path = tmp_path / "agent_open_search.jsonl"
    results = tmp_path / "open_search_results.jsonl"
    resolutions = tmp_path / "discovery.resolutions.jsonl"
    write_jsonl(
        input_path,
        [
            {
                "query": "q",
                "query_set": "freeform_open_sprint",
                "decision": "reject",
                "result_count": 1,
                "url": "https://example.com/reject",
                "title": "Rejected",
                "rejection_reason": "not family-office relevant",
            }
        ],
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "record-open-search-results",
            "--input",
            str(input_path),
            "--run-id",
            "record-cli",
            "--results-out",
            str(results),
            "--resolutions-out",
            str(resolutions),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["records"] == 0
    assert payload["resolutions"] == 1
    assert list(read_jsonl(resolutions))[0]["status"] == "success_no_relevant"
