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
        "what_happened": "7月2日，两名 UBS 私人银行家加入新加坡多家办 HP Wealth Management。",
        "why_it_matters": "这反映亚洲私人银行人才继续流向独立多家办平台。",
        "follow_up_queries": ['"HP Wealth Management" "Michael Sutter"'],
        "corroboration_status": "promoted",
        "corroboration_urls": ["https://example.com/source-2"],
    }
    record.update(overrides)
    return record


FULL_LOW_OUTPUT_LOG = """
risk_litigation_booster
people_moves_booster
succession_governance_booster
unconfigured_open_web_booster
social_linkedin_booster
macro_market_structure_booster
estate_tax_planning_booster
institutional_research_booster
private_wealth_macro_en
estate_tax_planning_en
regional_market_structure_en
institutional_research_en
private_banking_people_moves_en
family_office_events_en
recall_expansion_completed=true
strict_main_items=2
background_items=6
rejected_items=4
why_no_more_strict_items=weekend low output after wide recall
"""


def _write_passing_patrol(path):
    write_jsonl(
        path,
        [
            {
                "domain": "caproasia.com",
                "attempted": True,
                "status": "success_relevant",
                "entrypoints": ["https://caproasia.com/"],
                "items_seen": 10,
                "pages_read": 2,
                "followed_links": 1,
                "adopted_count": 1,
                "excluded_count": 9,
                "failure_reason": "",
            }
        ],
    )


def _write_passing_patrol_for_domains(path, domains):
    write_jsonl(
        path,
        [
            {
                "domain": domain,
                "attempted": True,
                "status": "success_no_relevant",
                "entrypoints": [f"https://{domain}/"],
                "items_seen": 1,
                "pages_read": 1,
                "followed_links": 0,
                "adopted_count": 0,
                "excluded_count": 1,
                "failure_reason": "",
            }
            for domain in domains
        ],
    )


def _write_source_config(path, domains=("caproasia.com",)):
    body = "source_weights:\n" + "".join(
        f"  {domain}:\n    source_type: family_office_vertical_media\n    reliability_score: 0.8\n" for domain in domains
    )
    body += "default:\n  source_type: unknown\n  base_evidence_level: D\n  reliability_score: 0.4\n"
    path.write_text(body, encoding="utf-8")


def _write_passing_seen(path):
    write_jsonl(
        path,
        [
            {
                "domain": "caproasia.com",
                "entrypoint": "https://caproasia.com/",
                "title": "Family Office",
                "url": "https://caproasia.com/category/news/family-office-news/",
                "matched": True,
                "match_reason": "keyword_or_date",
            }
        ],
    )


def _write_passing_discovery(path):
    rows = []
    for query_set in [
        "hard_news_core",
        "research_observation_core",
        "freeform_open_sprint",
        "batch0_family_capital_ecosystem_en",
        "private_wealth_macro_en",
        "estate_tax_planning_en",
        "regional_market_structure_en",
        "institutional_research_en",
        "private_banking_people_moves_en",
        "family_office_events_en",
    ]:
        rows.append(
            {
                "query_set": query_set,
                "query": f"{query_set} July 2, 2026",
                "attempted": True,
                "status": "success_no_relevant",
                "result_count": 3,
                "adopted_count": 0,
                "excluded_count": 3,
            }
        )
    write_jsonl(path, rows)


def _write_discovery_with_optional_backlog(path):
    rows = []
    for query_set in [
        "hard_news_core",
        "research_observation_core",
        "freeform_open_sprint",
        "batch0_family_capital_ecosystem_en",
        "private_wealth_macro_en",
        "estate_tax_planning_en",
        "regional_market_structure_en",
        "institutional_research_en",
        "private_banking_people_moves_en",
        "family_office_events_en",
    ]:
        rows.append(
            {
                "query_set": query_set,
                "query": f"{query_set} core July 2, 2026",
                "attempted": True,
                "status": "success_no_relevant",
                "result_count": 3,
                "adopted_count": 0,
                "excluded_count": 3,
            }
        )
        rows.append(
            {
                "query_set": query_set,
                "query": f"{query_set} backlog July 2, 2026",
                "attempted": False,
                "status": "backlog_optional",
                "result_count": None,
                "adopted_count": 0,
                "excluded_count": 0,
                "notes": "optional backlog after core coverage",
            }
        )
    write_jsonl(path, rows)


