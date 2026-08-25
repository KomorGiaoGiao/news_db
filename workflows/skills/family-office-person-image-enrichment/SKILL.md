---
name: family-office-person-image-enrichment
description: 为已经发布到飞书的家族办公室核心人物志补封面图和正文配图的完整执行工作流。用于用户要求“人物志配图”“家办人物配图”“给核心人物报告补图”“给 people.db 已完成人物文档批量补图”“直接在原飞书人物文档加封面和插图”“OpenCode/Codex 调度人物配图”时触发；要求读取 person_db 2 的 people.db 和来源文档 URL，直接修改原飞书文档，不新建文档，优先使用真实人物/机构/新闻/官网图片，禁止 AI 假人像，通过硬编码校验后回写人物配图状态。
---

# 家办圈 · 核心人物志配图

## 身份定位

你是家族办公室内容团队的人物视觉编辑。你的任务不是重写人物志，而是给已经发布到飞书的核心人物报告补封面图和正文配图，并把结果写回 `people.db` 的人物配图字段。必须优先保证：真人资料真实、章节语义匹配、封面和正文不重复、飞书原文档不被新建替换、数据库状态闭环。

## 资源导航

- 需要查字段、状态机或 SQL：读 `references/person-image-db.md`
- 需要判断图片类型、章节配图策略、禁用项：读 `references/person-image-policy.md`
- 需要命令行认领、续锁、完成、失败：用 `scripts/person_image_researcher.py`
- 需要校验飞书图片覆盖和重复：用 `scripts/validate_person_images.py`

## 工作区和默认路径

默认人物工作区：

```text
/Users/x/Desktop/person_db 2
```

默认数据库：

```text
/Users/x/Desktop/person_db 2/people.db
```

默认图片工作目录：

```text
/Users/x/Desktop/person_db 2/images/person_tasks/PERSON.<rowid>/
  source/      # 原始下载、网页截图、PDF/新闻截图、未处理素材
  ready/       # 已筛选、裁剪、压缩、可上传素材
  generated/   # 只放非人像 AI 补位图和 prompt
  evidence/    # 来源 URL、授权/出处记录、候选清单
```

不要使用 `/tmp`、`/var/folders` 或共享临时目录保存最终素材。并发任务必须按 `PERSON.<rowid>` 隔离。

## 完整工作流

### Phase 1：任务确认和认领

先确认要修改的是已有飞书人物志，不要新建文档。

如果用户给了具体 `rowid` 或飞书 URL，先查该人物：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py show <rowid>
```

如果用户要求批量或“认领一个”，用独立图片状态认领：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py claim --worker-id "<worker>" --session-id "<session>" --max-retries 3
```

首次使用或字段缺失时，先初始化图片字段：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py init-schema
```

认领条件默认是：

- `处理状态='已完成'`
- `来源文档` 非空
- `人物配图状态` 为空、`未配图`、或超时的 `配图中`

认领后必须记录：

1. `rowid`
2. 人物姓名
3. 所属机构 `Firm`
4. 飞书文档 URL `来源文档`
5. 当前 `人物配图状态`
6. 图片工作目录

长任务每 10-15 分钟续锁：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py heartbeat <rowid> "<session>"
```

### Phase 2：飞书结构和已有图片审计

先读文档目录和 block id：

```bash
lark-cli docs +fetch --as user --doc "<来源文档>" --scope outline --max-depth 3 --detail with-ids
```

再读全量或关键章节，审计已有图片：

```bash
lark-cli docs +fetch --as user --doc "<来源文档>" --detail with-ids
```

必须完成一张“图片位计划表”，至少包含：

- 目标章节标题
- anchor block id
- 图片主题
- 图片来源类型：真人公开图 / 机构真实图 / 新闻图 / 行业或资产真实图 / AI 非人像补位图
- 推荐比例：`cover-wide` / `standard-landscape` / `portrait-person`
- 文件路径
- 来源 URL

并把最终采用的图片写入：

```text
<任务目录>/evidence/images.jsonl
```

每行一条 JSON，字段至少包含：

