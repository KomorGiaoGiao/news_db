# 诉讼复核

当 event 或 claim 涉及诉讼、法院文件、调查、和解、判决或上诉时使用。

必须先读：

- `docs/evidence-policy.md`
- `skills/source-verification.md`

执行命令：

```bash
RUN_ID=${RUN_ID:-$(date +%F)-daily}
PYTHONPATH=. .venv/bin/python tools/verify_claim.py --run-id "$RUN_ID" --db data/intel.db --claim-status needs_human_review --out "data/review_queue/${RUN_ID}.litigation_review.md"
```

规则：

- 必须区分 filed、alleged、dismissed、settled、judgment、appeal、investigation 和 unknown。
- 诉状或起诉文件记录的是主张，不等于事实成立。
- 优先使用法院记录、监管公告和上市公司披露。
- 如果找不到最终判决或官方确认，必须明确说明。
- 高风险指控保留在 `claims`，并保持 `needs_human_review`。

必查字段：

- 管辖地和机构：法院、监管机构或执法机构。
- 当事方：原告、被告、调查对象或处罚对象。
- 当前状态：filed、alleged、dismissed、settled、judgment、appeal、investigation、unknown。
- 日期依据：起诉日、裁定日、处罚日、报道发布日期分别是什么。
- 金额和救济请求：如果只是 claim，必须标为 alleged。
- 是否有回应、否认、和解不承认责任等限定。

禁止行为：

- 不要把诉状指控写成已确认不当行为。
- 不要省略诉讼状态。
- 不要把媒体报道日期写成法院裁定日期。
- 不要在没有 docket/order/regulatory notice 时把案件状态写死。

必须输出：

- 诉讼 claim 数量。
- 每条 claim 的证据等级。
- 允许使用的措辞。
- 来源 URL 和 quote。

需要人工复核：

- 没有判决或官方确认的任何指控。
- 没有来源文件支撑的和解表述。
