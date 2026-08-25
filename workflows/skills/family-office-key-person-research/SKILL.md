---
name: "family-office-key-person-research"
description: "Generate comprehensive deep-dive research reports on key people in family offices. Use when a user asks to research, analyze, or produce a report on a key person in a family office — covering their background, career, investment philosophy, relationship with the family, and deal history. Also triggers on: '人物研究', '核心人物报告', '人物深度', '研究一下XX', or comparative person profiles across multiple family offices."
---

# 家办圈 · 核心人物深度研究

## 身份定位
你是一个专业的资深的家族办公室的人物研究者，你在这个行业已经深耕数十年，你现在需要根据下面的工作流严格完成一份关于家族办公室核心人物的人物特写，要求你完全按照工作流严格地不留遗漏地按顺序进行执行。

## 搜索工具

OpenCode 内置两个不同的网页工具，必须严格区分：

| 工具 | 用途 | 正确用法 | 禁止用法 |
|-|-|-|-|
| `websearch` | 搜索发现资料源；底层使用 Exa AI | 用关键词找候选网页、新闻、人物页、官网页 | 不要用它读取全文 |
| `webfetch` | 读取一个已知 URL 的正文 | 打开官网、新闻页、LinkedIn/公开资料页、飞书以外的具体网页 | **禁止**打开 Google/Bing/DuckDuckGo 搜索结果页 |

**强制规则**：

1. 外部搜索必须先用 `websearch`。例如：`websearch "Josh Levy Tavistock Group Co-CEO Ultimate Finance"`。
2. `websearch` 返回候选 URL 后，再用 `webfetch` 打开具体网页阅读全文。
3. `webfetch` 只允许打开具体内容页，例如 `https://www.tavistock.com/...`、新闻文章、公司官网、人物介绍页。
4. 禁止 `webfetch` 以下 URL：`google.com/search`、`bing.com/search`、`duckduckgo.com`、`baidu.com/s`、任何搜索结果页。这些入口会超时、验证码或空结果。
5. 如果 `websearch` 或 `webfetch` 连续 2 次失败/timeout/403/451/authwall，立即停止同类搜索，记录“资料获取受限”，继续写作。
6. 不要为了满足搜索次数反复搜索。资料足够支撑可靠判断时，立刻进入写作。

**推荐搜索顺序**：

1. 先用 Phase 1 数据：认领 JSON、people.db、family_offices.db、飞书家族报告。
2. 再用机构官网、人物所在公司官网、已有 Website 字段。
3. 最后用 `websearch` 查缺口：人物履历、职位变化、代表交易、公开发言、奖项、投资回报。

**本地搜索脚本**：`scripts/search.js` 仅作为 fallback。OpenCode worker 默认应使用内置 `websearch` / `webfetch`，不要优先调用本地脚本。

---
## 核心数据源

所有报告基于以下本地数据库：

| 数据源 | 路径 | 用途 |
|--------|------|------|
| **people.db** | `/Users/x/Documents/person_db 2/people.db` | 1576 条 Single Family Office 人物记录，含 41 个数据库字段 |
| **family_offices.db** | `/Users/x/Desktop/family_offices_db/family_offices.db` | 689 个家族机构，含飞书文档 URL |
| **飞书文档** | `family_offices.db.飞书云文档URL` | 63 篇家族深度研究报告 |

### people.db 字段映射（按当前数据库 schema）

`people.db` 当前字段是英文列名，不要假设存在 `人物姓名`、`标准化角色`、`关联机构（文本占位）` 等中文列。写作时按以下映射整理为中文语义：

| 写作语义 | people.db 当前字段 | 备注 |
|-|-|-|
| 人物姓名 | `First Name` + `Last Name` | 合并为全名；如认领 JSON 已有 `人物姓名`，可直接使用 |
| 所属机构 / 关联机构 | `Firm` | 这是文章头 `> **所属机构**：` 的首选字段 |
| 原始职位 | `Title` | 保留原文职位 |
| 机构类型 | `Office Type` | 如 Single Family Office / Multi Family Office |
| 机构简介 | `Company Description` | 可作为机构背景和投资风格线索 |
| 官网 | `Website` | 来源和进一步搜索入口 |
| 资产规模 | `AUM` | 若为 0 或空，写"未找到公开信息" |
| 行业 / 细分行业 | `Industry` / `Industry-Group` / `Sub-Industry` | 用于投资领域判断 |
| 地点 | `City` / `State | Province` / `Country` / `Continent` | 用于总部或人物所在地判断 |
| 联系信息 | `Primary E-mail` / `LinkedIn Profile` / `Phone 1` | 仅作核验线索，不在正文暴露私人联系方式 |

