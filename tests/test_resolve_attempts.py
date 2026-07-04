import json
import subprocess
import sys

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.resolve_attempts import resolve_attempts


def test_resolve_attempts_updates_pending_rows_and_keeps_unresolved_pending(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    resolutions = tmp_path / "resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(
        attempts,
        [
            {
                "run_id": "resolve-test",
                "date_text": "July 2, 2026",
                "domain": "sec.gov",
                "query": 'site:sec.gov "July 2, 2026"',
                "source_type": "official_regulatory",
                "attempted": False,
                "tool_source": "manual_open_web",
                "status": "pending_manual_search",
                "result_count": 0,
                "adopted_count": 0,
                "excluded_count": 0,
                "failure_reason": "",
            },
            {
                "run_id": "resolve-test",
                "date_text": "July 2, 2026",
                "domain": "familywealthreport.com",
                "query": 'site:familywealthreport.com "July 2, 2026"',
                "source_type": "family_office_vertical_media",
                "attempted": False,
                "tool_source": "manual_open_web",
                "status": "pending_manual_search",
                "result_count": 0,
                "adopted_count": 0,
                "excluded_count": 0,
                "failure_reason": "",
            },
        ],
    )
    write_jsonl(
        resolutions,
        [
            {
                "domain": "sec.gov",
                "status": "success_no_relevant",
                "result_count": 4,
                "adopted_count": 0,
                "excluded_count": 4,
                "failure_reason": "searched live web; no relevant family-office item",
                "tool_source": "codex_live_search",
                "checked_url_or_search": 'site:sec.gov "July 2, 2026"',
                "top_results_seen": 4,
                "notes": "top results were filings not connected to family offices",
            }
        ],
    )

    stats = resolve_attempts(str(attempts), str(resolutions), str(out))

    rows = list(read_jsonl(out))
    assert stats == {"total": 2, "resolved": 1, "pending": 1, "invalid": 0}
    assert rows[0]["attempted"] is True
    assert rows[0]["status"] == "success_no_relevant"
    assert rows[0]["result_count"] == 4
    assert rows[0]["excluded_count"] == 4
    assert rows[0]["tool_source"] == "codex_live_search"
    assert rows[1]["status"] == "pending_manual_search"


def test_resolve_attempts_rejects_unknown_status(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    resolutions = tmp_path / "resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(attempts, [{"domain": "sec.gov", "status": "pending_manual_search"}])
    write_jsonl(resolutions, [{"domain": "sec.gov", "status": "maybe"}])

    stats = resolve_attempts(str(attempts), str(resolutions), str(out))

    rows = list(read_jsonl(out))
    assert stats["invalid"] == 1
    assert rows[0]["status"] == "pending_manual_search"


def test_resolve_attempts_rejects_success_without_search_evidence(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    resolutions = tmp_path / "resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(attempts, [{"domain": "sec.gov", "status": "pending_manual_search"}])
    write_jsonl(
        resolutions,
        [
            {
                "domain": "sec.gov",
                "status": "success_no_relevant",
                "result_count": 2,
                "excluded_count": 2,
                "failure_reason": "no relevant item",
            }
        ],
    )

    stats = resolve_attempts(str(attempts), str(resolutions), str(out))

    rows = list(read_jsonl(out))
    assert stats["invalid"] == 1
    assert rows[0]["status"] == "pending_manual_search"
    assert "missing resolution evidence" in rows[0]["failure_reason"]


def test_resolve_attempts_requires_success_relevant_url(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    resolutions = tmp_path / "resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(attempts, [{"domain": "familywealthreport.com", "status": "pending_manual_search"}])
    write_jsonl(
        resolutions,
        [
            {
                "domain": "familywealthreport.com",
                "status": "success_relevant",
                "result_count": 1,
                "adopted_count": 1,
                "checked_url_or_search": 'site:familywealthreport.com "July 2, 2026"',
                "top_results_seen": 1,
                "notes": "found relevant headline but forgot URL",
            }
        ],
    )

    stats = resolve_attempts(str(attempts), str(resolutions), str(out))

    rows = list(read_jsonl(out))
    assert stats["invalid"] == 1
    assert rows[0]["status"] == "pending_manual_search"
    assert "success_relevant requires evidence_url" in rows[0]["failure_reason"]


def test_foi_resolve_attempts_cli_json(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    resolutions = tmp_path / "resolutions.jsonl"
    out = tmp_path / "resolved.jsonl"
    write_jsonl(attempts, [{"domain": "sec.gov", "status": "pending_manual_search"}])
    write_jsonl(
        resolutions,
        [
            {
                "domain": "sec.gov",
                "status": "blocked_paywall",
                "failure_reason": "paywall",
                "checked_url_or_search": 'site:sec.gov "July 2, 2026"',
                "top_results_seen": 1,
            }
        ],
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "resolve-attempts",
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
    assert list(read_jsonl(out))[0]["status"] == "blocked_paywall"
