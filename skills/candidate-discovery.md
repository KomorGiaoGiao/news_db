# 家办日报候选发现

用于每日简报的第一阶段：用 LLM/live web search 先找候选地图。只有在 `global-family-office-news-brief.md` 要求进入 Stage 1，或发现层低产出、明显漏项时才读取本文件。

目标：先像研究员一样打开搜索空间，生成 10-20 条候选。不要从 source-sweep、配置源列表或单一 `family office` 字面词开局。

## 候选地图硬门

Stage 1 结束前必须形成候选地图；没有候选地图，不许进入 source-sweep。

```text
candidate_id:
title:
url:
source_name:
source_type:
date_basis:
date_evidence:
category:
main_type: hard_news | research_observation | background | reject
why_family_office_relevant:
first_query:
next_queries:
needs_second_hop:
status: keep | observe | reject
notes:
```

最低要求：

- 目标 10-20 条候选；少于 10 条时记录补搜路径和仍不足的原因。
- 覆盖至少 6 类：人员、结构、区域、治理、风险、投资、传承、家族企业、慈善/基金会。
- 每个 query 记录 result_count、采用/剔除理由。
- 不得只用 `site:` query；不得只搜配置源；不得只搜 `family office`。

## 第一批普通语义搜索

把 `{date_text}` 替换成目标日期英文，例如 `June 16, 2026`；同时使用 `{date_text_alt}`，例如 `16 June 2026`。

```text
"family office" "{date_text}"
"family offices" "{date_text_alt}"
"single family office" "{date_text}"
"multi-family office" "{date_text}"
"family office sector" "{date_text}"
"family office services" "{date_text}"
"family office investment arm" "{date_text}"
"family office governance" "{date_text}"
"family office AI" "{date_text}"
"family office cybersecurity" "{date_text}"
"family office Hong Kong" "{date_text}"
"family office Singapore" "{date_text}"
"family office Indonesia" "{date_text}"
"family office Abu Dhabi" "{date_text}"
"family office Dubai" "{date_text}"
```

## 日期变体搜索

```text
"family office" "{date_text_alt}"
"family office" "Jun 16, 2026"
"family office" "2026/06/16"
"family office" "2026-06-16"
```

## 语义扩展搜索

真正有价值的家办情报不一定写 `family office`。

```text
"private wealth" "{date_text}" "family"
"UHNW" "{date_text}" "family"
"billionaire family" "{date_text}"
"business family" "{date_text}"
"family business governance" "{date_text}"
"family-controlled company" "{date_text}"
"family trust" "{date_text}"
"wealth governance" "{date_text}"
"succession planning" "family office" "{date_text}"
"investment arm" "family office" "{date_text}"
"single family office exemption" "{date_text}"
"family wealth" "AI" "{date_text}"
"family wealth" "prenup" "{date_text}"
```

## 主题定向搜索

```text
people_moves: "family office" appointment OR appoints OR hires OR joins "{date_text}"
structure: "family office" acquisition OR launch OR platform OR office "{date_text}"
regional: "family office" Singapore OR Hong Kong OR Dubai OR Abu Dhabi OR Indonesia "{date_text}"
governance: "family office" governance OR prenup OR trust OR succession "{date_text}"
risk: "family office" lawsuit OR regulatory OR cyber OR AI OR privacy "{date_text}"
investment: "family office" real estate OR JV OR private equity OR venture "{date_text}"
```

## 垂直源定向

垂直源 query 可以用 `site:`，但它是补充，不是围栏。

```text
site:familywealthreport.com "{date_text}" "family office"
site:wealthbriefing.com "{date_text}" "family office"
site:wealthbriefingasia.com "{date_text}" "family office"
site:hubbis.com "{date_text}" "family office"
site:asianprivatebanker.com "{date_text}" "family office"
site:privatebankerinternational.com "{date_text}" "family office"
site:familybusinessmagazine.com "{date_text}" "family"
site:ffipractitioner.org "{date_text}" "family office"
site:forsters.co.uk "{date_text}" "family office"
site:prnewswire.com "{date_text}" "family office"
site:businesswire.com "{date_text}" "family office"
```

## 研究观察类不要误杀

这些不是硬新闻，但日期命中且家办本体相关时，可以作为 `research_observation` 进入正文：

- SFO/MFO 监管框架、设立路径、牌照豁免。
- ADGM/DIFC/新加坡/香港等家办架构选择。
- 婚前协议、离婚风险、信托、继承、家族企业控制权。
- AI、网络安全、数据权限、家族隐私、信托文件泄露。
- 家办运营、内控、人才和服务商选择。

误杀信号：文章不是交易/任命，但标题和正文明确写 family office、family wealth、SFO、UHNW family，且有实操内容。此时保留为观察候选，交给二跳追证。

## 低产出补搜

如果候选少或 gated 主文少于 4 条，补这些 query，并把 batch 名写入 run_log：

```text
risk_litigation_booster:
"family office" lawsuit "{date_text}"
"billionaire family" lawsuit inheritance "{date_text}"
"family trust" dispute court "{date_text}"

people_moves_booster:
"private banker" "family office" "{date_text}"
"multi-family office" hires "{date_text}"
"family office services" appointment "{date_text}"

succession_governance_booster:
"family business" succession "{date_text}"
"family office governance" "{date_text}"
"wealth governance" "family office" "{date_text}"

unconfigured_open_web_booster:
"family office" "{date_text}" -site:familywealthreport.com -site:wealthbriefing.com
"investment arm" "family office" "{date_text}"
"family office" "AI" "{date_text}"

social_linkedin_booster:
site:x.com "family office" "{date_text}"
site:linkedin.com/posts "family office" "{date_text}"
```

如果补完后仍少于 4 条主文候选，或投资/治理/结构/区域/风险中缺两类以上，读取 `skills/discovery-expansion-patterns.md`，按扩散循环继续找。扩散后仍低产出可以 PASS，但必须在 run_log 写明 `recall_expansion_completed=true`、空栏目、已尝试 query 和为什么没有更多候选。

## 6.16 回归检查

当验证发现层质量时，用 2026-06-16 作为 gold set。应该尝试发现：

- 新加坡 SFO 新框架。
- 欧洲家办看香港。
- 印尼家办中心野心。
- ADGM 家办架构。
- FFI prenup/postnup 家办治理。
- Family Wealth Report AI/cyber roadmap。
- Gewirz/PIP 地产 JV。
- Cresset 家办服务负责人。

要求不是全部硬塞主文，而是：发现、日期口径、二跳、主文/降级判断都要可解释。
