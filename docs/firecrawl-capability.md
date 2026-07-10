# Firecrawl Cloud Scrape

## 架构

| 层 | 文件 | 用途 |
|---|---|---|
| **生产模块** | `tools/firecrawl.py` | 核心 scrape 逻辑（`firecrawl_scrape` / `firecrawl_batch` / `summarize_content`），供正式工具调用 |
| 测试脚本 | `tools/test_firecrawl_capability.py` | 针对已知 paywall/保护页面，测试 Firecrawl Cloud 能力 |
| 测试脚本 | `tools/bulk_firecrawl_test.py` | 批量抓取多个 URL，输出可读摘要 |

测试脚本 import 生产模块，不重复实现 scrape 逻辑。

## 环境变量

```bash
export FIRECRAWL_API_KEY="..."
# 可选：自定义 API 端点
export FIRECRAWL_API_URL="https://api.firecrawl.dev/v2/scrape"
```

Keep the API key in the environment; do not commit or log it.

## 生产模块用法（代码调用）

```python
from tools.firecrawl import firecrawl_scrape, firecrawl_batch

# 单页抓取
result = firecrawl_scrape(
    "https://example.com",
    api_key=os.environ["FIRECRAWL_API_KEY"],
    proxy="auto",
    country="US",
)

# 批量抓取
results = firecrawl_batch(
    ["https://example.com/a", "https://example.com/b"],
    api_key=os.environ["FIRECRAWL_API_KEY"],
    rate_limit_seconds=1.0,
)
```

## 测试脚本用法

### 单页能力测试（默认 paywall 页面集合）

```bash
.venv/bin/python -m tools.test_firecrawl_capability \
  --out data/run_logs/firecrawl_tests/YYYY-MM-DD.firecrawl_capability.auto.jsonl \
  --proxy auto \
  --country US
```

强制 enhanced 代理：

```bash
.venv/bin/python -m tools.test_firecrawl_capability \
  --out data/run_logs/firecrawl_tests/YYYY-MM-DD.firecrawl_capability.enhanced.jsonl \
  --proxy enhanced \
  --country US
```

### 批量抓取测试

```bash
# 命令行传 URL
.venv/bin/python -m tools.bulk_firecrawl_test \
  --api-key "$FIRECRAWL_API_KEY" \
  --out data/run_logs/firecrawl_tests/bulk_test.jsonl \
  https://example.com https://example.org

# 或从 stdin 读取
cat urls.txt | .venv/bin/python -m tools.bulk_firecrawl_test \
  --api-key "$FIRECRAWL_API_KEY" \
  --out data/run_logs/firecrawl_tests/bulk_test.jsonl
```

## 已知观察（2026-07-08 测试）

- Firecrawl Cloud 对 WSJ / FT / Bloomberg / Barron's 四个页面均返回 200。
- Bloomberg 从本地 robot 页面改善为可读的 Markets 页面。
- WSJ 返回带 paywall/bot 信号的页面外壳；作为公开外壳内容可用，不能获取订阅正文。
- `auto` 和 `enhanced` 代理模式在此小样本上表现等价。
