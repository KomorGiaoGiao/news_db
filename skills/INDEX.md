# Skill Index

本目录不是普通文档目录，而是给通用 agent 读取的工作流说明。agent 应先从项目根目录 `AGENTS.md` 进入，再按用户意图选择这里的 skill。

## 工作流分类

| Skill | 触发场景 | 输出形态 |
|---|---|---|
| `global-family-office-news-brief.md` | 用户要某天/某周全球家办资讯、爆点、传承、人员变动、丑闻总结 | 中文结构化情报简报 |
| `candidate-discovery.md` | 每日简报 Stage 0-1，freeform_open_sprint 自然语言宽搜、LLM/live web search 候选发现、候选地图、低产出补搜、6.16 gold set 回归 | candidate map / discovery log |
| `discovery-expansion-patterns.md` | 候选发现低召回、栏目空缺或主文少于 4 条时，用角色词、动作词、实体追踪、负向排除扩散搜索 | recall expansion log |
| `second-hop-verification.md` | 每日简报 Stage 2，对候选做实体、数字、标题、官方源二跳追证 | follow_up / corroboration fields |
| `daily-brief-format.md` | 已有 gated candidates，需要生成或检查中文日报正文格式 | Markdown 日报格式契约 |
| `cn-humanizer.md` | 日报候选含英文摘要或翻译腔中文，需要补自然中文正文 | `what_happened_zh` / `why_it_matters_zh` |
| `article-to-lark-doc/SKILL.md` | 用户要把一篇具体资讯做成飞书云文档：中文摘要、中文主译文与逐段英文引用对照、家办视角解读 | 单篇双语飞书资讯文档 |
| `discovery-attempts` CLI | 把 `configs/discovery_queries.yaml` 开放发现 query sets 展开成结构化 attempts，防止只写 run_log marker 冒充广度搜索 | discovery attempts JSONL |
| `open-search` CLI | 用 Firecrawl Search 执行 query->URL 开放搜索，生成标准 `agent_open_search_results.jsonl`，避免代理停在 attempts 或 RSS | open search JSONL |
| `resolve-discovery-attempts` CLI | 把 live/open web search 后的 query 结果回填到 discovery attempts，并把非核心待办标为 backlog_optional | resolved discovery attempts JSONL |
| `candidate-map` CLI | 把开放搜索 raw results 整理成候选/剔除地图，记录 query_set、来源边界、打开 URL、二跳和剔除理由 | candidate map JSONL |
| `check-discovery-depth` CLI | 在 source-patrol 前检查开放研究深度，防止用 query 清单或配置源巡检冒充研究 | discovery depth JSON |
| `research-candidates` CLI | 把 search results JSONL 转成 research brief candidates | candidates JSONL |
| `research-brief-review.md` | 交付研究员式简报前的质量门 | 内部复核 / 修正清单 |
| `source-patrol` CLI | 对 `configs/source_weights.yaml` 配置源逐源真实巡检，生成 items_seen/adopted/excluded/failure 和读到链接明细 | source_patrol JSONL / seen JSONL / attempts JSONL |

## 架构层级

```text
Layer 1: AGENTS.md
         告诉 agent 如何判断任务类型、先读哪个 skill、什么不能做。

Layer 2: skills/*.md
         告诉 agent 某类任务的研究方法、工具调用、质量标准和输出格式。

Layer 3: tools/*.py + configs/*.yaml + schemas/*.json
         提供可执行工具、配置和数据结构约束。
```

## 使用原则

- 每日简报、日报和入库任务统一使用 `global-family-office-news-brief.md`。
- 旧 pipeline 不再是 agent-facing 每日入口；旧 events/claims/entities 工具和 skill 已移除。
- 敏感内容必须按 `docs/evidence-policy.md` 在当前 research_items 链路内标注限定语。
- 每次输出给用户的事实都必须能回到来源 URL。
- 未接入当前 `discovery-attempts -> open-search/live query->URL search -> record-open-search-results -> check-open-search-coverage -> resolve-discovery-attempts -> candidate-map -> check-discovery-depth -> source-patrol -> source-sweep -> research-candidates -> validate-dates -> editorial-gate -> fetch-articles/extract-articles -> check-brief-quality -> normalize-items -> write-items -> research-brief/report/DB` 链路的 skill 或工具，不得作为日报完成依据。