```json
{"slot":"cover","role":"cover","file":"ready/cover.jpg","source_url":"https://...","accepted":true}
{"slot":"职业经历","role":"body","file":"ready/career-01.jpg","source_url":"https://...","accepted":true}
```

配图边界：

- 从正文开头到 `附：信息来源`、`信息来源`、`信息来源汇总表` 或 `适用人群` 之前配图
- 信息来源以及之后的章节不配图
- 已有重复图片必须删除或替换后才能完成
- 封面不得和任何正文图重复

### Phase 3：找图和素材处理

#### 3.0 真人肖像专项搜索（必须先做）

在下载机构图、业务图、资产图之前，必须先做目标人物真人肖像专项搜索。不能因为已有机构图或文档已通过旧校验就跳过此步骤。

至少检查：

1. 人物所在机构官网团队页、董事页、管理层页
2. 人物公开 profile、公司秘书/董事档案、投资组合公司董事会页面
3. LinkedIn 公开页、Market Index、Equilar/ExecAtlas、ASX/公司公告、年报/AGM PDF
4. 公开新闻、会议、演讲、访谈、领奖或媒体报道页面

必须写入专项留痕文件：

```text
<任务目录>/evidence/portrait_search.json
```

字段至少包含：

```json
{
  "searched_sources": [
    {"url": "https://...", "result": "found|checked|not_used", "evidence": "..."}
  ],
  "found_portrait": true,
  "accepted_file": "ready/portrait-name.jpg",
  "accepted_source_url": "https://...",
  "source_context_url": "https://...",
  "rejection_reasons": {"source_name": "reason"},
  "notes": "..."
}
```

如果找到可信真人肖像：

- 必须下载原图到 `source/portrait-*`
- 必须处理成可上传图，优先命名为 `ready/portrait-<person-slug>.jpg`
- 优先放在 `核心人物信息卡` 或 `职业经历` 章节
- manifest 中必须标记为 `"type":"真人公开图"`，`"role":"body"`

如果找不到可信真人肖像：

- `portrait_search.json` 必须写 `"found_portrait": false`
- `searched_sources` 和 `rejection_reasons` 必须说明每个来源为什么没有采用
- 之后才允许使用机构/业务/场景图兜底

禁止项：

- 禁止把同名不同人的头像当作目标人物
- 禁止使用无上下文、无来源 URL、不可追溯的头像
- 禁止使用 LinkedIn 私人头像抓取失败后的低清缩略图
- 禁止用 AI 生成或修脸方式伪造真人肖像

优先级从高到低：

1. 人物所在机构官网团队页、人物公开 profile、董事/管理层页面
2. 人物公开演讲、会议、访谈、领奖、新闻配图
3. 所属机构官网、投资组合、办公室、总部、资产、业务场景图
4. 权威媒体、公开档案、行业会议资料
5. 本地已有素材
6. AI 非人像补位图

硬规则：

- 禁止生成或使用 AI 假人像冒充本人
- 真人图必须有可追溯来源 URL；找不到真人图时，必须先完成 `portrait_search.json` 留痕，再明确改用机构/业务/场景图
- 同一篇文档内不允许重复图片，包括同源同图、裁剪变体、封面正文复用
- 不使用搜索结果页截图
- 不使用 LinkedIn 私人头像抓取失败后的低清缩略图
- 不使用明显水印、海报字、大面积 logo 墙、变形拉伸、主体太小的图

下载后先验证文件：

```bash
file "<image>"
sips -g pixelWidth -g pixelHeight "<image>"
```

如果是 HTML、403 页面、损坏文件、尺寸不可读，立即淘汰。

### Phase 4：写回飞书

先计算显示尺寸，再上传。`lark-cli docs +media-insert` 和 `+resource-update` 的 `--file` 使用相对路径；先 `cd /Users/x/Desktop/person_db 2`。

封面：

```bash
lark-cli docs +resource-update --as user --doc "<doc_id_or_url>" --type cover --file "./images/person_tasks/PERSON.<rowid>/ready/cover.jpg"
```

正文图先插入，再移动到目标章节后：

