import json
import subprocess
import sys

from tools.check_brief_quality import check_brief_quality
from tools.common.jsonl import write_jsonl


def _candidate(**overrides):
    record = {
        "title_zh": "两名 UBS 私人银行家加入新加坡多家办",
        "category": "personnel_change",
        "eligible_for_daily_main": True,
        "source_url": "https://example.com/ubs-hp-wealth",
        "follow_up_queries": ['"HP Wealth Management" "Michael Sutter"'],
        "corroboration_status": "promoted",
        "corroboration_urls": ["https://example.com/source-2"],
    }
    record.update(overrides)
    return record


def test_check_brief_quality_requires_booster_batches_when_main_count_is_low(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    write_jsonl(gated, [_candidate()])
    run_log.write_text(
        """
# run log

## Batch 0 open discovery
query: "family office" appointment "July 2, 2026"
""",
        encoding="utf-8",
    )

    stats = check_brief_quality(str(gated), str(run_log), str(out), min_main_items=4)

    assert stats["decision"] == "REVISE"
    assert stats["main_items"] == 1
    assert "risk_litigation_booster" in stats["missing_booster_batches"]
    assert "people_moves_booster" not in stats["missing_booster_batches"]
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["decision"] == "REVISE"


def test_check_brief_quality_flags_candidates_without_second_hop(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    write_jsonl(
        gated,
        [
            _candidate(
                title_zh="只有单一报道的候选",
                follow_up_queries=[],
                corroboration_status="pending",
                corroboration_urls=[],
            )
        ],
    )
    run_log.write_text(
        """
risk_litigation_booster
people_moves_booster
succession_governance_booster
unconfigured_open_web_booster
social_linkedin_booster
""",
        encoding="utf-8",
    )

    stats = check_brief_quality(str(gated), str(run_log), str(out), min_main_items=1)

    assert stats["decision"] == "REVISE"
    assert stats["second_hop_missing"] == ["只有单一报道的候选"]


def test_foi_check_brief_quality_cli_json(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    write_jsonl(gated, [_candidate(), _candidate(title_zh="第二条")])
    run_log.write_text(
        """
risk_litigation_booster
people_moves_booster
succession_governance_booster
unconfigured_open_web_booster
social_linkedin_booster
""",
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "check-brief-quality",
            "--gated-candidates",
            str(gated),
            "--run-log",
            str(run_log),
            "--out",
            str(out),
            "--min-main-items",
            "2",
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
