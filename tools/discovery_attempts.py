from __future__ import annotations

import argparse
import json

import yaml

from tools.common.jsonl import write_jsonl
from tools.common.time import utc_now_iso


DEFAULT_DISCOVERY_CONFIG = "configs/discovery_queries.yaml"
DEFAULT_REQUIRED_QUERY_SETS = [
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
]


def load_discovery_queries(config_path: str = DEFAULT_DISCOVERY_CONFIG) -> dict:
    with open(config_path, "r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    return config.get("query_sets") or {}


def render_query(template: str, date_text: str, date_text_alt: str | None = None) -> str:
    return template.replace("{date}", date_text).replace("{date_text}", date_text).replace(
        "{date_text_alt}", date_text_alt or date_text
    )


def build_discovery_attempts(
    run_id: str,
    date: str,
    date_text: str,
    out: str,
    config_path: str = DEFAULT_DISCOVERY_CONFIG,
    query_sets: list[str] | None = None,
    date_text_alt: str | None = None,
) -> dict:
    configured = load_discovery_queries(config_path)
    selected_names = query_sets or list(configured)
    attempts = []
    missing_query_sets = []
    for query_set in selected_names:
        payload = configured.get(query_set)
        if not payload:
            missing_query_sets.append(query_set)
            continue
        for index, template in enumerate(payload.get("queries") or [], start=1):
            attempts.append(
                {
                    "run_id": run_id,
                    "date": date,
                    "date_text": date_text,
                    "query_set": query_set,
                    "description": payload.get("description") or "",
                    "query_index": index,
                    "query": render_query(str(template), date_text, date_text_alt),
                    "attempted": False,
                    "status": "pending_live_search",
                    "result_count": None,
                    "adopted_count": 0,
                    "excluded_count": 0,
                    "checked_url_or_search": "",
                    "failure_reason": "",
                    "notes": "",
                    "created_at": utc_now_iso(),
                }
            )
    write_jsonl(out, attempts)
    return {
        "out": out,
        "attempts": len(attempts),
        "query_sets": len({row["query_set"] for row in attempts}),
        "missing_query_sets": missing_query_sets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build structured discovery query attempts for live/open web search.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--date-text", required=True)
    parser.add_argument("--date-text-alt")
    parser.add_argument("--out", required=True)
    parser.add_argument("--config", default=DEFAULT_DISCOVERY_CONFIG)
    parser.add_argument("--query-set", action="append", dest="query_sets")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    stats = build_discovery_attempts(
        args.run_id,
        args.date,
        args.date_text,
        args.out,
        args.config,
        args.query_sets,
        args.date_text_alt,
    )
    payload = {"status": "success", **stats}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(" ".join(f"{key}={value}" for key, value in payload.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
