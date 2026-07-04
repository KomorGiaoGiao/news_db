# 敏感 Claim 复核

> 处理高风险说法：诉讼、欺诈、贿赂、制裁、监管调查、继承争议、家族纠纷、私人生活传闻。

## 何时使用

使用：

- 用户要求复核某个指控、传闻、诉讼、监管调查或丑闻。
- pipeline 产生了 `review_status = needs_human_review` 的 claim。
- 报告中有 D/E 级敏感内容，准备对外使用前需要措辞。

不要使用：

- 普通投资、任命、迁址等非敏感事件。
- 已经有清晰官方公告且不涉及指控的事项。

## 预读文件

- `docs/evidence-policy.md`
- `configs/evidence_rules.yaml`
- `schemas/claim.schema.json`
- 诉讼相关内容再读 `skills/litigation-review.md`

## 判断矩阵

| 情况 | 状态 | 措辞 |
|---|---|---|
| 官方文件确认 | 可标 `confirmed` | “经官方来源确认” |
| 多个独立可信来源但无官方文件 | `partially_supported` | “多家媒体报道，仍待官方确认” |
| 单一媒体来源 | `unverified` | “据报道，尚未获得独立确认” |
| 来源互相冲突 | `contradicted` | “相关说法存在冲突，暂不建议发布为事实” |
| 社媒/匿名/八卦来源 | `unverified` / `do_not_publish` | “不建议发布” |

## 执行命令

```bash
RUN_ID=${RUN_ID:-$(date +%F)-claim-review}
PYTHONPATH=. .venv/bin/python tools/verify_claim.py \
  --run-id "$RUN_ID" \
  --db data/intel.db \
  --claim-status needs_human_review \
  --out "data/review_queue/${RUN_ID}.claim_review.md"
```

## 人工复核要求

必须复核：

- 所有 `review_status = needs_human_review` 的 claim。
- 所有诉讼、监管、欺诈、贿赂、制裁、继承争议。
- 所有涉及私人生活、亲属关系、婚姻纠纷的说法。
- 所有来源冲突的 claim。

## 状态优先于故事性

敏感内容先判状态，再写叙述：

- `alleged`：诉状、指控、被告否认或尚未审理。
- `investigation`：监管/执法调查中。
- `filed`：案件已提交，但未有实质裁决。
- `dismissed`：被驳回。
- `settled`：和解；不要暗示承认责任，除非文件写明。
- `judgment`：已有判决或处罚决定。
- `unknown`：状态不清，不能写成确定事实。

只有 `judgment`、明确监管处罚或官方确认，才可写成“已确认发生”。其他状态都必须使用限定语。

## 输出给用户

每条 claim 输出：

- claim 文本
- 证据等级
- 核验状态
- 是否禁止发布
- 来源 URL
- quote span 或证据摘录
- 建议中文措辞
- 还缺什么证据

## 反模式

- 不要在没有官方或强佐证时标 `confirmed`。
- 不要把诉状主张写成已证实事实。
- 不要为了简报好看省略限定语。
- 不要移除复核状态而不写审计记录。
- 不要把“争议很大/金额很大”当成证据强；爆点和证据等级分开判断。
