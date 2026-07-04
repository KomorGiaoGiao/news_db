# 实体消歧

当需要合并、拆分或复核实体身份时使用。

必须先读：

- `configs/evidence_rules.yaml`
- `docs/evidence-policy.md`

主要命令：

```bash
PYTHONPATH=. .venv/bin/python -m pytest tests/test_entity_resolution.py
RUN_ID=${RUN_ID:-$(date +%F)-daily}
PYTHONPATH=. .venv/bin/python tools/dedupe_events.py --run-id "$RUN_ID" --input "data/processed/events/${RUN_ID}.scored_events.jsonl" --out "data/processed/events/${RUN_ID}.deduped_events.jsonl" --db data/intel.db --entity-candidates-out "data/processed/events/${RUN_ID}.dedupe_entity_candidates.jsonl" --entity-review-out "data/review_queue/${RUN_ID}.entity_review.jsonl"
```

规则：

- 同名不等于同一实体。
- 必须比较国家、行业、家族成员、公司注册上下文和来源事件。
- 只有在置信度足够且有来源支撑时才能合并。
- 合并前后状态必须写入 `audit_log`。
- 关键事实冲突时保留为不同实体。
- 新闻标题、搜索摘要、列表页不够支撑实体合并。
- 敏感 claim 中出现的人名/公司名只能创建低置信候选，不能自动绑定到既有实体。

禁止行为：

- 不要静默合并高风险冲突。
- 不要把 alias candidate 当作已确认身份。
- 不要因为同属一个家族姓氏就合并 family/person/company。

必须输出：

- 自动合并候选。
- alias 候选。
- 高风险复核记录。
- 实际合并的 audit 记录。

需要人工复核：

- 国家冲突。
- 实体类型冲突。
- 只有名称相似、没有其他佐证。
