# 家族办公室情报框架

这是一个本地优先的家族办公室情报系统，用来做广域公开资讯发现、证据分级、敏感 claim 隔离、SQLite 入库和 Markdown 报告生成。

## Agent 入口

通用 agent 处理本项目时应先读 [AGENTS.md](/Users/x/Desktop/资讯数据库/AGENTS.md)。`AGENTS.md` 是当前唯一入口。每日资讯、日报、入库都统一走研究员式简报链路：先生成 discovery attempts，并先执行 `freeform_open_sprint` 自然语言宽搜，再按分类做 live research 扩大新闻池，用 resolve-discovery-attempts 回填核心覆盖，再把开放搜索结果做成 candidate-map 并通过 check-discovery-depth，之后再做 source-patrol 配置源真实逐源巡检、source-sweep 日期 query 兼容兜底、日期校验、编辑门、质量检查、结构化 items、SQLite 入库和中文日报。

运行日志和 source attempts 覆盖证明放在 `data/run_logs/`，不要混进报告目录。

系统的每日使用方式是：

1. 先读取 `skills/global-family-office-news-brief.md`。
2. 先用 `foi discovery-attempts` 生成开放发现 attempts，第一轮必须执行 `freeform_open_sprint`，再用 `foi open-search` 生成 Codex 内置搜索要执行的 query 账本，由主 agent 用 Codex live search / browser search 等 query->URL 搜索能力填写结果和收集候选；Firecrawl Search 只有显式 `--provider firecrawl` 时作为付费兜底。RSS 只能补充，不能单独完成 Stage 1。用 `foi resolve-discovery-attempts` 回填核心 query 覆盖和 optional backlog，把 raw open search results 落成 `candidate-map` 并通过 `check-discovery-depth`，再用 source-patrol 真实读取配置源入口页/latest/news/insights/events 等页面，用 source-sweep 做日期 query 兼容兜底，并检查 X/Twitter watchlist 线索。
3. 把采用结果落成 raw JSONL，并记录 query、结果数、采用/剔除理由。
4. 运行 candidates、日期校验、editorial gate、`check-brief-quality`，PASS 后再跑 items、DB 写入和中文报告工具。
5. 交付前按 `skills/research-brief-review.md` 自审。

## 快速开始

```bash
.venv/bin/foi init-db --db data/intel.db --json
PYTHONPATH=. .venv/bin/python -m pytest tests
```

研究员式简报链路：

```bash
RUN_ID=2026-07-02.global_fo_daily
PYTHONPATH=. .venv/bin/python -m tools.foi discovery-attempts \
  --run-id "$RUN_ID" \
  --date 2026-07-02 \
  --date-text "July 2, 2026" \
  --date-text-alt "2 July 2026" \
  --out data/run_logs/2026-07-02.discovery.attempts.jsonl \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi open-search \
  --run-id "$RUN_ID" \
  --date 2026-07-02 \
  --date-text "July 2, 2026" \
  --date-text-alt "2 July 2026" \
  --out data/run_logs/2026-07-02.agent_open_search_results.jsonl \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi record-open-search-results \
  --run-id "$RUN_ID" \
  --input data/run_logs/2026-07-02.agent_open_search_results.jsonl \
  --results-out data/raw/search_results/2026-07-02.open_search_results.jsonl \
  --resolutions-out data/run_logs/2026-07-02.discovery.resolutions.jsonl \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi check-open-search-coverage \
  --input data/run_logs/2026-07-02.agent_open_search_results.jsonl \
  --out data/run_logs/2026-07-02.open_search_coverage.json \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi resolve-discovery-attempts \
  --attempts data/run_logs/2026-07-02.discovery.attempts.jsonl \
  --resolutions data/run_logs/2026-07-02.discovery.resolutions.jsonl \
  --out data/run_logs/2026-07-02.discovery.resolved_attempts.jsonl \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi candidate-map \
  --input data/raw/search_results/2026-07-02.open_search_results.jsonl \
  --date 2026-07-02 \
  --out data/run_logs/2026-07-02.candidate_map.jsonl \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi check-discovery-depth \
  --candidate-map data/run_logs/2026-07-02.candidate_map.jsonl \
  --out data/run_logs/2026-07-02.discovery_depth.json \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi source-patrol \
  --run-id "$RUN_ID" \
  --date 2026-07-02 \
  --date-text "July 2, 2026" \
  --out data/raw/search_results/2026-07-02.source_patrol.jsonl \
  --seen-out data/run_logs/2026-07-02.source_patrol.seen.jsonl \
  --attempts-out data/run_logs/2026-07-02.source_patrol.attempts.jsonl \
  --workers 8 \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi source-sweep \
  --run-id "$RUN_ID" \
  --date-text "July 2, 2026" \
  --out data/raw/search_results/2026-07-02.source_sweep.jsonl \
  --run-log data/run_logs/2026-07-02.source_sweep.run_log.md \
  --attempts-out data/run_logs/2026-07-02.source_sweep.attempts.jsonl \
  --json
```

