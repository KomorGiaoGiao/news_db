# 全球家族办公室资讯简报

把指定日期的全球家族办公室、富豪家族、家族企业、私人财富和家族资本生态资讯，做成中文结构化研究简报。

核心原则：**LLM 先当研究员，工具后当审稿人和档案员**。先用 live web search 做语义发现，找出 10-20 条候选；再用 source-sweep、日期校验、证据规则和质量门做审计闭环。不要让配置源、pipeline 或关键词模板决定今天世界上发生了什么。

一句话定位：这不是“跑配置源日报”，而是“研究员式发现 + 机器可追溯审计”。配置源是兜底覆盖，不是搜索围栏；工具链是防漏和归档，不是发现主路径。

研究员式简报必须同时有分类开放发现、配置源覆盖和配置外搜索记录；先按分类开放发现，再用配置源兜底覆盖。

## 何时使用

使用：

- 用户指定日期或时间段，例如“找 6 月 16 号发生/发布的全球家族办公室资讯”。
- 用户要中文总结、结构化标题、今日判断、可追溯来源。
- 用户关心人员变动、家办平台、区域中心、传承治理、诉讼监管、丑闻风险、投资配置、家族企业控制权。
- 用户没有明确要求只查单一 claim。

不要使用：

- 用户只问某个 claim 是否可靠。用 `sensitive-claim-review.md` 或 `source-verification.md`。
- 用户要实体合并/消歧。用 `entity-resolution.md`。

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
LLM 语义发现 -> 候选地图 -> 二跳追证 -> source-sweep 兜底审计 -> 日期/编辑门 -> 质量检查 -> 中文日报/items/DB
```

错误顺序：

```text
source-sweep -> 自动候选 -> 自动报告 -> LLM 补洞
```

不要让 source-sweep 或 `source_weights.yaml` 抢在研究员发现前面。source-sweep 只回答“配置源有没有扫过、有没有漏掉”，不回答“今天有哪些家办资讯”。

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

### Stage 1：分类开放发现

## Discovery Modules

### Module：Batch0 家族资本生态开放发现

先跑 batch0 家族资本生态开放发现，再展开到人员、结构、传承、争议、投资等分类。不要只从 `family office` 字面词开局，也要覆盖 family capital、private wealth、wealth governance、family business governance、investment arm、tycoon family、business family、political dynasty、succession、trust、foundation、inheritance dispute 等语义。

### Module：人员与团队变动

围绕家办、多家办、私人银行 UHNW 团队、家族企业控股平台、CIO/CEO/Head of Family Office Services 等角色做日期锚定搜索。

### Module：诉讼、监管、丑闻和爆点

围绕 litigation、regulatory、lawsuit、fraud、sanction、inheritance dispute、divorce、trust dispute、family business feud 等风险词做开放搜索。敏感 claim 必须按证据政策处理。

## Stage 1：LLM 语义发现

目标：先像研究员一样找候选，而不是像表格员一样扫域名。进入本阶段必须读取 `skills/candidate-discovery.md`，按其中规则用 live web search 生成候选地图。

硬门：

- 没有候选地图，不许进入 source-sweep。
- 候选发现必须包含普通语义搜索、日期变体、语义扩展、主题定向和垂直源定向。
- 每个 query 记录 result_count、采用/剔除理由。
- 不得只搜索配置源或只搜索 `family office` 字面词。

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

### Stage 2：配置源兜底覆盖

## Stage 3：source-sweep 兜底审计

目标：证明配置源已覆盖，防止漏掉高信号源。source-sweep 在发现之后执行，不替代 Stage 1。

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

### Stage 3：配置外补漏和社交线索

只搜 source-sweep 列出的域名，没有配置外开放发现；这不算完成。不得把 `source-sweep` 当成搜索引擎。配置外开放发现必须记录普通 web query、实体追踪、date anchor、LinkedIn/社交线索追证、采用/剔除理由，并把可用来源标记为 `unconfigured_source` 或等价 boundary。

## Stage 4：社交和 LinkedIn 线索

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

把 Stage 1-4 采用的结果写成 raw JSONL，再进入工具链：

```text
raw search_results -> research-candidates -> validate-dates -> editorial-gate -> check-brief-quality -> normalize-items -> write-items/report
```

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

## 低产出补搜

如果 gated candidates 中少于 4 条主文，不要直接写“当天信息少”。必须回到 `skills/candidate-discovery.md` 的低产出补搜模块，追加 booster，并记录在 run_log。

### Gate：低产出追加搜索

少于 4 条主文时，至少追加 `risk_litigation_booster`、人员变动 booster、传承治理 booster、配置外开放 web booster、社交/LinkedIn booster，并把每轮 query/result_count/剔除理由写入 run_log。

然后运行：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi check-brief-quality \
  --gated-candidates data/processed/research_briefs/YYYY-MM-DD.global_fo_daily.gated_candidates.jsonl \
  --run-log data/run_logs/YYYY-MM-DD.global_fo_daily.source_sweep.run_log.md \
  --out data/run_logs/YYYY-MM-DD.global_fo_daily.quality_check.json \
  --min-main-items 4 \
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
- 4 分以下：通常剔除。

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
| 日期 | 每条主文都有目标日发布/公告/活动/发生证据 |
| 正文类型 | 区分 hard_news 与 research_observation |
| source-sweep | attempts/resolved_attempts 完整，pending=0、invalid=0 |
| 配置外发现 | 有普通 web query 和采用/剔除理由 |
| 社交线索 | 已运行 watchlist，至少 5 个账号 query，有 promoted/rejected 说明 |
| 二跳追证 | 每条主文都有 follow_up/second_hop 和 corroboration_status |
| 低产出 | 少于 4 条主文时已跑 booster |
| 质量门 | `check-brief-quality` decision=PASS |
| 中文 | 正文无英文摘要残留 |
| 来源 | 每条主文都有 URL 和证据等级 |
| 敏感内容 | 用限定语，不把指控写成事实 |

## 常见坑

- 让 source-sweep 先跑，导致配置源变成事实围栏。
- 只搜 `family office`，漏掉 SFO、family office sector、investment arm、wealth governance、family business governance。
- 把研究观察类文章全打成泛观点，漏掉 AI 安全、婚前协议、ADGM 架构、SFO 监管这种家办真正关心的内容。
- 把“目标日发布”误判为“目标日发生”，或反过来把目标日发布的好线索误杀。
- 自动候选分类错误但不人工修正。
- 只记录采用项，不记录剔除项。
- 有 X/Twitter 线索但没有补证就进正文。
- 质量检查 PASS 了但报告使用的不是修正后的 gated candidates。
