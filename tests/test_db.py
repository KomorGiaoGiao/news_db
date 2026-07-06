import sqlite3

from tools.init_db import init_db


def test_init_db_creates_required_tables_and_sources(tmp_path):
    db_path = tmp_path / "intel.db"

    init_db(db_path)
    init_db(db_path)

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        source_count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]

    expected = {
        "pipeline_runs",
        "pipeline_tasks",
        "articles",
        "sources",
        "tool_failures",
        "audit_log",
        "manual_sources",
        "research_items",
    }
    assert expected.issubset(tables)
    assert not {"events", "claims", "claim_sources", "entities", "event_entities", "event_sources"} & tables
    assert source_count >= 6
