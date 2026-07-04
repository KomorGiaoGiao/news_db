from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_research_brief_skill_requires_open_discovery_beyond_configured_sources():
    text = _read("skills/global-family-office-news-brief.md")

    assert "研究员式简报必须同时有分类开放发现、配置源覆盖和配置外搜索记录" in text
    assert "先按分类开放发现，再用配置源兜底覆盖" in text
    assert "## Workflow Stages" in text
    assert "## Discovery Modules" in text
    assert "## Quality Gates" in text
    assert "### Stage 1：分类开放发现" in text
    assert "### Stage 2：配置源兜底覆盖" in text
    assert text.index("### Stage 1：分类开放发现") < text.index("### Stage 2：配置源兜底覆盖")
    assert "### Stage 3：配置外补漏和社交线索" in text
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
    assert "少于 4 条主文" in text
    assert "follow_up_queries" in text


def test_agent_entrypoint_and_registry_do_not_make_source_pool_a_boundary():
    agents = _read("AGENTS.md")
    registry = _read("tools/registry.yaml")
    review = _read("skills/research-brief-review.md")

    assert "先按 batch0 家族资本生态开放发现，再按分类展开" in agents
    assert "不要只从 `family office` 字面词或配置源开局" in agents
    assert "再用 `foi source-sweep` 做配置源兜底覆盖" in agents
    assert "必须有配置外开放发现记录" in agents
    assert "不要只搜索 `source_weights.yaml` 或 `source-sweep` 列出的域名" in agents
    assert "必须运行 `foi social-watchlist`" in agents
    assert "记录 promoted/rejected 理由" in agents
    assert "这是保底覆盖工具，不是全网搜索器" in registry
    assert "默认覆盖 source_weights.yaml 全量配置源" in registry
    assert "必须另有开放 web/分类 query/实体追踪等配置外发现记录" in registry
    assert "resolve-attempts" in registry
    assert "success_no_relevant" in registry
    assert "not_machine_readable" in registry
    assert "转成 Codex live search 的 site:x.com/<handle> query" in registry
    assert "未补证线索只能留在 social_signal/run_log" in registry
    assert "check-brief-quality" in registry
    assert "低产出日报" in registry
    assert "只搜 `source-sweep` 列出的域名不可放行" in review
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
    assert "search_results -> candidates -> validate-dates -> editorial-gate -> check-brief-quality -> normalize-items -> write-items/report" in daily
    assert "交付前运行 `foi check-brief-quality`" in agents
    assert "只有少量信息 | 不可直接放行" in review
    assert "research-candidates -> validate-dates -> editorial-gate -> check-brief-quality -> normalize-items -> write-items -> research-brief" in readme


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
