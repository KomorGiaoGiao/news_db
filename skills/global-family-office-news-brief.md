# 全球家族办公室资讯简报

把指定日期的全球家族办公室、富豪家族、家族企业、私人财富和家族资本生态资讯，做成中文结构化研究简报。

核心原则：**LLM 先当研究员，工具后当审稿人和档案员**。先用 live web search 做语义发现，找出至少 25 条真实候选；再用 source-patrol 真实逐源巡检配置源，最后用日期校验、证据规则和质量门做审计闭环。不要让配置源、pipeline 或关键词模板决定今天世界上发生了什么，也不要用“生成了 query 清单”冒充“读过配置源”。

一句话定位：这不是“跑配置源日报”，而是“研究员式发现 + 机器可追溯审计”。配置源是兜底覆盖，不是搜索围栏；工具链是防漏和归档，不是发现主路径。

研究员式简报必须同时有自然语言宽搜、分类开放发现、配置源真实巡检和配置外搜索记录；先做 `hard_news_core`、`research_observation_core`、`freeform_open_sprint` 和分类开放发现，再用 source-patrol 对配置源逐源读取兜底。

`configs/discovery_queries.yaml` 是 few-shot seed 和覆盖提醒，不是 allowlist、白名单或完整题库。执行时必须基于 seed 自己扩展同义词、地区、中文词、实体词、动作词和二跳 query；真正硬卡的是 `open_search_results -> candidate-map -> check-discovery-depth` 的落盘证据，不是 seed query 是否机械跑完。

## 何时使用

使用：

- 用户指定日期或时间段，例如“找 6 月 16 号发生/发布的全球家族办公室资讯”。
- 用户要中文总结、结构化标题、今日判断、可追溯来源。
- 用户关心人员变动、家办平台、区域中心、传承治理、诉讼监管、丑闻风险、投资配置、家族企业控制权。
- 用户没有明确要求只查单一 claim。

不要使用：

- 用户只问某个 claim 是否可靠。当前项目没有 agent-facing 的独立敏感 claim skill；按 `docs/evidence-policy.md` 做证据分级和二跳追证，或说明需要人工复核。
- 用户要实体合并/消歧。当前日报链路没有已接入的实体消歧节点；只能在 run_log 记录人工消歧依据，不得假装已跑实体消歧流水线。

## 必读文件

开始前必须读取：

1. `AGENTS.md`
2. `tools/registry.yaml`
3. `configs/source_weights.yaml`
4. `configs/discovery_queries.yaml`
5. `docs/evidence-policy.md`

生成最终日报前还必须读取：

- `skills/daily-brief-format.md`
- `skills/research-brief-review.md`

按需读取：

- `skills/candidate-discovery.md`：进入 Stage 1 候选发现、低产出补搜或需要 6.16 gold set 回归时读取。
- `skills/second-hop-verification.md`：进入 Stage 2 二跳追证，或某条候选需要补日期/主体/来源证据时读取。

如果没有读取这些文件，不要生成正式报告。

## 总体流程

## Workflow Stages

正确顺序：

```text
discovery-attempts 结构化开放发现 -> freeform_open_sprint 自然语言宽搜 -> open-search/LLM live search 从 query 发现 URL -> record-open-search-results -> check-open-search-coverage -> resolve-discovery-attempts 结案核心覆盖/标记 backlog -> candidate-map 候选地图 -> check-discovery-depth 研究深度门 -> 二跳追证 -> source-patrol 逐源巡检 -> source-sweep 日期 query 兼容兜底 -> 日期/编辑门 -> 质量检查 -> 中文日报/items/DB
```

错误顺序：

```text
source-sweep -> 自动候选 -> 自动报告 -> LLM 补洞
```

不要让 source-sweep 或 `source_weights.yaml` 抢在研究员发现前面。`source-patrol` 才是配置源真实巡检证明；source-sweep 只生成 date query 兼容清单，不回答“这个配置源真的读过没有”。

机器链路固定为：

```text
search_results -> candidates -> validate-dates -> editorial-gate -> check-brief-quality -> normalize-items -> write-items/report
```

## 严格日期口径

用户说“严格某日”时，允许进入正文的日期依据有三种：

- `event_date=目标日期`：目标日期发生或生效。
- `published_date=目标日期`：目标日期发布、公告、媒体报道或机构发文。
- `activity_date=目标日期`：目标日期活动、论坛、发布会、申报或交易公告日。

必须写清楚是哪一种。尤其注意：

- “6月15日生效，6月16日报道/解读”可以进 6月16日正文，但正文必须写成“6月16日发布/报道，6月15日生效”。
- “6月8日任命，6月16日媒体报道”可以进 6月16日正文，但必须写成“6月16日媒体报道，原始任命为 6月8日”。
- `url_date` 只能作为弱证据，不得单独放主文。
- 搜索结果在目标日期出现，不等于目标日期发布或发生。
- 临近日期强线索可以放背景，但不得混入正式主文。

每条候选必须保留：

