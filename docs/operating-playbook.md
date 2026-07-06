# 运行手册

研究员式日报必须按 `AGENTS.md` 和 `skills/global-family-office-news-brief.md` 执行；本项目不再提供一键旧日报脚本。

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

敏感 claim 复核必须在当前 `research_items` 链路内依据 `docs/evidence-policy.md` 做限定语、证据等级和二跳追证记录；旧 `foi review claims` 入口已移除。

状态检查：

```bash
.venv/bin/foi status --db data/intel.db --json
```

本地自动化：

- `configs/cron.example`：仅保留人工研究提醒示例，不再调用旧日报脚本。
- `configs/com.family-office-intel.daily.plist.example`：仅保留人工研究提醒示例，不再调用旧日报脚本。

需要重点监控：

- `data/run_logs/` 是否记录 query、失败原因、采用/剔除理由和 attempts 覆盖证明。
- `data/reports/daily/` 是否生成目标日期日报。
- `data/intel.db` 的 `research_items` 数量和主文数量是否符合预期。

汇报时只汇报运行状态、数量、失败文件和复核队列路径。不要凭记忆补新闻事实。
