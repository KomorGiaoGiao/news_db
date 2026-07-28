# 日级去重审查：语义重复与封面重复

本文件约束 `dedupe` 工位。模型只审查**同一天、已完成写作**的候选清单，判断语义重复与封面重复；程序负责构建封面指纹、落盘决策、过滤后续 structure/publish，以及按决策重选封面。

## 0. 前置条件

1. 输入只来自本地 `slate.json`，不得搜索、不得打开 URL、不得调用 Firecrawl、不得改写正文。
2. 不得新增文章，不得发明 `item_id`。
3. 语义判断只能依据清单中的标题、快览、来源、分类、地区；不得靠常识补新闻事实。
4. 封面判断只能依据清单中的 `cover_image_url` / `cover_content_md5` / `cover_status`；不得描述或生成图片。

## 1. 输入

程序提供当天全部已写作文章的精简卡片：

```json
{
  "date": "YYYY-MM-DD",
  "items": [
    {
      "item_id": "article_...",
      "title_zh": "...",
      "quicklook_zh": "...",
      "source_name": "...",
      "source_url": "https://...",
      "category": "<11 类之一>",
      "region_tags": ["..."],
      "keywords": ["..."],
      "cover_status": "original_ready|no_metadata|metadata_unusable",
      "cover_image_url": "https://... or null",
      "cover_content_md5": "<md5 or null>"
    }
  ]
}
```

## 2. 输出

只写一个文件 `dedupe_decisions.json`，且必须是**单个 JSON 对象**（不是 JSONL）：

```json
{
  "date": "YYYY-MM-DD",
  "items": [
    {
      "item_id": "<原样返回>",
      "decision": "keep|suppress_semantic_duplicate",
      "primary_item_id": null,
      "semantic_reason": "<一句中文理由；keep 也可写为何独立>",
      "cover_action": "keep|regenerate",
      "cover_reason": "<一句中文理由>"
    }
  ]
}
```

## 3. 语义重复规则

把“同一事实事件、只是不同媒体转述/改写”判为语义重复。

应判重复的典型情形：
- 同一主体 + 同一动作 + 同一对象，仅来源或措辞不同（如巴菲特与盖茨基金会关系变化的多源报道）
- 同一监管文件/指引的多源解读，核心要求相同
- 明显转载、聚合站复述主稿

应保留为独立条目的情形：
- 同一主题但事实点不同（例如两条都谈私人银行，但是不同地区/不同名单）
- 相关但不构成同一事件（同日同人，另一笔独立交易）
- 榜单/名录系列中条目集合不同

处理方式：
1. 每个重复簇只保留 **1** 条 `decision=keep` 作为主稿。
2. 其余标记 `decision=suppress_semantic_duplicate`，且 `primary_item_id` 必须指向该簇主稿 `item_id`。
3. 主稿优先顺序（从高到低）：正式发布机关的法规、公告、裁判文书等一手原文 > 信息更完整的快览 > 更接近一手来源 > 标题更具体 > `item_id` 字典序更小。答记者问、地方转载、媒体报道与专业解读均不得替代正式公告正文作为主稿。
4. 被 suppress 的条目**不要**再为它单独保留“补充视角”；本系统日更画廊以不重复为先。

## 4. 封面重复规则

只审查**拟保留**条目（`keep`）之间的封面冲突。

应 `cover_action=regenerate` 的情形：
- 两条及以上 `keep` 条目的 `cover_content_md5` 相同且非空
- 两条及以上 `keep` 条目的 `cover_image_url` 完全相同且非空
- 封面明显是站群重复占位图，导致多卡视觉撞车（若 URL/hash 已显示撞车，按上两条处理）

处理方式：
1. 同一撞车组内只允许 **1** 条 `cover_action=keep`（优先信息量更高的主稿）。
2. 其余 keep 条目必须 `cover_action=regenerate`。
3. 已被 `suppress_semantic_duplicate` 的条目：`cover_action` 固定写 `keep`（不会发布，程序忽略其封面）。
4. `cover_status=no_metadata` 或 `metadata_unusable` 的 keep 条目：写 `cover_action=regenerate`，让程序走 Commons 兜底。

## 5. 硬限制

- `date` 必须与输入一致。
- `items` 必须覆盖输入全部 `item_id`，不多不少，且每个 `item_id` 仅一次。
- `decision` 只能是 `keep` 或 `suppress_semantic_duplicate`。
- `suppress_semantic_duplicate` 时 `primary_item_id` 必须是某个 `decision=keep` 的 `item_id`，且不能等于自身。
- `keep` 时 `primary_item_id` 必须为 `null`。
- `cover_action` 只能是 `keep` 或 `regenerate`。
- 若输入为空列表，输出 `items: []`。
- 不得输出 Markdown，不得输出解释性前后文，只写 JSON 文件。

## 6. 自检清单

写盘前确认：
1. 每个语义重复簇只有一个 keep 主稿。
2. 所有 suppress 都指向有效 keep。
3. 所有 keep 之间没有相同 `cover_content_md5` / `cover_image_url` 仍双双 `cover_action=keep`。
4. 字段集合严格符合上文 schema。
