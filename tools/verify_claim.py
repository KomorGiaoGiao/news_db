from __future__ import annotations

import argparse
from dataclasses import dataclass
import urllib.parse

from tools.common.db import connect, initialize_database, insert_audit_log
from tools.common.paths import ensure_parent
from tools.common.text import domain_from_url
from tools.common.time import utc_now_iso


OFFICIAL_DOMAINS = {
    "sec.gov",
    "gov.uk",
    "justice.gov",
    "fca.org.uk",
    "courtlistener.com",
    "find-and-update.company-information.service.gov.uk",
}


@dataclass(frozen=True)
class ClaimVerification:
    verification_status: str
    review_status: str
    do_not_publish: bool
    evidence_level: str
    reason: str
    allowed_wording_zh: str
    allowed_wording_en: str


def _is_official(url: str) -> bool:
    domain = domain_from_url(url)
    return any(domain == official or domain.endswith("." + official) for official in OFFICIAL_DOMAINS)


def _independent_domains(urls: list[str]) -> set[str]:
    return {domain_from_url(url) for url in urls if url}


def _search_url(query: str) -> str:
    return "https://www.google.com/search?" + urllib.parse.urlencode({"q": query})


def add_verification_search_candidates(conn, *, claim_id: str, article_id: str, claim_text: str) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT OR IGNORE INTO articles
          (article_id, run_id, url, title, fetched_at, raw_text, text_length, fetch_status)
        SELECT ?, run_id, ?, ?, ?, '', 0, 'skipped'
        FROM claims
        WHERE claim_id = ?
        """,
        (article_id, f"internal://claim-review/{claim_id}", f"Claim review placeholder for {claim_id}", now, claim_id),
    )
    candidates = [
        (
            "second_source_search",
            _search_url(f'"{claim_text}" family office claim second source'),
            "用于查找第二独立来源的搜索候选。",
        ),
        (
            "official_source_search",
            _search_url(f'"{claim_text}" site:sec.gov OR site:gov.uk OR regulator notice'),
            "用于查找官方或一手来源的搜索候选。",
        ),
    ]
    for support_type, url, quote in candidates:
        conn.execute(
            """
            INSERT OR IGNORE INTO claim_sources
              (claim_id, article_id, url, support_type, quote, quote_start, quote_end, created_at)
            VALUES (?, ?, ?, ?, ?, NULL, NULL, ?)
            """,
            (claim_id, article_id, url, support_type, quote, now),
        )


def classify_claim_sources(current_evidence: str, sources: list[tuple[str, str]]) -> ClaimVerification:
    supporting = [url for url, support_type in sources if support_type in {"mentions", "supports", "official_document"}]
    contradicting = [url for url, support_type in sources if support_type == "contradicts"]
    if contradicting:
        return ClaimVerification(
            "contradicted",
            "needs_human_review",
            True,
            current_evidence,
            "发现相互矛盾来源",
            "存在相互矛盾来源，禁止发布为事实",
            "conflicting sources found; do not publish as fact",
        )
    if any(_is_official(url) for url in supporting):
        return ClaimVerification(
            "confirmed",
            "reviewed",
            False,
            "A",
            "发现官方来源",
            "经官方来源确认",
            "confirmed by official source",
        )
    if len(_independent_domains(supporting)) >= 2:
        return ClaimVerification(
            "partially_supported",
            "needs_human_review",
            False,
            "C" if current_evidence in {"D", "E"} else current_evidence,
            "发现第二独立来源",
            "有第二独立来源支持，但仍需人工复核",
            "supported by a second independent source; still requires human review",
        )
    return ClaimVerification(
        "unverified",
        "needs_human_review",
        True,
        current_evidence,
            "未发现官方来源或第二独立来源",
        "据报道，尚未获得独立确认",
        "reported by one source; not independently confirmed",
    )


def verify_claims(run_id: str, db: str, claim_status: str, out: str) -> int:
    initialize_database(db)
    with connect(db) as conn:
        rows = conn.execute(
            """
            SELECT claim_id, article_id, claim_type, claim_text, evidence_level, allowed_wording_zh, allowed_wording_en,
                   verification_status, review_status, do_not_publish
            FROM claims
            WHERE run_id = ? AND review_status = ?
            ORDER BY evidence_level, claim_type
            """,
            (run_id, claim_status),
        ).fetchall()
        lines = [f"# 敏感 Claim 复核 - {run_id}", "", f"状态筛选：`{claim_status}`", "", f"Claim 数量：{len(rows)}", ""]
        for claim_id, article_id, claim_type, claim_text, evidence, wording_zh, wording_en, old_verification, old_review, old_do_not_publish in rows:
            add_verification_search_candidates(conn, claim_id=claim_id, article_id=article_id, claim_text=claim_text)
            sources = conn.execute(
                "SELECT url, support_type, quote, quote_start, quote_end FROM claim_sources WHERE claim_id = ?",
                (claim_id,),
            ).fetchall()
            source_pairs = [(row[0], row[1]) for row in sources]
            verification = classify_claim_sources(evidence, source_pairs)
            now = utc_now_iso()
            conn.execute(
                """
                UPDATE claims
                SET verification_status = ?,
                    review_status = ?,
                    do_not_publish = ?,
                    evidence_level = ?,
                    allowed_wording_zh = ?,
                    allowed_wording_en = ?,
                    updated_at = ?
                WHERE claim_id = ?
                """,
                (
                    verification.verification_status,
                    verification.review_status,
                    1 if verification.do_not_publish else 0,
                    verification.evidence_level,
                    verification.allowed_wording_zh,
                    verification.allowed_wording_en,
                    now,
                    claim_id,
                ),
            )
            insert_audit_log(
                conn,
                run_id=run_id,
                action="verify-claim",
                object_type="claim",
                object_id=claim_id,
                before={
                    "verification_status": old_verification,
                    "review_status": old_review,
                    "do_not_publish": bool(old_do_not_publish),
                    "evidence_level": evidence,
                    "allowed_wording_zh": wording_zh,
                    "allowed_wording_en": wording_en,
                },
                after={
                    "verification_status": verification.verification_status,
                    "review_status": verification.review_status,
                    "do_not_publish": verification.do_not_publish,
                    "evidence_level": verification.evidence_level,
                    "allowed_wording_zh": verification.allowed_wording_zh,
                    "allowed_wording_en": verification.allowed_wording_en,
                },
                reason=verification.reason,
            )
            urls = [row[0] for row in sources]
            lines.extend(
                [
                    f"## {claim_id}",
                    "",
                    f"- 类型：`{claim_type}`",
                    f"- 证据等级：`{verification.evidence_level}`",
                    f"- 核验状态：`{verification.verification_status}`",
                    f"- 是否禁止发布：`{'是' if verification.do_not_publish else '否'}`",
                    f"- 复核原因：{verification.reason}",
                    f"- Claim：{claim_text}",
                    f"- 建议中文措辞：{verification.allowed_wording_zh}",
                    f"- 建议英文措辞：{verification.allowed_wording_en}",
                    f"- 来源：{', '.join(urls)}",
                    "- 是否需要人工复核：是",
                ]
            )
            for url, support_type, quote, quote_start, quote_end in sources:
                if quote:
                    lines.append(f"- 证据摘录 `{support_type}`（{quote_start}-{quote_end}）来自 {url}：{quote}")
            lines.append("")
    ensure_parent(out).write_text("\n".join(lines), encoding="utf-8")
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate sensitive claim review package.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--claim-status", default="needs_human_review")
    parser.add_argument("--out", required=True)
    parser.add_argument("--failures-out")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        ensure_parent(args.out).write_text("", encoding="utf-8")
        print("claims=0 dry_run=true")
        return 0
    count = verify_claims(args.run_id, args.db, args.claim_status, args.out)
    print(f"claims={count} out={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
