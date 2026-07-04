import json
import sqlite3
import subprocess
import sys

from tools.common.db import initialize_database
from tools.common.jsonl import write_jsonl
from tools.write_research_items import write_research_items


def _item(**overrides):
    record = {
        "item_id": "2026-07-02-apb-ubs-hp-wealth",
        "headline_zh": "两名 UBS 私人银行家加入新加坡多家办 HP Wealth Management",
        "category": "personnel_change",
        "score": 9,
        "evidence_level": "B",
        "entities": [
            {"name": "UBS", "type": "organization", "role": "former_employer"},
            {"name": "HP Wealth Management", "type": "organization", "role": "new_employer"},
        ],
        "event": {
            "type": "personnel_move",
            "action": "joined",
            "event_date": None,
            "published_date": "2026-07-02",
            "location": "Singapore",
            "amount": None,
            "status": "reported",
        },
        "summary": {
            "what_happened": "两名 UBS 私人银行家加入 HP Wealth Management。",
            "why_it_matters": "这反映人才继续流向多家办平台。",
        },
        "date_validation": {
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
        },
        "sources": [
            {
                "name": "Asian Private Banker",
                "url": "https://asianprivatebanker.com/private-wealth/two-ubs-private-bankers-join-singapore-multi-family-office/",
                "role": "primary",
                "published_date": "2026-07-02",
            }
        ],
        "risk": {"sensitive": False, "wording_rule": None},
    }
    record.update(overrides)
    return record


def test_init_db_creates_research_items_table(tmp_path):
    db = tmp_path / "intel.db"

    initialize_database(db)

    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        columns = {row[1] for row in conn.execute("PRAGMA table_info(research_items)")}
    assert "research_items" in tables
    assert {"item_id", "headline_zh", "target_date", "eligible_for_daily_main", "sources_json"}.issubset(columns)


def test_write_research_items_upserts_and_preserves_nested_json(tmp_path):
    db = tmp_path / "intel.db"
    input_path = tmp_path / "items.jsonl"
    write_jsonl(input_path, [_item()])

    stats = write_research_items("items-test", str(db), str(input_path))

    assert stats == {"items": 1}
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM research_items WHERE item_id = ?", ("2026-07-02-apb-ubs-hp-wealth",)).fetchone()
        run = conn.execute("SELECT pipeline_name, status FROM pipeline_runs WHERE run_id = 'items-test'").fetchone()
    assert row["headline_zh"] == "两名 UBS 私人银行家加入新加坡多家办 HP Wealth Management"
    assert row["event_type"] == "personnel_move"
    assert row["target_date"] == "2026-07-02"
    assert row["eligible_for_daily_main"] == 1
    assert json.loads(row["entities_json"])[0]["name"] == "UBS"
    assert json.loads(row["sources_json"])[0]["name"] == "Asian Private Banker"
    assert tuple(run) == ("write_research_items", "success")


def test_foi_write_items_cli_json(tmp_path):
    db = tmp_path / "intel.db"
    input_path = tmp_path / "items.jsonl"
    write_jsonl(input_path, [_item()])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "write-items",
            "--db",
            str(db),
            "--run-id",
            "items-cli",
            "--input",
            str(input_path),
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
    with sqlite3.connect(db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM research_items").fetchone()[0]
    assert count == 1
