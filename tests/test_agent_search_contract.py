from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_research_brief_skill_requires_open_discovery_beyond_configured_sources():
    text = _read("skills/global-family-office-news-brief.md")

    assert "研究员式简报必须同时有自然语言宽搜、分类开放发现、配置源真实巡检和配置外搜索记录" in text
    assert "先做 `hard_news_core`、`research_observation_core`、`freeform_open_sprint` 和分类开放发现，再用 source-patrol 对配置源逐源读取兜底" in text
    assert "few-shot seed 和覆盖提醒，不是 allowlist、白名单或完整题库" in text
    assert "candidate-map 候选地图 -> check-discovery-depth 研究深度门" in text
    assert "freeform_open_sprint 自然语言宽搜" in text
    assert "candidate-map` 中至少 5 条候选来自 `query_set=freeform_open_sprint`" in text
    assert "至少 3 条候选来自硬新闻层" in text
    assert "至少 2 条来自研究观察层" in text
    assert "没有候选地图，不许进入 source-patrol/source-sweep" in text
    assert "REVISE 时不许进入 source-patrol/source-sweep" in text
    assert "## Workflow Stages" in text
    assert "## Discovery Modules" in text
    assert "## Quality Gates" in text
    assert "### Stage 1：分类开放发现" in text
    assert "## Stage 3：source-patrol 逐源巡检审计" in text
    assert text.index("### Stage 1：分类开放发现") < text.index("## Stage 3：source-patrol 逐源巡检审计")
    assert "### Stage 4：配置外补漏和社交线索" in text
    assert "batch0 家族资本生态开放发现" in text
    assert "### Module：Batch0 家族资本生态开放发现" in text
    assert "`family office` 字面词" in text
    assert "tycoon family" in text
    assert "political dynasty" in text
    assert "### Module：人员与团队变动" in text
    assert "### Module：诉讼、监管、丑闻和爆点" in text
    assert "### Gate：低产出追加搜索" in text
    assert "默认覆盖 `configs/source_weights.yaml` 里的全部配置源" in text
    assert "不要只执行 16 个垂直源" in text
    assert "attempts JSONL 行数必须等于配置源数量" in text
    assert "--source-patrol-attempts" in text
    assert "只搜 source-sweep 列出的域名，没有配置外开放发现；这不算完成。" in text
    assert "source-sweep` 当成搜索引擎" in text
    assert "unconfigured_source" in text
    assert "site:x.com/MrFamilyOffice" in text
    assert "已运行 `foi social-watchlist`" in text
    assert "至少记录 5 个 high/medium priority handle" in text
    assert "线索追证" in text
    assert "corroboration_status=promoted|rejected|pending" in text
    assert "foi check-brief-quality" in text
    assert "risk_litigation_booster" in text
    assert "少于 4 条严格主文" in text
    assert "最终报告目标至少提供 12 条可读资讯" in text
    assert "private_wealth_macro_en" in text
    assert "foi discovery-attempts" in text
    assert "foi open-search" in text
    assert "默认 `provider=codex` 不调用 Firecrawl" in text
    assert "Firecrawl Search 是付费兜底" in text
    assert "freeform_open_sprint" in text
    assert "hard_news_core" in text
    assert "research_observation_core" in text
    assert "foi candidate-map" in text
    assert "foi check-discovery-depth" in text
    assert "foi record-open-search-results" in text
    assert "foi check-open-search-coverage" in text
    assert "agent_open_search_results.jsonl" in text
    assert "pending_live_search" in text
    assert "macro_market_structure_booster" in text
    assert "follow_up_queries" in text


