from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from tools.common.paths import ensure_parent
from tools.common.time import utc_now_iso


DDL = """
CREATE TABLE IF NOT EXISTS pipeline_runs (
  run_id TEXT PRIMARY KEY,
  pipeline_name TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL,
  args_json TEXT NOT NULL,
  stats_json TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  domain TEXT UNIQUE NOT NULL,
  source_name TEXT,
  source_type TEXT,
  base_evidence_level TEXT,
  reliability_score REAL DEFAULT 0.4,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS articles (
  article_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  url TEXT NOT NULL,
  canonical_url TEXT,
  title TEXT,
  source_name TEXT,
  domain TEXT,
  published_at TEXT,
  fetched_at TEXT,
  language TEXT,
  html_path TEXT,
  raw_text TEXT,
  text_hash TEXT,
  text_length INTEGER,
  fetch_status TEXT,
  error TEXT,
  UNIQUE(canonical_url),
  UNIQUE(url)
);

CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  article_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  event_date TEXT,
  title TEXT,
  summary TEXT NOT NULL,
  family_name TEXT,
  family_office_name TEXT,
  evidence_level TEXT NOT NULL,
  confidence REAL NOT NULL,
  sensitivity TEXT NOT NULL,
  is_sensitive INTEGER NOT NULL DEFAULT 0,
  review_status TEXT NOT NULL,
  extraction_notes TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(article_id) REFERENCES articles(article_id)
);

CREATE TABLE IF NOT EXISTS event_sources (
  event_id TEXT NOT NULL,
  url TEXT NOT NULL,
  article_id TEXT,
  evidence_level TEXT,
  PRIMARY KEY(event_id, url)
);

CREATE TABLE IF NOT EXISTS entities (
  entity_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  normalized_name TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  aliases_json TEXT NOT NULL DEFAULT '[]',
  countries_json TEXT NOT NULL DEFAULT '[]',
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  confidence REAL NOT NULL DEFAULT 0.5,
  UNIQUE(normalized_name, entity_type)
);

CREATE TABLE IF NOT EXISTS event_entities (
  event_id TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  role TEXT NOT NULL,
  PRIMARY KEY(event_id, entity_id, role)
);

CREATE TABLE IF NOT EXISTS claims (
  claim_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  article_id TEXT NOT NULL,
  event_id TEXT,
  claim_type TEXT NOT NULL,
  claim_text TEXT NOT NULL,
  subject_entities_json TEXT NOT NULL DEFAULT '[]',
  source_urls_json TEXT NOT NULL DEFAULT '[]',
  evidence_level TEXT NOT NULL,
  verification_status TEXT NOT NULL,
  allowed_wording_zh TEXT NOT NULL,
  allowed_wording_en TEXT NOT NULL,
  review_status TEXT NOT NULL,
  do_not_publish INTEGER NOT NULL DEFAULT 0,
  notes TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS claim_sources (
  claim_id TEXT NOT NULL,
  article_id TEXT NOT NULL,
  url TEXT NOT NULL,
  support_type TEXT NOT NULL,
  quote TEXT,
  quote_start INTEGER,
  quote_end INTEGER,
  created_at TEXT NOT NULL,
  PRIMARY KEY(claim_id, article_id, url),
  FOREIGN KEY(claim_id) REFERENCES claims(claim_id),
  FOREIGN KEY(article_id) REFERENCES articles(article_id)
);

CREATE TABLE IF NOT EXISTS pipeline_tasks (
  task_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  step_id TEXT NOT NULL,
  tool_name TEXT NOT NULL,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  locked_at TEXT,
  started_at TEXT,
  finished_at TEXT,
  input_json TEXT,
  output_json TEXT,
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES pipeline_runs(run_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
  audit_id TEXT PRIMARY KEY,
  run_id TEXT,
  action TEXT NOT NULL,
  object_type TEXT NOT NULL,
  object_id TEXT,
  before_json TEXT,
  after_json TEXT,
  reason TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tool_failures (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  tool_name TEXT NOT NULL,
  input_ref TEXT,
  error_type TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manual_sources (
  record_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  source_type TEXT NOT NULL,
  adapter TEXT NOT NULL,
  citation_id TEXT NOT NULL,
  title TEXT,
  summary TEXT NOT NULL,
  copyright_safe INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_items (
  item_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  headline_zh TEXT NOT NULL,
  category TEXT NOT NULL,
  score INTEGER,
  evidence_level TEXT,
  event_type TEXT,
  event_action TEXT,
  event_date TEXT,
  published_date TEXT,
  target_date TEXT,
  date_basis TEXT,
  date_status TEXT,
  date_confidence TEXT,
  date_evidence TEXT,
  eligible_for_daily_main INTEGER NOT NULL DEFAULT 0,
  date_mismatch_reason TEXT,
  location TEXT,
  amount TEXT,
  event_status TEXT,
  what_happened TEXT,
  why_it_matters TEXT,
  is_sensitive INTEGER NOT NULL DEFAULT 0,
  wording_rule TEXT,
  entities_json TEXT NOT NULL DEFAULT '[]',
  sources_json TEXT NOT NULL DEFAULT '[]',
  risk_json TEXT NOT NULL DEFAULT '{}',
  raw_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_articles_domain ON articles(domain);
CREATE INDEX IF NOT EXISTS idx_articles_published_at ON articles(published_at);
CREATE INDEX IF NOT EXISTS idx_events_event_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_review_status ON events(review_status);
CREATE INDEX IF NOT EXISTS idx_claims_review_status ON claims(review_status);
CREATE INDEX IF NOT EXISTS idx_entities_normalized_name ON entities(normalized_name);
CREATE INDEX IF NOT EXISTS idx_pipeline_tasks_run_status ON pipeline_tasks(run_id, status);
CREATE INDEX IF NOT EXISTS idx_manual_sources_run_id ON manual_sources(run_id);
CREATE INDEX IF NOT EXISTS idx_research_items_target_date ON research_items(target_date);
CREATE INDEX IF NOT EXISTS idx_research_items_category ON research_items(category);
CREATE INDEX IF NOT EXISTS idx_research_items_daily_main ON research_items(eligible_for_daily_main);
"""


