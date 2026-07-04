# 失败恢复

所有工具都应保留 JSONL 中间文件，这样失败步骤可以单独重跑。

常用恢复命令：

```bash
.venv/bin/foi recover --run-id RUN_ID --db data/intel.db --mode release-locks --json
.venv/bin/foi recover --run-id RUN_ID --db data/intel.db --mode retry-failed --json
```

`pipeline_tasks` 中 `status = running` 且 `locked_at` 超过阈值的任务会被视为 stale lock。恢复动作必须更新任务状态，并写入 `audit_log`。
