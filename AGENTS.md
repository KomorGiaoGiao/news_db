# Family Office Intel

这是本项目给通用 agent 的唯一入口。处理本项目里的家族办公室情报任务前，先读本文件，再按真实可执行链路工作。

目标不是让 agent 机械跑脚本，而是让它在家族办公室情报任务中做到：会找、会筛、会追溯、会复核、会写给人看。

## 任务路由

| 用户意图 | 优先读取 |
|---|---|
| “今天/某天全球家办有什么新闻”“帮我找资讯并总结” | `skills/global-family-office-news-brief.md` |
| “跑每日扫描”“按框架跑一次”“入库”“生成日报” | `skills/global-family-office-news-brief.md` |
| “复核这条诉讼/丑闻/指控” | 当前日报链路内按 `docs/evidence-policy.md` 敏感 claim 规则处理；旧 events/claims 工具已移除 |
| “给这个事件找官方来源/补证” | 当前日报链路内做二跳追证和来源等级标注；旧 events/claims 工具已移除 |
| “这个人/公司是不是同一个实体” | 当前日报链路暂不提供已接入的实体消歧入口；不得假装已跑实体消歧 |

如需完整 skill 列表，读 `skills/INDEX.md`。

## 每日主线：研究员式简报

适用于用户要“找某天发生的全球家族办公室资讯”“总结一篇东西”“标题结构化”等任务。

唯一执行说明在 `skills/global-family-office-news-brief.md`。本文件不复制日报流程、字段、阈值或输出格式，避免多处维护导致冲突。agent 必须按该 skill 读取它引用的 `tools/registry.yaml`、`configs/discovery_queries.yaml`、`docs/evidence-policy.md`、`skills/daily-brief-format.md` 和 `skills/research-brief-review.md`。

本项目不再保留独立的“每日流水线日报”入口。每日任务统一走研究员式简报链路：live search / resolve-discovery-attempts / candidate-map / check-discovery-depth / source-patrol / source-sweep 兼容兜底 / candidates / 日期校验 / editorial gate / check-brief-quality / items / DB / 中文日报。

旧 events/claims/entities pipeline 和旧 CLI 入口已移除，不再作为历史兼容路径保留。未接入 `research_briefs -> research_items` 的 skill 或节点不得作为完成依据。

Codex live search / browser search / Firecrawl Search 等能从 query 发现 URL 的能力，是开放发现主路径；RSS、垂直源定向搜索和 manual web search 是补充路径。RSS 不得单独作为 Stage 1 完成依据。任何单一搜索源失败时，必须记录失败并降级到可用路径，不要让整份日报卡死在一个 source adapter 上。

## 权威文档边界

- 日报流程和质量门：`skills/global-family-office-news-brief.md`
- 最终 Markdown 结构：`skills/daily-brief-format.md`
- 交付前自审：`skills/research-brief-review.md`
- 证据等级和敏感 claim：`docs/evidence-policy.md`
- 工具用途和 guardrails：`tools/registry.yaml`

如果这些文件和本文件存在冲突，以更具体的权威文档为准，并修正重复说明，而不是在两处各自解释。
