# 情报简报复核

> 在交付任何家族办公室资讯简报前使用。它是质量门，防止搜索结果堆砌、日期误判、敏感事实写错。

## 何时使用

在使用 `global-family-office-news-brief.md` 完成简报草稿后，发送给用户前进行一次自审。

## 复核原则

复核不是挑错姿态，而是保护输出质量。每个问题都必须具体、可定位、可修复。

## 检查清单

### 0. 可追踪性

- 是否存在 `data/run_logs/<run_id>.run_log.md` 或等价记录？
- `run_log` 是否列出 query、结果数、失败源、采用/剔除理由？
- 是否存在 `data/run_logs/<run_id>.discovery.attempts.jsonl` 和 resolved discovery attempts，且 required query sets 已执行覆盖；非核心长尾 pending 必须转成 `backlog_optional` 并写明原因，不得把未搜索 query 写成成功。
- raw search、candidates、validated candidates、items、report、DB 数量是否能对上？
- 是否存在 gated candidates，且 report、items、DB 都使用 gated candidates？
- 是否存在 `data/run_logs/<run_id>.quality_check.json`，且 `decision=PASS`？
- 是否存在 `data/run_logs/<run_id>.source_patrol.attempts.jsonl`，且每个配置源都有 attempted/status/pages_read/followed_links/items_seen/adopted_count/excluded_count/failure_reason？
- 是否存在 `data/run_logs/<run_id>.source_patrol.seen.jsonl`，能看到每个入口页和二级跟进页实际读到的 title/url/depth/parent_url/matched/candidate_link/match_reason？
- `foi check-brief-quality` 是否传入了 `--source-patrol-attempts`？
- source-patrol 是否没有被短 deadline 截断？若 attempts 中大量 `source patrol deadline exceeded`，是否已分批或无短 deadline 重跑，而不是把 deadline 当作真实源失败？
- 如果主文少于 4 条，是否已经补跑低产出 booster，并在 run_log 记录 query、结果数、采用/剔除理由？
- 每条主文是否有 `follow_up_queries` / `second_hop_queries` 和 `corroboration_status`？
- `date_eligible_for_daily_main` 和最终 `eligible_for_daily_main` 是否分开？
- 如果用了 manual web search、Codex live search、Firecrawl Search 或 RSS，是否把 adopted/rejected 结果落成 JSONL，而不是只写进最终报告？RSS 是否只是补充而非唯一开放搜索来源？

### 1. 日期准确性

- 每条信息是否标明 `目标日期发布/目标日期发生/背景线索/日期不清`？
- 是否跑过 `tools/validate_research_dates.py` 或等价日期校验？
- 主文和今日核心判断是否只使用 `eligible_for_daily_main=true` 的候选？
- 有没有把“搜索到”误写成“当天发生”？
- 背景线索是否被明确标注？
- 是否展示或保留了 `date_evidence` 和 `date_mismatch_reason`？

### 2. 家办相关性

- 是否直接涉及家族办公室、多家办、私人银行超高净值团队、富豪家族、家族企业治理？
- 如果只是普通金融/科技新闻，是否解释了为什么与家办生态相关？
- 是否删掉了弱相关 SEO 或泛泛观点文？
- 是否把配置源当成优先级而不是边界？配置外好线索不能因来源陌生直接丢掉。
- 是否把配置内弱文章误放进主文？来源优先级不能替代新闻价值判断。
- 是否有配置外开放发现记录？只搜 `source-sweep` 列出的域名不可放行；没有 `source-patrol` 真实逐源巡检也不可放行。
- 配置外 query 是否记录了结果数、采用/剔除理由和来源 boundary？
- 是否运行了 `foi social-watchlist` 并记录至少 5 个 high/medium priority X/Twitter handle 的 `site:x.com/<handle>` query？
- X/Twitter 结果是否仍标为 `social_signal_only`，没有未经补证进入主文？
- 每条具体 X/Twitter 线索是否继续搜索官方、公司公告、法院/监管或可信媒体补证？
- 被写入主文或 candidates 的社交线索是否有 `corroboration_status=promoted` 和补证 URL？

主文不得包含：

- 列表页、栏目页、监管索引页。
- 活动页、奖项页、排名页。
- 没有具体事件的市场观点。
- 产品营销、供应商合作稿，除非它改变了家办/财富平台结构且有独立价值。

### 3. 分类完整性

每条主文是否至少属于下列之一：

- 人员与团队变动
- 家办 / 家族企业结构变化
- 传承与治理
- 家族纠纷与继承争议
- 信托、税务与财富结构
- 税务居民、身份与跨境规划
- 慈善、基金会与影响力
- 诉讼、监管与争议
- 投资与配置动向
- 区域迁移与生态变化

### 4. 证据和来源

- 每条主文是否有 URL？
- 来源是否足以支持正文说法？
- 是否区分了官方来源、垂直媒体、一线媒体、普通媒体和弱来源？
- 是否避免复制长段版权文本？

### 5. 敏感内容

涉及诉讼、监管、欺诈、贿赂、制裁、继承争议、丑闻时：

- 是否用了“据报道”“诉状称”“尚未独立确认”等限定语？
- 是否没有把指控写成事实成立？
- 是否说明仍需官方/法院/监管确认？

### 6. 可读性

- 是否已经按 `skills/daily-brief-format.md` 检查最终 Markdown？
- 是否没有空栏目？没有内容的栏目应省略。
- 每条主文是否显式包含 `**要点**`、`**为什么值得关注**`、`**证据与日期**` 和 `**来源**`？
- 背景或降级线索是否只进入背景观察区：允许 `background_curated`，或普通 `background` 且 `score >= 5`、`date_status != unclear`、中文摘要完整、有来源 URL；是否显式包含 `**处理口径**`，而不是混入正式主文？
- 如果 run_log 里有强线索被日期不匹配、付费墙、社交未补证或旧案原因剔除，日报是否只收录符合背景门槛的观察项，而不是把降级清单整段倒进正文？
- 标题是否结构化，能表达判断，而不是只翻译原标题？
- 如果候选原文是英文，是否按 `skills/cn-humanizer.md` 翻译模式补了 `what_happened_zh` / `why_it_matters_zh`，而不是让报告直接复制英文摘要？
- 中文正文是否像人写的：少套话、少翻译腔，不用“具有重要意义”“未来可期”这类空话？
- 执行摘要是否总结主线，而不是复述目录或内部流程？

## 判定

| 情况 | 动作 |
|---|---|
| 来源缺失、日期误判、敏感事实写错 | 必须修正后再交付 |
| 分类不清、标题弱、解释不足 | 优先修正 |
| 正文残留英文摘要，或缺少自然中文 `*_zh` 字段 | 不可放行，先补中文 |
| 只有少量信息 | 不可直接放行；先跑低产出 booster 和 `foi check-brief-quality`，PASS 后再说明当天信息稀少 |
| 低于质量门数量阈值 | 默认不可放行；只有用户明确接受低产出日报时才可用 `--allow-low-output` |
| 没有 `data/run_logs/<run_id>.run_log.md` 或候选链路 | 不可放行，先补记录 |
| 主文含 background_signal 或营销/列表内容 | 降级后再交付 |
| `foi check-brief-quality` 返回 REVISE | 不可放行，先补搜、补证或降级 |
| 空栏目、缺少“要点/为什么值得关注/证据与日期”、0 主文却伪装成正式日报 | 不可放行，按 `daily-brief-format.md` 重写 |

## 输出内部复核格式

不要默认把复核表发给用户。内部使用：

```text
Decision: PASS / REVISE
Critical fixes:
- ...
Suggestions:
- ...
```
