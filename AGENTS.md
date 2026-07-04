# Family Office Intel

这是本项目给通用 agent 的唯一入口。处理本项目里的家族办公室情报任务前，先读本文件，再按用户意图选择对应 skill。

目标不是让 agent 机械跑脚本，而是让它在家族办公室情报任务中做到：会找、会筛、会追溯、会复核、会写给人看。

## 任务路由

| 用户意图 | 优先读取 |
|---|---|
| “今天/某天全球家办有什么新闻”“帮我找资讯并总结” | `skills/global-family-office-news-brief.md` |
| “跑每日扫描”“按框架跑一次”“入库”“生成日报” | `skills/global-family-office-news-brief.md` |
| “复核这条诉讼/丑闻/指控” | `skills/sensitive-claim-review.md`，必要时再读 `skills/litigation-review.md` |
| “给这个事件找官方来源/补证” | `skills/source-verification.md` |
| “这个人/公司是不是同一个实体” | `skills/entity-resolution.md` |

如需完整 skill 列表，读 `skills/INDEX.md`。

## 每日主线：研究员式简报

适用于用户要“找某天发生的全球家族办公室资讯”“总结一篇东西”“标题结构化”等任务。

必须：

1. 读取 `skills/global-family-office-news-brief.md`。
2. 使用 live web search 或用户指定来源检索。
3. 先按 batch0 家族资本生态开放发现，再按分类展开：batch0 必须覆盖显性家办、私人财富、富豪家族、商业家族、家族企业、继承人、控股变化、传承、纠纷、信托、丑闻、诉讼监管、慈善、投资和区域生态；不要只从 `family office` 字面词或配置源开局。
4. 再用 `foi source-sweep` 做配置源兜底覆盖，生成配置源日期扫全清单和 `attempts.jsonl`；不要把来源池当成牢笼。配置源负责补漏和审计，不负责决定世界上只有这些来源。
5. 必须有配置外开放发现记录：用 date anchor、分类 query、实体追踪、搜索引擎 `site:` 以外的普通 query、社交 watchlist 线索等方式找配置外来源。没有配置外结果也要记录 query、结果数和剔除理由。
6. 必须运行 `foi social-watchlist`，并用 Codex live search 搜索至少 5 个 high/medium priority X/Twitter 账号的 `site:x.com/<handle>` query；X 只作为 `social_signal_only`，不能直接当事实来源。发现线索后必须提取人物/机构/事件关键词继续搜官方、公司公告、法院/监管或可信媒体，记录 promoted/rejected 理由。
7. 按人员变动、家办/企业结构变动、传承、诉讼监管、争议丑闻、投资/配置动向分类。
8. 对每条信息标注来源、日期和证据强度。
9. 产出或维护 `data/run_logs/<run_id>.run_log.md` 和 `data/run_logs/*.attempts.jsonl`：记录 query、结果数、采用/剔除理由、失败源和降级原因。没有机器可查覆盖记录的研究任务不算完成。
10. 每条主文必须做二跳追证，记录 `follow_up_queries` / `second_hop_queries` 和 `corroboration_status`；少于 4 条主文时必须追加风险、人员、传承、配置外开放 web、社交/LinkedIn booster 搜索。
11. 交付前运行 `foi check-brief-quality`，并用 `skills/research-brief-review.md` 自审。
12. 用中文输出可读简报，而不是流水线日志。

本项目不再保留独立的“每日流水线日报”入口。每日任务统一走研究员式简报链路：live search / source sweep / candidates / 日期校验 / editorial gate / items / DB / 中文日报。

`tools/` 里的部分底层工具和数据库表仍可用于审计、恢复、复核和历史兼容，但不能把它们当成每日主产品，也不能把旧 pipeline 产物直接交给用户。

RSS、垂直源定向搜索和 manual web search 是当前默认发现路径。任何单一搜索源失败时，必须记录失败并降级到可用路径，不要让整份日报卡死在一个 source adapter 上。

## 证据和敏感信息规则

必须读取并遵守 `docs/evidence-policy.md`。

- A：官方文件、法院记录、监管公告、上市公司公告。
- B：Reuters、Bloomberg、FT、WSJ、AP 等高可信媒体。
- C：多个独立可信媒体来源。
- D：单一未确认报道。
- E：社交媒体、论坛、匿名爆料、八卦来源。

诉讼、监管调查、欺诈、贿赂、制裁、家族纠纷、继承争议、私人生活传闻，都必须作为敏感 claim 处理。没有官方文件或强佐证时，不得写成确定事实。

## 输出契约

面向用户的情报输出默认用中文，并且使用结构化标题。

推荐结构：

```markdown
# 总标题

## 今日核心判断

## 人员与团队变动

## 家族企业 / 家办结构变化

## 传承与治理

## 诉讼、监管与争议

## 投资与配置动向

## 值得继续跟踪的线索

## 来源
```

每条具体资讯都要有来源链接。对低可信或敏感内容，要明确写“据报道”“尚未独立确认”“诉状主张不等于事实成立”等限定语。

## 禁止行为

- 不要因为 `skills/` 里有 pipeline skill，就把所有任务都机械路由成 pipeline。
- 不要把测试数据、fixture 数据当正式情报。
- 不要把搜索结果列表直接当简报。
- 不要省略来源链接。
- 不要把 D/E 级敏感 claim 写成事实。
- 不要绕过登录墙、付费墙或反爬限制。
- 不要因为来源不在配置文件里就丢掉高质量线索；也不要因为来源在配置文件里就自动放进主文。
- 不要只搜索 `source_weights.yaml` 或 `source-sweep` 列出的域名；研究员式简报必须做配置外开放发现。