def test_agent_entrypoint_and_registry_do_not_make_source_pool_a_boundary():
    agents = _read("AGENTS.md")
    registry = _read("tools/registry.yaml")
    review = _read("skills/research-brief-review.md")

    assert "唯一执行说明在 `skills/global-family-office-news-brief.md`" in agents
    assert "本文件不复制日报流程、字段、阈值或输出格式" in agents
    assert "`skills/daily-brief-format.md`" in agents
    assert "`docs/evidence-policy.md`" in agents
    assert "## 输出契约" not in agents
    assert "推荐结构" not in agents
    assert "- A：官方文件" not in agents
    assert "这是真实逐源巡检" in registry
    assert "这是兼容兜底工具，不是真实逐源巡检" in registry
    assert "默认覆盖 source_weights.yaml 全量配置源" in registry
    assert "必须另有开放 web/分类 query/实体追踪等配置外发现记录" in registry
    assert "resolve-attempts" in registry
    assert "success_no_relevant" in registry
    assert "not_machine_readable" in registry
    assert "转成 Codex live search 的 site:x.com/<handle> query" in registry
    assert "未补证线索只能留在 social_signal/run_log" in registry
    assert "check-brief-quality" in registry
    assert "check-discovery-depth" in registry
    assert "REVISE 时不得进入 source-patrol 后续日报链路" in registry
    assert "--source-patrol-attempts" in registry
    assert "discovery-attempts" in registry
    assert "open-search" in registry
    assert "默认 provider=codex" in registry
    assert "只有显式传 --provider firecrawl" in registry
    assert "不得退回只跑 RSS/source-sweep" in registry
    assert "requests-first + Firecrawl scrape fallback" in registry
    assert "record-open-search-results" in registry
    assert "check-open-search-coverage" in registry
    assert "搜了但没有进入链路" in registry
    assert "低产出日报" in registry
    assert "只搜 `source-sweep` 列出的域名不可放行" in review
    assert "没有 `source-patrol` 真实逐源巡检也不可放行" in review
    assert "至少 5 个 high/medium priority X/Twitter handle" in review
    assert "corroboration_status=promoted" in review


def test_research_brief_skill_requires_resolving_source_sweep_attempts():
    text = _read("skills/global-family-office-news-brief.md")

    assert "foi resolve-attempts" in text
    assert "attempt_resolutions.jsonl" in text
    assert "resolved attempts 缺失" in text
    assert "success_relevant" in text
    assert "success_no_relevant" in text
    assert "blocked_paywall" in text
    assert "not_machine_readable" in text


def test_daily_instructions_put_quality_gate_before_db_and_report():
    daily = _read("skills/global-family-office-news-brief.md")
    agents = _read("AGENTS.md")
    review = _read("skills/research-brief-review.md")
    readme = _read("README.md")

    assert daily.index("跑 `foi check-brief-quality`") < daily.index("只用 quality-checked gated candidates")
    assert "search_results -> research-candidates -> validate-dates -> editorial-gate -> 正文缓存/抽取 -> check-brief-quality -> normalize-items -> write-items/report" in daily
    assert "唯一执行说明在 `skills/global-family-office-news-brief.md`" in agents
    assert "--discovery-attempts" in daily
    assert "只有少量信息 | 不可直接放行" in review
    assert "candidate-map -> check-discovery-depth" in readme
    assert "foi open-search" in readme
    assert "record-open-search-results" in readme
    assert "check-open-search-coverage" in readme
    assert "research-candidates -> validate-dates -> editorial-gate -> fetch-articles/extract-articles -> check-brief-quality --source-patrol-attempts ... --source-patrol-seen ... --discovery-attempts ... -> normalize-items -> write-items -> research-brief" in readme


def test_project_bundles_cn_humanizer_skill_for_portable_daily_briefs():
    skill = _read("skills/cn-humanizer.md")
    daily = _read("skills/global-family-office-news-brief.md")
    review = _read("skills/research-brief-review.md")
    index = _read("skills/INDEX.md")

    assert "name: cn-humanizer" in skill
    assert "what_happened_zh" in skill
    assert "why_it_matters_zh" in skill
    assert "不要逐句硬翻" in skill
    assert "18种中文AI模式" in skill
    assert "12种翻译腔" in skill
    assert "句长变化" in skill
    assert "赋能" in skill
    assert "skills/cn-humanizer.md" in daily
    assert "skills/cn-humanizer.md" in review
    assert "`cn-humanizer.md`" in index


def test_daily_brief_format_is_separate_skill_loaded_for_report_writing():
    format_skill = _read("skills/daily-brief-format.md")
    daily = _read("skills/global-family-office-news-brief.md")
    review = _read("skills/research-brief-review.md")
    index = _read("skills/INDEX.md")

    assert "家办专业日报格式契约" in format_skill
    assert "**要点**：" in format_skill
    assert "**为什么值得关注**：" in format_skill
    assert "**证据与日期**：" in format_skill
    assert "**处理口径**：" in format_skill
    assert "没有内容的主栏目直接省略" in format_skill
    assert "0 主文" in format_skill
    assert "YYYY-MM-DD.daily.md" in format_skill
    assert "skills/daily-brief-format.md" in daily
    assert "daily-brief-format.md" in review
    assert "`daily-brief-format.md`" in index
    assert "## 中文简报模板" not in daily