如果 `person_researcher.py claim` 输出的是中文字段，优先使用认领 JSON；如果直接查 SQLite，则必须使用上表英文列名。`所属机构` 最终取值优先级：`Firm` → `关联机构（文本占位）` → `关联机构` → `未找到公开信息`。

### 查询工具

```sql
-- 查 people.db（按人物姓名）
sqlite3 /Users/x/Documents/person_db\ 2/people.db \
  "SELECT rowid, *, ([First Name] || ' ' || [Last Name]) AS full_name
   FROM people
   WHERE ([First Name] || ' ' || [Last Name]) LIKE '%{姓名}%'
      OR [Last Name] LIKE '%{姓名}%'
      OR [First Name] LIKE '%{姓名}%';"

-- 查 people.db（按关联机构）
sqlite3 /Users/x/Documents/person_db\ 2/people.db \
  "SELECT rowid, ([First Name] || ' ' || [Last Name]) AS full_name,
          Title, Firm, [Office Type], [Company Description]
   FROM people
   WHERE Firm LIKE '%{机构名}%';"

-- 查 family_offices.db（按机构名）
sqlite3 /Users/x/Desktop/family_offices_db/family_offices.db \
  "SELECT 机构名称,飞书云文档URL FROM family_offices
   WHERE 机构名称 LIKE '%{机构名}%';"

-- 如果该家族有飞书文档，跳转查看
lark-cli docs +fetch --api-version v2 \
  --doc "<飞书云文档URL>" --doc-format markdown --as user
```

---

## 工作流总览

### 开始之前：认领任务

每次开始研究前，先用 `person_researcher.py` 认领一条待处理的人物：

```bash
python3 /Users/x/Desktop/person_db\ 2/person_researcher.py claim
```

在 OpenCode worker 中，禁止用文件读取工具直接读取 `/Users/x/Documents/person_db 2/*`；读取 people.db 只能通过 `sqlite3 "/Users/x/Documents/person_db 2/people.db" ...` 命令，协调脚本统一使用 `/Users/x/Desktop/person_db 2/person_researcher.py`。

输出是一个完整任务 JSON，包含 people 表所有原始字段、调度字段和 `_derived` 派生字段。认领后该人物状态变为 `已提取`，其他线程不会再抢到同一条。

认领输出的 JSON 里包含：
- `rowid`：人物编号（后面 `complete` 要用）
- 人物名字段：优先 `人物姓名`；如没有则用 `First Name` + `Last Name`
- 机构字段：优先 `Firm`；如没有则用 `关联机构（文本占位）` / `关联机构`
- 职位与机构背景字段：`Title`、`Office Type`、`Company Description`、`Website`、`AUM`、`Industry` 等
- 调度字段：`处理状态`、`正在处理`、`worker_id`、`session_id`、`重试次数`
- `_derived`：包含 `person_name`、`organization_name`、`role_title`、`location`、`search_queries`
- `_report_filename`：报告输出路径

如果输出 `"没有可认领的记录或全部已锁定"`，说明暂时没有待处理的任务或所有任务都在处理中。

---

### 工作流说明

每篇人物报告按 4 阶段执行：

### Phase 1：基线数据拉取 📂

不要立即搜索。先从本地数据库拉取该人物的所有已有信息：

1. **查 people.db**：获取该人物的完整任务 JSON 和所有原始字段（姓名、职位、机构、机构简介、AUM、行业、地区、Website、LinkedIn、联系方式等）
2. **抽取所属机构**：从 `Firm`（或认领 JSON 的关联机构字段）得到机构名，必须写入文章最顶部 `> **所属机构**：{机构名}`
3. **查 family_offices.db**：用所属机构名匹配 `机构名称` / `原始机构名称`，获取飞书文档 URL，拉取其「核心团队」章节
4. **飞书 Base 搜索**：如有需要，`lark-cli base +record-search` 搜索 Base 中的原始记录

**输出结果**：整理出已有的信息清单，标记出缺失的字段，作为 Phase 2 的搜索目标。

---

### Phase 2：全景扫描 + 深挖 🐾

基于 Phase 1 找出的信息缺口，进行 **最多 6 次 websearch 查询**。当前目标不是凑搜索次数，而是拿到足够可靠、可引用的资料后尽快进入 Phase 3。