```text
target_date:
event_date:
published_date:
activity_date:
url_date:
date_basis:
date_status: target_date | nearby_context | date_mismatch | unclear
date_evidence:
date_mismatch_reason:
```

## 正文准入类型

日报正文分两类，不要只认交易/任命。

### A. 硬新闻正文

目标日期发生、公告或报道，且有具体主体和动作：

- 人员任命、离职、加入。
- 家办、多家办、私人银行 UHNW 团队设立、收购、合并、迁址。
- 家族企业控制权、传承、董事会、股权、私有化。
- 监管、诉讼、法院、制裁、调查、合规整改。
- 家办投资、地产 JV、基金、直接投资、资产配置动作。
- 区域家办中心政策、税制、招商、豁免框架。

### B. 研究观察正文

目标日期发布，主题直接服务家办治理或运营，即使不是一条“硬新闻”也可以进正文，但要标注为观察/框架文章：

- 家办治理、婚前协议/离婚风险、传承工具。
- SFO/MFO 监管框架、设立路径、信托/基金会结构。
- AI、网络安全、数据权限、家族隐私、信托文件泄露。
- 跨境税务、身份、家族办公室架构选择。
- 家办运营、内控、人才、服务商选择。

研究观察正文必须满足：

- 发布日期命中目标日期。
- 来源是垂直媒体、专业机构、律师事务所、会计/税务/信托服务商、官方或可信媒体。
- 主题直接写 family office / SFO / family wealth / family business governance / UHNW family。
- 不是纯营销、空泛观点、活动预告或无具体洞察的 SEO 文。

### Stage 0：自然语言宽搜

先执行 `freeform_open_sprint`。这一轮不要像表格员一样顺着配置源跑；要像研究员一样问：目标日全球家办圈、私人财富圈、家族企业和家族资本生态有什么值得看？允许把家办直接新闻、同日专业文章、活动、税务/信托/科技/私募/慈善/网络安全/跨境财富管理等高相关生态信号先放进素材篮子，后续再分层。

硬要求：

- `candidate-map` 中至少 5 条候选来自 `query_set=freeform_open_sprint`。
- `candidate-map` 中至少 3 条候选来自硬新闻层或 `content_tier=hard_news`，至少 2 条来自研究观察层或 `content_tier=research_observation`。
- 这一轮必须先于 source-patrol/source-sweep。
- 不要在这一轮过早判断“不是硬新闻所以不要”；先保留为 `same_day_observation` 或 `ecosystem_background`，再交给日期门和编辑门。
- 不能把背景伪装成严格主文；宽搜只负责扩大素材面。

### Stage 1：分类开放发现

## Discovery Modules

### Module：Batch0 家族资本生态开放发现

先跑 batch0 家族资本生态开放发现，再展开到人员、结构、传承、争议、投资等分类。不要只从 `family office` 字面词开局，也要覆盖 family capital、private wealth、wealth governance、family business governance、investment arm、tycoon family、business family、political dynasty、succession、trust、foundation、inheritance dispute 等语义。

### Module：人员与团队变动

围绕家办、多家办、私人银行 UHNW 团队、家族企业控股平台、CIO/CEO/Head of Family Office Services 等角色做日期锚定搜索。

### Module：诉讼、监管、丑闻和爆点

围绕 litigation、regulatory、lawsuit、fraud、sanction、inheritance dispute、divorce、trust dispute、family business feud 等风险词做开放搜索。敏感 claim 必须按证据政策处理。

## Stage 1 执行：LLM 语义发现

目标：先像研究员一样找候选，而不是像表格员一样扫域名。进入本阶段必须读取 `skills/candidate-discovery.md`，先生成结构化 discovery attempts，再按其中规则用 live web search 填写结果并生成候选地图。

`hard_news_core` 和 `research_observation_core` 是两层核心搜索 few-shot：

- A 层硬新闻：人事、家办/多家办/私人银行 UHNW 团队设立收购合并迁址、家族企业控制权/传承/董事会/股权/私有化、监管诉讼法院制裁调查合规整改、家办投资/JV/基金/直接投资/配置动作、区域家办中心政策税制招商豁免。
- B 层研究观察：家办治理、婚前协议/离婚风险/传承工具、SFO/MFO 监管框架/设立路径/信托基金会结构、AI/网络安全/数据权限/家族隐私/信托文件泄露、跨境税务/身份/架构选择、家办运营/内控/人才/服务商选择。

这两层不是限制；它们规定“必须覆盖这些意图”，不规定“只能搜这些 query”。

先生成 attempts：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi discovery-attempts \
  --run-id YYYY-MM-DD.global_fo_daily \
  --date YYYY-MM-DD \
  --date-text "June 16, 2026" \
  --date-text-alt "16 June 2026" \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.discovery.attempts.jsonl \
  --json
