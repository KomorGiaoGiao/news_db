import json
import sqlite3
import subprocess
import sys

from tools.common.db import initialize_database


def _seed_profile_db(db):
    initialize_database(db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            """
            INSERT INTO entities
              (entity_id, name, normalized_name, entity_type, aliases_json, countries_json,
               first_seen_at, last_seen_at, confidence)
            VALUES ('entity-1', 'Smith Family Office', 'smith family office', 'family_office',
                    '["Smith FO"]', '["US"]', '2026-07-01T00:00:00Z',
                    '2026-07-02T00:00:00Z', 0.9)
            """
        )
        conn.execute(
            """
            INSERT INTO events
              (event_id, run_id, article_id, event_type, event_date, title, summary,
               evidence_level, confidence, sensitivity, is_sensitive, review_status,
               extraction_notes, created_at, updated_at)
            VALUES
              ('invest-1', 'profile-run', 'a1', 'investment', '2026-07-01',
               'Investment event', 'Smith Family Office invested in Alpha.', 'B', 0.8,
               'normal', 0, 'pending_review', 'fixture', '2026-07-01T00:00:00Z',
               '2026-07-01T00:00:00Z'),
              ('lawsuit-1', 'profile-run', 'a2', 'lawsuit', '2026-07-02',
               'Lawsuit event', 'A lawsuit was filed.', 'D', 0.5,
               'high', 1, 'needs_human_review', 'fixture', '2026-07-02T00:00:00Z',
               '2026-07-02T00:00:00Z')
            """
        )
        conn.execute("INSERT INTO event_entities (event_id, entity_id, role) VALUES ('invest-1', 'entity-1', 'family_office')")
        conn.execute("INSERT INTO event_entities (event_id, entity_id, role) VALUES ('lawsuit-1', 'entity-1', 'family_office')")
        conn.execute("INSERT INTO event_sources (event_id, url, article_id, evidence_level) VALUES ('invest-1', 'https://news.example/invest', 'a1', 'B')")
        conn.execute("INSERT INTO event_sources (event_id, url, article_id, evidence_level) VALUES ('lawsuit-1', 'https://news.example/lawsuit', 'a2', 'D')")


def test_build_profile_summarizes_linked_people_from_shared_events(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "profile.md"
    _seed_profile_db(db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            """
            INSERT INTO entities
              (entity_id, name, normalized_name, entity_type, aliases_json, countries_json,
               first_seen_at, last_seen_at, confidence)
            VALUES ('person-1', 'Jane Smith', 'jane smith', 'person', '[]', '["US"]',
                    '2026-07-01T00:00:00Z', '2026-07-02T00:00:00Z', 0.8)
            """
        )
        conn.execute("INSERT INTO event_entities (event_id, entity_id, role) VALUES ('invest-1', 'person-1', 'principal')")

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "build-profile",
            "--entity-id",
            "entity-1",
            "--include-sensitive",
            "none",
            "--format",
            "markdown",
            "--output",
            str(out),
            "--db",
            str(db),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    text = out.read_text(encoding="utf-8")
    assert "Jane Smith" in text
    assert "principal" in text
    assert "invest-1" in text


def test_build_profile_markdown_filters_sensitive(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "profile.md"
    _seed_profile_db(db)

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "build-profile",
            "--entity-id",
            "entity-1",
            "--include-sensitive",
            "none",
            "--format",
            "markdown",
            "--output",
            str(out),
            "--db",
            str(db),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    text = out.read_text(encoding="utf-8")
    assert "# Smith Family Office" in text
    assert "投资事件时间线" in text
    assert "Investment event" in text
    assert "Lawsuit event" not in text
    assert "来源附录" in text


def test_build_profile_json_includes_reviewed_sensitive_only(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "profile.json"
    _seed_profile_db(db)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE events SET review_status = 'reviewed' WHERE event_id = 'lawsuit-1'")

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "build-profile",
            "--entity-id",
            "entity-1",
            "--include-sensitive",
            "reviewed_only",
            "--format",
            "json",
            "--output",
            str(out),
            "--db",
            str(db),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert {event["event_id"] for event in payload["events"]} == {"invest-1", "lawsuit-1"}
    assert payload["risk_events"][0]["event_id"] == "lawsuit-1"
