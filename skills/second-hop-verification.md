# 家办日报二跳追证

用于每日简报候选发现之后，确认候选能不能进正文。只有在 `global-family-office-news-brief.md` 要求 Stage 2，或某条线索需要补日期/主体/来源证据时读取本文件。

目标：第一跳找标题，第二跳找标题背后的实体、数字、来源和事实。不要继续泛搜 `site:source "{date}"`。

## 主文硬门

每条主文都必须有：

```json
{
  "follow_up_queries": ["..."],
  "second_hop_queries": ["..."],
  "corroboration_status": "promoted | rejected | pending",
  "corroboration_urls": ["https://..."],
  "corroboration_notes": "..."
}
```

状态规则：

- `promoted`：日期、主体、家办相关性已确认，可以进正文。
- `rejected`：日期、主体、来源或相关性不足，降级背景或剔除。
- `pending`：还没补证完，不得进正文。

## 二跳 query 生成规则

从候选里抽 5 类东西：标题、主体、数字、地点、动作。

```text
"[exact title]"
"[entity name]" "family office"
"[entity name]" "[number or amount]"
"[entity name]" "[location]" "[action]"
"[person name]" "[firm name]"
"[firm name]" announcement "family office"
"[case/family name]" lawsuit regulator filing
```

再按来源类型补官方/高可信源：

```text
site:mas.gov.sg "[entity]"
site:investhk.gov.hk "[entity]"
site:adgm.com "[entity]"
site:sec.gov "[entity]"
site:courtlistener.com "[entity]"
site:reuters.com "[entity]"
site:bloomberg.com "[entity]"
site:prnewswire.com "[entity]"
site:businesswire.com "[entity]"
```

## 日期确认

必须区分：

- 目标日发生或生效：`event_date`
- 目标日发布/报道/机构发文：`published_date`
- 目标日活动/公告/申报：`activity_date`
- URL 里的日期：`url_date`，只能弱证据

示例口径：

```text
6月16日媒体报道，MAS 框架 6月15日生效。
6月16日媒体报道，原始任命公告为 6月8日。
6月16日公司公告，交易仍待监管批准。
```

## 典型二跳模板

### 区域中心和招商数字

```text
"30 European family offices" "InvestHK"
"160 family office projects" "InvestHK"
"European family offices" "Hong Kong" "InvestHK"
site:investhk.gov.hk "family offices" "Europe"
```

若只能找到媒体转述、官方页不可得，可以进正文但证据等级保持 B/D；若页面打不开且没有片段证据，降级背景。

### 印尼家办中心

```text
"Indonesia" "family office sector"
"Indonesia" "family office" "global wealth"
"Indonesia" "family office" "WealthBriefingAsia"
site:antaranews.com "family office"
site:indonesia.go.id "family office"
```

重点确认是不是政策信号、媒体评论，还是具体官方公告。

### ADGM / 中东家办架构

```text
"ADGM" "family office" "FSRA"
"controlled activity" "family office" "ADGM"
site:adgm.com "family office"
site:forsters.co.uk "family office" "Abu Dhabi"
```

专业机构文章可作为 `research_observation`，但若没有官方二跳，证据等级不要拔太高。

### 投资臂 / 地产 JV

```text
"Potomac Investment Properties" "Gewirz family office"
"Rockpoint" "LCOR" "Potomac Investment Properties"
"Georgetown office-to-residential redevelopment"
site:rockpoint.com "Potomac Investment Properties"
site:prnewswire.com "302801670"
```

若公司公告或 PR Newswire 能确认日期和主体，通常可进硬新闻正文。

### 人员变动

```text
"Mark Tremblay" "Cresset" "Head of Family Office Services"
"Cresset" "Head of Family Office Services" "family office"
site:cressetcapital.com "Mark Tremblay"
site:familywealthreport.com "Cresset" "Head of Family Office Services"
```

如果目标日只是媒体报道而任命早于目标日，可以进正文，但必须写明报道日和原始任命日。

### 治理 / AI / 风险观察

```text
"Cyber-Safe AI Roadmap" "Family Offices"
"family office" "AI policy" "trust documents"
"Prenuptial Agreements as Wealth Governance"
"prenup" "family office leadership"
```

这类主文看的是实操价值，不要求有交易动作；但必须日期命中、家办本体相关、不是纯营销。

## 降级规则

以下情况降级为背景或观察，不进主文：

- 只有 URL 日期，没有可解析 published/event/activity date。
- 页面打不开，搜索片段也不足以支持核心事实。
- 只有社交媒体，没有官方/媒体/公司/法院/监管补证。
- 只是活动页、榜单页、泛观点、SEO 法律营销。
- 来源和标题都不直接指向家办/家族财富，只能弱相关。

降级也要写清楚原因：

```text
corroboration_status=rejected
corroboration_notes=official source not found; media page inaccessible; retained as background lead only
```
