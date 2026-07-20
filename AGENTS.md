# Family Office Intel

这是本项目给通用 agent 的唯一入口。处理本项目里的家族办公室情报任务前，先读本文件，再按真实可执行链路工作。

目标不是让 agent 机械跑脚本，而是让它在家族办公室情报任务中做到：会找、会筛、会追溯、会复核、会写给人看。

## 任务路由

| 用户意图 | 优先读取 |
|---|---|
| “今天/某天全球家办有什么新闻”“帮我找资讯并总结” | `skills/global-family-office-news-brief.md` |
| “跑每日扫描”“按框架跑一次”“入库”“生成日报” | `skills/global-family-office-news-brief.md` |
| “生成单篇中英对照详情页” | `skills/single-brief-format.md` |

如需完整 skill 列表，读 `skills/INDEX.md`。

## 每日主线：研究员式简报

适用于用户要“找某天发生的全球家族办公室资讯”“总结一篇东西”“标题结构化”等任务。

唯一执行说明在 `skills/global-family-office-news-brief.md`。本文件不复制日报流程、字段、阈值或输出格式，避免多处维护导致冲突。

重构中的每日任务入口是 `foi run --date YYYY-MM-DD`。新状态机只允许：开放搜索 URL、抓取并判定正文可用性、严格日期与 11 类审核、固定格式写作、日级语义/封面去重审查、结构化事件/主体抽取、发布。模型只进入开放搜索、审核、最终写作、日级去重审查和结构化抽取五个工位。

需要同时跑多个日期时，只能使用 `tools.daily_brief_scheduler` 作为父调度器；它通过 SQLite 队列和独立子进程调用既有的 `foi run --date`，不得复制、跳过或改写日报七阶段。

除本文件列出的单一路径外，不保留任何兼容入口、旁路或内部数据链。

Codex live search / browser search 是开放发现主路径；垂直源定向搜索和 manual web search 是补充路径。开放搜索不得调用 Firecrawl Search；若 Codex/browser 搜索不可用，必须记录 `blocked/incomplete`，不得绕过到付费搜索源。

Firecrawl 边界：开放发现、`source-patrol` 配置源巡检和 `fetch-articles` 正文抓取仍可按各自 guardrail 使用 Firecrawl 兜底；只有 `event-structure-template -> extract-event-structures -> finalize-daily-brief` 的结构化事实路径永久禁止 Firecrawl JSON 抽取，必须由研究员/LLM 基于本地 `raw_text` 填写 `researcher_structures.jsonl`。

## 权威文档边界

- 日报流程、正文与日期硬门：`skills/global-family-office-news-brief.md`
- 单篇详情固定格式：`skills/single-brief-format.md`

如果两者冲突，以更具体的单篇格式契约为准。
