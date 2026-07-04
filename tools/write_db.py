from __future__ import annotations

import argparse
import json
import traceback

from tools.common.db import connect, initialize_database, record_pipeline_run
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.text import normalize_space
from tools.common.time import utc_now_iso


def upsert_article(conn, article: dict) -> str:
    existing = conn.execute(
        """
        SELECT article_id FROM articles
        WHERE article_id = ? OR url = ? OR (canonical_url IS NOT NULL AND canonical_url = ?)
        LIMIT 1
        """,
        (article["article_id"], article["url"], article.get("canonical_url")),
    ).fetchone()
    resolved_article_id = existing[0] if existing else article["article_id"]
    conn.execute(
        """
        INSERT INTO articles
          (article_id, run_id, url, canonical_url, title, source_name, domain, published_at,
           fetched_at, language, html_path, raw_text, text_hash, text_length, fetch_status, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(article_id) DO UPDATE SET
          title = excluded.title,
          raw_text = excluded.raw_text,
          text_hash = excluded.text_hash,
          text_length = excluded.text_length,
          fetch_status = excluded.fetch_status,
          error = excluded.error
        """,
            (
            resolved_article_id,
            article["run_id"],
            article["url"],
            article.get("canonical_url"),
            article.get("title"),
            article.get("source_name"),
            article.get("domain"),
            article.get("published_at"),
            article.get("fetched_at"),
            article.get("language"),
            article.get("html_path"),
            article.get("raw_text"),
            article.get("text_hash"),
            article.get("text_length"),
            article.get("fetch_status"),
            article.get("error"),
        ),
    )
    return resolved_article_id


