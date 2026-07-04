# Skill Index

本目录不是普通文档目录，而是给通用 agent 读取的工作流说明。agent 应先从项目根目录 `AGENTS.md` 进入，再按用户意图选择这里的 skill。

## 工作流分类

| Skill | 触发场景 | 输出形态 |
|---|---|---|
| `global-family-office-news-brief.md` | 用户要某天/某周全球家办资讯、爆点、传承、人员变动、丑闻总结 | 中文结构化情报简报 |
| `candidate-discovery.md` | 每日简报 Stage 1，LLM/live web search 候选发现、候选地图、低产出补搜、6.16 gold set 回归 | candidate map / discovery log |
| `discovery-expansion-patterns.md` | 候选发现低召回、栏目空缺或主文少于 4 条时，用角色词、动作词、实体追踪、负向排除扩散搜索 | recall expansion log |
| `second-hop-verification.md` | 每日简报 Stage 2，对候选做实体、数字、标题、官方源二跳追证 | follow_up / corroboration fields |
| `daily-brief-format.md` | 已有 gated candidates，需要生成或检查中文日报正文格式 | Markdown 日报格式契约 |
| `cn-humanizer.md` | 日报候选含英文摘要或翻译腔中文，需要补自然中文正文 | `what_happened_zh` / `why_it_matters_zh` |
| `research-candidates` CLI | 把 search results JSONL 转成 research brief candidates | candidates JSONL |
| `research-brief-review.md` | 交付研究员式简报前的质量门 | 内部复核 / 修正清单 |
| `event-extraction.md` | 从文章中抽取事件、claim、实体候选 | JSONL 结构化结果 |
| `source-verification.md` | 给 event / claim 做来源打分、官方补证 | scored JSONL / evidence upgrade |
| `sensitive-claim-review.md` | 复核诉讼、丑闻、欺诈、监管调查等敏感 claim | claim review package |
| `litigation-review.md` | 专门复核法院、诉讼、和解、判决、调查状态 | litigation review package |
| `entity-resolution.md` | 判断同名实体是否应合并或拆分 | entity review queue |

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
- 旧 pipeline 不再是 agent-facing 每日入口；底层工具只作为审计、恢复、复核和历史兼容使用。
- 敏感内容必须走 claim/review 逻辑。
- 每次输出给用户的事实都必须能回到来源 URL。