```

然后执行 live/open web search。`pending_live_search` 只是 discovery-attempts 的初始状态；required query sets 的核心 query 必须真实执行，并先把采用/剔除结果写成 `data/run_logs/YYYY-MM-DD.global_fo_daily.agent_open_search_results.jsonl`，再用 `foi record-open-search-results` 同时落成 raw results 和 discovery resolutions。正式日报不得只在上下文或 run_log 里说“搜过”。

repo-native 路径先用 `foi open-search` 生成 Codex 内置搜索要执行的 query 账本。默认 `provider=codex` 不调用 Firecrawl、不烧 Firecrawl credit；主 agent 必须用 Codex 自带搜索工具把 query 搜成 URL，再把 rows 补成 adopted/rejected URL 记录。只有显式传 `--provider firecrawl` 时才用 Firecrawl Search 做付费兜底。

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi open-search \
  --run-id YYYY-MM-DD.global_fo_daily \
  --date YYYY-MM-DD \
  --date-text "June 16, 2026" \
  --date-text-alt "16 June 2026" \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.agent_open_search_results.jsonl \
  --json
```

开放搜索要使用能从 query 发现 URL 的搜索能力，例如 `foi open-search`、Codex live search、Firecrawl Search、Google News RSS、Bing/Brave/Serp API 或人工浏览器搜索。`requests` 只能读取已知 URL/入口页，不能单独完成开放搜索；不要把 requests 配置源读取说成开放搜索。Firecrawl Search 可以用于批量 query 发现，但仍必须逐条保留 `query/result_count/adopt|reject/url/title/snippet/fetch_status/opened_url/notes`，不能用一段 research summary 代替 JSONL 账本。

Firecrawl Search 是付费兜底：除非用户明确允许或当前环境没有任何 Codex/browser/search API 可用，否则不要用它扩散开放搜索。正文读取可以继续用 Firecrawl scrape 作为 requests 失败兜底，但这和 query 阶段的 Firecrawl Search 是两件事。

开放搜索阶段不能只汇报“应该怎么搜”或停在 CLI help/计划。只要任务允许写入 run artifacts，就必须至少真实执行 required query sets 的核心 query 并落盘；如果当前代理没有可调用的 Codex/browser live search 工具，必须改用 Firecrawl Search API 或其他 query->URL 搜索 API 执行 query。若既不能调用搜索能力也不能落盘，必须明确标记为 `blocked/incomplete`，不得声称开放搜索完成，也不得进入 `candidate-map`。

`agent_open_search_results.jsonl` 每行至少包含：

```json
{"query":"...","query_set":"hard_news_core","decision":"adopt","result_count":5,"url":"https://...","title":"...","snippet":"...","published_at":"2026-07-06","opened_url":"https://...","follow_up_queries":["..."],"corroboration_status":"promoted"}
{"query":"...","query_set":"hard_news_core","decision":"reject","result_count":5,"url":"https://...","title":"...","rejection_reason":"日期不符或家办相关性不足"}
```

落盘命令：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi record-open-search-results \
  --run-id YYYY-MM-DD.global_fo_daily \
  --input data/run_logs/YYYY-MM-DD.global_fo_daily.agent_open_search_results.jsonl \
  --results-out data/raw/search_results/YYYY-MM-DD.global_fo_daily.open_search_results.jsonl \
  --resolutions-out data/run_logs/YYYY-MM-DD.global_fo_daily.discovery.resolutions.jsonl \
  --json
```

落盘后先跑开放搜索覆盖预检；REVISE 时不得进入 candidate-map/source-patrol/source-sweep，必须继续扩展配置外普通 web、官方源、一级媒体、区域本地源、公司公告、律所/税务/信托服务商：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi check-open-search-coverage \
  --input data/run_logs/YYYY-MM-DD.global_fo_daily.agent_open_search_results.jsonl \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.open_search_coverage.json \
  --json
```

然后用 `foi resolve-discovery-attempts` 回填为 `success_relevant`、`success_no_relevant`、`failed`、`blocked_paywall` 或 `not_machine_readable`，填写 `attempted/result_count/adopted_count/excluded_count/checked_url_or_search/failure_reason/notes`。非核心长尾 query 可以标为 `backlog_optional`，但必须写明原因；只在 run_log 写 batch 名不算完成。

回填示例：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi resolve-discovery-attempts \
  --attempts data/run_logs/YYYY-MM-DD.global_fo_daily.discovery.attempts.jsonl \
  --resolutions data/run_logs/YYYY-MM-DD.global_fo_daily.discovery.resolutions.jsonl \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.discovery.resolved_attempts.jsonl \
  --json
