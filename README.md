# Family Office Intel

全球家族办公室日报的单路径实现。

```bash
python -m tools.foi run --date 2026-07-08 --model gpt-5.4
python -m tools.foi publish --date 2026-07-08
python -m tools.foi status --date 2026-07-08
```

运行目录为 `data/daily_brief/YYYY-MM-DD/`：

- `discovery_urls.jsonl`：开放搜索得到的去重 URL
- `article_bodies.jsonl`：抓取结果和正文可用性判断
- `reviewed_articles.jsonl`：严格日期和 11 类审核通过的文章
- `detail_briefs.jsonl`：固定单篇详情稿
- `slate.json` / `dedupe_decisions.json` / `publish_queue.jsonl`：日级语义与封面去重审查
- `event_structures.jsonl`：可统计事件与主体抽取结果
- `published.jsonl`：飞书详情文档与资讯/主体/事件表的发布账本

发布时在 `资讯数据库` 下创建或复用 `YYYY.MM.DD` 日期节点，把单篇详情 Docx 挂到该节点下；资讯按月写入 `资讯-YY-MM` 多维表格（如 `资讯-26-07`，缺失自动建表）；主体按规范化名称去重写入“主体”表，可统计事件写入“可统计事件”表并尽量回链资讯；同时在对应月表维护 `M/D` 画册视图（如 `7/15`），按发布日期精确筛选当天资讯。

完整流程和硬门见 [skills/global-family-office-news-brief.md](skills/global-family-office-news-brief.md)。单篇详情格式见 [skills/single-brief-format.md](skills/single-brief-format.md)。事件/主体抽取格式见 [skills/event-structure-format.md](skills/event-structure-format.md)。日级去重审查见 [skills/slate-dedupe-format.md](skills/slate-dedupe-format.md)。
