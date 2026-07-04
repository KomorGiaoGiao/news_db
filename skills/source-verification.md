# 来源核验

> 用更强来源校验 event 或 claim，并决定是否能提升证据等级。

## 何时使用

使用：

- 用户问“这条靠谱吗”“找官方来源”“补证”“把 D 级升上去”。
- event / claim 只有单一媒体来源，需要第二来源或官方文件。
- 敏感 claim 涉及诉讼、监管、欺诈、制裁、继承争议。

不要使用：

- 用户只是要初步新闻简报时，不要把每条都做深度补证。
- 没有明确 event / claim / source URL 时，先做研究或抽取。

## 证据优先级

1. 官方文件、法院文件、监管公告、上市公司公告。
2. 一线媒体：Reuters、Bloomberg、FT、WSJ、AP 等。
3. 多个相互独立的可信来源。
4. 单一普通媒体来源。
5. 社交媒体、论坛、匿名或八卦来源。

转载稿不算独立佐证。付费墙片段只能作为上下文，除非有授权全文。

## 执行命令

```bash
RUN_ID=${RUN_ID:-$(date +%F)-daily}
PYTHONPATH=. .venv/bin/python tools/score_source.py \
  --run-id "$RUN_ID" \
  --events "data/processed/events/${RUN_ID}.events.jsonl" \
  --claims "data/processed/claims/${RUN_ID}.claims.jsonl" \
  --events-out "data/processed/events/${RUN_ID}.scored_events.jsonl" \
  --claims-out "data/processed/claims/${RUN_ID}.scored_claims.jsonl"
```

官方来源 backfill：

```bash
PYTHONPATH=. .venv/bin/python tools/official_sources.py \
  --run-id "$RUN_ID" \
  --query "family office" \
  --events "data/processed/events/${RUN_ID}.deduped_events.jsonl" \
  --out "data/processed/events/${RUN_ID}.official_sources.jsonl" \
  --upgrades-out "data/processed/events/${RUN_ID}.evidence_upgrades.jsonl" \
  --dry-run
```

## 升级规则

- 有官方文件或法院/监管记录：可考虑 A。
- 一线媒体独家报道：通常 B，但敏感指控仍需谨慎措辞。
- 两个以上独立可信媒体：可考虑 C。
- 单一普通来源：保持 D。
- 社媒或匿名爆料：保持 E，并进入人工复核。

敏感事项升级必须保留 audit log。

## 独立性判断

下列不算第二独立来源：

- 同一新闻稿被多个网站转载。
- 同一媒体集团的镜像/区域站重复发布。
- 搜索结果摘要、站内列表页、社交转发。
- 只引用原报道而没有新增事实的聚合页。

下列可作为更强来源：

- 法院、监管、交易所、公司公告等原始文件。
- Reuters、Bloomberg、FT、WSJ、AP 等独立采写报道。
- 垂直媒体对同一事件的独立采访或新增细节。

找不到官方来源时，必须明确写“未找到官方来源”，不能静默升级。

## 输出给用户

每条事项输出：

- 当前证据等级
- 可升级到的等级
- 升级理由
- 来源 URL
- 是否仍需人工复核
- 允许使用的措辞

## 反模式

- 不要把转载稿当第二来源。
- 不要把诉状指控当事实成立。
- 不要因为媒体标题确定，就忽略正文限定语。
- 不要省略“未找到官方来源”。
- 不要用来源权重覆盖事实核验；高权重来源也可能只是在报道一项未决主张。
