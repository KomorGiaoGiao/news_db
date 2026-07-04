# 家族办公室情报框架

这是一个本地优先的家族办公室情报系统，用来做广域公开资讯发现、证据分级、敏感 claim 隔离、SQLite 入库和 Markdown 报告生成。

## Agent 入口

通用 agent 处理本项目时应先读 [AGENTS.md](/Users/x/Desktop/资讯数据库/AGENTS.md)。`AGENTS.md` 是当前唯一入口。每日资讯、日报、入库都统一走研究员式简报链路：先按分类做 live research 扩大新闻池，再做 source sweep 配置源兜底覆盖、日期校验、编辑门、质量检查、结构化 items、SQLite 入库和中文日报。

运行日志和 source attempts 覆盖证明放在 `data/run_logs/`，不要混进报告目录。

系统的每日使用方式是：

1. 先读取 `skills/global-family-office-news-brief.md`。
2. 先按分类用 Codex live search / 开放 web 收集候选，再用 source sweep 做配置源兜底覆盖，并检查 X/Twitter watchlist 线索。
3. 把采用结果落成 raw JSONL，并记录 query、结果数、采用/剔除理由。
4. 运行 candidates、日期校验、editorial gate、`check-brief-quality`，PASS 后再跑 items、DB 写入和中文报告工具。
5. 交付前按 `skills/research-brief-review.md` 自审。

## 快速开始

```bash
.venv/bin/foi init-db --db data/intel.db --json
REPORT_DATE=$(date +%F) scripts/run_strict_daily.sh
PYTHONPATH=. .venv/bin/python -m pytest tests
```

研究员式简报链路：

```bash
RUN_ID=2026-07-02-strict-daily
PYTHONPATH=. .venv/bin/python -m tools.foi source-sweep \
  --run-id 2026-07-02-source-sweep \
  --date-text "July 2, 2026" \
  --out data/raw/search_results/2026-07-02.source_sweep.jsonl \
  --run-log data/run_logs/2026-07-02.source_sweep.run_log.md \
  --attempts-out data/run_logs/2026-07-02.source_sweep.attempts.jsonl \
  --json
PYTHONPATH=. .venv/bin/python -m tools.foi run strict-daily \
  --date 2026-07-02 \
  --date-text "July 2, 2026" \
  --run-id "$RUN_ID" \
  --json
```

如果使用 manual web search fallback，必须把 query、结果数、采用/剔除理由写入 `data/run_logs/${RUN_ID}.run_log.md`，把每个配置源覆盖状态写入 `data/run_logs/*.attempts.jsonl`，并把人工确认结果落成 `data/raw/search_results/*.jsonl` 后再走 `research-candidates -> validate-dates -> editorial-gate -> check-brief-quality -> normalize-items -> write-items -> research-brief`。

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
pipeline_defs/            历史兼容用定义，不作为每日主入口
docs/                     设计说明和操作手册
tests/                    回归测试和 fixtures
data/intel.db             SQLite 数据库
data/raw/                 原始搜索结果、HTML、人工来源
data/raw/social_signals/  X/Twitter、LinkedIn、Reddit 等社交或平台线索
data/processed/           candidates、gated candidates、items、events、claims
data/reports/             用户可读日报
data/run_logs/            每次运行的 query、失败、采用/剔除、计数日志和 attempts 覆盖证明
data/review_queue/        人工复核队列
logs/                     脚本或计划任务日志
```

## 当前范围

当前版本重点保证本地闭环稳定：

- 配置、schema 和 JSONL 契约。
- pipeline run / task / article / event / claim / entity / audit 表。
- RSS 搜索、source sweep、manual/open web 结果规范化。
- 候选评分、日期硬校验、编辑门、结构化 items。
- 证据 A-E 分级。
- 敏感 claim 复核包。
- 统一 `foi` CLI。
- 中文研究员式日报和 SQLite 入库。

系统不会绕过付费墙，不会凭记忆补新闻事实，也不会把敏感指控直接写成确定事实。
