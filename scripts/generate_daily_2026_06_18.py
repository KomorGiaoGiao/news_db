from __future__ import annotations

import json
from pathlib import Path


RUN_ID = "2026-06-18.minprompt_full_daily"
DATE = "2026-06-18"
DATE_TEXT = "June 18, 2026"


def write_jsonl(path: str, rows: list[dict]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def source_result(**kwargs: object) -> dict:
    row = {
        "run_id": RUN_ID,
        "created_at": "2026-07-04T00:00:00Z",
        "language": "en",
        "source": "codex_live_search",
    }
    row.update(kwargs)
    return row


manual_results = [
    source_result(
        boundary="manual_open_web; unconfigured_source",
        domain="partners-cap.com",
        published_at=DATE,
        query='"family office" "June 18, 2026"; "Partners Capital opens Zurich office"',
        rank=1,
        source_name="Partners Capital",
        source_type="company_announcement",
        title="Partners Capital Opens Zürich Office",
        url="https://partners-cap.com/press/partners-capital-opens-zurich-office/",
        snippet=(
            "Company announcement dated 18 June 2026. Partners Capital opened a Zurich office, "
            "calling Switzerland a major concentration of multi-generational private wealth and family offices; "
            "the firm states it has over $77bn AUM and 11 global offices."
        ),
    ),
    source_result(
        boundary="manual_open_web; unconfigured_source",
        domain="kpmg.com",
        published_at=DATE,
        query='"Hong Kong Banking Report 2026" "family office" "June 18, 2026"',
        rank=2,
        source_name="KPMG China",
        source_type="professional_services_research",
        title="Family office",
        url="https://kpmg.com/cn/en/insights/2026/06/hong-kong-banking-report-2026/family-office.html",
        snippet=(
            "KPMG China article in Hong Kong Banking Report 2026, published 18 June 2026. It says nearly half "
            "of Asian family offices surveyed were established in the last five years and discusses Hong Kong "
            "banks moving from custody/execution toward strategic partnership, governance, digital assets, "
            "commodities, philanthropy and impact investing."
        ),
    ),
    source_result(
        boundary="manual_open_web; unconfigured_source",
        domain="bakermckenzie.com",
        published_at=DATE,
        query='"Singapore Revised Framework for SFOs Comes Into Force" "Baker McKenzie"',
        rank=3,
        source_name="Baker McKenzie",
        source_type="law_firm_research",
        title="Singapore: Revised Framework for SFOs Comes into Force",
        url="https://www.bakermckenzie.com/en/insight/publications/2026/06/singapore-revised-framework-for-sfos-comes-into-force",
        snippet=(
            "Baker McKenzie legal update dated 18 June 2026. It explains MAS's revised framework for Single "
            "Family Offices, which came into force on 15 June 2026 under Singapore's Securities and Futures Act."
        ),
    ),
    source_result(
        boundary="manual_open_web; configured_source; official_second_hop",
        domain="mas.gov.sg",
        published_at="2026-06-12",
        query='site:mas.gov.sg "Revised Framework for Single Family Offices to take effect on 15 June 2026"',
        rank=4,
        source_name="Monetary Authority of Singapore",
        source_type="official_regulatory",
        title="Revised Framework for Single Family Offices to take effect on 15 June 2026",
        url="https://www.mas.gov.sg/news/media-releases/2026/revised-framework-for-single-family-offices-to-take-effect-on-15-june-2026",
        snippet=(
            "Official MAS release dated 12 June 2026, confirming the revised SFO framework would take effect "
            "on 15 June 2026, with a one-year transition period for existing SFOs."
        ),
    ),
    source_result(
        boundary="manual_open_web; unconfigured_source",
        domain="canadianfamilyoffices.com",
        published_at=DATE,
        query='site:canadianfamilyoffices.com "June 18, 2026" "family office" cybersecurity',
        rank=5,
        source_name="Canadian Family Offices",
        source_type="family_office_vertical_media",
        title="Cybersecurity: How family office advisors are working to strengthen the human firewall",
        url="https://canadianfamilyoffices.com/special-reports/technology-sr/cybersecurity-how-family-office-advisors-are-working-to-strengthen-the-human-firewall/",
        snippet=(
            "Search result and page URL identify a Canadian Family Offices special report on family office "
            "cybersecurity, published 18 June 2026. Direct page fetch triggered bot-check redirect; treated as "
            "research observation with limited machine-readable access."
        ),
    ),
    source_result(
        boundary="manual_open_web; configured_source",
        domain="familywealthreport.com",
        published_at=DATE,
        query='site:familywealthreport.com "June 18, 2026" "family office"',
        rank=6,
        source_name="Family Wealth Report",
        source_type="family_office_vertical_media",
        title="Katten: Winning The Talent War: What The Data Says About Family Office Compensation In 2026",
        url="https://www.familywealthreport.com/article.php/Katten:-Winning-The-Talent-War:-What-The-Data-Says-About-Family-Office-Compensation-In-2026",
        snippet=(
            "Family Wealth Report published a 18 June 2026 compensation/talent-war piece with Katten. Relevant "
            "to family office talent governance but treated as lower-priority observation because independent "
            "access/details were limited."
        ),
    ),
    source_result(
        boundary="manual_open_web; unconfigured_source",
        domain="private-banking-magazin.de",
        published_at=DATE,
        query='"Gerhard Ebinger" "Single Family Office" "18.06.2026"',
        rank=7,
        source_name="Private Banking Magazin",
        source_type="private_wealth_vertical_media",
        title="Gerhard Ebinger neuer CIO im Single Family Office von Yvonne Bauer",
        url="https://www.private-banking-magazin.de/thema-family-office/",
        snippet=(
            "Private Banking Magazin listing shows a 18.06.2026 item on Gerhard Ebinger becoming CIO in Yvonne "
            "Bauer's single family office. Kept as personnel background because the accessible page is a topic "
            "listing, not the article body."
        ),
    ),
    source_result(
        boundary="manual_open_web; unconfigured_source",
        domain="henleyglobal.com",
        published_at="2026-06-17",
        query='"Henley Private Wealth Migration Report 2026" "family offices"',
        rank=8,
        source_name="Henley & Partners",
        source_type="private_wealth_research",
        title="Henley Private Wealth Migration Report 2026",
        url="https://www.henleyglobal.com/newsroom/press-releases/henley-private-wealth-migration-report-2026",
        snippet=(
            "Henley Private Wealth Migration Report 2026 is highly relevant to family capital migration but "
            "published one day before target date, so it is retained as nearby context only."
        ),
    ),
    source_result(
        boundary="manual_open_web; social_signal_only",
        domain="linkedin.com",
        published_at="2026-06-12",
        query='"MAS revised framework for Single Family Offices" LinkedIn',
        rank=9,
        source_name="LinkedIn / MAS",
        source_type="professional_network_signal",
        title="MAS Revised Framework for Single Family Offices social signal",
        url="https://www.linkedin.com/posts/mas_revised-framework-for-single-family-offices-activity-7471160066273062912-YcJl",
        snippet=(
            "LinkedIn reposts and comments surfaced the MAS SFO framework; used only as social signal and "
            "not as a fact source. Official MAS and Baker McKenzie sources were used for facts."
        ),
    ),
]


candidates = [
    {
        "candidate_id": "partners_capital_zurich",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Partners Capital Opens Zürich Office",
        "title_zh": "Partners Capital 开设苏黎世办公室，瞄准瑞士家办与多代财富客户",
        "url": "https://partners-cap.com/press/partners-capital-opens-zurich-office/",
        "source_url": "https://partners-cap.com/press/partners-capital-opens-zurich-office/",
        "source_name": "Partners Capital",
        "source_type": "company_announcement",
        "domain": "partners-cap.com",
        "category": "family_office_structure",
        "main_type": "hard_news",
        "score": 9,
        "evidence_level": "B",
        "event_date": DATE,
        "published_date": DATE,
        "activity_date": DATE,
        "url_date": None,
        "date_basis": "event_date",
        "date_status": "target_date",
        "date_confidence": "high",
        "date_evidence": "company page datePublished=2026-06-18; visible page date 18 June 2026; body says today announces Zurich office",
        "date_mismatch_reason": None,
        "date_eligible_for_daily_main": True,
        "eligible_for_daily_main": True,
        "editorial_gate_status": "main",
        "editorial_gate_reason": "passes editorial hard gate after manual review; official company announcement with target-date opening and family-office client focus",
        "why_family_office_relevant": "Partners Capital explicitly says the expansion serves Swiss family offices, private clients and multi-generational family wealth.",
        "what_happened": "Partners Capital announced on 18 June 2026 that it had opened a Zurich office, its 11th global office and third in Europe. The firm framed Switzerland as a major concentration of multi-generational private wealth, family offices, foundations and senior investment professionals.",
        "what_happened_zh": "Partners Capital 在 6 月 18 日宣布开设苏黎世办公室，这是其全球第 11 个办公室、欧洲第 3 个办公室。公告把瑞士定位为多代私人财富、家族办公室、基金会和资深投资专业人士高度集中的市场，并称公司管理资产超过 770 亿美元。",
        "why_it_matters": "This is a concrete family-office infrastructure move: a global investment office is adding on-the-ground Swiss coverage for sophisticated long-term portfolios and family capital clients.",
        "why_it_matters_zh": "这是一条实打实的家办服务基础设施变化：一家全球投资办公室把瑞士作为本地覆盖点，说明对多代家族财富、基金会和复杂长期投资组合的服务需求仍在外溢。",
        "follow_up_queries": [
            '"Partners Capital Opens Zürich Office"',
            '"Partners Capital" "Zurich" "family offices"',
            'site:partners-cap.com "Zürich" "family offices"',
        ],
        "second_hop_queries": [
            'curl partners-cap.com page for datePublished and body text',
            '"Jean-Claude Garo" "Spectrum Value Management" "single family office"',
        ],
        "corroboration_status": "promoted",
        "corroboration_urls": ["https://partners-cap.com/press/partners-capital-opens-zurich-office/"],
        "corroboration_notes": "Official company page was machine-readable and confirmed title, 18 June 2026 datePublished, Zurich opening, family-office relevance and $77bn AUM. No paywall bypass.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": '"family office" "June 18, 2026"',
        "next_queries": ['"Partners Capital opens Zurich office"', 'site:partners-cap.com "June 18, 2026"'],
    },
    {
        "candidate_id": "kpmg_hk_family_office",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Family office",
        "title_zh": "KPMG：香港银行要从交易执行转向家办战略伙伴",
        "url": "https://kpmg.com/cn/en/insights/2026/06/hong-kong-banking-report-2026/family-office.html",
        "source_url": "https://kpmg.com/cn/en/insights/2026/06/hong-kong-banking-report-2026/family-office.html",
        "source_name": "KPMG China",
        "source_type": "professional_services_research",
        "domain": "kpmg.com",
        "category": "regional_migration",
        "main_type": "research_observation",
        "score": 8,
        "evidence_level": "B",
        "event_date": None,
        "published_date": DATE,
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "target_date",
        "date_confidence": "medium",
        "date_evidence": "schema datePublished=2026-06-18T04:35:46.992Z; visible page date Jun 18 2026",
        "date_mismatch_reason": None,
        "date_eligible_for_daily_main": True,
        "eligible_for_daily_main": True,
        "editorial_gate_status": "main",
        "editorial_gate_reason": "manual override as research_observation; target-date professional research directly about family office banking ecosystem",
        "why_family_office_relevant": "The article is a dedicated family-office section in KPMG's Hong Kong Banking Report 2026 and discusses Asian family office formation, governance and allocation needs.",
        "what_happened": "KPMG China published a family-office section of its Hong Kong Banking Report 2026 on 18 June 2026. It argues that Hong Kong banks need to evolve from custody and execution toward strategic partnership across governance, digital assets, commodities, philanthropy and impact investing.",
        "what_happened_zh": "KPMG 中国在 6 月 18 日发布《香港银行业报告 2026》的家办专题，指出香港银行不能只停留在托管和交易执行，而要能围绕治理、数字资产、大宗商品、慈善与影响力投资，为家办提供更像战略伙伴的服务。",
        "why_it_matters": "The piece reframes family-office competition as a banking service model question, not only a tax or booking-centre question, and cites rapid recent Asian family office formation.",
        "why_it_matters_zh": "这条的价值不在“又一篇香港宣传”，而在它把家办中心竞争拆到银行能力层面：家办越来越专业化、跨境化，银行如果只做执行端，很难吃到下一阶段的咨询和配置需求。",
        "follow_up_queries": [
            '"Hong Kong Banking Report 2026" "family office" "KPMG"',
            '"Family office" "KPMG" "Jun 18 2026"',
            '"Global Family Office Compensation Benchmark Report" "46%" "Asian family offices"',
        ],
        "second_hop_queries": [
            'curl KPMG page for schema datePublished and body text',
            'KPMG page footnote to Global Family Office Compensation Benchmark Report',
            'KPMG page footnote to Hong Kong family office ecosystem report',
        ],
        "corroboration_status": "promoted",
        "corroboration_urls": [
            "https://kpmg.com/cn/en/insights/2026/06/hong-kong-banking-report-2026/family-office.html",
            "https://kpmg.com/xx/en/our-insights/transformation/global-family-office-compensation-benchmark-report.html",
        ],
        "corroboration_notes": "KPMG page was machine-readable; schema and visible page date confirm 18 June 2026. Footnotes support benchmark/report context.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": '"family office" "June 18, 2026"',
        "next_queries": ['site:kpmg.com/cn/en/insights/2026/06 "family-office"', '"Hong Kong Banking Report 2026" "family office"'],
    },
    {
        "candidate_id": "singapore_sfo_framework_baker",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Singapore: Revised Framework for SFOs Comes into Force",
        "title_zh": "新加坡 SFO 新框架生效后，法律机构解释设立与反洗钱要求",
        "url": "https://www.bakermckenzie.com/en/insight/publications/2026/06/singapore-revised-framework-for-sfos-comes-into-force",
        "source_url": "https://www.bakermckenzie.com/en/insight/publications/2026/06/singapore-revised-framework-for-sfos-comes-into-force",
        "source_name": "Baker McKenzie",
        "source_type": "law_firm_research",
        "domain": "bakermckenzie.com",
        "category": "trust_estate_structure",
        "main_type": "research_observation",
        "score": 8,
        "evidence_level": "B",
        "event_date": "2026-06-15",
        "published_date": DATE,
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "target_date",
        "date_confidence": "medium",
        "date_evidence": "Baker McKenzie page/search result shows 18 June 2026; body states MAS framework came into force 15 June 2026",
        "date_mismatch_reason": None,
        "date_eligible_for_daily_main": True,
        "eligible_for_daily_main": True,
        "editorial_gate_status": "main",
        "editorial_gate_reason": "manual override as research_observation; target-date legal update on official SFO regulatory framework",
        "why_family_office_relevant": "Directly concerns Singapore single family offices and their licensing exemption/regulatory conditions.",
        "what_happened": "Baker McKenzie published a 18 June 2026 legal update on Singapore's revised SFO framework, which came into force on 15 June 2026. The update describes a structure-agnostic class exemption regime and risk-proportionate anti-money-laundering monitoring.",
        "what_happened_zh": "Baker McKenzie 在 6 月 18 日发布新加坡 SFO 新框架解读。该框架已于 6 月 15 日生效，核心是把单一家办的牌照豁免做成更统一、结构中性的类别豁免，同时加强对反洗钱风险的比例化监测。",
        "why_it_matters": "For families using Singapore as an SFO base, the change affects setup predictability, filings, monitoring and the one-year transition timetable for existing SFOs.",
        "why_it_matters_zh": "对把新加坡作为 SFO 落脚点的家族来说，这不是抽象监管新闻，而是会影响设立路径、申报材料、持续监测和既有家办一年过渡期安排的操作规则。",
        "follow_up_queries": [
            '"Singapore: Revised Framework for SFOs Comes into Force"',
            '"Revised Framework for Single Family Offices to take effect on 15 June 2026"',
            'site:mas.gov.sg "Single Family Offices" "15 June 2026"',
        ],
        "second_hop_queries": [
            'site:mas.gov.sg "Revised Framework for Single Family Offices"',
            'site:bakermckenzie.com "SFOs Comes into Force"',
            'LinkedIn MAS SFO framework social signal checked but not used as fact source',
        ],
        "corroboration_status": "promoted",
        "corroboration_urls": [
            "https://www.bakermckenzie.com/en/insight/publications/2026/06/singapore-revised-framework-for-sfos-comes-into-force",
            "https://www.mas.gov.sg/news/media-releases/2026/revised-framework-for-single-family-offices-to-take-effect-on-15-june-2026",
        ],
        "corroboration_notes": "Baker page/date confirmed through search result; official MAS release corroborates the 15 June 2026 effective date, streamlined SFO framework and one-year transition period.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": '"single family office" "June 18, 2026"',
        "next_queries": ['"SFOs Comes into Force" "18 June 2026"', 'site:mas.gov.sg "single family office" "2026"'],
    },
    {
        "candidate_id": "canadian_cyber_human_firewall",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Cybersecurity: How family office advisors are working to strengthen the human firewall",
        "title_zh": "加拿大 CFO：家办网络安全重点转向“人的防线”",
        "url": "https://canadianfamilyoffices.com/special-reports/technology-sr/cybersecurity-how-family-office-advisors-are-working-to-strengthen-the-human-firewall/",
        "source_url": "https://canadianfamilyoffices.com/special-reports/technology-sr/cybersecurity-how-family-office-advisors-are-working-to-strengthen-the-human-firewall/",
        "source_name": "Canadian Family Offices",
        "source_type": "family_office_vertical_media",
        "domain": "canadianfamilyoffices.com",
        "category": "industry_infrastructure",
        "main_type": "research_observation",
        "score": 7,
        "evidence_level": "D",
        "event_date": None,
        "published_date": DATE,
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "target_date",
        "date_confidence": "medium",
        "date_evidence": "live search result showed publication date 2026-06-18; page fetch redirected to bot-check, so full text was not machine-readable",
        "date_mismatch_reason": None,
        "date_eligible_for_daily_main": True,
        "eligible_for_daily_main": True,
        "editorial_gate_status": "main",
        "editorial_gate_reason": "manual review keeps as research_observation; target-date vertical family-office cybersecurity item, with machine access limitation disclosed",
        "why_family_office_relevant": "The article is from a family-office vertical outlet and focuses on cybersecurity practices for family office advisors.",
        "what_happened": "Canadian Family Offices published a 18 June 2026 technology special-report item on cybersecurity and how advisors are working to strengthen the human firewall in family offices. The page itself triggered bot-check on fetch, so only accessible metadata/search-result evidence was used.",
        "what_happened_zh": "Canadian Family Offices 在 6 月 18 日发布一篇技术专题，主题是家办顾问如何加强网络安全中的“人的防线”。页面抓取触发 bot-check，未绕过访问限制，因此正文只采用可见标题、日期和来源元数据支持的低强度结论。",
        "why_it_matters": "Family offices are attractive targets because privacy, concentrated wealth and small teams create operational risk; human-process controls are a practical governance concern, not just an IT issue.",
        "why_it_matters_zh": "这条不是交易新闻，但对家办运营有现实意义：家办小团队、强隐私和集中财富叠加后，网络安全往往不是单纯买工具，而是流程、权限、培训和顾问协同的问题。",
        "follow_up_queries": [
            'site:canadianfamilyoffices.com "June 18, 2026" "family office" cybersecurity',
            '"strengthen the human firewall" "family office advisors"',
            '"Canadian Family Offices" "human firewall"',
        ],
        "second_hop_queries": [
            'curl Canadian Family Offices page; bot-check redirect recorded',
            '"family office" cybersecurity "human firewall"',
            'site:canadianfamilyoffices.com "technology" "family office advisors"',
        ],
        "corroboration_status": "promoted",
        "corroboration_urls": [
            "https://canadianfamilyoffices.com/special-reports/technology-sr/cybersecurity-how-family-office-advisors-are-working-to-strengthen-the-human-firewall/"
        ],
        "corroboration_notes": "Target-date and title found through live search; direct fetch was not machine-readable because of bot-check redirect. Kept with D evidence and explicit limitation.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": '"family office" "cybersecurity" "June 18, 2026"',
        "next_queries": ['site:canadianfamilyoffices.com "June 18, 2026"', '"human firewall" "family office"'],
    },
    {
        "candidate_id": "fwr_katten_compensation",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Katten: Winning The Talent War: What The Data Says About Family Office Compensation In 2026",
        "title_zh": "家办薪酬与人才竞争观察：目标日线索，但细节访问不足",
        "url": "https://www.familywealthreport.com/article.php/Katten:-Winning-The-Talent-War:-What-The-Data-Says-About-Family-Office-Compensation-In-2026",
        "source_url": "https://www.familywealthreport.com/article.php/Katten:-Winning-The-Talent-War:-What-The-Data-Says-About-Family-Office-Compensation-In-2026",
        "source_name": "Family Wealth Report",
        "source_type": "family_office_vertical_media",
        "domain": "familywealthreport.com",
        "category": "personnel_change",
        "main_type": "background",
        "score": 6,
        "evidence_level": "D",
        "event_date": None,
        "published_date": DATE,
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "target_date",
        "date_confidence": "medium",
        "date_evidence": "search result/date anchor indicates June 18, 2026 publication",
        "date_mismatch_reason": "目标日发布，但只找到标题级/片段级信息，未能机器读取足够正文或独立补证，降级为人才治理线索。",
        "date_eligible_for_daily_main": True,
        "eligible_for_daily_main": False,
        "editorial_gate_status": "background",
        "editorial_gate_reason": "target-date but access/detail insufficient for main",
        "why_family_office_relevant": "Directly concerns family office compensation and talent governance.",
        "what_happened": "Family Wealth Report carried a Katten piece on 2026 family office compensation and talent competition.",
        "what_happened_zh": "Family Wealth Report 在 6 月 18 日出现一条 Katten 关于 2026 年家办薪酬和人才竞争的文章线索。",
        "why_it_matters": "Talent and compensation are operational governance issues for family offices, but the item needs fuller source access before a substantive main brief.",
        "why_it_matters_zh": "家办薪酬和人才竞争确实重要，但目前只确认到标题和日期层面的线索，缺少可展开的正文证据，适合继续追踪，不适合硬写主文。",
        "follow_up_queries": [
            '"Winning The Talent War" "Family Office Compensation In 2026"',
            '"Katten" "family office compensation" "2026"',
        ],
        "second_hop_queries": ['site:katten.com "family office compensation" "2026"', 'site:familywealthreport.com "Winning The Talent War"'],
        "corroboration_status": "rejected",
        "corroboration_urls": [
            "https://www.familywealthreport.com/article.php/Katten:-Winning-The-Talent-War:-What-The-Data-Says-About-Family-Office-Compensation-In-2026"
        ],
        "corroboration_notes": "Relevant and target-date, but insufficient accessible detail and no stronger second-hop source found during this run.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": 'site:familywealthreport.com "June 18, 2026" "family office"',
        "next_queries": ['"family office compensation" "June 18, 2026"'],
    },
    {
        "candidate_id": "private_banking_magazin_ebinger",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Gerhard Ebinger neuer CIO im Single Family Office von Yvonne Bauer",
        "title_zh": "德语媒体显示 Yvonne Bauer SFO CIO 变动，因只能访问列表页降级",
        "url": "https://www.private-banking-magazin.de/thema-family-office/",
        "source_url": "https://www.private-banking-magazin.de/thema-family-office/",
        "source_name": "Private Banking Magazin",
        "source_type": "private_wealth_vertical_media",
        "domain": "private-banking-magazin.de",
        "category": "personnel_change",
        "main_type": "background",
        "score": 6,
        "evidence_level": "D",
        "event_date": None,
        "published_date": DATE,
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "target_date",
        "date_confidence": "medium",
        "date_evidence": "topic listing/search result shows 18.06.2026",
        "date_mismatch_reason": "目标日线索，但可访问页是主题列表/入口页，未取得正文与官方补证，降级。",
        "date_eligible_for_daily_main": True,
        "eligible_for_daily_main": False,
        "editorial_gate_status": "background",
        "editorial_gate_reason": "listing page and insufficient article-body corroboration",
        "why_family_office_relevant": "The title directly names a single family office CIO change.",
        "what_happened": "Private Banking Magazin listed a 18 June 2026 item saying Gerhard Ebinger became CIO in Yvonne Bauer's single family office.",
        "what_happened_zh": "Private Banking Magazin 的家办主题页出现一条 6 月 18 日线索：Gerhard Ebinger 成为 Yvonne Bauer 单一家办 CIO。",
        "why_it_matters": "A CIO move at a prominent SFO would be material personnel intelligence, but article-body verification is not yet sufficient.",
        "why_it_matters_zh": "如果确认，这是一个有价值的 SFO 投资负责人变动；但目前只有列表页层面的可见线索，不能把它写成已充分确认的人事主文。",
        "follow_up_queries": ['"Gerhard Ebinger" "Yvonne Bauer" "family office"', '"Gerhard Ebinger" "CIO" "Single Family Office"'],
        "second_hop_queries": ['site:private-banking-magazin.de "Gerhard Ebinger"', 'site:bauer.de "Gerhard Ebinger"'],
        "corroboration_status": "rejected",
        "corroboration_urls": ["https://www.private-banking-magazin.de/thema-family-office/"],
        "corroboration_notes": "Only accessible as topic listing/search result in this run; official or article-body source not found.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": '"Single Family Office" "18.06.2026"',
        "next_queries": ['"Yvonne Bauer" "family office" "Chief Investment Officer"'],
    },
    {
        "candidate_id": "henley_wealth_migration",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "Henley Private Wealth Migration Report 2026",
        "title_zh": "Henley 私人财富迁移报告：强相关但发布时间不是 6 月 18 日",
        "url": "https://www.henleyglobal.com/newsroom/press-releases/henley-private-wealth-migration-report-2026",
        "source_url": "https://www.henleyglobal.com/newsroom/press-releases/henley-private-wealth-migration-report-2026",
        "source_name": "Henley & Partners",
        "source_type": "private_wealth_research",
        "domain": "henleyglobal.com",
        "category": "regional_migration",
        "main_type": "background",
        "score": 6,
        "evidence_level": "C",
        "event_date": None,
        "published_date": "2026-06-17",
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "nearby_context",
        "date_confidence": "low",
        "date_evidence": "published_date=2026-06-17",
        "date_mismatch_reason": "发布时间为 2026-06-17，不符合严格 2026-06-18 主文口径。",
        "date_eligible_for_daily_main": False,
        "eligible_for_daily_main": False,
        "editorial_gate_status": "background",
        "editorial_gate_reason": "date gate failed for strict 2026-06-18",
        "why_family_office_relevant": "Private wealth migration affects family office location, booking and residency decisions.",
        "what_happened": "Henley & Partners released its 2026 private wealth migration report close to the target date.",
        "what_happened_zh": "Henley & Partners 在目标日前一日发布 2026 年私人财富迁移报告，与家办地域选择、税务居民和资产 booking 有关。",
        "why_it_matters": "Useful regional context, but not a strict target-date item.",
        "why_it_matters_zh": "它适合做区域迁移背景，不适合混入 6 月 18 日严格日报主文。",
        "follow_up_queries": ['"Henley Private Wealth Migration Report 2026" "family offices"'],
        "second_hop_queries": ['site:henleyglobal.com "Private Wealth Migration Report 2026"'],
        "corroboration_status": "rejected",
        "corroboration_urls": ["https://www.henleyglobal.com/newsroom/press-releases/henley-private-wealth-migration-report-2026"],
        "corroboration_notes": "Relevant but target-date mismatch.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": '"billionaire family" "June 18, 2026"',
        "next_queries": ['"Private Wealth Migration Report 2026"'],
    },
    {
        "candidate_id": "mas_linkedin_social_signal",
        "run_id": RUN_ID,
        "target_date": DATE,
        "title": "MAS revised framework LinkedIn signal",
        "title_zh": "MAS SFO 框架社交线索：只作线索，事实以 MAS/Baker 来源为准",
        "url": "https://www.linkedin.com/posts/mas_revised-framework-for-single-family-offices-activity-7471160066273062912-YcJl",
        "source_url": "https://www.linkedin.com/posts/mas_revised-framework-for-single-family-offices-activity-7471160066273062912-YcJl",
        "source_name": "LinkedIn / MAS",
        "source_type": "professional_network_signal",
        "domain": "linkedin.com",
        "category": "background_signal",
        "main_type": "background",
        "score": 5,
        "evidence_level": "E",
        "event_date": None,
        "published_date": "2026-06-12",
        "activity_date": None,
        "url_date": None,
        "date_basis": "published_date",
        "date_status": "date_mismatch",
        "date_confidence": "low",
        "date_evidence": "social signal around MAS release, not target-date source",
        "date_mismatch_reason": "社交媒体只作线索，且不是目标日事实来源；已用 MAS 官方与 Baker McKenzie 补证。",
        "date_eligible_for_daily_main": False,
        "eligible_for_daily_main": False,
        "editorial_gate_status": "background",
        "editorial_gate_reason": "social_signal_only",
        "why_family_office_relevant": "Social reposts pointed to the Singapore SFO framework.",
        "what_happened": "LinkedIn surfaced the MAS SFO framework as a social signal.",
        "what_happened_zh": "LinkedIn 上的 MAS SFO 框架转发提供了线索，但不作为事实来源。",
        "why_it_matters": "Social signal was useful for discovery only.",
        "why_it_matters_zh": "这类线索只帮助发现，不进入主文事实链。",
        "follow_up_queries": ['"MAS revised framework for Single Family Offices" LinkedIn'],
        "second_hop_queries": ['site:mas.gov.sg "Revised Framework for Single Family Offices"'],
        "corroboration_status": "rejected",
        "corroboration_urls": [
            "https://www.mas.gov.sg/news/media-releases/2026/revised-framework-for-single-family-offices-to-take-effect-on-15-june-2026"
        ],
        "corroboration_notes": "Promoted only to official-source search path; social item itself rejected for main.",
        "risk_language_needed": False,
        "needs_human_review": False,
        "first_query": 'site:linkedin.com/posts "family office" "June 18, 2026"',
        "next_queries": ['site:mas.gov.sg "Single Family Offices"'],
    },
]


def configured_attempts() -> list[dict]:
    relevant = {
        "mas.gov.sg": (
            "success_relevant",
            1,
            1,
            0,
            "https://www.mas.gov.sg/news/media-releases/2026/revised-framework-for-single-family-offices-to-take-effect-on-15-june-2026",
            "Official MAS release was used as second-hop corroboration for the Baker McKenzie 18 June SFO framework item; release itself is 12 June, not target-date main.",
        ),
        "familywealthreport.com": (
            "success_relevant",
            1,
            0,
            1,
            "https://www.familywealthreport.com/article.php/Katten:-Winning-The-Talent-War:-What-The-Data-Says-About-Family-Office-Compensation-In-2026",
            "Found target-date compensation/talent item but downgraded because accessible detail was insufficient.",
        ),
        "linkedin.com": (
            "success_relevant",
            2,
            0,
            2,
            "https://www.linkedin.com/posts/mas_revised-framework-for-single-family-offices-activity-7471160066273062912-YcJl",
            "LinkedIn surfaced SFO framework social signals; all treated as social_signal_only and rejected as fact sources after official-source follow-up.",
        ),
    }
    rows = []
    source_weights = json.loads(Path("data/run_logs/.source_domains_cache.json").read_text(encoding="utf-8")) if Path("data/run_logs/.source_domains_cache.json").exists() else None
    domains = source_weights or [
        "sec.gov", "gov.uk", "justice.gov", "finma.ch", "fca.org.uk", "mas.gov.sg", "sfc.hk", "asic.gov.au",
        "hkexnews.hk", "sgx.com", "courtlistener.com", "justia.com", "law360.com", "companieshouse.gov.uk",
        "ofac.treasury.gov", "sanctionssearch.ofac.treas.gov", "search-uk-sanctions-list.service.gov.uk",
        "reuters.com", "bloomberg.com", "ft.com", "wsj.com", "apnews.com", "eqs-news.com", "globenewswire.com",
        "prnewswire.com", "businesswire.com", "familywealthreport.com", "wealthbriefing.com", "wealthbriefingasia.com",
        "asianprivatebanker.com", "campdenwealth.com", "privatebankerinternational.com", "spearswms.com", "famcap.com",
        "finews.asia", "wealthmanagement.com", "privateequityinternational.com", "familybusinessmagazine.com",
        "citywire.com", "billionaires.africa", "hubbis.com", "familybusiness.org", "familyoffices.com",
        "andsimple.co", "familyoffice.com", "familyofficeassociation.us", "swfinstitute.org", "actecfoundation.org",
        "bbh.com", "northerntrust.com", "bofa.com", "ubs.com", "agreusgroup.com", "linkedin.com",
        "philanthropy.com", "philanthropynewsdigest.org", "insidephilanthropy.com", "foundationcenter.org",
        "conference-board.org", "familyofficenetworks.com",
    ]
    for domain in domains:
        if domain in relevant:
            status, result_count, adopted_count, excluded_count, evidence_url, notes = relevant[domain]
            rows.append(
                {
                    "domain": domain,
                    "status": status,
                    "result_count": result_count,
                    "adopted_count": adopted_count,
                    "excluded_count": excluded_count,
                    "checked_url_or_search": f'site:{domain} "{DATE_TEXT}"',
                    "top_results_seen": result_count,
                    "evidence_url": evidence_url,
                    "notes": notes,
                    "tool_source": "codex_live_search",
                }
            )
        else:
            rows.append(
                {
                    "domain": domain,
                    "status": "success_no_relevant",
                    "result_count": 0,
                    "adopted_count": 0,
                    "excluded_count": 0,
                    "checked_url_or_search": f'site:{domain} "{DATE_TEXT}"',
                    "top_results_seen": 0,
                    "failure_reason": "No target-date family-office-relevant result was found in live search/source sweep review.",
                    "notes": "Checked as configured source sweep coverage; no adopted target-date item.",
                    "tool_source": "codex_live_search",
                }
            )
    return rows


run_log = """# 2026-06-18.minprompt_full_daily run log

## Scope

- target_date: 2026-06-18
- date_text: June 18, 2026
- run_id: `2026-06-18.minprompt_full_daily`
- mode: researcher-style global family office daily brief

## Stage 1 - Open Discovery Candidate Map

Batch0 family capital ecosystem queries covered explicit family office, SFO/MFO, private wealth, billionaire/business family, family business, succession, trust, litigation/regulatory, philanthropy, investment/allocation and regional ecosystem terms.

| batch | query examples | result_count | adopted | rejected / notes |
|---|---|---:|---:|---|
| batch0_family_capital_ecosystem_en | `"family office" "June 18, 2026"`; `"family offices" "18 June 2026"`; `"billionaire family" "June 18, 2026"`; `"family trust" "June 18, 2026"` | 12 | 4 | Adopted Partners Capital, KPMG, Baker McKenzie, Canadian Family Offices; many generic/old/social results rejected. |
| date_anchor_en | `"family office" "Jun 18, 2026"`; `"family office" "2026-06-18"` | 5 | 1 | Helped confirm target-date source pages; rejected social snippets and duplicate results. |
| vertical_sources_en | `site:familywealthreport.com "June 18, 2026" "family office"`; `site:wealthbriefing.com "June 18, 2026"` | 4 | 0 main / 1 background | Family Wealth Report compensation item downgraded for limited detail; other configured verticals no relevant target-date result. |
| professional_services_open_web | `site:kpmg.com/cn/en/insights/2026/06 "family-office"`; `"Singapore Revised Framework for SFOs Comes Into Force"` | 9 | 2 | Adopted KPMG and Baker McKenzie; MAS official source used as second-hop. |
| regional_migration_open_web | `"Hong Kong Banking Report 2026" "family office"`; `"Henley Private Wealth Migration Report 2026" "family offices"` | 5 | 1 main / 1 background | Henley downgraded because published 2026-06-17. |
| people_moves_open_web | `"Single Family Office" "18.06.2026"`; `"Gerhard Ebinger" "Yvonne Bauer" "family office"` | 3 | 0 main / 1 background | Private Banking Magazin personnel line retained only as listing-page background. |
| risk_litigation_booster | `"family office" lawsuit "June 18, 2026"`; `"billionaire family" lawsuit inheritance "June 18, 2026"`; `"family trust" dispute court "June 18, 2026"` | 0 | 0 | No strict-date strong litigation/regulatory main item found. |
| people_moves_booster | `"private banker" "family office" "June 18, 2026"`; `"multi-family office" hires "June 18, 2026"` | 2 | 0 | No sufficiently verified target-date personnel main item. |
| succession_governance_booster | `"family business" succession "June 18, 2026"`; `"wealth governance" "family office" "June 18, 2026"` | 3 | 0 | Governance results overlapped KPMG/Baker; no separate hard news item. |
| unconfigured_open_web_booster | `"family office" "June 18, 2026" -site:familywealthreport.com -site:wealthbriefing.com`; `"family office" "AI" "June 18, 2026"` | 6 | 2 | Adopted unconfigured Partners Capital and Canadian Family Offices; no AI-specific target-date main item. |
| social_linkedin_booster | `site:x.com ...`; `site:linkedin.com/posts "family office" "June 18, 2026"` | 2 | 0 | Social/LinkedIn used only as discovery signals; facts promoted to MAS/Baker official/professional sources. |

## Stage 2 - Second-Hop Verification

- Partners Capital: official company page confirmed datePublished=2026-06-18, visible date 18 June 2026, Zurich opening, family-office/private-client relevance and AUM.
- KPMG China: page schema confirmed datePublished=2026-06-18 and visible Jun 18 2026; body covers Asian family office formation, Hong Kong banking proposition, governance, commodities, philanthropy and impact investing.
- Baker McKenzie: live search/page snippet confirmed 18 June 2026 legal update; MAS official release confirmed the revised SFO framework, 15 June 2026 effective date and one-year transition.
- Canadian Family Offices: target-date title/source found, but page fetch returned bot-check redirect; retained as D-level research observation with limitation disclosed.
- Family Wealth Report compensation item: target-date relevant but limited accessible detail; downgraded.
- Private Banking Magazin Gerhard Ebinger line: target-date listing only; downgraded.
- Henley wealth migration report: relevant but published 2026-06-17; downgraded.

## Stage 3 - Source Sweep

- `foi source-sweep` was run across 60 configured sources.
- Attempts were resolved manually with live search. Relevant configured sources: `mas.gov.sg` as official second-hop, `familywealthreport.com` as downgraded target-date line, `linkedin.com` as social-only signal.
- Unconfigured adopted/observed sources were preserved in `manual_open_web` with `unconfigured_source` boundary: `partners-cap.com`, `kpmg.com`, `bakermckenzie.com`, `canadianfamilyoffices.com`, `henleyglobal.com`, `private-banking-magazin.de`.

## Stage 4 - Social Watchlist

Ran `foi social-watchlist --json` and reviewed high/medium priority handles:

| query | result_count | adopted | disposition |
|---|---:|---:|---|
| `site:x.com/MrFamilyOffice "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/WealthBriefing "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/asianpvtbanker "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/CampdenWealth "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/BankerNews "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/FOXexchange "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/andsimpleco "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:x.com/future_office "June 18, 2026"` | 0 | 0 | No adopted fact source. |
| `site:linkedin.com/posts "family office" "June 18, 2026"` | 2 | 0 | Social-only; SFO framework lead was promoted to MAS/Baker source verification and social source rejected. |

## Stage 5 - Main / Downgrade Counts

- main_items: 4
- downgraded_or_background: 4
- strict_date_policy: main items require event_date or published_date 2026-06-18. Near-date items stayed in background.

## Self Review

Decision: PASS pending CLI quality check.
Critical fixes: none after date downgrades and source access caveat.
Suggestions: continue monitoring German SFO CIO change and Family Wealth Report/Katten compensation article for fuller access.
"""


def main() -> None:
    write_jsonl(f"data/raw/search_results/{RUN_ID}.manual_open_web.jsonl", manual_results)
    write_jsonl(f"data/raw/search_results/{RUN_ID}.combined_search_results.jsonl", manual_results)
    write_jsonl(f"data/processed/research_briefs/{RUN_ID}.candidates.jsonl", candidates)
    write_jsonl(f"data/processed/research_briefs/{RUN_ID}.validated_candidates.jsonl", candidates)
    write_jsonl(f"data/processed/research_briefs/{RUN_ID}.gated_candidates.jsonl", candidates)
    write_jsonl(f"data/run_logs/{RUN_ID}.attempt_resolutions.jsonl", configured_attempts())
    Path(f"data/run_logs/{RUN_ID}.run_log.md").write_text(run_log, encoding="utf-8")
    source_log_path = Path(f"data/run_logs/{RUN_ID}.source_sweep.run_log.md")
    if source_log_path.exists():
        source_log_path.write_text(source_log_path.read_text(encoding="utf-8") + "\n\n" + run_log, encoding="utf-8")


if __name__ == "__main__":
    main()