def upsert_event(conn, event: dict) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO events
          (event_id, run_id, article_id, event_type, event_date, title, summary, family_name,
           family_office_name, evidence_level, confidence, sensitivity, is_sensitive,
           review_status, extraction_notes, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(event_id) DO UPDATE SET
          summary = excluded.summary,
          evidence_level = excluded.evidence_level,
          confidence = excluded.confidence,
          sensitivity = excluded.sensitivity,
          is_sensitive = excluded.is_sensitive,
          review_status = excluded.review_status,
          extraction_notes = excluded.extraction_notes,
          updated_at = excluded.updated_at
        """,
        (
            event["event_id"],
            event["run_id"],
            event["article_id"],
            event["event_type"],
            event.get("event_date"),
            event.get("title"),
            event["summary"],
            event.get("family_name"),
            event.get("family_office_name"),
            event["evidence_level"],
            event["confidence"],
            event["sensitivity"],
            1 if event.get("is_sensitive") else 0,
            event["review_status"],
            event.get("extraction_notes"),
            now,
            now,
        ),
    )
    for url in event.get("source_urls", []):
        conn.execute(
            """
            INSERT OR REPLACE INTO event_sources
              (event_id, url, article_id, evidence_level)
            VALUES (?, ?, ?, ?)
            """,
            (event["event_id"], url, event["article_id"], event["evidence_level"]),
        )


def upsert_claim(conn, claim: dict) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO claims
          (claim_id, run_id, article_id, event_id, claim_type, claim_text,
           subject_entities_json, source_urls_json, evidence_level, verification_status,
           allowed_wording_zh, allowed_wording_en, review_status, notes, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(claim_id) DO UPDATE SET
          claim_text = excluded.claim_text,
          evidence_level = excluded.evidence_level,
          verification_status = excluded.verification_status,
          review_status = excluded.review_status,
          notes = excluded.notes,
          updated_at = excluded.updated_at
        """,
        (
            claim["claim_id"],
            claim["run_id"],
            claim["article_id"],
            claim.get("event_id"),
            claim["claim_type"],
            claim["claim_text"],
            json.dumps(claim.get("subject_entities", []), ensure_ascii=False),
            json.dumps(claim.get("source_urls", []), ensure_ascii=False),
            claim["evidence_level"],
            claim["verification_status"],
            claim["allowed_wording_zh"],
            claim["allowed_wording_en"],
            claim["review_status"],
            claim.get("notes"),
            now,
            now,
        ),
    )
    for url in claim.get("source_urls", []):
        conn.execute(
            """
            INSERT OR REPLACE INTO claim_sources
              (claim_id, article_id, url, support_type, quote, quote_start, quote_end, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                claim["claim_id"],
                claim["article_id"],
                url,
                "mentions",
                claim.get("quote") or claim["claim_text"],
                claim.get("quote_start"),
                claim.get("quote_end"),
                now,
            ),
        )


def upsert_entity(conn, entity: dict) -> None:
    normalized_name = normalize_space(entity["name"]).lower()
    conn.execute(
        """
        INSERT INTO entities
          (entity_id, name, normalized_name, entity_type, aliases_json, countries_json,
           first_seen_at, last_seen_at, confidence)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(entity_id) DO UPDATE SET
          name = excluded.name,
          aliases_json = excluded.aliases_json,
          countries_json = excluded.countries_json,
          last_seen_at = excluded.last_seen_at,
          confidence = MAX(confidence, excluded.confidence)
        """,
        (
            entity["entity_id"],
            entity["name"],
            normalized_name,
            entity["entity_type"],
            json.dumps(entity.get("aliases", []), ensure_ascii=False),
            json.dumps(entity.get("countries", []), ensure_ascii=False),
            entity.get("first_seen_at") or utc_now_iso(),
            entity.get("last_seen_at") or utc_now_iso(),
            entity.get("confidence", 0.5),
        ),
    )
    for event_id in entity.get("source_event_ids", []):
        conn.execute(
            """
            INSERT OR REPLACE INTO event_entities
              (event_id, entity_id, role)
            VALUES (?, ?, ?)
            """,
            (event_id, entity["entity_id"], entity["entity_type"]),
        )


def write_db(
    run_id: str,
    db: str,
    articles: str,
    events: str,
    claims: str,
    entities: str | None = None,
) -> dict:
    initialize_database(db)
    stats = {"articles": 0, "events": 0, "claims": 0, "entities": 0}
    article_id_map: dict[str, str] = {}
    with connect(db) as conn:
        for article in read_jsonl(articles):
            article_id_map[article["article_id"]] = upsert_article(conn, article)
            stats["articles"] += 1
        for event in read_jsonl(events):
            if event.get("article_id") in article_id_map:
                event = dict(event)
                event["article_id"] = article_id_map[event["article_id"]]
            upsert_event(conn, event)
            stats["events"] += 1
        for claim in read_jsonl(claims):
            if claim.get("article_id") in article_id_map:
                claim = dict(claim)
                claim["article_id"] = article_id_map[claim["article_id"]]
            upsert_claim(conn, claim)
            stats["claims"] += 1
        if entities:
            for entity in read_jsonl(entities):
                upsert_entity(conn, entity)
                stats["entities"] += 1
        record_pipeline_run(conn, run_id, "write_db", "success", {"db": db}, finished_at=utc_now_iso(), stats=stats)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Write article, event, and claim JSONL into SQLite.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--articles", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--claims", required=True)
    parser.add_argument("--entities")
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        print("articles=0 events=0 claims=0 dry_run=true")
        return 0
    try:
        stats = write_db(args.run_id, args.db, args.articles, args.events, args.claims, args.entities)
    except Exception as exc:
        initialize_database(args.db)
        with connect(args.db) as conn:
            conn.execute(
                """
                INSERT INTO tool_failures
                  (run_id, tool_name, input_ref, error_type, error_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    args.run_id,
                    "write_db",
                    args.articles,
                    exc.__class__.__name__,
                    str(exc),
                    utc_now_iso(),
                ),
            )
            record_pipeline_run(
                conn,
                args.run_id,
                "write_db",
                "failed",
                {"db": args.db},
                finished_at=utc_now_iso(),
                error=str(exc),
            )
        if args.failures_out:
            write_jsonl(
                args.failures_out,
                [
                    {
                        "run_id": args.run_id,
                        "tool_name": "write_db",
                        "error_type": exc.__class__.__name__,
                        "error_message": str(exc),
                        "traceback": traceback.format_exc(),
                        "created_at": utc_now_iso(),
                    }
                ],
            )
        print(f"error={exc}")
        return 5
    print(f"articles={stats['articles']} events={stats['events']} claims={stats['claims']} entities={stats['entities']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