DEFAULT_SOURCES = [
    ("sec.gov", "SEC", "official_regulatory", "A", 1.0),
    ("gov.uk", "UK Government", "official_government", "A", 1.0),
    ("companieshouse.gov.uk", "Companies House", "official_corporate_registry", "A", 0.98),
    ("courtlistener.com", "CourtListener", "official_legal_records", "A", 0.98),
    ("fca.org.uk", "Financial Conduct Authority", "official_regulatory", "A", 1.0),
    ("mas.gov.sg", "Monetary Authority of Singapore", "official_regulatory", "A", 1.0),
    ("sfc.hk", "Securities and Futures Commission Hong Kong", "official_regulatory", "A", 1.0),
    ("asic.gov.au", "Australian Securities and Investments Commission", "official_regulatory", "A", 1.0),
    ("hkexnews.hk", "HKEXnews", "official_exchange", "A", 1.0),
    ("sgx.com", "Singapore Exchange", "official_exchange", "A", 1.0),
    ("ofac.treasury.gov", "OFAC", "official_sanctions", "A", 1.0),
    ("sanctionssearch.ofac.treas.gov", "OFAC Sanctions Search", "official_sanctions", "A", 1.0),
    ("search-uk-sanctions-list.service.gov.uk", "UK Sanctions List Search", "official_sanctions", "A", 1.0),
    ("reuters.com", "Reuters", "tier1_media", "B", 0.9),
    ("bloomberg.com", "Bloomberg", "tier1_media", "B", 0.9),
    ("ft.com", "Financial Times", "tier1_media", "B", 0.9),
    ("wsj.com", "Wall Street Journal", "tier1_media", "B", 0.9),
    ("apnews.com", "Associated Press", "tier1_media", "B", 0.9),
    ("familywealthreport.com", "Family Wealth Report", "family_office_vertical_media", "B", 0.86),
    ("wealthbriefing.com", "WealthBriefing", "family_office_vertical_media", "B", 0.86),
    ("wealthbriefingasia.com", "WealthBriefingAsia", "family_office_vertical_media", "B", 0.86),
    ("asianprivatebanker.com", "Asian Private Banker", "private_wealth_vertical_media", "B", 0.84),
    ("campdenwealth.com", "Campden Wealth", "family_office_vertical_media", "B", 0.82),
    ("privatebankerinternational.com", "Private Banker International", "private_wealth_vertical_media", "B", 0.82),
    ("spearswms.com", "Spear's", "private_wealth_vertical_media", "B", 0.82),
    ("famcap.com", "Family Capital", "family_office_vertical_media", "B", 0.82),
    ("finews.asia", "finews.asia", "private_wealth_vertical_media", "B", 0.8),
    ("wealthmanagement.com", "WealthManagement.com", "wealth_management_vertical_media", "B", 0.8),
    ("privateequityinternational.com", "Private Equity International", "alternatives_vertical_media", "B", 0.8),
    ("hubbis.com", "Hubbis", "private_wealth_vertical_media", "B", 0.8),
    ("familybusinessmagazine.com", "Family Business Magazine", "family_business_vertical_media", "B", 0.78),
    ("citywire.com", "Citywire", "wealth_management_vertical_media", "B", 0.78),
    ("familybusiness.org", "FamilyBusiness.org", "family_business_vertical_media", "B", 0.76),
    ("billionaires.africa", "Billionaires.Africa", "billionaire_wealth_vertical_media", "C", 0.72),
    ("familyoffices.com", "Family Office Club", "family_office_community_media", "C", 0.62),
]


