# 事件抽取

当需要从相关网页文章中抽取结构化 event、claim 和 entity candidate 时使用。

必须先读：

- `schemas/event.schema.json`
- `schemas/claim.schema.json`
- `configs/event_types.yaml`

执行命令：

```bash
RUN_ID=${RUN_ID:-$(date +%F)-daily}
PYTHONPATH=. .venv/bin/python tools/extract_event.py --run-id "$RUN_ID" --input "data/processed/relevant_articles/${RUN_ID}.relevant_articles.jsonl" --events-out "data/processed/events/${RUN_ID}.events.jsonl" --claims-out "data/processed/claims/${RUN_ID}.claims.jsonl" --entities-out "data/processed/events/${RUN_ID}.entity_candidates.jsonl"
PYTHONPATH=. .venv/bin/python tools/validate_jsonl.py --schema schemas/event.schema.json --input "data/processed/events/${RUN_ID}.events.jsonl"
PYTHONPATH=. .venv/bin/python tools/validate_jsonl.py --schema schemas/claim.schema.json --input "data/processed/claims/${RUN_ID}.claims.jsonl"
```

边界：

- Event：具体交易、家办成立/关闭、所有权变动、诉讼状态、监管行动、制裁、破产等明确发展。
- Claim：指控、传闻、敏感私人事项、有争议说法、未经确认的诉讼主张。
- Background：观点文章、榜单、活动、产品营销、行业趋势、没有具体动作的材料。默认不抽 event；必要时只作为背景线索。

规则：

- 没有 source URL，就不能生成 event。
- 没有清晰事件时输出空。
- 多个不相关事件要拆开。
- 未知字段用 null 或空数组。
- 敏感 claim 必须和 confirmed event 分开。
- 诉讼信息必须保留状态：filed、alleged、dismissed、settled、judgment、appeal、investigation 或 unknown。

禁止行为：

- 不要创建没有来源 URL 的 event 或 claim。
- 不要添加文章外事实。
- 不要把诉讼指控写成已证实事实。
- 不要为了入库把普通观点、列表页、活动页、奖项页、产品营销稿硬抽成 event。
- 不要只因为文章来自高权重来源就生成 event。

必须输出：

- event 数量。
- claim 数量。
- entity candidate 数量。
- schema 校验结果。

需要人工复核：

- 所有敏感 claim。
- confidence 低于 0.5。
- 诉讼、监管、欺诈、贿赂、制裁、继承争议。
