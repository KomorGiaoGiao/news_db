import subprocess
import sys

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.research_candidates import build_research_candidates


def _search_result(**overrides):
    record = {
        "run_id": "candidate-test",
        "query": "family office appointment",
        "source": "fixture",
        "url": "https://asianprivatebanker.com/private-wealth/example",
        "title": "Two UBS private bankers join Singapore multi-family office",
        "snippet": "Two UBS senior relationship managers join HP Wealth Management.",
        "published_at": "2026-07-02T00:00:00Z",
        "language": "en",
        "rank": 1,
        "created_at": "2026-07-02T00:01:00Z",
    }
    record.update(overrides)
    return record


def test_build_research_candidates_scores_and_classifies(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(),
            _search_result(
                url="https://www.familywealthreport.com/article.php/claim",
                title="Standard Chartered fails to strike out 1MDB-linked lawsuit",
                snippet="Singapore court allows lawsuit claim to continue.",
                query="family office lawsuit",
            ),
            _search_result(
                url="https://example.com/generic",
                title="General finance marketing tips",
                snippet="Generic content about budgeting tips for retail consumers.",
                query="finance",
                rank=20,
            ),
        ],
    )

    count = build_research_candidates(str(input_path), "2026-07-02", str(out))

    records = list(read_jsonl(out))
    assert count == 2
    assert records[0]["category"] == "personnel_change"
    assert records[0]["title_zh"] == "UBS 私人银行家加入新加坡多家办 HP Wealth Management"
    assert records[0]["date_status"] == "target_date"
    assert records[0]["date_basis"] == "published_date"
    assert records[0]["published_date"] == "2026-07-02"
    assert records[0]["event_date"] is None
    assert records[0]["eligible_for_daily_main"] is True
    assert records[0]["date_evidence"] == "published_date=2026-07-02"
    assert records[0]["evidence_level"] == "B"
    lawsuit = next(record for record in records if record["category"] == "litigation_regulatory")
    assert lawsuit["risk_language_needed"] is True
    assert lawsuit["title_zh"] == "渣打新加坡 1MDB 相关索赔继续审理"
    assert lawsuit["score"] >= 7


def test_build_research_candidates_marks_nearby_context(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://www.billionaires.africa/example",
                title="Billionaire family business succession test",
                snippet="Founder steps down from family business.",
                published_at="2026-06-30T00:00:00Z",
                query="family business succession",
            )
        ],
    )

    build_research_candidates(str(input_path), "2026-07-02", str(out))

    records = list(read_jsonl(out))
    assert records[0]["category"] == "family_business_succession"
    assert records[0]["date_status"] == "nearby_context"
    assert records[0]["date_basis"] == "published_date"
    assert records[0]["eligible_for_daily_main"] is False
    assert records[0]["evidence_level"] == "C"


def test_family_business_vertical_source_passes_relevance_gate(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://familybusinessmagazine.com/succession/example",
                title="Founder succession plan enters next phase",
                snippet="The family company prepared a governance transition.",
                query="site:familybusinessmagazine.com succession",
            )
        ],
    )

    count = build_research_candidates(str(input_path), "2026-07-02", str(out), min_score=1)

    records = list(read_jsonl(out))
    assert count == 1
    assert records[0]["evidence_level"] == "B"
    assert records[0]["category"] == "family_business_succession"


def test_build_research_candidates_uses_url_date_when_published_date_missing(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://www.billionaires.africa/2026/06/29/south-african-billionaire-example/",
                title="Billionaire family business succession test",
                snippet="Founder steps down from family business.",
                published_at=None,
                created_at=None,
                query="family business succession",
            )
        ],
    )

    build_research_candidates(str(input_path), "2026-07-02", str(out))

    records = list(read_jsonl(out))
    assert records[0]["date_basis"] == "url_date"
    assert records[0]["url_date"] == "2026-06-29"
    assert records[0]["date_status"] == "nearby_context"
    assert records[0]["eligible_for_daily_main"] is False
    assert records[0]["date_mismatch_reason"] == "URL 日期接近目标日期，但不是目标日期"


def test_build_research_candidates_prefers_event_date_over_published_date(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                event_date="2026-07-02",
                published_at="2026-07-04T00:00:00Z",
                title="Family office appoints new CIO",
                snippet="Family office appoints a new chief investment officer.",
            )
        ],
    )

    build_research_candidates(str(input_path), "2026-07-02", str(out))

    records = list(read_jsonl(out))
    assert records[0]["date_status"] == "target_date"
    assert records[0]["date_basis"] == "event_date"
    assert records[0]["event_date"] == "2026-07-02"
    assert records[0]["published_date"] == "2026-07-04"


def test_build_research_candidates_does_not_score_from_query_only(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                query="family office acquisition",
                title="Unrelated real estate policy",
                snippet="20260420T040000Z",
                url="https://example.com/unrelated",
                published_at="20260420T040000Z",
            )
        ],
    )

    count = build_research_candidates(str(input_path), "2026-07-02", str(out))

    assert count == 0
    assert list(read_jsonl(out)) == []


