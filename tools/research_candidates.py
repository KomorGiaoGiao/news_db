from __future__ import annotations

import argparse
from datetime import datetime

import yaml

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.text import contains_any, domain_from_url, normalize_space
from tools.score_source import weight_for_url
from tools.validate_research_dates import validate_candidate_date


CATEGORY_RULES = [
    (
        "tax_residency_citizenship",
        [
            "tax residency",
            "tax residence",
            "citizenship by investment",
            "golden visa",
            "residence planning",
            "residency planning",
            "cross-border tax",
            "cross-border wealth planning",
            "passport",
            "税务居民",
            "税务居留",
            "身份规划",
            "投资移民",
            "黄金签证",
            "跨境税务",
            "护照",
        ],
    ),
    (
        "philanthropy_foundation",
        [
            "philanthropy",
            "grant-making",
            "grantmaking",
            "charitable foundation",
            "family foundation",
            "impact investing",
            "giving pledge",
            "慈善",
            "公益",
            "家族基金会",
            "慈善基金会",
            "影响力投资",
            "捐赠",
        ],
    ),
    (
        "family_dispute_inheritance",
        [
            "inheritance dispute",
            "estate dispute",
            "trust dispute",
            "family dispute",
            "succession dispute",
            "will dispute",
            "probate",
            "家族纠纷",
            "继承纠纷",
            "遗产纠纷",
            "信托纠纷",
            "争产",
        ],
    ),
    (
        "scandal_reputation",
        [
            "scandal",
            "reputation risk",
            "reputational",
            "money laundering",
            "bribery",
            "corruption",
            "tax evasion",
            "allegation",
            "丑闻",
            "声誉风险",
            "洗钱",
            "贿赂",
            "腐败",
            "逃税",
            "指控",
        ],
    ),
    (
        "trust_estate_structure",
        [
            "family trust",
            "trust restructuring",
            "estate planning",
            "succession vehicle",
            "foundation",
            "family foundation",
            "holding company restructuring",
            "wealth structure",
            "家族信托",
            "信托架构",
            "遗产规划",
            "基金会",
            "控股架构",
            "财富结构",
        ],
    ),
    (
        "ownership_control_change",
        [
            "sells stake",
            "sell stake",
            "share sale",
            "reduces holding",
            "reduces stake",
            "control change",
            "ownership change",
            "family-controlled company",
            "founder family sells",
            "privatization",
            "delisting",
            "出售股权",
            "减持",
            "控制权变化",
            "控股权",
            "私有化",
            "退市",
        ],
    ),
    (
        "personnel_change",
        [
            "appointment",
            "appoints",
            "appointed",
            "hires",
            "hired",
            "joins",
            "joined",
            "private banker",
            "relationship manager",
            "cio",
            "ceo",
            "chairman",
            "senior hire",
            "任命",
            "加入",
            "人事",
        ],
    ),
    (
        "litigation_regulatory",
        [
            "lawsuit",
            "claim",
            "court",
            "regulatory",
            "investigation",
            "fraud",
            "sanction",
            "strike out",
            "1mdb",
            "诉讼",
            "监管",
            "调查",
            "欺诈",
        ],
    ),
    (
        "family_business_succession",
        [
            "succession",
            "founder steps down",
            "steps down",
            "next generation",
            "inheritance",
            "family business",
            "传承",
            "继承",
            "接班",
            "创始人",
        ],
    ),
    (
        "family_office_structure",
        [
            "launch",
            "closure",
            "relocation",
            "opens office",
            "split",
            "carve out",
            "acquires",
            "acquisition",
            "merger",
            "multi-family office",
            "platform",
            "迁址",
            "分拆",
            "收购",
            "合并",
        ],
    ),
    (
        "investment_allocation",
        [
            "asset allocation",
            "private equity",
            "venture capital",
            "private credit",
            "private markets",
            "ipo",
            "long-term investors",
            "real estate",
            "alternative investments",
            "portfolio",
            "配置",
            "私募",
            "另类资产",
        ],
    ),
    (
        "regional_migration",
        [
            "hong kong",
            "singapore",
            "london",
            "forum",
            "conference",
            "europe",
            "asia",
            "regional",
            "currency trading",
            "offshore transactions",
            "capital market access",
            "msci developed market",
            "market structure",
            "香港",
            "新加坡",
            "伦敦",
        ],
    ),
    (
        "industry_infrastructure",
        [
            "digital wealth",
            "ai",
            "artificial intelligence",
            "cybersecurity",
            "cybercriminals",
            "technology management",
            "data",
            "data governance",
            "technology platform",
            "wealth platform",
            "avatar banking",
            "数字财富",
            "人工智能",
            "平台",
        ],
    ),
]