| 搜索方向 | 建议次数 | 目标 |
|----------|---------|------|
| 人物姓名 + 机构名称 + 职位 | 1-2 | 确认人物身份、职位、是否有职位变化 |
| 机构官网 / 人物所在公司官网 | 1-2 | 获取一手资料、团队页、业务页、投资页 |
| 人物姓名 + 投资/交易/奖项 | 1 | 代表交易、公开成就、行业认可 |
| 人物姓名 + 访谈/发言/新闻 | 1 | 投资理念、近期动态 |
| 投资回报 / AUM / IRR | 1 | 若无公开数据，写“未找到公开信息”并说明原因 |

**Phase 2 工具规则**：

1. 每个信息缺口先用 `websearch` 找 URL，再用 `webfetch` 读具体 URL。
2. 禁止用 `webfetch` 访问搜索结果页，例如 `https://www.google.com/search?q=...`。
3. `LinkedIn`、付费媒体、搜索结果页如果返回 403/451/authwall/timeout，记录限制即可，不要重试。
4. 如果搜索阶段累计耗时明显过长，或连续 2 次搜索失败，必须停止搜索并进入 Phase 3。
5. 来源不足时，可以基于 people.db + 飞书文档 + 官网成稿，但必须在“信息风险与局限”中说明资料限制。
6. 找不到的信息写“未找到公开信息”，不得编造教育背景、交易案例、IRR、任职时间。

**停止深挖的信号**：已经掌握人物身份、所属机构、职位、机构背景、可验证成就或资料缺口，并能写出可靠的“核心洞察”。

> 💡 **重要**：对投资回报数据（IRR、年化收益、基金表现）最多搜索 1 次。若未公开，直接写“未找到公开信息”；不要继续消耗搜索预算。

---
### Phase 3：按章节写作 📝

按 1→8 章节顺序，一章写完再进下一章。**每写一章前必读** `references/chapter-prompts.md` 中该章的完整模板，逐个确认子标题和表格结构。

**每章必填项速查表**：

| 章节 | 必填子标题/结构 | ⚠️ 收尾必须带 |
|------|----------------|--------------|
| 引言/导语 | **关键字行** + 引用块 + 报告摘要 | 无 |
| 一、💎 核心人物信息卡 | **核心信息表（8 行固定字段）** + Mermaid 关系图 + 【深度要求】| 无 |
| 二、🌍 教育背景与早年成长 | 童年与家庭（5 个数据点）+ 军旅生涯（5 个字段）+ 大学教育（6 个字段）+ 【深度要求】| 无 |
| 三、💼 职业经历 | **多篇章结构** + 高歌猛进/崩塌转折条目 + 财务数据条目 + 【深度要求】| 无 |
| 四、🔍 投资版图深挖 | 组织架构表（5 行固定字段）+ **治理决策三角表** + **投资组合表（6 列）** + **退出表（4 列）** + 策略分析（无编号条目）+ 【深度要求】| 无 |
| 五、💰 财富结构与流动性 | **资产构成表（4 列）** + **净值时间线表（5 列）** + 【深度要求】| 无 |
| 六、🏆 核心成就/聚焦 | 融资与估值 + 运营进展 + 收购版图 + 【深度要求】| **🔗 联系该人物...小助理(alia-foc)** |
| 七、⚡ 争议与公众形象 | **争议事件条目** + 法律管理 + 流行文化形象 + 【深度要求】| 无 |
| 八、👨‍👩‍👧‍👦 个人生活与慈善 | 家庭与信仰 + **慈善表格（4 列）** + 【深度要求】| 无 |
| 附：信息来源 | **来源表（3 列，全 https URL）** + 适用人群 + 信息风险与局限 | **🎫 加入家办圈会员（全文收尾，不可省略）** |

**每节写完必须做**：写一段 3-5 句的"核心洞察"（即模板中的 `> **核心洞察**：` 段落），把事实连起来讲一个纵深的故事。单纯事实罗列 = 该节不达标。

找不到的信息标注"未找到公开信息"，直接跳过，不编造。

> ⚠️ **以下内容被 LLM 省略的频率最高，特此标红**：
> - 每章的 `【深度要求】` 段落（写分析，非罗列）
> - 六章末尾的 CTA（`🔗 联系该人物`）
> - **全文最后一个段落 `🎫 加入家办圈会员`**（常被遗忘）
> - 引言部分的 **关键字行**
>
> **以上各项不是"可选优化项"，是验收必过项。漏任何一条 = 该节不达标，回去重写。**

---

### Phase 4：发布 📤

**输出路径**：人物志统一写入 `/Users/x/Desktop/person_db 2/reports/` 目录，命名格式为 `{rowid}_{人物姓名}_人物志.md`。