def test_build_research_candidates_keeps_wide_ecosystem_background_by_default(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://example.com/cyber-family-wealth",
                title="Cybersecurity risks rise for wealthy families",
                snippet="Advisers warn that cybersecurity, data governance and family wealth privacy are becoming operating risks.",
                query='"family office" "cybersecurity" "July 2, 2026"',
                query_set="freeform_open_sprint",
                published_at="2026-07-02T00:00:00Z",
                rank=6,
            )
        ],
    )

    count = build_research_candidates(str(input_path), "2026-07-02", str(out))

    records = list(read_jsonl(out))
    assert count == 1
    assert records[0]["category"] == "industry_infrastructure"
    assert records[0]["score"] >= 3
    assert records[0]["eligible_for_daily_main"] is True


def test_build_research_candidates_keeps_macro_market_structure_signal(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://example.com/korea-currency",
                title="South Korea expands currency trading access",
                snippet="The change affects offshore transactions, MSCI developed market access and cross-border wealth execution.",
                query='"currency trading" "wealth management" "July 2, 2026"',
                query_set="private_wealth_macro_en",
                published_at="2026-07-02T00:00:00Z",
                rank=8,
            )
        ],
    )

    count = build_research_candidates(str(input_path), "2026-07-02", str(out))

    records = list(read_jsonl(out))
    assert count == 1
    assert records[0]["category"] == "regional_migration"
    assert records[0]["score"] >= 3


def test_research_candidates_cli(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(input_path, [_search_result()])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.research_candidates",
            "--input",
            str(input_path),
            "--date",
            "2026-07-02",
            "--out",
            str(out),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "candidates=1" in completed.stdout
    assert out.exists()


def test_research_candidates_classifies_expanded_family_office_themes(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://www.familywealthreport.com/article.php/inheritance-dispute",
                title="Billionaire family inheritance dispute reaches court",
                snippet="A billionaire family trust dispute over succession and estate assets reaches court.",
                query="billionaire family inheritance dispute",
            ),
            _search_result(
                url="https://www.familywealthreport.com/article.php/scandal",
                title="Family office founder faces reputation scandal allegation",
                snippet="The family office founder faces a money laundering scandal allegation, according to filings.",
                query="family office scandal",
            ),
            _search_result(
                url="https://www.wealthbriefing.com/html/article.php/trust",
                title="Family trust restructuring creates new succession vehicle",
                snippet="A family trust and foundation structure is reorganized for estate planning.",
                query="family trust restructuring",
            ),
            _search_result(
                url="https://www.reuters.com/business/family-stake-sale",
                title="Founder family sells stake in family-controlled company",
                snippet="The founder family reduces its holding in a family-controlled company through a share sale.",
                query="family-controlled company share sale",
            ),
        ],
    )

    build_research_candidates(str(input_path), "2026-07-02", str(out), min_score=1)

    categories = {record["category"] for record in read_jsonl(out)}
    assert "family_dispute_inheritance" in categories
    assert "scandal_reputation" in categories
    assert "trust_estate_structure" in categories
    assert "ownership_control_change" in categories


def test_research_candidates_classifies_tax_residency_and_philanthropy(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(
        input_path,
        [
            _search_result(
                url="https://www.familywealthreport.com/article.php/tax-residency",
                title="Billionaire family office reviews tax residency and citizenship planning",
                snippet="The family office reviews tax residency, citizenship by investment and cross-border wealth planning for UHNW family members.",
                query="family office tax residency citizenship",
            ),
            _search_result(
                url="https://www.campdenwealth.com/article/family-foundation-philanthropy",
                title="Family foundation expands philanthropy governance programme",
                snippet="A billionaire family foundation expands its philanthropy governance programme and grant-making structure.",
                query="family foundation philanthropy governance",
            ),
        ],
    )

    build_research_candidates(str(input_path), "2026-07-02", str(out), min_score=1)

    categories = {record["category"] for record in read_jsonl(out)}
    assert "tax_residency_citizenship" in categories
    assert "philanthropy_foundation" in categories


def test_foi_research_candidates_cli_json(tmp_path):
    input_path = tmp_path / "search.jsonl"
    out = tmp_path / "candidates.jsonl"
    write_jsonl(input_path, [_search_result()])

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "research-candidates",
            "--input",
            str(input_path),
            "--date",
            "2026-07-02",
            "--out",
            str(out),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert '"status": "success"' in completed.stdout
    assert '"candidates": 1' in completed.stdout


def test_research_candidates_to_brief_fixture_smoke(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    brief = tmp_path / "brief.md"

    first = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "research-candidates",
            "--input",
            "tests/fixtures/research_search_results.sample.jsonl",
            "--date",
            "2026-07-02",
            "--out",
            str(candidates),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    second = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "research-brief",
            "--input",
            str(candidates),
            "--date",
            "2026-07-02",
            "--out",
            str(brief),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert first.returncode == 0
    assert second.returncode == 0
    text = brief.read_text(encoding="utf-8")
    assert "## 执行摘要" in text
    assert "未形成可对外发布的正式主文" in text
    assert "UBS 私人银行家加入新加坡多家办 HP Wealth Management" not in text
    assert "渣打新加坡 1MDB 相关索赔继续审理" not in text
    assert "英文摘要未进入正式正文" not in text