def test_check_brief_quality_requires_booster_batches_when_main_count_is_low(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(gated, [_candidate()])
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_passing_discovery(discovery)
    _write_source_config(config)
    run_log.write_text(
        """
# run log

## Batch 0 open discovery
query: "family office" appointment "July 2, 2026"
""",
        encoding="utf-8",
    )

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=4,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "REVISE"
    assert stats["main_items"] == 1
    assert "risk_litigation_booster" in stats["missing_booster_batches"]
    assert "people_moves_booster" not in stats["missing_booster_batches"]
    assert "private_wealth_macro_en" in stats["missing_wide_recall_batches"]
    assert "recall_expansion_completed=true" in stats["missing_low_output_closure_markers"]
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["decision"] == "REVISE"


def test_check_brief_quality_flags_candidates_without_second_hop(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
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
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_passing_discovery(discovery)
    _write_source_config(config)

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=1,
        min_readable_items=1,
        min_candidate_items=0,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "REVISE"
    assert stats["second_hop_missing"] == ["只有单一报道的候选"]


def test_check_brief_quality_revises_low_output_even_with_wide_recall_and_closure(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(
        gated,
        [
            _candidate(title_zh="严格正文 1"),
                _candidate(
                    title_zh="背景线索",
                    eligible_for_daily_main=False,
                    score=5,
                    editorial_gate_status="background",
                ),
        ],
    )
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_passing_discovery(discovery)
    _write_source_config(config)

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=12,
        min_readable_items=16,
        min_candidate_items=40,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "REVISE"
    assert stats["low_output"] is True
    assert stats["low_output_errors"]
    assert stats["readable_items"] == 2
    assert stats["missing_booster_batches"] == []
    assert stats["missing_wide_recall_batches"] == []
    assert stats["missing_low_output_closure_markers"] == []


def test_check_brief_quality_can_explicitly_allow_low_output(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(gated, [_candidate(title_zh="严格正文 1")])
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_passing_discovery(discovery)
    _write_source_config(config)

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=12,
        min_readable_items=16,
        min_candidate_items=40,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
        allow_low_output=True,
    )

    assert stats["decision"] == "PASS"
    assert stats["allow_low_output"] is True
    assert stats["low_output_errors"] == []


def test_check_brief_quality_checks_source_patrol_attempts(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    out = tmp_path / "quality.json"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(gated, [_candidate()])
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_source_config(config, ("caproasia.com", "wealthbriefing.com", "blocked.example"))
    _write_passing_seen(seen)
    _write_passing_discovery(discovery)
    write_jsonl(
        patrol,
        [
            {
                "domain": "caproasia.com",
                "attempted": True,
                "status": "success_relevant",
                "entrypoints": ["https://caproasia.com/"],
                "items_seen": 10,
                "pages_read": 2,
                "followed_links": 1,
                "adopted_count": 1,
                "excluded_count": 9,
                "failure_reason": "",
            },
            {
                "domain": "wealthbriefing.com",
                "attempted": False,
                "status": "pending",
                "entrypoints": ["https://wealthbriefing.com/"],
                "items_seen": 0,
                "pages_read": 0,
                "followed_links": 0,
                "adopted_count": 0,
                "excluded_count": 0,
                "failure_reason": "",
            },
        ],
    )

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=1,
        min_readable_items=1,
        min_candidate_items=0,
        source_patrol_attempts=str(patrol),
        min_source_patrol_attempts=3,
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "REVISE"
    assert stats["source_patrol"]["total"] == 2
    assert stats["source_patrol"]["not_attempted"] == 1
    assert len(stats["source_patrol_errors"]) == 3


def test_foi_check_brief_quality_cli_json(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(gated, [_candidate(), _candidate(title_zh="第二条")])
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_passing_discovery(discovery)
    _write_source_config(config)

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
            "--source-patrol-attempts",
            str(patrol),
            "--source-config",
            str(config),
            "--source-patrol-seen",
            str(seen),
            "--discovery-attempts",
            str(discovery),
            "--min-main-items",
            "2",
            "--min-readable-items",
            "2",
            "--min-candidate-items",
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


def test_check_brief_quality_checks_discovery_attempts(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    config = tmp_path / "source_weights.yaml"
    discovery = tmp_path / "discovery.attempts.jsonl"
    write_jsonl(gated, [_candidate()])
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_source_config(config)
    write_jsonl(
        discovery,
        [
            {
                "query_set": "batch0_family_capital_ecosystem_en",
                "attempted": False,
                "status": "pending_live_search",
                "result_count": None,
                "adopted_count": 0,
                "excluded_count": 0,
            }
        ],
    )

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=1,
        min_readable_items=1,
        min_candidate_items=0,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "REVISE"
    assert any("discovery missing required query sets" in error for error in stats["discovery_errors"])
    assert any("discovery required coverage below minimum" in error for error in stats["discovery_errors"])


def test_check_brief_quality_allows_optional_discovery_backlog_after_core_coverage(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    config = tmp_path / "source_weights.yaml"
    discovery = tmp_path / "discovery.attempts.jsonl"
    write_jsonl(gated, [_candidate()])
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_source_config(config)
    _write_discovery_with_optional_backlog(discovery)

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=1,
        min_readable_items=1,
        min_candidate_items=0,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "PASS"
    assert stats["discovery"]["backlog_optional"] == 10
    assert stats["discovery_errors"] == []


def test_check_brief_quality_revises_when_vertical_sources_dominate(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(
        gated,
        [
            _candidate(title_zh=f"垂直源 {index}", source_url=f"https://familywealthreport.com/article.php/{index}")
            for index in range(1, 7)
        ],
    )
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol(patrol)
    _write_passing_seen(seen)
    _write_discovery_with_optional_backlog(discovery)
    _write_source_config(config, ("familywealthreport.com",))

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=1,
        min_readable_items=1,
        min_candidate_items=0,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "REVISE"
    assert stats["source_diversity"]["vertical_share"] == 1.0
    assert any("vertical source share too high" in error for error in stats["source_diversity_errors"])
    assert any("unconfigured readable source domains below minimum" in error for error in stats["source_diversity_errors"])


def test_check_brief_quality_passes_with_mixed_configured_and_open_sources(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    patrol = tmp_path / "source_patrol.attempts.jsonl"
    seen = tmp_path / "source_patrol.seen.jsonl"
    discovery = tmp_path / "discovery.attempts.jsonl"
    config = tmp_path / "source_weights.yaml"
    write_jsonl(
        gated,
        [
            _candidate(title_zh="垂直源 1", source_url="https://familywealthreport.com/article.php/1"),
            _candidate(title_zh="垂直源 2", source_url="https://wealthbriefing.com/html/article.php/2"),
            _candidate(title_zh="官方源", source_url="https://mas.gov.sg/news/item"),
            _candidate(title_zh="开放源 1", source_url="https://example.com/open-1"),
            _candidate(title_zh="开放源 2", source_url="https://another.example/open-2"),
            _candidate(title_zh="开放源 3", source_url="https://third.example/open-3"),
        ],
    )
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")
    _write_passing_patrol_for_domains(patrol, ("familywealthreport.com", "wealthbriefing.com", "mas.gov.sg"))
    _write_passing_seen(seen)
    _write_discovery_with_optional_backlog(discovery)
    _write_source_config(config, ("familywealthreport.com", "wealthbriefing.com", "mas.gov.sg"))

    stats = check_brief_quality(
        str(gated),
        str(run_log),
        str(out),
        min_main_items=1,
        min_readable_items=1,
        min_candidate_items=0,
        source_patrol_attempts=str(patrol),
        source_config=str(config),
        source_patrol_seen=str(seen),
        discovery_attempts=str(discovery),
    )

    assert stats["decision"] == "PASS"
    assert stats["source_diversity"]["unique_domains"] == 6
    assert stats["source_diversity"]["unconfigured_domains"] == 3
    assert stats["source_diversity_errors"] == []


def test_foi_check_brief_quality_cli_defaults_are_aggressive(tmp_path):
    gated = tmp_path / "gated.jsonl"
    run_log = tmp_path / "run_log.md"
    out = tmp_path / "quality.json"
    write_jsonl(gated, [_candidate()])
    run_log.write_text(FULL_LOW_OUTPUT_LOG, encoding="utf-8")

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
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["min_main_items"] == 4
    assert payload["min_readable_items"] == 12
    assert payload["min_candidate_items"] == 25
    assert payload["decision"] == "REVISE"
    assert "source_patrol_attempts missing" in payload["source_patrol_errors"]
    assert "discovery_attempts missing" in payload["discovery_errors"]