DIRECT_RELEVANCE_TERMS = [
    "family office",
    "family offices",
    "multi-family office",
    "single family office",
    "private wealth",
    "uhnw",
    "billionaire family",
    "family business",
    "family-controlled",
    "family trust",
    "家族办公室",
    "家办",
    "富豪家族",
    "家族企业",
    "家族信托",
]

WIDE_DISCOVERY_QUERY_SETS = {
    "hard_news_core",
    "research_observation_core",
    "freeform_open_sprint",
    "private_wealth_macro_en",
    "estate_tax_planning_en",
    "regional_market_structure_en",
    "institutional_research_en",
    "private_banking_people_moves_en",
    "family_office_events_en",
    "vertical_source_sweep_en",
    "allocation_verticals_en",
    "emerging_market_family_office_vc_en",
}

HARD_NEWS_QUERY_SETS = {"hard_news_core"}
RESEARCH_OBSERVATION_QUERY_SETS = {
    "research_observation_core",
    "institutional_research_en",
    "estate_tax_planning_en",
}

HARD_NEWS_CATEGORIES = {
    "personnel_change",
    "family_office_structure",
    "ownership_control_change",
    "family_business_succession",
    "litigation_regulatory",
    "scandal_reputation",
    "family_dispute_inheritance",
    "investment_allocation",
    "regional_migration",
}

RESEARCH_OBSERVATION_CATEGORIES = {
    "trust_estate_structure",
    "tax_residency_citizenship",
    "industry_infrastructure",
}

ECOSYSTEM_RELEVANCE_TERMS = [
    "private wealth",
    "wealth management",
    "private banking",
    "uhnw",
    "high net worth",
    "family wealth",
    "wealth planning",
    "estate planning",
    "trust planning",
    "succession planning",
    "cross-border wealth",
    "offshore transactions",
    "currency trading",
    "offshore cny",
    "msci developed market",
    "capital market access",
    "tax",
    "philanthropy",
    "foundation",
    "private credit",
    "private markets",
    "private equity",
    "venture capital",
    "ipo",
    "ai",
    "artificial intelligence",
    "cybersecurity",
    "technology management",
    "data governance",
    "family business governance",
    "sfo",
    "mfo",
    "single family office exemption",
    "multi-family office",
    "family office governance",
    "prenup",
    "divorce risk",
    "succession tool",
    "data rights",
    "family privacy",
    "internal controls",
    "service provider",
    "家办治理",
    "婚前协议",
    "离婚风险",
    "传承工具",
    "监管框架",
    "设立路径",
    "信托",
    "基金会",
    "网络安全",
    "数据权限",
    "家族隐私",
    "跨境税务",
    "身份规划",
    "架构选择",
    "内控",
    "服务商",
]

EVENT_TERMS = sorted({term for _, terms in CATEGORY_RULES for term in terms})
RISK_CATEGORIES = {"litigation_regulatory", "scandal_reputation", "family_dispute_inheritance"}
VERTICAL_SOURCE_TYPES = {
    "family_office_vertical_media",
    "family_business_vertical_media",
    "private_wealth_vertical_media",
    "wealth_management_vertical_media",
    "billionaire_wealth_vertical_media",
    "alternatives_vertical_media",
}

CATEGORY_TITLE_PREFIXES = {
    "personnel_change": "人员变动",
    "litigation_regulatory": "诉讼监管",
    "scandal_reputation": "声誉丑闻",
    "family_dispute_inheritance": "家族纠纷",
    "trust_estate_structure": "信托结构",
    "tax_residency_citizenship": "税务身份",
    "philanthropy_foundation": "慈善基金会",
    "ownership_control_change": "控制权变化",
    "family_business_succession": "家族传承",
    "family_office_structure": "架构变化",
    "investment_allocation": "资产配置",
    "regional_migration": "区域迁移",
    "industry_infrastructure": "财富科技",
    "background_signal": "背景线索",
}