```

硬门：

- 没有候选地图，不许进入 source-patrol/source-sweep。
- 候选地图必须由 `foi candidate-map` 生成，并用 `foi check-discovery-depth` 检查；REVISE 时不许进入 source-patrol/source-sweep。
- 候选发现必须包含普通语义搜索、日期变体、语义扩展、主题定向和垂直源定向。
- 必须把 `configs/discovery_queries.yaml` 里的 query set 当成 Stage 1 seed，而不是 allowlist。至少覆盖 `hard_news_core`、`research_observation_core`、`freeform_open_sprint`、`private_wealth_macro_en`、`estate_tax_planning_en`、`regional_market_structure_en`、`institutional_research_en`、`private_banking_people_moves_en`、`family_office_events_en`，用于捕捉不直接写 family office 但影响家办配置、税务、传承、币种和市场准入的线索。
- Stage 1 目标至少形成 25 条 `candidate_map` 候选；少于 25 条时不得直接进入 source-patrol/source-sweep，必须继续扩散并记录为什么仍不足。
- 候选发现必须覆盖至少 8 组：家办本体/SFO/MFO，私人财富/UHNW/private banking，亚洲与中东金融中心/家办税制，外汇/资本市场准入/离岸交易/MSCI/跨境流动性，税务/信托/儿童账户/赠与/传承规划，家族企业控制权/继承/治理，慈善/基金会/影响力投资，诉讼/监管/争议/声誉风险。
- 每个 query 记录 result_count、采用/剔除理由。
- 交付前 `--discovery-attempts` 应指向 resolved discovery attempts。required query sets 必须达到质量门最低已执行覆盖；非核心 backlog 可保留为 `backlog_optional`，但不得把未搜索 query 写成成功。
- 不得只搜索配置源或只搜索 `family office` 字面词。

候选地图和深度门：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi candidate-map \
  --input data/raw/search_results/YYYY-MM-DD.global_fo_daily.open_search_results.jsonl \
  --date YYYY-MM-DD \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.candidate_map.jsonl \
  --json

PYTHONPATH=. .venv/bin/python -m tools.foi check-discovery-depth \
  --candidate-map data/run_logs/YYYY-MM-DD.global_fo_daily.candidate_map.jsonl \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.discovery_depth.json \
  --json
```

默认深度门要求至少 25 条候选、8 个 query set、8 个打开过的 URL、4 个二跳/补证、3 个配置外来源、5 个非 `family office` 字面 query、5 条有理由剔除记录，且 `freeform_open_sprint` 至少贡献 5 条候选，硬新闻层至少 3 条候选，研究观察层至少 2 条候选。它检查的是研究强度，不是最终日报质量。

最终质量门还会检查来源多样性：当可读项达到 6 条以上时，唯一来源域名至少 4 个，配置外可读来源域名至少 2 个，垂直家办/财富媒体占比不得超过 60%。Family Wealth Report、WealthBriefing 等可以使用，但不能霸榜；如果当天确实低产出，需要在 run_log 写清扩散和人工接受理由。

## Stage 2：二跳追证

目标：对候选逐条确认日期、来源和家办相关性。进入本阶段必须读取 `skills/second-hop-verification.md`，按其中规则从标题、实体、数字、地点和动作生成二跳 query。

每条主文候选必须补：

```text
follow_up_queries:
second_hop_queries:
corroboration_status:
corroboration_urls:
corroboration_notes:
```

`corroboration_status` 规则：

- `promoted`：二跳确认日期、主体和家办相关性，可以进入主文。
- `rejected`：日期、主体、来源或相关性不足，降级背景或剔除。
- `pending`：还没补证完，不得进入主文。

## Stage 3：source-patrol 逐源巡检审计

目标：真实读取配置源入口页/latest/news/insights/events 等页面，并受控跟进同域内容/栏目链接，防止漏掉高信号源，也防止“只生成 site:domain 日期 query 但没读网站”。source-patrol 在发现之后执行，不替代 Stage 1。

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi source-patrol \
  --run-id YYYY-MM-DD.global_fo_daily \
  --date YYYY-MM-DD \
  --date-text "June 16, 2026" \
  --out data/raw/search_results/YYYY-MM-DD.global_fo_daily.source_patrol.jsonl \
  --seen-out data/run_logs/YYYY-MM-DD.global_fo_daily.source_patrol.seen.jsonl \
  --attempts-out data/run_logs/YYYY-MM-DD.global_fo_daily.source_patrol.attempts.jsonl \
  --workers 8 \
  --json