如果使用 manual web search fallback，必须先把 adopted/rejected URL 写入 `data/run_logs/${RUN_ID}.agent_open_search_results.jsonl`，再用 `foi record-open-search-results` 生成 `data/raw/search_results/${RUN_ID}.open_search_results.jsonl` 和 `data/run_logs/${RUN_ID}.discovery.resolutions.jsonl`，并用 `foi check-open-search-coverage` 确认开放搜索广度；REVISE 时继续补搜，不得进入 candidate-map 或配置源巡检。通过后用 `foi resolve-discovery-attempts` 生成 resolved discovery attempts；开放搜索 raw results 必须先走 `candidate-map -> check-discovery-depth`，REVISE 时继续补搜和二跳，不得进入配置源巡检；把每个配置源真实巡检状态写入 `data/run_logs/*.source_patrol.attempts.jsonl`，把读到的链接明细写入 `data/run_logs/*.source_patrol.seen.jsonl`，全量 source-patrol 不要用短 deadline 截断，必要时分批跑后合并；把 source-sweep 兼容 query 状态写入 `data/run_logs/*.source_sweep.attempts.jsonl`，并把人工确认结果落成 `data/raw/search_results/*.jsonl` 后再走 `research-candidates -> validate-dates -> editorial-gate -> fetch-articles/extract-articles -> check-brief-quality --source-patrol-attempts ... --source-patrol-seen ... --discovery-attempts ... -> normalize-items -> write-items -> research-brief`。

查看当前 X/Twitter watchlist：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi social-watchlist --json
```

Watchlist 配置在 `configs/social_watchlist.yaml`。它解决“先盯哪些账号”的问题；免费路线优先用搜索引擎发现公开 X 链接，再用 FxTwitter 类工具读取已知 tweet URL。X/Twitter 内容只作为 `social_signal`，默认不能直接进入日报主文，必须再找官方、监管、法院、公司公告或高可信媒体补证。

## 目录约定

```text
AGENTS.md                 agent 入口和任务路由
skills/                   agent 可读工作流
tools/                    可执行工具和底层库
tools/registry.yaml       agent-facing 工具注册表
configs/                  搜索、来源和证据配置
schemas/                  JSONL / 结构化数据契约
pipeline_defs/            预留目录；旧 pipeline 定义已移除
docs/                     设计说明和操作手册
tests/                    回归测试和 fixtures
data/intel.db             SQLite 数据库
data/raw/                 原始搜索结果、HTML、人工来源
data/raw/social_signals/  X/Twitter、LinkedIn、Reddit 等社交或平台线索
data/processed/           candidates、gated candidates、items
data/reports/             用户可读日报
data/run_logs/            每次运行的 query、失败、采用/剔除、计数日志和 attempts 覆盖证明
data/review_queue/        人工复核队列
logs/                     脚本或计划任务日志
```

## 当前范围

当前版本重点保证本地闭环稳定：

- 配置、schema 和 JSONL 契约。
- pipeline run / task / article / audit / research_items 表。
- discovery attempts、resolve-discovery-attempts、candidate-map、check-discovery-depth、RSS 搜索、source-patrol 真实逐源巡检、source-sweep 兼容兜底、manual/open web 结果规范化。
- 候选评分、日期硬校验、编辑门、结构化 items。
- 证据 A-E 分级。
- 敏感 claim 在当前 research_items 链路内做限定语和证据等级标注。
- 统一 `foi` CLI。
- 中文研究员式日报和 SQLite 入库。

系统不会绕过付费墙，不会凭记忆补新闻事实，也不会把敏感指控直接写成确定事实。