KNOWN_TITLE_TRANSLATIONS = [
    (
        ["ubs", "hp wealth"],
        "UBS 私人银行家加入新加坡多家办 HP Wealth Management",
    ),
    (
        ["standard chartered", "1mdb"],
        "渣打新加坡 1MDB 相关索赔继续审理",
    ),
]


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y%m%dT%H%M%SZ", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def infer_date_status(date_value: str | None, target_date: str) -> str:
    parsed = _parse_date(date_value)
    try:
        target = datetime.strptime(target_date, "%Y-%m-%d")
    except ValueError:
        return "unclear"
    if not parsed:
        return "unclear"
    delta_days = (parsed.date() - target.date()).days
    if delta_days == 0:
        return "target_date"
    if abs(delta_days) <= 3:
        return "nearby_context"
    return "unclear"


def _date_iso(value: str | None) -> str | None:
    parsed = _parse_date(value)
    if not parsed:
        return None
    return parsed.date().isoformat()


def _event_date(record: dict) -> str | None:
    return record.get("event_date") or record.get("occurred_at") or record.get("happened_at")


def infer_date_metadata(record: dict, target_date: str) -> dict:
    return validate_candidate_date(
        {
            "event_date": _event_date(record),
            "published_at": _published_at(record),
            "url": record.get("url"),
        },
        target_date,
    )


def infer_category(text: str) -> str:
    for category, terms in CATEGORY_RULES:
        if contains_any(text, terms):
            return category
    return "background_signal"


def score_candidate(record: dict, category: str, evidence_level: str, date_status: str) -> int:
    content = _content_text(record)
    query = normalize_space(str(record.get("query") or ""))
    score = 0
    if contains_any(content, DIRECT_RELEVANCE_TERMS):
        score += 3
    elif contains_any(query, DIRECT_RELEVANCE_TERMS) and contains_any(content, ["office", "wealth", "family", "家族", "财富"]):
        score += 1
    elif _is_wide_discovery_record(record) and contains_any(f"{content} {query}", ECOSYSTEM_RELEVANCE_TERMS):
        score += 1
    if category != "background_signal":
        score += 2
    if contains_any(content, EVENT_TERMS):
        score += 2
    if evidence_level in {"A", "B"}:
        score += 2
    elif evidence_level == "C":
        score += 1
    if date_status == "target_date":
        score += 1
    rank = int(record.get("rank") or 999)
    if rank <= 3:
        score += 1
    return min(score, 10)


def passes_relevance_gate(record: dict, weight: dict) -> bool:
    content = _content_text(record)
    if contains_any(content, DIRECT_RELEVANCE_TERMS):
        return True
    if weight.get("source_type") in VERTICAL_SOURCE_TYPES:
        return True
    if _is_wide_discovery_record(record) and contains_any(f"{content} {record.get('query') or ''}", ECOSYSTEM_RELEVANCE_TERMS):
        return True
    return False


def _is_wide_discovery_record(record: dict) -> bool:
    query_set = str(record.get("query_set") or record.get("batch") or "")
    return query_set in WIDE_DISCOVERY_QUERY_SETS


def _haystack(record: dict) -> str:
    return normalize_space(" ".join(str(record.get(key) or "") for key in ("query", "title", "snippet", "url")))


def _content_text(record: dict) -> str:
    return normalize_space(" ".join(str(record.get(key) or "") for key in ("title", "snippet", "url")))


def _published_at(record: dict) -> str | None:
    return record.get("published_at") or record.get("snippet") or record.get("created_at")


def title_zh_for(title: str, category: str, context: str = "") -> str:
    normalized = normalize_space(title)
    lowered = normalize_space(f"{normalized} {context}").lower()
    for terms, translated in KNOWN_TITLE_TRANSLATIONS:
        if all(term in lowered for term in terms):
            return translated
    prefix = CATEGORY_TITLE_PREFIXES.get(category, "家办线索")
    if not normalized:
        return f"{prefix}：未命名线索"
    return f"{prefix}：{normalized}"