```

执行要求：

- 默认覆盖 `configs/source_weights.yaml` 全量配置源。
- source-patrol 使用 `configs/source_fetch_routes.yaml` 热启动：已验证可读的 282 个源直接走 requests；近期 requests-only 基线验证为 403/429、SSL/TLS、超时或 JS 空壳的 72 个源直接走 Firecrawl 主入口一次；3 个 401/付费墙源仍走 requests，默认不消耗 Firecrawl。不要每次先全量 requests-only 再让失败源即时转 Firecrawl，也不要把 Firecrawl 源的 5 个默认入口直接扩成 5 次调用。
- 路由表不是永久结论。每次 attempts 都保留 `fetch_route/requests_attempted/firecrawl_used`；新的 requests 失败或 Firecrawl 失败需要进入下次周期性 requests-only 复测，再用 `foi build-source-fetch-routes` 更新路由。2026-07-10 全量基线是 279/354 可读、75 个 requests 失败，其中 72 个进入 Firecrawl 路由，3 个 401/付费墙保持 requests。
- 全量 354 源巡检不要使用过短 deadline。`--deadline-seconds 300` 曾导致 333 个源被写成 `source patrol deadline exceeded`，这不是 requests 覆盖失败。正式日报应不设短 deadline，或按 50-100 个域名分批跑后合并 artifacts；若出现大量 `deadline exceeded`，必须重跑或分批补跑，不能把它当成真实 source failure。
- 如果要节省 Firecrawl credit，先 requests-only 完成配置源巡检，再只对 requests 失败源用 Firecrawl `proxy=auto/enhanced`、较长 timeout/wait 兜底；兜底结果也要写入 attempts/seen/raw，而不是只写测试摘要。
- attempts JSONL 行数必须等于配置源数量。
- 每个配置源必须有 `attempted/status/entrypoints/pages_read/followed_links/items_seen/adopted_count/excluded_count/failure_reason`。
- `source_patrol.seen.jsonl` 必须保留每个入口页和二级跟进页实际看到的链接、标题、depth、parent_url、matched、candidate_link 和 match_reason，不能只交 items_seen 数字；`matched=true` 的栏目页只用于跟进和审计，只有 `candidate_link=true` 才能进入 raw candidates。
- 网络失败、403、超时、不可机器读取也必须记录为 `attempted=true` 和明确 `failure_reason`，不能静默当成无相关。
- `source patrol deadline exceeded` 是执行超时/调度失败，不是该源真实不可读；不得把 deadline exceeded 计入“requests 失败率”或作为完成依据。
- `source_patrol.jsonl` 产出的链接只是候选入口；进入正文前仍需日期、相关性和二跳追证。
- 正式交付前质量门必须读取 `--source-patrol-attempts`。

## Stage 3b：source-sweep 日期 query 兼容兜底

目标：作为 source-patrol 之外的日期 query 补充。source-sweep 不是真实逐源阅读，不得替代 source-patrol。

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi source-sweep \
  --run-id YYYY-MM-DD.global_fo_daily \
  --date-text "June 16, 2026" \
  --out data/raw/search_results/YYYY-MM-DD.global_fo_daily.source_sweep.jsonl \
  --run-log data/run_logs/YYYY-MM-DD.global_fo_daily.source_sweep.run_log.md \
  --attempts-out data/run_logs/YYYY-MM-DD.global_fo_daily.source_sweep.attempts.jsonl \
  --json
```

执行要求：

- 默认覆盖 `configs/source_weights.yaml` 全量配置源；默认覆盖 `configs/source_weights.yaml` 里的全部配置源，不要只执行 16 个垂直源。
- 只有用户明确要求窄扫时才使用 `--vertical-only`。
- attempts JSONL 行数必须等于 source-sweep query 数。
- 每个配置源必须有 `attempted/status/result_count/adopted_count/excluded_count/failure_reason`。
- 正式交付前不得留下未解释的 `pending_manual_search`。
- 配置外来源必须写入 manual results，并标记 `unconfigured_source` 或等价 boundary。
- source-sweep 的 resolved attempts 只能证明日期 query 兜底，不得作为配置源真实巡检完成依据。

逐源执行后写 `attempt_resolutions.jsonl`。每行必须有：

```jsonl
{"domain":"familywealthreport.com","status":"success_relevant","result_count":3,"adopted_count":1,"excluded_count":2,"checked_url_or_search":"site:familywealthreport.com \"June 16, 2026\"","top_results_seen":3,"evidence_url":"https://...","notes":"adopted target-date AI roadmap; rejected two old items","tool_source":"codex_live_search"}
{"domain":"sec.gov","status":"success_no_relevant","result_count":4,"adopted_count":0,"excluded_count":4,"checked_url_or_search":"site:sec.gov \"June 16, 2026\" \"family office\"","top_results_seen":4,"failure_reason":"top results were filings not connected to family office daily brief","tool_source":"codex_live_search"}
```

合并：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi resolve-attempts \
  --attempts data/run_logs/YYYY-MM-DD.global_fo_daily.source_sweep.attempts.jsonl \
  --resolutions data/run_logs/YYYY-MM-DD.global_fo_daily.attempt_resolutions.jsonl \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.source_sweep.resolved_attempts.jsonl \
  --json
```

`resolved_attempts` 必须 `pending=0`、`invalid=0` 才能交付。

resolved attempts 缺失、pending 未清零、invalid 未清零，均不得交付。

常见 attempt resolution 状态包括 `success_relevant`、`success_no_relevant`、`blocked_paywall`、`not_machine_readable`。

### Stage 4：配置外补漏和社交线索

只搜 source-sweep 列出的域名，没有配置外开放发现；这不算完成。不得把 `source-sweep` 当成搜索引擎。配置外开放发现必须记录普通 web query、实体追踪、date anchor、LinkedIn/社交线索追证、采用/剔除理由，并把可用来源标记为 `unconfigured_source` 或等价 boundary。

## Stage 4b：社交和 LinkedIn 线索

目标：用社交 watchlist 补漏，但不把社交当事实来源。

先运行：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi social-watchlist --json
```

