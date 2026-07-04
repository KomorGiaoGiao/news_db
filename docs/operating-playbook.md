# 运行手册

研究员式严格日报：

```bash
REPORT_DATE=$(date +%F) scripts/run_strict_daily.sh
```

配置源扫全：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi source-sweep \
  --run-id $(date +%F)-source-sweep \
  --date-text "$(date '+%B %-d, %Y')" \
  --out data/raw/search_results/$(date +%F).source_sweep.jsonl \
  --run-log data/run_logs/$(date +%F).source_sweep.run_log.md \
  --attempts-out data/run_logs/$(date +%F).source_sweep.attempts.jsonl \
  --json
```

X/Twitter watchlist：

```bash
PYTHONPATH=. .venv/bin/python -m tools.foi social-watchlist --json
```

免费路线优先从 watchlist 出发，用搜索引擎发现公开 X 链接，再用 FxTwitter 类工具读取已知 tweet URL。社交/平台信号只作为线索，不能不经补证直接写入日报主文。

敏感 claim 复核：

```bash
.venv/bin/foi review claims --run-id $(date +%F)-review --db data/intel.db --out data/review_queue/$(date +%F).claim_review.md --json
```

状态检查：

```bash
.venv/bin/foi status --db data/intel.db --json
```

本地自动化：

- `scripts/run_strict_daily.sh`：运行研究员式严格日报，脚本 stdout 追加到 `logs/`，研究运行记录写入 `data/run_logs/`。
- `configs/cron.example`：cron 示例。
- `configs/com.family-office-intel.daily.plist.example`：launchd 示例。

需要重点监控：

- `data/run_logs/` 是否记录 query、失败原因、采用/剔除理由和 attempts 覆盖证明。
- `data/reports/daily/` 是否生成目标日期日报。
- `data/intel.db` 的 `research_items` 数量和主文数量是否符合预期。

汇报时只汇报运行状态、数量、失败文件和复核队列路径。不要凭记忆补新闻事实。