def candidate_from_search_result(record: dict, target_date: str, weights: dict) -> dict:
    text = _content_text(record)
    category = infer_category(text)
    url = record.get("url") or ""
    weight = weight_for_url(url, weights)
    if not passes_relevance_gate(record, weight):
        return None
    evidence_level = weight.get("base_evidence_level", "D")
    date_meta = infer_date_metadata(record, target_date)
    date_status = date_meta["date_status"]
    score = score_candidate(record, category, evidence_level, date_status)
    source_name = record.get("source_name") or domain_from_url(url) or record.get("source") or "来源"
    title = normalize_space(record.get("title") or "未命名线索")
    snippet = normalize_space(record.get("snippet") or "")
    content_tier = infer_content_tier(record, category)
    return {
        "title_zh": title_zh_for(title, category, snippet),
        "category": category,
        "content_tier": content_tier,
        "main_type": content_tier,
        "score": score,
        "date_status": date_status,
        "date_basis": date_meta["date_basis"],
        "event_date": date_meta["event_date"],
        "published_date": date_meta["published_date"],
        "url_date": date_meta["url_date"],
        "date_confidence": date_meta["date_confidence"],
        "date_evidence": date_meta["date_evidence"],
        "eligible_for_daily_main": date_meta["eligible_for_daily_main"],
        "date_mismatch_reason": date_meta["date_mismatch_reason"],
        "evidence_level": evidence_level,
        "source_name": source_name,
        "source_url": url,
        "what_happened": snippet or title,
        "why_it_matters": why_it_matters(category),
        "risk_language_needed": category in RISK_CATEGORIES,
    }


def infer_content_tier(record: dict, category: str) -> str:
    query_set = str(record.get("query_set") or record.get("batch") or "")
    text = normalize_space(f"{_content_text(record)} {record.get('query') or ''}").lower()
    if query_set in HARD_NEWS_QUERY_SETS or category in HARD_NEWS_CATEGORIES:
        return "hard_news"
    if query_set in RESEARCH_OBSERVATION_QUERY_SETS or category in RESEARCH_OBSERVATION_CATEGORIES:
        return "research_observation"
    if contains_any(
        text,
        [
            "governance",
            "framework",
            "setup path",
            "exemption",
            "estate planning",
            "trust planning",
            "cybersecurity",
            "data governance",
            "cross-border tax",
            "operations",
            "internal controls",
            "家办治理",
            "监管框架",
            "设立路径",
            "网络安全",
            "跨境税务",
            "内控",
        ],
    ):
        return "research_observation"
    return "background"


def why_it_matters(category: str) -> str:
    reasons = {
        "personnel_change": "这类人员流动能反映家办、多家办和私人银行之间的人才迁移，以及超高净值客户服务平台的竞争变化。",
        "litigation_regulatory": "这类事项会影响私人财富机构、家办和离岸结构的合规风险判断，需要继续跟踪官方或法院文件。",
        "scandal_reputation": "这类声誉风险可能影响家族资本、家办治理和合作机构的风险判断，必须使用审慎措辞。",
        "family_dispute_inheritance": "家族纠纷和继承争议往往暴露信托、控股权和代际治理安排的薄弱环节。",
        "trust_estate_structure": "信托、基金会和财富结构调整通常反映家族传承、税务规划和资产保护安排的变化。",
        "tax_residency_citizenship": "税务居民、身份和跨境规划变化会影响家族成员迁移、税负安排和资产持有结构。",
        "philanthropy_foundation": "家族基金会和慈善安排能反映家族治理、声誉管理、代际价值观和影响力资本配置。",
        "ownership_control_change": "控股权或持股变化会影响家族企业控制力、接班安排和资产配置方向。",
        "family_business_succession": "这是家族企业治理和代际传承信号，重点不只是职位交接，也包括控制权、文化和治理机制能否延续。",
        "family_office_structure": "这类结构变化反映家办平台化、跨境扩张、分拆或整合趋势，可能影响区域服务网络。",
        "investment_allocation": "这类配置变化能反映家办风险偏好、资产类别选择和市场观点。",
        "regional_migration": "这类线索反映家办活动中心、监管环境和区域财富生态变化。",
        "industry_infrastructure": "这类基础设施变化说明私人财富服务正在向平台化、数字化或专业化方向演进。",
    }
    return reasons.get(category, "该线索与家办生态存在一定关联，建议结合更多来源判断其新闻价值。")


def build_research_candidates(input_path: str, date_value: str, out: str, min_score: int = 3) -> int:
    with open("configs/source_weights.yaml", "r", encoding="utf-8") as handle:
        weights = yaml.safe_load(handle)
    candidates = []
    seen_urls = set()
    for record in read_jsonl(input_path):
        url = record.get("url")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        candidate = candidate_from_search_result(record, date_value, weights)
        if not candidate:
            continue
        if candidate["score"] >= min_score:
            candidates.append(candidate)
    candidates.sort(key=lambda item: (item["score"], item["evidence_level"]), reverse=True)
    return write_jsonl(out, candidates)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build research brief candidate JSONL from search results.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-score", type=int, default=3)
    args = parser.parse_args()
    count = build_research_candidates(args.input, args.date, args.out, args.min_score)
    print(f"candidates={count} out={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