def connect(db_path: str | Path) -> sqlite3.Connection:
    ensure_parent(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database(db_path: str | Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(DDL)
        _ensure_column(conn, "claims", "do_not_publish", "INTEGER NOT NULL DEFAULT 0")
        conn.executemany(
            """
            INSERT INTO sources
              (domain, source_name, source_type, base_evidence_level, reliability_score)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(domain) DO UPDATE SET
              source_name = excluded.source_name,
              source_type = excluded.source_type,
              base_evidence_level = excluded.base_evidence_level,
              reliability_score = excluded.reliability_score
            """,
            DEFAULT_SOURCES,
        )


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def record_pipeline_run(
    conn: sqlite3.Connection,
    run_id: str,
    pipeline_name: str,
    status: str,
    args: dict,
    *,
    finished_at: str | None = None,
    stats: dict | None = None,
    error: str | None = None,
) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO pipeline_runs
          (run_id, pipeline_name, started_at, finished_at, status, args_json, stats_json, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET
          finished_at = excluded.finished_at,
          status = excluded.status,
          args_json = excluded.args_json,
          stats_json = excluded.stats_json,
          error = excluded.error
        """,
        (
            run_id,
            pipeline_name,
            now,
            finished_at,
            status,
            json.dumps(args, ensure_ascii=False, sort_keys=True),
            json.dumps(stats, ensure_ascii=False, sort_keys=True) if stats is not None else None,
            error,
        ),
    )


def insert_audit_log(
    conn: sqlite3.Connection,
    *,
    run_id: str | None,
    action: str,
    object_type: str,
    object_id: str | None,
    before: dict | None,
    after: dict | None,
    reason: str,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_log
          (audit_id, run_id, action, object_type, object_id, before_json, after_json, reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            run_id,
            action,
            object_type,
            object_id,
            json.dumps(before, ensure_ascii=False, sort_keys=True) if before else None,
            json.dumps(after, ensure_ascii=False, sort_keys=True) if after else None,
            reason,
            utc_now_iso(),
        ),
    )
