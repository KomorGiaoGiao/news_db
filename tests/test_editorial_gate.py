import subprocess
import sys

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.editorial_gate import apply_editorial_gate, editorial_decision


def _candidate(**overrides):
    record = {
        "title_zh": "新加坡多家办 HP Wealth 从 UBS 引入两名资深私人银行家",
        "category": "personnel_change",
        "score": 9,
        "date_status": "target_date",
        "date_basis": "published_date",
        "published_date": "2026-07-02",
        "date_evidence": "published_date=2026-07-02",
        "eligible_for_daily_main": True,
        "evidence_level": "B",
        "source_name": "Asian Private Banker",
        "source_url": "https://example.com/hp-wealth",
        "what_happened": "Two UBS private bankers join Singapore multi-family office HP Wealth.",
        "why_it_matters": "Direct multi-family office personnel move.",
    }
    record.update(overrides)
    return record


def test_editorial_gate_keeps_concrete_family_office_event():
    gated = editorial_decision(_candidate())

    assert gated["date_eligible_for_daily_main"] is True
    assert gated["eligible_for_daily_main"] is True
    assert gated["editorial_gate_status"] == "main"
    assert gated["editorial_gate_reason"] == "passes editorial hard gate"


def test_editorial_gate_rejects_background_signal_event_page():
    gated = editorial_decision(
        _candidate(
            title_zh="Family Office Forum London 是活动页，按硬门剔除主文",
            category="background_signal",
            score=4,
            source_url="https://www.thisisayu.com/ayu-events/family-office-forum-london-3",
            what_happened="Family Office Forum London event page.",
        )
    )

    assert gated["date_eligible_for_daily_main"] is True
    assert gated["eligible_for_daily_main"] is False
    assert gated["editorial_gate_status"] == "background"
    assert "background_signal" in gated["editorial_gate_reason"]
    assert "activity/listing page" in gated["editorial_gate_reason"]


def test_editorial_gate_rejects_low_score_roundup_and_generic_allocation_view():
    roundup = editorial_decision(
        _candidate(
            title_zh="WealthBriefing 当日财富管理人事汇总缺少家办强绑定",
            category="personnel_change",
            score=5,
            source_url="https://example.com/whos-moving-where",
            what_happened="Who's moving where in wealth management roundup.",
        )
    )
    allocation = editorial_decision(
        _candidate(
            title_zh="DBS Private Bank 将能源基础设施列为 UHNW 组合高信心主题",
            category="investment_allocation",
            score=6,
            source_url="https://example.com/dbs-energy-infra",
            what_happened="DBS CIO picks energy infrastructure as high conviction for UHNW portfolios.",
        )
    )

    assert roundup["eligible_for_daily_main"] is False
    assert "score below main threshold" in roundup["editorial_gate_reason"]
    assert "roundup/list item" in roundup["editorial_gate_reason"]
    assert allocation["eligible_for_daily_main"] is False
    assert "generic allocation/viewpoint" in allocation["editorial_gate_reason"]


def test_editorial_gate_rejects_generic_private_bank_view_misclassified_as_personnel():
    gated = editorial_decision(
        _candidate(
            title_zh="DBS CIO picks energy infra as high conviction for UHNW portfolios",
            category="personnel_change",
            score=8,
            what_happened="DBS Private Bank is advising UHNW clients to consider energy infrastructure exposure linked to AI-driven electricity demand.",
            why_it_matters="这不是家办人员变动，而是私人银行配置观点。",
        )
    )

    assert gated["eligible_for_daily_main"] is False
    assert "generic allocation/viewpoint" in gated["editorial_gate_reason"]


def test_editorial_gate_keeps_six_score_concrete_event():
    gated = editorial_decision(
        _candidate(
            title_zh="家办平台完成区域办公室调整",
            category="family_office_structure",
            score=6,
            what_happened="A multi-family office opens a new Singapore office.",
        )
    )

    assert gated["eligible_for_daily_main"] is True
    assert gated["editorial_gate_reason"] == "passes editorial hard gate"


def test_editorial_gate_rejects_date_ineligible_even_if_high_score():
    gated = editorial_decision(
        _candidate(
            title_zh="Corient 收购法国多家办 Letus 的官方事件日不在 7月2日",
            category="family_office_structure",
            score=9,
            event_date="2026-06-30",
            published_date=None,
            date_status="nearby_context",
            eligible_for_daily_main=False,
        )
    )

    assert gated["date_eligible_for_daily_main"] is False
    assert gated["eligible_for_daily_main"] is False
    assert "date gate failed" in gated["editorial_gate_reason"]


def test_apply_editorial_gate_writes_records_and_stats(tmp_path):
    input_path = tmp_path / "validated.jsonl"
    out = tmp_path / "gated.jsonl"
    write_jsonl(
        input_path,
        [
            _candidate(),
            _candidate(
                title_zh="Family Office Forum London 是活动页",
                category="background_signal",
                score=4,
                source_url="https://example.com/events/forum",
                what_happened="event page",
            ),
        ],
    )

    stats = apply_editorial_gate(str(input_path), str(out))
    rows = list(read_jsonl(out))

    assert stats == {"total": 2, "editorial_main": 1, "editorial_background": 1}
    assert [row["eligible_for_daily_main"] for row in rows] == [True, False]


def test_foi_editorial_gate_cli_json(tmp_path):
    input_path = tmp_path / "validated.jsonl"
    out = tmp_path / "gated.jsonl"
    write_jsonl(input_path, [_candidate(), _candidate(category="background_signal", score=4)])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "editorial-gate",
            "--input",
            str(input_path),
            "--out",
            str(out),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert '"editorial_main": 1' in completed.stdout
    assert list(read_jsonl(out))[1]["eligible_for_daily_main"] is False
