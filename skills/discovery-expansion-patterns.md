# 家办日报发现扩散模式

用于候选发现阶段低召回、候选池偏窄、或某些栏目为空时。只有在 `candidate-discovery.md` 要求扩散，或日报主文少于 4 条、投资/治理/结构/区域/风险中缺两类以上时读取。

目标：激发 LLM 像研究员一样扩散搜索。这里固定的是搜索动作模式，不是固定来源或答案。

## 扩散循环

按这个循环跑，不要只堆关键词：

```text
1. 日期锚定泛搜
2. 角色词扩散
3. 动作词扩散
4. 发现实体后实体追踪
5. 按空栏目补搜
6. 配置外负向排除
7. 更新 candidate_map
```

每一轮都写入 run_log：query、result_count、adopted、excluded、notes。

## 1. 反向问法搜索

不要只搜 `family office + date`。搜“家办新闻通常怎么被写出来”。

```text
"serves family offices" "{date_text}"
"family office clients" "{date_text}"
"private wealth clients" "{date_text}"
"opens Zurich office" "family offices"
"serving family offices" "{date_text}"
"for family offices" "{date_text}" "announced"
"advises family offices" "{date_text}"
```

## 2. 角色词扩散

把家办扩到生态角色。

```text
"principal" "{date_text}" "family office"
"next generation" "{date_text}" "family enterprise"
"wealth owner" "{date_text}" "family"
"UHNW family" "{date_text}"
"family enterprise" "{date_text}" "succession"
"foundation" "{date_text}" "family office"
"trustee" "{date_text}" "family wealth"
"beneficial owner" "{date_text}" "family"
"investment office" "{date_text}" "family"
"holding company" "{date_text}" "family"
```

## 3. 动作词扩散

按事件动作找，而不是只按行业名找。

```text
"appoints" "family office" "{date_text}"
"hires" "family office" "{date_text}"
"opens office" "family offices" "{date_text}"
"launches fund" "family office" "{date_text}"
"leads round" "family office" "{date_text}"
"backs" "family office" "{date_text}"
"acquires shares" "Family Office LLC" "{date_text}"
"forms joint venture" "family office" "{date_text}"
"updates framework" "single family office" "{date_text}"
"issues guidance" "family office" "{date_text}"
```

## 4. 实体追踪

每发现一个具体实体，至少派生 3 个实体追踪 query。

模板：

```text
"[entity]" "family office"
"[entity]" "{date_text}"
"[entity]" "[action]"
"[entity]" "[amount_or_number]"
site:official-domain "[entity]"
```

示例：

```text
"Apeiron" "Enhanced Group"
"Christian Angermayer" "family office" "Enhanced Group"
"Enhanced Group" "50 million" "June 21, 2026"

"Stenger Family Office" "Alphabet"
"Stenger Family Office LLC" "GOOG"
"Stenger Family Office" "13F"

"Partners Capital" "Zurich office"
"Partners Capital" "family offices" "Switzerland"
"Partners Capital" "June 18, 2026"
```

## 5. 栏目缺口补搜

第一轮后检查空栏目。缺什么搜什么。

### 投资为空

```text
"family office" "leads round" "{date_text}"
"family office" "backs" "{date_text}"
"family office" "funding round" "{date_text}"
"family office" "acquires shares" "{date_text}"
"family office" "13F" "{date_text}"
"family office" "joint venture" "{date_text}"
```

### 治理为空

```text
"family office governance" "{date_text}"
"SFO vs MFO" "{date_text}"
"single family office" "multi-family office" "cost" "{date_text}"
"family office coordinator" "{date_text}"
"fractional family office" "{date_text}"
"family constitution" "{date_text}"
```

### 结构/区域为空

```text
"family office" "opens office" "{date_text}"
"family office" "Zurich" "{date_text}"
"family office" "Singapore" "{date_text}"
"family office" "Hong Kong" "{date_text}"
"family office" "Dubai" "{date_text}"
"family office" "Abu Dhabi" "{date_text}"
"family office" "Florida" "{date_text}"
"family office" "Form ADV" "{date_text}"
```

### 风险/运营为空

```text
"family office" "cybersecurity" "{date_text}"
"family office" "AI" "confidentiality" "{date_text}"
"family office" "CRE" "AI" "{date_text}"
"family office" "tax residency" "{date_text}"
"family office" "compliance" "{date_text}"
```

## 6. 配置外负向排除

当结果被少数垂直源垄断时，主动排除它们，逼搜索引擎找配置外来源。

```text
"family office" "{date_text}" -site:familywealthreport.com -site:wealthbriefing.com
"family office" "{date_text}" -site:asianinvestor.net
"family office governance" "{date_text}" -site:wealthbriefing.com
"family office" "AI" "{date_text}" -site:familywealthreport.com
"family office" "funding" "{date_text}" -site:prnewswire.com
```

## 放行条件

扩散后更新 candidate_map。若仍少于 4 条主文候选，必须在 run_log 写明：

```text
recall_expansion_completed: true
empty_categories:
queries_attempted:
why_no_more_candidates:
```

这样低产出可以 PASS，但不能静默低召回。