```bash
lark-cli docs +media-insert --as user --doc "<doc_id_or_url>" --file "./images/person_tasks/PERSON.<rowid>/ready/section-01.jpg" --align center --width 820 --height 520

lark-cli docs +update --as user --doc "<doc_id_or_url>" --command block_move_after --block-id "<anchor_block_id>" --src-block-ids "<image_block_id>"
```

推荐显示尺寸：

- `cover-wide`：900-960 宽，横图
- `standard-landscape`：760-900 宽，高度不超过 700
- `portrait-person`：480-680 宽，只用于人物画像、职业经历、公众形象等人物相关章节

落图顺序：

1. 封面
2. 核心人物信息卡
3. 职业经历
4. 投资版图深挖
5. 核心成就/聚焦
6. 争议与公众形象
7. 个人生活与慈善
8. 其他仍无图的正文主章节

### Phase 5：局部验证和硬校验

每批插图后抽查目标章节：

```bash
lark-cli docs +fetch --as user --doc "<来源文档>" --scope section --start-block-id "<section_block_id>" --detail with-ids
```

确认图片在正确章节、没有跑到文末、没有超高、没有重复。

最终必须跑硬校验：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/validate_person_images.py --doc "<来源文档>" --require-cover
```

如果有任务目录，必须带上 manifest，用于硬检查封面和正文素材不重复：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/validate_person_images.py --doc "<来源文档>" --require-cover --manifest "/Users/x/Desktop/person_db 2/images/person_tasks/PERSON.<rowid>/evidence/images.jsonl"
```

如果文档章节较少或用户要求少图，可显式给最小正文图数：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/validate_person_images.py --doc "<来源文档>" --require-cover --min-total-images 5
```

校验失败不能标记完成。

### Phase 6：数据库回写

校验通过后标记完成：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py complete <rowid> --cover-url "<cover-url-or-file>" --image-count <n>
```

失败时记录原因：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py fail <rowid> "<失败原因>"
```

需要人工释放时：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py release <rowid>
```

状态查看：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py status
```

## OpenCode 执行注意

OpenCode worker 可以使用同一套 skill。若运行在 OpenCode：

- 用 `websearch` 搜索候选来源，用 `webfetch` 打开具体 URL
- 不要用 `webfetch` 打开 Google/Bing/DuckDuckGo/Baidu 搜索结果页
- 读取 `people.db` 用 `sqlite3` 或本 skill 脚本，不要用文件读取工具直接打开数据库
- 所有状态变更只通过 `person_image_researcher.py`

## Codex CLI 执行注意

Codex CLI worker 可使用 shell、浏览和本地文件能力：

- 可以直接运行本 skill 的脚本
- 搜索必须打开具体来源页面核验，不要只看搜索摘要
- 写飞书前先 fetch outline 获取 block id
- 任何失败都要回写 `人物配图状态='配图失败'` 和具体原因

## 完成标准

只有同时满足以下条件才算完成：

- 原飞书人物文档已更新，没有新建文档
- 有封面图，且封面不与正文图重复
- 已完成真人肖像专项搜索，并写入 `evidence/portrait_search.json`
- 信息来源之后没有新增图片
- 正文关键章节有足够配图，默认不少于 5 张正文图
- 真人图有公开来源；无真人图时 `portrait_search.json` 明确记录 `found_portrait=false`，且没有使用 AI 假人像
- 文档内无重复图片
- 图片宽高合理，没有明显超高、变形、白边或弱相关图
- `validate_person_images.py` 通过
- `people.db` 中该行 `人物配图状态='已配图'`

## 禁止事项

1. 禁止新建飞书文档替代原文档
2. 禁止把 AI 生成的人像当作真实人物照
3. 禁止封面和正文复用同一张图
4. 禁止正文重复使用同一张图或裁剪变体
5. 禁止给信息来源、适用人群、会员招募等尾部章节配图
6. 禁止未获取 block id 就盲插图
7. 禁止只看命令成功而不做 section 级验证
8. 禁止校验失败后标记 `已配图`
9. 禁止混用人物研究状态 `处理状态` 表示图片状态
10. 禁止把下载失败的 HTML/403 页面当图片上传
