import subprocess
import sys
import json

from tools.common.jsonl import write_jsonl
from tools.render_research_brief import render_research_brief


def _candidate(**overrides):
    record = {
        "title_zh": "两名 UBS 私人银行家加入新加坡多家办",
        "category": "personnel_change",
        "score": 9,
        "date_status": "target_date",
        "date_basis": "event_date",
        "event_date": "2026-07-02",
        "published_date": "2026-07-03",
        "date_evidence": "event_date=2026-07-02",
        "eligible_for_daily_main": True,
        "evidence_level": "B",
        "source_name": "Asian Private Banker",
        "source_url": "https://example.com/ubs-hp-wealth",
        "what_happened": "两名 UBS 私人银行家加入 HP Wealth Management。",
        "why_it_matters": "这反映亚洲私人银行人才继续流向独立多家办平台。",
        "risk_language_needed": False,
    }
    record.update(overrides)
    return record


def test_render_research_brief_groups_candidates_and_sources(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(),
            _candidate(
                title_zh="1MDB 相关索赔继续审理",
                category="litigation_regulatory",
                score=8,
                evidence_level="B",
                source_name="Family Wealth Report",
                source_url="https://example.com/1mdb",
                what_happened="渣打新加坡未能阻止 1MDB 相关索赔进入审理。",
                why_it_matters="这提醒私人财富机构和家办关注离岸结构与银行尽调风险。",
                risk_language_needed=True,
            ),
            _candidate(
                title_zh="弱线索",
                category="industry_infrastructure",
                score=5,
                date_status="nearby_context",
                editorial_gate_status="background_curated",
                eligible_for_daily_main=False,
                date_mismatch_reason="发布时间接近目标日期，但不是目标日期",
                source_url="https://example.com/context",
                what_happened="这是背景线索。",
                why_it_matters="仍可后续观察。",
            ),
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "# 全球家办情报日报｜2026年7月2日" in text
    assert "## 执行摘要" in text
    assert "## 今日重点" in text
    assert "## 分类观察" in text
    assert "## 人员与团队变动" in text
    assert "## 诉讼、监管与争议" in text
    assert "## 值得继续跟踪的线索" not in text
    assert "## 精选背景观察" in text
    assert "两名 UBS 私人银行家加入新加坡多家办" in text
    assert "**要点**：两名 UBS 私人银行家加入 HP Wealth Management。" in text
    assert "**为什么值得关注**：这反映亚洲私人银行人才继续流向独立多家办平台。" in text
    assert "**证据与日期**：证据等级 B；目标日期；事件日期 2026-07-02；event_date=2026-07-02。" in text
    assert "**处理口径**：背景线索；事件日期 2026-07-02；event_date=2026-07-02；发布时间接近目标日期，但不是目标日期。" in text
    assert "敏感表述：据报道，相关说法仍需以法院、监管或官方文件确认为准。" in text
    assert "- [Asian Private Banker](https://example.com/ubs-hp-wealth)" in text
    assert "日期状态：" not in text
    assert "日期依据：" not in text
    assert "日期证据：" not in text
    assert "日期降级原因：" not in text


def test_render_research_brief_filters_low_score(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(candidates, [_candidate(title_zh="低价值 SEO", score=3)])

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "低价值 SEO" not in text
    assert "未形成可对外发布的正式主文" in text


def test_render_research_brief_does_not_copy_english_body_into_markdown(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(
                title_zh="UBS 私人银行家加入新加坡多家办 HP Wealth Management",
                what_happened="Published 2 July 2026. HP Wealth Management appointed Michael Sutter and Alex Grindley as senior relationship managers.",
                why_it_matters="This personnel move reflects private-banking talent migration into multi-family office platforms.",
            )
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "Published 2 July 2026" not in text
    assert "This personnel move reflects" not in text
    assert "英文摘要未进入正式正文" not in text
    assert "未形成可对外发布的正式主文" in text


def test_render_research_brief_prefers_humanized_chinese_fields(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(
                title_zh="UBS 私人银行家加入新加坡多家办 HP Wealth Management",
                what_happened="Published 2 July 2026. HP Wealth Management appointed Michael Sutter and Alex Grindley as senior relationship managers.",
                what_happened_zh="7月2日，HP Wealth Management 任命 Michael Sutter 和 Alex Grindley 为高级客户关系经理。两人都来自 UBS。",
                why_it_matters="This personnel move reflects private-banking talent migration into multi-family office platforms.",
                why_it_matters_zh="这类流动值得看一眼：亚洲私人银行的人才，正在继续往独立多家办平台走。",
            )
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "HP Wealth Management 任命 Michael Sutter" in text
    assert "正在继续往独立多家办平台走" in text
    assert "Published 2 July 2026" not in text
    assert "英文摘要未进入正文" not in text


def test_render_research_brief_labels_date_mismatch_in_chinese(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(
                title_zh="日期不匹配线索",
                score=7,
                date_status="date_mismatch",
                eligible_for_daily_main=False,
                date_mismatch_reason="发布时间不是目标日期",
            )
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "日期不匹配线索" not in text
    assert "date_mismatch" not in text


def test_render_research_brief_excludes_uncurated_background_noise(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(
                title_zh="旧文章噪声",
                score=10,
                eligible_for_daily_main=False,
                editorial_gate_status="background",
                date_status="unclear",
                date_basis="unclear",
                event_date=None,
                published_date=None,
                date_evidence="no date evidence",
                what_happened="Matched source patrol keywords/date on https://example.com/",
                why_it_matters="这类线索不应进入日报。",
            )
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "旧文章噪声" not in text
    assert "背景线索与降级说明" not in text
    assert "Matched source patrol" not in text


def test_render_research_brief_keeps_readable_dated_background(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(
                title_zh="韩国外汇交易时段扩展影响跨境配置",
                score=6,
                eligible_for_daily_main=False,
                editorial_gate_status="background",
                date_status="nearby_context",
                date_basis="published_date",
                published_date="2026-07-05",
                date_evidence="published_date=2026-07-05",
                source_url="https://example.com/korea-fx",
                what_happened="韩国推进更长时段的外汇交易安排，市场关注韩元流动性和跨境交易便利度。",
                why_it_matters="这类市场基础设施变化会影响亚洲资产配置、币种管理和家办跨境交易执行。",
            )
        ],
    )

    stats = render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert stats["kept_count"] == 1
    assert "## 精选背景观察" in text
    assert "韩国外汇交易时段扩展影响跨境配置" in text
    assert "市场基础设施变化会影响亚洲资产配置" in text


def test_render_research_brief_adds_risk_language_by_category(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(
                title_zh="诉讼事项",
                category="litigation_regulatory",
                risk_language_needed=False,
                what_happened="某索赔进入审理。",
            )
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    assert "敏感表述：据报道，相关说法仍需以法院、监管或官方文件确认为准。" in out.read_text(encoding="utf-8")


def test_render_research_brief_groups_expanded_categories(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(title_zh="家族继承纠纷进入法院", category="family_dispute_inheritance"),
            _candidate(title_zh="家族信托完成重组", category="trust_estate_structure"),
            _candidate(title_zh="创始人家族出售控股权益", category="ownership_control_change"),
            _candidate(title_zh="家办创始人涉及声誉丑闻", category="scandal_reputation"),
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "## 家族纠纷与继承争议" in text
    assert "## 信托、税务与财富结构" in text
    assert "## 家办 / 家族企业结构变化" in text
    assert "## 诉讼、监管与争议" in text
    assert "敏感表述：据报道" in text


def test_render_research_brief_groups_tax_and_philanthropy_categories(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(
        candidates,
        [
            _candidate(title_zh="家办调整税务居民与身份规划", category="tax_residency_citizenship"),
            _candidate(title_zh="家族基金会扩大慈善治理项目", category="philanthropy_foundation"),
        ],
    )

    render_research_brief(str(candidates), "2026-07-02", str(out))

    text = out.read_text(encoding="utf-8")
    assert "## 税务居民、身份与跨境规划" in text
    assert "## 慈善、基金会与影响力" in text


def test_render_research_brief_json_and_unknown_category(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.json"
    write_jsonl(candidates, [_candidate(category="unknown_category", date_status="not-a-standard-status")])

    payload = render_research_brief(str(candidates), "not-a-date", str(out), output_format="json")
    data = json.loads(out.read_text(encoding="utf-8"))

    assert payload["candidate_count"] == 1
    assert data["metadata"]["kept_count"] == 1
    assert data["candidates"][0]["heading"] == "值得继续跟踪的线索"
    assert data["candidates"][0]["date_status"] == "not-a-standard-status"


def test_foi_research_brief_cli(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    out = tmp_path / "brief.md"
    write_jsonl(candidates, [_candidate()])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "research-brief",
            "--input",
            str(candidates),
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
    assert '"status": "success"' in completed.stdout
    assert out.exists()
