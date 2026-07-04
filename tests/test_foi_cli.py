import json
import subprocess
import sys

from tools import foi
from tools.common.jsonl import read_jsonl
from tools.common.jsonl import write_jsonl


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


def test_foi_review_claims_json(tmp_path):
    db = tmp_path / "intel.db"
    out = tmp_path / "claims.md"

    completed = _run_foi("review", "claims", "--db", str(db), "--run-id", "empty", "--out", str(out), "--json")

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["claims"] == 0
    assert out.exists()


def test_foi_cli_no_longer_exposes_legacy_scan_command():
    completed = _run_foi("--help")
    run_help = _run_foi("run", "--help")

    assert completed.returncode == 0
    assert "scan" not in completed.stdout
    assert run_help.returncode == 0
    assert "strict-daily" in run_help.stdout


def test_foi_run_strict_daily_from_existing_search_jsonl(tmp_path):
    db = tmp_path / "intel.db"
    search = tmp_path / "search.jsonl"
    out_dir = tmp_path / "out"
    write_jsonl(
        search,
        [
            {
                "run_id": "strict-daily-test",
                "query": 'site:example.com "June 30, 2026"',
                "source": "fixture",
                "url": "https://asianprivatebanker.com/private-wealth/two-ubs-private-bankers-join-singapore-multi-family-office/",
                "title": "Two UBS private bankers join Singapore multi-family office",
                "snippet": "Two UBS senior relationship managers join HP Wealth Management in Singapore.",
                "published_at": "2026-06-30T00:00:00Z",
                "language": "en",
                "rank": 1,
            }
        ],
    )

    completed = _run_foi(
        "run",
        "strict-daily",
        "--db",
        str(db),
        "--date",
        "2026-06-30",
        "--run-id",
        "strict-daily-test",
        "--search-input",
        str(search),
        "--out-dir",
        str(out_dir),
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["items"] == 1
    assert payload["eligible_for_daily_main"] == 1
    assert payload["report"].endswith("daily/2026-06-30.strict_research_brief.md")
    assert (out_dir / "processed" / "research_briefs" / "2026-06-30.strict-daily-test.candidates.jsonl").exists()
    assert (out_dir / "processed" / "research_briefs" / "2026-06-30.strict-daily-test.validated_candidates.jsonl").exists()
    assert (out_dir / "processed" / "research_items" / "2026-06-30.strict-daily-test.items.jsonl").exists()
    assert (out_dir / "reports" / "daily" / "2026-06-30.strict_research_brief.md").exists()


def test_foi_run_strict_daily_defaults_to_rss():
    args = foi.build_parser().parse_args(["run", "strict-daily", "--date", "2026-07-01"])

    assert args.source == "rss"
    assert args.query_set.split(",")[0] == "batch0_family_capital_ecosystem_en"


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
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["queries"] == 2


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
        "--json",
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["queries"] == 1


def test_foi_run_strict_daily_falls_back_to_rss_and_writes_run_log(monkeypatch, tmp_path, capsys):
    db = tmp_path / "intel.db"
    out_dir = tmp_path / "out"
    calls = []

    def fake_run_search(
        run_id,
        query_set,
        source,
        out,
        limit,
        failures_out=None,
        since=None,
        user_agent=None,
        rate_limit_seconds=0.0,
        request_timeout=20,
        max_queries=None,
        date_value=None,
    ):
        calls.append({"source": source, "query_set": query_set, "out": out})
        if source == "unsupported_source":
            write_jsonl(out, [])
            write_jsonl(
                failures_out or f"{out}.failures.jsonl",
                [{"run_id": run_id, "query": 'site:familywealthreport.com "July 1, 2026"', "error": "unsupported source"}],
            )
            return 0, 1
        write_jsonl(
            out,
            [
                {
                    "run_id": run_id,
                    "query": "rss fallback",
                    "source": "rss",
                    "url": "https://asianprivatebanker.com/private-wealth/two-ubs-private-bankers-join-singapore-multi-family-office/",
                    "title": "Two UBS private bankers join Singapore multi-family office",
                    "snippet": "Two UBS senior relationship managers join HP Wealth Management in Singapore.",
                    "published_at": "2026-07-01T00:00:00Z",
                    "language": "en",
                    "rank": 1,
                }
            ],
        )
        return 1, 0

    monkeypatch.setattr(foi, "run_search", fake_run_search)
    args = foi.build_parser().parse_args(
        [
            "run",
            "strict-daily",
            "--json",
            "--db",
            str(db),
            "--date",
            "2026-07-01",
            "--date-text",
            "July 1, 2026",
            "--run-id",
            "fallback-test",
            "--out-dir",
            str(out_dir),
            "--source",
            "unsupported_source",
        ]
    )

    assert foi.command_run_strict_daily(args) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["search_fallback_used"] is True
    assert payload["search_source"] == "rss"
    assert [call["source"] for call in calls] == ["unsupported_source", "rss"]
    assert payload["search_results"].endswith("2026-07-01.fallback-test.search_results.jsonl")

    run_log = out_dir / "run_logs" / "fallback-test.run_log.md"
    assert run_log.exists()
    log_text = run_log.read_text(encoding="utf-8")
    assert "primary_search_failed_or_empty" in log_text
    assert "fallback source: rss" in log_text
    assert "unsupported source" in log_text

    records = list(read_jsonl(out_dir / "raw" / "search_results" / "2026-07-01.fallback-test.search_results.jsonl"))
    assert len(records) == 1
    assert records[0]["source"] == "rss"