再用 live search 至少搜 5 个 high/medium priority 账号：

```text
site:x.com/MrFamilyOffice "June 16, 2026"
site:x.com/WealthBriefing "June 16, 2026"
site:x.com/asianpvtbanker "June 16, 2026"
site:x.com/CampdenWealth "June 16, 2026"
site:x.com/BankerNews "June 16, 2026"
site:x.com/FOXexchange "June 16, 2026"
site:x.com/andsimpleco "June 16, 2026"
```

规则：

- 已运行 `foi social-watchlist`，并且至少记录 5 个 high/medium priority handle 的 site:x.com 查询。
- X/Twitter、LinkedIn、论坛只作 `social_signal_only`。
- 发现具体线索后，必须提取人物/机构/事件关键词继续找官方、公司公告、法院/监管或可信媒体。
- 未补证社交线索只能进 run_log，不得进主文。
- 没结果也要记录 query、result_count=0、剔除理由。
- 社交线索要做线索追证，并记录 `corroboration_status=promoted|rejected|pending`。

## Stage 5：候选链路和机器校验

把 Stage 0-4 采用的结果写成 raw JSONL，再进入工具链：

```text
raw search_results -> research-candidates -> validate-dates -> editorial-gate -> 正文缓存/抽取 -> check-brief-quality -> normalize-items -> write-items/report
```

候选评分、日期门和编辑门不依赖正文；它们只使用 `title/snippet/url/source_type/date_evidence/query/query_set` 等轻量字段做粗筛。正文抓取只服务于通过筛选后的写作、中文扩写、二跳复核和避免只看 snippet 写文章，不得把正文抓取前置成评分门。

命令：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi research-candidates \
  --input data/raw/search_results/YYYY-MM-DD.global_fo_daily.source_sweep.jsonl \
  --date YYYY-MM-DD \
  --out data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.candidates.jsonl

PYTHONPATH=. .venv/bin/python -m tools.foi validate-dates \
  --input data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.candidates.jsonl \
  --date YYYY-MM-DD \
  --out data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.validated_candidates.jsonl

PYTHONPATH=. .venv/bin/python -m tools.foi editorial-gate \
  --input data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.validated_candidates.jsonl \
  --out data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.gated_candidates.jsonl
```

重要：如果工具误分或误杀候选，研究员必须人工修正 gated candidates，但修正要写入 run_log：

- 自动分类错误，例如把 CREST 融资误归为诉讼监管，要修正 category。
- 研究观察类文章被当成 generic viewpoint，但它对家办治理/运营有直接价值，可以人工放入正文并标注 `main_type=research_observation`。
- 日期口径需要保留“目标日发布，但事件日较早”的说明。
- 人工修正后仍必须补中文字段、二跳字段和质量检查。

## Stage 5b：正文缓存和正文抽取

目标：后续要把每条资讯写成文章，因此通过候选筛选、准备进入写作/复核的 URL 必须形成统一正文缓存。无论 URL 来自 open search、source-patrol、source-sweep、Firecrawl fallback 还是普通 requests，写文章前都不得只保留 title/snippet。

先把通过筛选的 raw/gated URL 合并成一个输入 JSONL，然后抓取正文：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi fetch-articles \
  --run-id YYYY-MM-DD.global_fo_daily \
  --input data/raw/search_results/YYYY-MM-DD.global_fo_daily.gated_urls.jsonl \
  --out data/processed/articles/YYYY-MM-DD.global_fo_daily.fetch_manifest.jsonl \
  --html-dir data/raw/articles_html/YYYY-MM-DD.global_fo_daily \
  --cached-content data/run_logs/YYYY-MM-DD.global_fo_daily.source_patrol.seen.jsonl \
  --failures-out data/run_logs/YYYY-MM-DD.global_fo_daily.fetch_article.failures.jsonl \
  --json
```

再抽取正文文本：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi extract-articles \
  --run-id YYYY-MM-DD.global_fo_daily \
  --input data/processed/articles/YYYY-MM-DD.global_fo_daily.fetch_manifest.jsonl \
  --out data/processed/articles/YYYY-MM-DD.global_fo_daily.articles.jsonl \
  --text-dir data/processed/articles/YYYY-MM-DD.global_fo_daily.text \
  --failures-out data/run_logs/YYYY-MM-DD.global_fo_daily.extract_article.failures.jsonl \
  --min-text-length 500 \
  --json