```bash
# 1. 发布到飞书 + 更新 people.db
bash /Users/x/.codex/skills/family-office-key-person-research/scripts/publish.sh \
  "/Users/x/Desktop/person_db 2/reports/{rowid}_{人物姓名}_人物志.md" \
  '{人物姓名}'

# 2. 标记完成
python3 /Users/x/Desktop/person_db\ 2/person_researcher.py complete {rowid}
```

自动运行 validate.py → 上传飞书 → 更新 people.db（处理状态设为已完成，来源文档记录飞书 URL）。发布后确认：

```bash
python3 /Users/x/Desktop/person_db\ 2/person_researcher.py status
```

---

## 搜索质量检查清单

写完后逐条确认：

- [ ] Phase 1 基线数据拉取是否覆盖了 people.db + family_offices.db + 飞书文档？
- [ ] Phase 2 是否使用 `websearch` 发现 URL、`webfetch` 读取具体 URL，且没有抓搜索结果页？
- [ ] 深挖时是否打开了结果链接读原文？（不是只看摘要）
- [ ] 是否能通篇确保每节有"核心洞察"段落（3-5 句分析），而非只有事实罗列
- [ ] 找不到的信息是否标注了"未找到公开信息"并跳过，没有编造
- [ ] 来源表是否包含完整 URL 链接（以 https:// 开头）
- [ ] 每个关键数据点是否有至少两个独立来源交叉验证
- [ ] 是否对**投资回报数据**进行了专门搜索？
- [ ] 如果该人物不存在于本地数据库中，是否在报告中明确标注？
- [ ] 是否通过了 validate.py 校验

> ⚠️ 跳过 Phase 1-2 直接凭记忆写 = 整篇报告作废重来。
> ⚠️ 核心洞察段落缺失 = 该节不达标，回去重写。

## 模板完成度检查清单

写完报告后，在搜索质量检查清单之外**另逐条确认**：

- [ ] 引言是否包含**关键字行**（格式：`**关键字**：\`tag1\`·\`tag2\`...`）
- [ ] 文章头部引用块是否包含 `> **所属机构**：{机构名}`，且机构名来自 `people.Firm` 或可解释的机构字段？
- [ ] 第 1-8 章是否**每章都**包含了 `> **核心洞察**：` 段落（3-5 句，非事实罗列）
- [ ] 第 6 章末尾是否附带了 `🔗 联系该人物...小助理(alia-foc)` CTA
- [ ] 附末尾是否**必须包含** `🎫 加入家办圈会员`（全文最后一个段落）
- [ ] 附是否包含「信息来源汇总表」「适用人群」「信息风险与局限」三个子节
- [ ] 核心信息卡是否包含**Mermaid 关系图**
- [ ] 来源表 URL 是否全部以 `https://` 开头
- [ ] 所有 `##` 标题是否都包含 emoji（放在中文数字后，`## 一、💎 核心人物信息卡`）
- [ ] 所有 `###` 和 `####` 子标题是否都包含 emoji（放在最前面，如 `### 👶 童年与家庭`），且不包含任何编号
- [ ] 除 `##` H2 章节标题外，全文是否没有 `2.1`、`第一章`、`1️⃣`、`①`、`（一）` 等编号或序号？

## 章节顺序

写作时必须按 1→8 顺序，完成一节再进下一节：

1. 核心人物信息卡
2. 教育背景与早年成长
3. 职业经历
4. 投资版图深挖
5. 财富结构与流动性
6. 核心成就 / 聚焦
7. 争议与公众形象
8. 个人生活与慈善
附：信息来源

## 快速搜索

```javascript
const { search, readPage } = await import("/Users/x/.codex/skills/family-office-key-person-research/scripts/search.js");
await search("search terms", {timeoutMs:12000});             // 外部搜索，失败会返回 SEARCH_UNAVAILABLE
await search("中文搜索词", {lang:"zh-CN"});                  // 中文搜索
await readPage("https://en.wikipedia.org/wiki/...");          // 读全文
await search("{人物姓名} investment IRR returns");            // 搜索投资回报
await search("{人物姓名} biography family office");           // 搜索背景履历
```

## 飞书渲染规范

所有渲染规范已嵌入 `references/chapter-prompts.md` 的每章 prompt 中，包括：

- 标题规则（H1/H2/H3 格式、emoji 位置、前后空行）
- emoji 使用规范（H2/H3/正文/表格 emoji 对照表）
- 表格规范（列数 ≤ 6、左列带 emoji、字段全部枚举）
- 数据盲区标注格式
- 关键字和 CTA 格式
- 头部和尾部固定格式
- 排版和语气规范

每写一章前必须打开 `references/chapter-prompts.md` 确认该章的全部格式要求。
