import json
import subprocess
import sys

from tools.candidate_map import build_candidate_map
from tools.common.jsonl import read_jsonl, write_jsonl


def _raw_result(**overrides):
    record = {
        "run_id": "candidate-map-test",
        "query": '"private wealth" "July 6 2026"',
        "query_set": "private_wealth_macro_en",
        "source": "open_web",
        "boundary": "manual_open_web; unconfigured_source",
        "url": "https://www.familywealthreport.com/article.php/example",
        "title": "Family office appoints new chief investment officer",
        "snippet": "A family office appoints a new CIO for private wealth portfolios.",
        "published_at": "2026-07-06T00:00:00Z",
        "rank": 1,
        "opened_url": "https://www.familywealthreport.com/article.php/example",
        "follow_up_queries": ["Family office appoints new CIO official"],
        "corroboration_status": "promoted",
    }
    record.update(overrides)
    return record


def test_build_candidate_map_records_candidates_and_rejections(tmp_path):
    input_path = tmp_path / "open_search_results.jsonl"
    out = tmp_path / "candidate_map.jsonl"
    write_jsonl(
        input_path,
        [
            _raw_result(),
            _raw_result(
                url="https://example.com/unrelated",
                title="Generic market comment",
                snippet="A generic market article without family capital relevance.",
                query="market comment July 6 2026",
                query_set="regional_market_structure_en",
                opened_url="https://example.com/unrelated",
                follow_up_queries=[],
                corroboration_status="",
            ),
            _raw_result(title="Duplicate URL should be skipped"),
        ],
    )

    stats = build_candidate_map(str(input_path), "2026-07-06", str(out))

    rows = list(read_jsonl(out))
    assert stats["rows"] == 2
    assert stats["candidates"] == 1
    assert stats["rejected"] == 1
    candidate = next(row for row in rows if row["status"] == "candidate")
    rejected = next(row for row in rows if row["status"] == "rejected")
    assert candidate["query_set"] == "private_wealth_macro_en"
    assert candidate["boundary"] == "manual_open_web; unconfigured_source"
    assert candidate["opened_url"] is True
    assert candidate["follow_up_queries"] == ["Family office appoints new CIO official"]
    assert candidate["corroboration_status"] == "promoted"
    assert candidate["date_status"] == "target_date"
    assert rejected["rejection_reason"] == "failed relevance or score gate"
    assert rejected["opened_url"] is True


def test_candidate_map_cli_outputs_json(tmp_path):
    input_path = tmp_path / "open_search_results.jsonl"
    out = tmp_path / "candidate_map.jsonl"
    write_jsonl(input_path, [_raw_result()])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "candidate-map",
            "--input",
            str(input_path),
            "--date",
            "2026-07-06",
            "--out",
            str(out),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["candidates"] == 1
    assert payload["out"] == str(out)


def test_candidate_map_keeps_wide_discovery_ecosystem_signals(tmp_path):
    input_path = tmp_path / "open_search_results.jsonl"
    out = tmp_path / "candidate_map.jsonl"
    write_jsonl(
        input_path,
        [
            _raw_result(
                url="https://example.com/korea-fx",
                title="South Korea expands 24-hour currency trading window",
                snippet="The market structure change may improve offshore transactions and capital market access.",
                query='"currency trading" "July 6 2026" "wealth management"',
                query_set="private_wealth_macro_en",
                source_name="Example Markets",
                boundary="manual_open_web; unconfigured_source",
                follow_up_queries=[],
                corroboration_status="",
            )
        ],
    )

    stats = build_candidate_map(str(input_path), "2026-07-06", str(out))

    rows = list(read_jsonl(out))
    assert stats["candidates"] == 1
    assert rows[0]["status"] == "candidate"
    assert rows[0]["category"] == "regional_migration"
    assert rows[0]["score"] >= 3