```

执行要求：

- `fetch_manifest` 每条 URL 必须标注 `fetch_status/fetch_method/content_format/content_type/content_length/page_type/html_path/error`。只接受具体文章候选；主页、栏目/搜索页、PDF、二进制内容和超过 `--max-content-chars` 的页面必须写失败原因，不能伪装为正文。
- `fetch_method` 可以是 `cached_source_patrol`、`requests` 或 `firecrawl`；Firecrawl key 可从 `FIRECRAWL_API_KEY` 读取，也可显式传 `--firecrawl-api-key`。
- `content_format=markdown` 时，抽取器按 markdown 转正文；`content_format=html` 时按 HTML 抽正文。
- source-patrol 已经跟进并缓存过的 URL，优先复用 `source_patrol.seen.jsonl` 里格式已验证的 `content`（历史 `markdown` 字段只作兼容读取），避免重复抓取；缓存命中仍须校验 URL 类型、content type、文件头和大小。
- 正文抓取失败、正文过短、付费墙、403、不可机器读取都必须写 failures JSONL；不能在写文章时假装读过全文。
- `articles.jsonl` 必须输出 `paragraphs/paragraph_count/extractor/quality_status`，并在传入 `--text-dir` 时写 `clean_text_path`；`html_path` 保留原始抓取证据，`clean_text_path` 保留清洗后的可读正文。单篇飞书文档按 `paragraphs` 保持中文译文后紧接对应原文引用块。后续写文章、补中文 `what_happened_zh/why_it_matters_zh` 和二跳复核时，应优先引用这些正文段落，而不是只看搜索 snippet。

## 低产出补搜

如果 gated candidates 中少于 4 条严格主文，或少于 12 条可读资讯，不要直接写“当天信息少”。必须回到 `skills/candidate-discovery.md` 的低产出补搜模块，追加 booster，并记录在 run_log。

### Gate：低产出追加搜索

少于 4 条严格主文或少于 12 条可读资讯时，至少追加 `risk_litigation_booster`、人员变动 booster、传承治理 booster、配置外开放 web booster、社交/LinkedIn booster，并额外追加 `macro_market_structure_booster`、`estate_tax_planning_booster`、`institutional_research_booster`，把每轮 query/result_count/剔除理由写入 run_log。

最终报告目标至少提供 12 条可读资讯，但不能把背景或待复核线索伪装成严格当天主文。严格日期合格的正文放入 `今日严格正文`；不足部分放入 `配置环境与财富规划信号`、`近期背景动态`、`待复核线索`，并清楚标出 `strict_main_items`、`background_items`、`rejected_items` 和 `why_no_more_strict_items`。

默认情况下，低于 `--min-main-items`、`--min-readable-items` 或 `--min-candidate-items` 的日报必须 `REVISE`，不能只靠 run_log closure marker 放行。只有用户明确接受“低产出日报”时，才允许人工加 `--allow-low-output` 重跑质量门。

然后运行：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi check-brief-quality \
  --gated-candidates data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.gated_candidates.jsonl \
  --run-log data/run_logs/YYYY-MM-DD.global_fo_daily.source_sweep.run_log.md \
  --source-patrol-attempts data/run_logs/YYYY-MM-DD.global_fo_daily.source_patrol.attempts.jsonl \
  --source-patrol-seen data/run_logs/YYYY-MM-DD.global_fo_daily.source_patrol.seen.jsonl \
  --source-config configs/source_weights.yaml \
  --discovery-attempts data/run_logs/YYYY-MM-DD.global_fo_daily.discovery.attempts.jsonl \
  --min-source-patrol-attempts 1 \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.quality_check.json \
  --min-main-items 4 \
  --min-readable-items 12 \
  --min-candidate-items 25 \
  --json
```

`decision=REVISE` 不得交付。

## Quality Gates

跑 `foi check-brief-quality` 后，才允许生成报告和写库；只用 quality-checked gated candidates 生成日报、items 和 DB 记录。

## 评分与分类

每条候选按 0-10 粗打分：

| 维度 | 分值 | 说明 |
|---|---:|---|
| 家办相关性 | 0-3 | 是否直接涉及家办、多家办、SFO、MFO、富豪家族、家族企业治理 |
| 日期命中 | 0-2 | 目标日发布/公告/活动/发生；日期依据越硬越高 |
| 事件或洞察具体性 | 0-2 | 是否有明确主体、动作、金额、职务、规则、风险框架 |
| 新闻/情报价值 | 0-2 | 是否影响区域生态、合规、治理、投资、人才、传承 |
| 来源质量 | 0-1 | 官方/垂直媒体/可信媒体/专业机构优先 |

分类标签：

- `personnel_change`
- `family_office_structure`
- `family_business_succession`
- `family_dispute_inheritance`
- `governance`
- `litigation_regulatory`
- `scandal_reputation`
- `trust_estate_structure`
- `tax_residency_citizenship`
- `philanthropy_foundation`
- `ownership_control_change`
- `investment_allocation`
- `regional_migration`
- `industry_infrastructure`
- `background_signal`

建议正文：

- 7 分以上：主文。
- 6 分：可进主文或观察，取决于日期和相关性。
- 5 分：观察/背景。
- 3-4 分：保留在候选池供日期门和编辑门处理，通常只作弱背景或审计线索。
- 2 分以下：通常剔除。

## 证据和敏感信息

遵守 `docs/evidence-policy.md`：

