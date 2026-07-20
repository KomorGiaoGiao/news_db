# 全球家办日报：新流程合同

唯一命令：

```bash
.venv/bin/python -m tools.foi run --date YYYY-MM-DD --model <model>
.venv/bin/python -m tools.foi publish --date YYYY-MM-DD
.venv/bin/python -m tools.foi status --date YYYY-MM-DD
```

单日期执行入口仍是 `foi run --date`。需要批量跑多个日期时，只允许由 `tools.daily_brief_scheduler` 作为父调度器并发调用该入口；它不得复制、跳过或改写七个阶段。父调度器负责日期级原子队列、进程组清理、日志心跳、指数退避和最多 3 次日期级重试。没有其它兼容入口、来源巡检、评分、证据等级或内部事件表路径。

## 外部节点失败边界

每一个外部节点都必须有有限等待与重试：Codex 搜索、审核、写作工位单次最长 5 分钟，最多 3 次；HTTP 单次最长 25 秒、Firecrawl 单次最长 55 秒，各最多 3 次；`lark-cli` 单次最长 120 秒，最多 3 次。三次失败必须落为该条明确失败回执或令当前阶段失败，不能无限等待、静默跳过或继续发布。

## 固定阶段

```text
discovery -> fetch -> review -> writing -> dedupe -> structure -> publish
```

1. `discovery`：默认执行 1 个独立搜索回合（可用 `foi run --search-rounds N` 覆盖），每轮默认 20 个 Codex 搜索工位（可用 `--search-workers` 覆盖）。每个工位必须返回至少 10 条、最多 20 条不同 URL，且使用程序固定的 `search_run`；每轮先单独去重并落盘，再做全局 URL 去重形成候选池。此阶段只收集 URL，不做相关性、采用或写作判断。
2. `fetch`：普通 HTTP 抓取失败时才用 Firecrawl。抓到页面不等于通过；程序抽取当前文章正文，拒绝正文缺失、付费墙在正文前中断、或正文和推荐流混合的页面。
3. `review`：模型仅基于通过正文门的本地文本，以 20 个并发工位逐篇确认发布日期严格等于目标日，并归入唯一一个 11 类分类，填地区和内容形态。日期必须来自正文可见日期或当前页面的 `datePublished`。每篇工位必须写一行通过或拒绝回执；空输出视为工位失败，不得静默当作不收录。
4. `writing`：模型只读取审核通过的文章正文，以 10 个并发工位逐篇严格执行 `single-brief-format.md` 的固定 JSON 和页面结构；每篇成功即落盘，重启时跳过已成功条目。
5. `dedupe`：程序先为当天全部详情稿构建 `slate.json`（含标题、快览、来源、封面 URL/内容指纹）；随后一个日级模型工位按 `slate-dedupe-format.md` 审查语义重复与封面冲突，输出 `dedupe_decisions.json`。语义重复只保留 1 条主稿，其余 `suppress_semantic_duplicate`；封面撞车或原文图不可用的保留条目标记 `cover_action=regenerate`。程序再强制执行封面指纹去重，并生成 `publish_queue.jsonl`。格式失败最多重试 3 次。
6. `structure`：模型只读取**去重后保留**的本地正文，以 10 个并发工位逐篇按 `event-structure-format.md` 抽取 0-3 个可统计事件及主体；输出 `event_structures.jsonl`。格式校验失败（如 item_id/source_url 未原样回填、枚举越界、行数不对）时，同一篇最多重试 3 次并带上具体错误回写；仍失败才记拒绝。程序在发布阶段对主体按规范化名称去重后写入“主体”表，并写入“可统计事件”表，回链资讯记录。
7. `publish`：程序先在 `资讯数据库` 下创建或复用当天日期节点 `YYYY.MM.DD`，再把每篇详情 Docx 挂到该日期节点下；同时按发布月份写入多维表格月表 `资讯-YY-MM`（例如 `2026-07-15` → `资讯-26-07`，缺失则按模板自动建表）。月表以 `原文URL` 作为幂等键，详情链接写入 `详情文档`。随后程序必须在该月表上创建或复用 `M/D` 画册视图（如 `7/15`；历史名 `YYYY.M.D 快览` 仍兼容）：类型固定为 gallery，封面固定为 `封面`，筛选固定为 `发布日期 = ExactDate(目标日期)`，并只显示 `标题、分类、主题标签、涉及地区、要点、详情文档、来源名称、原文URL、发布日期`。每张卡只能有一张可预览的图片。封面由程序决定：优先当前原文页面的 `og:image` / `twitter:image`，但必须先下载并确认是有效图片；缺失或下载为 `.bin`、非图片或失效资源时，只可用 Wikimedia Commons API 按分类、地区的固定词表寻找 CC 或公共领域的中性概念图。模型不得选图、不得生成图片，敏感类别只能用法院或公共建筑等中性意象；同一天的 Commons 封面不得重复；若 dedupe 标记 `cover_action=regenerate`，发布时跳过原文图并强制 Commons 换图。原图、Commons 来源、作者和许可只记在本地 `published.jsonl`，不新增公开表字段。

## 三个硬门

- `usable_body`：正文可连续阅读，且不是订阅墙、登录墙、搜索摘要或推荐流。
- `published_date`：必须严格等于任务日期；页面上其他组件日期不能冒充发布日期。
- `category`：必须是 11 类之一；无法实质归类的候选不进入写作。

开放搜索只能返回 URL；正文审核只能审核；写作只能写固定格式；去重审查只能基于本地 slate 判语义/封面冲突；结构抽取只能输出封闭词表事件/主体；发布只能同步去重后保留的本地文件、去重写入主体与可统计事件，并完成当天画册视图。没有任何节点可以拿缺失内容靠常识补齐，也不允许模型自行决定画册名称、筛选、封面或卡片字段。
