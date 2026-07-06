import json
import subprocess
import sys

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.resolve_discovery_attempts import resolve_discovery_attempts


def test_resolve_discovery_attempts_updates_by_query_and_allows_backlog(tmp_path):
    attempts = tmp_path / "discovery.attempts.jsonl"
    resolutions = tmp_path / "discovery.resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(
        attempts,
        [
            {
                "query_set": "batch0_family_capital_ecosystem_en",
                "query_index": 1,
                "query": '"family office" "July 4, 2026"',
                "attempted": False,
                "status": "pending_live_search",
                "result_count": None,
                "adopted_count": 0,
                "excluded_count": 0,
            },
            {
                "query_set": "private_wealth_macro_en",
                "query_index": 1,
                "query": '"private wealth" "July 4, 2026"',
                "attempted": False,
                "status": "pending_live_search",
                "result_count": None,
                "adopted_count": 0,
                "excluded_count": 0,
            },
        ],
    )
    write_jsonl(
        resolutions,
        [
            {
                "query": '"family office" "July 4, 2026"',
                "status": "success_no_relevant",
                "result_count": 5,
                "adopted_count": 0,
                "excluded_count": 5,
                "checked_url_or_search": '"family office" "July 4, 2026"',
                "notes": "searched live web; no strict-date main item",
            },
            {
                "query": '"private wealth" "July 4, 2026"',
                "status": "backlog_optional",
                "notes": "non-core query held for backlog after required coverage completed",
            },
        ],
    )

    stats = resolve_discovery_attempts(str(attempts), str(resolutions), str(out))

    rows = list(read_jsonl(out))
    assert stats == {"total": 2, "resolved": 1, "pending": 0, "backlog_optional": 1, "invalid": 0}
    assert rows[0]["attempted"] is True
    assert rows[0]["status"] == "success_no_relevant"
    assert rows[0]["result_count"] == 5
    assert rows[1]["attempted"] is False
    assert rows[1]["status"] == "backlog_optional"


def test_resolve_discovery_attempts_rejects_relevant_without_adoption(tmp_path):
    attempts = tmp_path / "discovery.attempts.jsonl"
    resolutions = tmp_path / "discovery.resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(attempts, [{"query_set": "batch0_family_capital_ecosystem_en", "query": "q", "status": "pending_live_search"}])
    write_jsonl(
        resolutions,
        [
            {
                "query": "q",
                "status": "success_relevant",
                "result_count": 1,
                "adopted_count": 0,
                "checked_url_or_search": "q",
                "notes": "found one but did not adopt",
            }
        ],
    )

    stats = resolve_discovery_attempts(str(attempts), str(resolutions), str(out))

    rows = list(read_jsonl(out))
    assert stats["invalid"] == 1
    assert rows[0]["status"] == "pending_live_search"
    assert "success_relevant requires adopted_count" in rows[0]["failure_reason"]


def test_foi_resolve_discovery_attempts_cli_json(tmp_path):
    attempts = tmp_path / "discovery.attempts.jsonl"
    resolutions = tmp_path / "discovery.resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(attempts, [{"query_set": "batch0_family_capital_ecosystem_en", "query": "q", "status": "pending_live_search"}])
    write_jsonl(
        resolutions,
        [
            {
                "query": "q",
                "status": "failed",
                "result_count": 0,
                "checked_url_or_search": "q",
                "failure_reason": "search backend unavailable",
            }
        ],
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "resolve-discovery-attempts",
            "--attempts",
            str(attempts),
            "--resolutions",
            str(resolutions),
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
    assert payload["resolved"] == 1
    assert list(read_jsonl(out))[0]["status"] == "failed"