- A：官方文件、法院记录、监管公告、上市公司公告。
- B：Reuters、Bloomberg、FT、WSJ、AP、高质量垂直媒体明确报道。
- C：多个独立可信媒体来源。
- D：单一普通来源或上下文不足。
- E：社交媒体、论坛、匿名、八卦。

诉讼、监管调查、欺诈、贿赂、制裁、家族纠纷、继承争议、私人生活传闻都必须使用限定语：

```text
据报道
诉状称
监管文件称
尚未独立确认
诉状主张不等于事实成立
```

D/E 级敏感内容不得写成确定事实。

## 中文正文要求

进入报告的候选必须补自然中文字段：

```text
title_zh:
what_happened_zh:
why_it_matters_zh:
```

如果原始候选是英文，必须按 `skills/cn-humanizer.md` 的翻译/改写模式处理。不要逐句硬翻，不要写“具有重要意义”“未来可期”这类空话。

日报正文格式以 `skills/daily-brief-format.md` 为准。每条主文必须包含：

```text
**要点**：
**为什么值得关注**：
**证据与日期**：
**来源**：
```

背景和降级线索必须写：

```text
**处理口径**：
```

## 输出 artifact

正式完成至少应有：

- `data/raw/search_results/<run_id>.source_patrol.jsonl`
- `data/raw/search_results/<run_id>.open_search_results.jsonl`
- `data/run_logs/<run_id>.candidate_map.jsonl`
- `data/run_logs/<run_id>.discovery_depth.json`
- `data/run_logs/<run_id>.discovery.attempts.jsonl`
- `data/run_logs/<run_id>.source_patrol.seen.jsonl`
- `data/run_logs/<run_id>.source_patrol.attempts.jsonl`
- `data/run_logs/<run_id>.source_sweep.run_log.md`
- `data/run_logs/<run_id>.source_sweep.attempts.jsonl`
- `data/run_logs/<run_id>.attempt_resolutions.jsonl`
- `data/run_logs/<run_id>.source_sweep.resolved_attempts.jsonl`
- `data/run_logs/<run_id>.quality_check.json`
- `data/raw/search_results/<run_id>.source_sweep.jsonl`
- `data/processed/research_briefs/<run_id>.candidates.jsonl`
- `data/processed/research_briefs/<run_id>.validated_candidates.jsonl`
- `data/processed/research_briefs/<run_id>.gated_candidates.jsonl`
- `data/processed/research_items/<run_id>.items.jsonl`
- `data/reports/daily/<run_id>.md`

入库任务还要运行 `write-items`，并核对 DB 写入数量。

## 交付前自审

交付前必须用 `skills/research-brief-review.md` 自审。最低放行条件：

| 检查项 | 要求 |
|---|---|
| LLM 发现 | 已先做语义发现，且不是从 source-sweep 开局 |
| discovery attempts | required query sets 已结构化记录并达到最低已执行覆盖；非核心 backlog 已标记 backlog_optional |
| candidate map / discovery depth | 候选地图存在；`check-discovery-depth` PASS；不能用 source-patrol seen 替代开放发现 |
| 日期 | 每条主文都有目标日发布/公告/活动/发生证据 |
| 正文类型 | 区分 hard_news 与 research_observation |
| source-patrol | 已真实逐源巡检配置源，attempts 行数覆盖配置源，且每行有 attempted/status/pages_read/followed_links/items_seen/adopted_count/excluded_count/failure_reason |
| source-sweep | 仅作为日期 query 兼容兜底；attempts/resolved_attempts 完整，pending=0、invalid=0 |
| 配置外发现 | 有普通 web query 和采用/剔除理由 |
| 社交线索 | 已运行 watchlist，至少 5 个账号 query，有 promoted/rejected 说明 |
| 二跳追证 | 每条主文都有 follow_up/second_hop 和 corroboration_status |
| 低产出 | 少于 4 条严格主文或少于 12 条可读资讯时已跑 booster 和宽召回扩展 |
| 信息量 | 最终报告目标至少 12 条可读资讯；不足 12 条时写明扩散完成和不足原因 |
| 质量门 | `check-brief-quality` decision=PASS |
| 中文 | 正文无英文摘要残留 |
| 来源 | 每条主文都有 URL 和证据等级 |
| 敏感内容 | 用限定语，不把指控写成事实 |

## 常见坑

- 让 source-sweep 先跑，导致配置源变成事实围栏。
- 用 source-sweep 代替 source-patrol，只有 site:domain 日期 query 清单，却没有真实读取配置源入口页。
- 只搜 `family office`，漏掉 SFO、family office sector、investment arm、wealth governance、family business governance。
- 把研究观察类文章全打成泛观点，漏掉 AI 安全、婚前协议、ADGM 架构、SFO 监管这种家办真正关心的内容。
- 把“目标日发布”误判为“目标日发生”，或反过来把目标日发布的好线索误杀。
- 自动候选分类错误但不人工修正。
- 只记录采用项，不记录剔除项。
- 有 X/Twitter 线索但没有补证就进正文。
- 质量检查 PASS 了但报告使用的不是修正后的 gated candidates。
