import subprocess
import sys

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.validate_research_dates import validate_candidate_date, validate_research_dates


def test_validate_candidate_date_prefers_event_date():
    record = validate_candidate_date(
        {
            "title_zh": "事件日期优先",
            "event_date": "2026-07-02",
            "published_date": "2026-07-04",
            "source_url": "https://example.com/2026/06/29/story",
        },
        "2026-07-02",
    )

    assert record["date_status"] == "target_date"
    assert record["date_basis"] == "event_date"
    assert record["date_confidence"] == "high"
    assert record["eligible_for_daily_main"] is True
    assert record["date_evidence"] == "event_date=2026-07-02"


def test_validate_candidate_date_rejects_nearby_url_date():
    record = validate_candidate_date(
        {
            "title_zh": "Billionaires.Africa 背景线索",
            "source_url": "https://www.billionaires.africa/2026/06/29/example-story/",
        },
        "2026-07-02",
    )

    assert record["date_status"] == "nearby_context"
    assert record["date_basis"] == "url_date"
    assert record["url_date"] == "2026-06-29"
    assert record["eligible_for_daily_main"] is False
    assert record["date_mismatch_reason"] == "URL 日期接近目标日期，但不是目标日期"


def test_validate_research_dates_cli_json(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "validated.jsonl"
    write_jsonl(
        input_path,
        [
            {"title_zh": "当天发布", "published_date": "2026-07-02"},
            {"title_zh": "近期开背景", "source_url": "https://example.com/2026/06/29/story"},
        ],
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "validate-dates",
            "--input",
            str(input_path),
            "--date",
            "2026-07-02",
            "--out",
            str(out),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert '"eligible_for_daily_main": 1' in completed.stdout
    records = list(read_jsonl(out))
    assert records[0]["eligible_for_daily_main"] is True
    assert records[1]["eligible_for_daily_main"] is False
