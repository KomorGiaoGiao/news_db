import json
import subprocess
import sys
from pathlib import Path

from tools import foi
from tools.common.jsonl import read_jsonl


def _run_foi(*args):
    return subprocess.run(
        [sys.executable, "-m", "tools.foi", *args],
        text=True,
        capture_output=True,
        check=False,
    )


def test_foi_init_db_json(tmp_path):
    db = tmp_path / "intel.db"

    completed = _run_foi("init-db", "--db", str(db), "--json")

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["db"] == str(db)
    assert db.exists()


def test_foi_cli_no_longer_exposes_legacy_run_or_review_commands():
    completed = _run_foi("--help")
    run_help = _run_foi("run", "--help")
    review_help = _run_foi("review", "--help")
    build_profile_help = _run_foi("build-profile", "--help")

    assert completed.returncode == 0
    assert "scan" not in completed.stdout
    assert run_help.returncode != 0
    assert review_help.returncode != 0
    assert build_profile_help.returncode != 0
    assert "strict-daily" not in completed.stdout
    assert "review" not in completed.stdout
    assert "build-profile" not in completed.stdout


def test_foi_discovery_attempts_cli_builds_structured_query_attempts(tmp_path):
    config = tmp_path / "discovery_queries.yaml"
    out = tmp_path / "discovery.attempts.jsonl"
    config.write_text(
        """
query_sets:
  private_wealth_macro_en:
    description: Private wealth macro
    queries:
      - '"private wealth" "{date}"'
      - '"family office" "{date_text_alt}"'
""",
        encoding="utf-8",
    )

    completed = _run_foi(
        "discovery-attempts",
        "--run-id",
        "discovery-cli",
        "--date",
        "2026-07-06",
        "--date-text",
        "July 6, 2026",
        "--date-text-alt",
        "6 July 2026",
        "--config",
        str(config),
        "--query-set",
        "private_wealth_macro_en",
        "--out",
        str(out),
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    rows = list(read_jsonl(out))
    assert payload["attempts"] == 2
    assert rows[0]["status"] == "pending_live_search"
    assert rows[0]["attempted"] is False
    assert rows[1]["query"] == '"family office" "6 July 2026"'


def test_foi_source_sweep_cli_normalizes_manual_results(tmp_path):
    config = tmp_path / "source_weights.yaml"
    manual = tmp_path / "manual.jsonl"
    out = tmp_path / "source-sweep.jsonl"
    attempts = tmp_path / "source-sweep.attempts.jsonl"
    run_log = tmp_path / "source-sweep.run_log.md"
    config.write_text(
        """
source_weights:
  wealthbriefing.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.86
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )
    manual.write_text(
        '{"domain":"wealthbriefing.com","url":"https://wealthbriefing.com/a","title":"A","published_at":"2026-07-01"}\n',
        encoding="utf-8",
    )

    completed = _run_foi(
        "source-sweep",
        "--run-id",
        "source-sweep-cli",
        "--date-text",
        "July 1, 2026",
        "--config",
        str(config),
        "--manual-results",
        str(manual),
        "--out",
        str(out),
        "--attempts-out",
        str(attempts),
        "--run-log",
        str(run_log),
        "--allow-before-discovery",
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["queries"] == 1
    assert payload["records"] == 1
    assert payload["attempts_out"] == str(attempts)
    assert list(read_jsonl(out))[0]["source"] == "source_sweep_manual"
    assert list(read_jsonl(attempts))[0]["status"] == "success"
    assert run_log.exists()


def test_foi_source_sweep_cli_defaults_to_all_sources(tmp_path):
    config = tmp_path / "source_weights.yaml"
    out = tmp_path / "source-sweep.jsonl"
    config.write_text(
        """
source_weights:
  wealthbriefing.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.86
  sec.gov:
    source_type: official_regulatory
    base_evidence_level: A
    reliability_score: 1.0
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    completed = _run_foi(
        "source-sweep",
        "--run-id",
        "source-sweep-all-cli",
        "--date-text",
        "July 1, 2026",
        "--config",
        str(config),
        "--out",
        str(out),
        "--allow-before-discovery",
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["queries"] == 2


def test_foi_source_patrol_parser_exposes_real_outputs(tmp_path):
    args = foi.build_parser().parse_args(
        [
            "source-patrol",
            "--run-id",
            "patrol-cli",
            "--date",
            "2026-07-06",
            "--date-text",
            "July 6, 2026",
            "--out",
            str(tmp_path / "patrol.jsonl"),
            "--attempts-out",
            str(tmp_path / "patrol.attempts.jsonl"),
            "--seen-out",
            str(tmp_path / "patrol.seen.jsonl"),
        ]
    )

    assert args.command == "source-patrol"
    assert args.run_id == "patrol-cli"
    assert str(args.seen_out).endswith("patrol.seen.jsonl")
    assert args.max_items_per_source == 100
    assert args.max_entrypoints_per_source == 5
    assert args.max_follow_links_per_source == 20
    assert args.workers == 8
    assert args.deadline_seconds is None
    assert args.timeout == 15
    assert args.allow_before_discovery is False


def test_foi_source_sweep_cli_vertical_only_keeps_narrow_mode(tmp_path):
    config = tmp_path / "source_weights.yaml"
    out = tmp_path / "source-sweep.jsonl"
    config.write_text(
        """
source_weights:
  wealthbriefing.com:
    source_type: family_office_vertical_media
    base_evidence_level: B
    reliability_score: 0.86
  sec.gov:
    source_type: official_regulatory
    base_evidence_level: A
    reliability_score: 1.0
default:
  source_type: unknown
  base_evidence_level: D
  reliability_score: 0.4
""",
        encoding="utf-8",
    )

    completed = _run_foi(
        "source-sweep",
        "--run-id",
        "source-sweep-vertical-cli",
        "--date-text",
        "July 1, 2026",
        "--config",
        str(config),
        "--out",
        str(out),
        "--vertical-only",
        "--allow-before-discovery",
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["queries"] == 1


def test_foi_source_sweep_requires_discovery_depth_by_default(tmp_path):
    out = tmp_path / "source-sweep.jsonl"

    completed = _run_foi(
        "source-sweep",
        "--run-id",
        "missing-depth-cli",
        "--date-text",
        "July 1, 2026",
        "--out",
        str(out),
        "--json",
    )

    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["status"] == "error"
    assert payload["error"] == "discovery_depth_missing"


def test_foi_source_sweep_rejects_forged_shallow_discovery_depth(tmp_path):
    run_id = "forged-depth-cli"
    depth = Path("data/run_logs") / f"{run_id}.discovery_depth.json"
    depth.parent.mkdir(parents=True, exist_ok=True)
    depth.write_text('{"decision":"PASS","candidates":1}\n', encoding="utf-8")
    try:
        completed = _run_foi(
            "source-sweep",
            "--run-id",
            run_id,
            "--date-text",
            "July 1, 2026",
            "--out",
            str(tmp_path / "source-sweep.jsonl"),
            "--json",
        )
    finally:
        depth.unlink(missing_ok=True)

    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["status"] == "error"
    assert payload["error"] == "discovery_depth_not_passed"
    assert any("opened_urls" in error for error in payload["errors"])


def test_foi_source_patrol_help_hides_isolated_test_bypass():
    completed = _run_foi("source-patrol", "--help")

    assert completed.returncode == 0
    assert "--allow-before-discovery" not in completed.stdout


def test_foi_fetch_and_extract_article_help():
    fetch_help = _run_foi("fetch-articles", "--help")
    extract_help = _run_foi("extract-articles", "--help")

    assert fetch_help.returncode == 0
    assert "--cached-content" in fetch_help.stdout
    assert "--firecrawl-api-key" in fetch_help.stdout
    assert extract_help.returncode == 0
    assert "--min-text-length" in extract_help.stdout


def test_foi_build_source_fetch_routes_cli(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    out = tmp_path / "routes.yaml"
    attempts.write_text(
        '{"domain":"blocked.example","status":"failed","failure_reason":"HTTP 403","pages_read":0}\n',
        encoding="utf-8",
    )

    completed = _run_foi("build-source-fetch-routes", "--attempts", str(attempts), "--out", str(out), "--json")

    assert completed.returncode == 0
    assert json.loads(completed.stdout)["mode_counts"] == {"firecrawl": 1}
    assert out.exists()
