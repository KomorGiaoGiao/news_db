import json
import subprocess
import sys

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.schema import validate_jsonl_file
from tools.normalize_research_items import normalize_research_items


def _candidate(**overrides):
    record = {
        "title_zh": "两名 UBS 私人银行家加入新加坡多家办 HP Wealth Management",
        "category": "personnel_change",
        "score": 9,
        "source_name": "Asian Private Banker",
        "source_url": "https://asianprivatebanker.com/private-wealth/two-ubs-private-bankers-join-singapore-multi-family-office/",
        "what_happened": "两名 UBS 资深私人银行家 Michael Sutter 和 Alex Grindley 加入新加坡多家办 HP Wealth Management。",
        "why_it_matters": "这反映亚洲私人银行人才继续向 EAM 和多家办平台流动。",
        "evidence_level": "B",
        "risk_language_needed": False,
        "target_date": "2026-07-02",
        "event_date": None,
        "published_date": "2026-07-02",
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "target_date",
        "date_confidence": "medium",
        "date_evidence": "published_date=2026-07-02",
        "eligible_for_daily_main": True,
        "date_mismatch_reason": None,
    }
    record.update(overrides)
    return record


def test_normalize_research_items_builds_event_level_record(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    write_jsonl(input_path, [_candidate()])

    count = normalize_research_items(str(input_path), str(out))

    items = list(read_jsonl(out))
    assert count == 1
    assert items[0]["item_id"].startswith(
        "2026-07-02-asianprivatebanker-com-two-ubs-private-bankers-join-singapore-multi-family-office-"
    )
    assert items[0]["headline_zh"] == "两名 UBS 私人银行家加入新加坡多家办 HP Wealth Management"
    assert items[0]["category"] == "personnel_change"
    assert items[0]["event"]["type"] == "personnel_move"
    assert items[0]["event"]["action"] == "joined"
    assert items[0]["event"]["location"] == "Singapore"
    assert {"name": "UBS", "type": "organization", "role": "former_employer"} in items[0]["entities"]
    assert {"name": "HP Wealth Management", "type": "organization", "role": "new_employer"} in items[0]["entities"]
    assert {"name": "Michael Sutter", "type": "person", "role": "new_senior_relationship_manager"} in items[0]["entities"]
    assert items[0]["date_validation"]["eligible_for_daily_main"] is True
    assert items[0]["sources"][0]["role"] == "primary"
    assert items[0]["risk"]["sensitive"] is False


def test_research_item_schema_accepts_normalized_item(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    write_jsonl(input_path, [_candidate()])

    normalize_research_items(str(input_path), str(out))

    result = validate_jsonl_file("schemas/research_item.schema.json", out)
    assert result.valid_count == 1
    assert result.errors == []


def test_foi_normalize_items_cli_json(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    write_jsonl(input_path, [_candidate()])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "normalize-items",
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
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["items"] == 1
    assert out.exists()


def test_location_prefers_specific_chinese_place_over_asian_substring(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    write_jsonl(
        input_path,
        [
            _candidate(
                title_zh="两名 UBS 私人银行家加入新加坡多家办 HP Wealth Management",
                what_happened="Asian Private Banker 报道，两名 UBS 私人银行家加入新加坡多家办。",
            )
        ],
    )

    normalize_research_items(str(input_path), str(out))

    item = list(read_jsonl(out))[0]
    assert item["event"]["location"] == "Singapore"


def test_normalize_research_items_maps_expanded_categories(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    write_jsonl(
        input_path,
        [
            _candidate(category="family_dispute_inheritance"),
            _candidate(category="trust_estate_structure", title_zh="家族信托完成重组"),
            _candidate(category="ownership_control_change", title_zh="创始人家族出售控股权益"),
            _candidate(category="scandal_reputation", title_zh="家办创始人涉及声誉丑闻"),
        ],
    )

    normalize_research_items(str(input_path), str(out))

    event_types = [item["event"]["type"] for item in read_jsonl(out)]
    assert event_types == [
        "inheritance_dispute",
        "trust_estate_structure",
        "ownership_change",
        "reputation_risk",
    ]


def test_normalize_research_items_maps_tax_and_philanthropy_categories(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    write_jsonl(
        input_path,
        [
            _candidate(category="tax_residency_citizenship", title_zh="家办调整税务居民与身份规划"),
            _candidate(category="philanthropy_foundation", title_zh="家族基金会扩大慈善治理项目"),
        ],
    )

    normalize_research_items(str(input_path), str(out))

    event_types = [item["event"]["type"] for item in read_jsonl(out)]
    assert event_types == ["tax_residency_citizenship", "philanthropy_foundation"]


def test_normalize_research_items_item_id_avoids_same_source_collision(tmp_path):
    input_path = tmp_path / "candidates.jsonl"
    out = tmp_path / "items.jsonl"
    same_url = "https://www.fundssociety.com/en/news/private-banking/family-office-update/"
    write_jsonl(
        input_path,
        [
            _candidate(source_url=same_url, title_zh="Funds Society 税务规划观察", category="tax_residency_citizenship"),
            _candidate(source_url=same_url, title_zh="Funds Society 财富管理平台观察", category="industry_infrastructure"),
        ],
    )

    normalize_research_items(str(input_path), str(out))

    item_ids = [item["item_id"] for item in read_jsonl(out)]
    assert len(item_ids) == 2
    assert len(set(item_ids)) == 2
