# 人物配图数据库和状态机

## 数据库

默认数据库：

```text
/Users/x/Desktop/person_db 2/people.db
```

默认表：

```text
people
```

已有核心字段：

| 字段 | 用途 |
|-|-|
| `rowid` | 人物任务 ID |
| `First Name` + `Last Name` | 人物姓名 |
| `Firm` | 所属机构 |
| `Title` | 职位 |
| `Office Type` | 机构类型 |
| `Website` | 机构官网或线索 |
| `LinkedIn Profile` | 公开资料线索，不直接当图片来源 |
| `处理状态` | 人物研究状态，不用于图片状态 |
| `来源文档` | 已发布人物志飞书 URL |

## 图片字段

`scripts/person_image_researcher.py init-schema` 会补齐：

| 字段 | 默认值 | 用途 |
|-|-|-|
| `人物配图状态` | `未配图` | `未配图` / `配图中` / `已配图` / `配图失败` / `待复核` |
| `人物配图开始时间` | 空 | 锁定开始时间 |
| `人物配图最近处理日期` | 空 | 完成、失败、续锁时间 |
| `人物配图worker_id` | 空 | 调度器 worker |
| `人物配图session_id` | 空 | CLI session |
| `人物封面图URL` | 空 | 封面来源或本地文件记录 |
| `人物正文图片数` | 0 | 正文图片数量 |
| `人物配图错误信息` | 空 | 失败原因 |
| `人物配图重试次数` | 0 | 配图重试次数 |

不要用人物研究字段 `处理状态` 表示图片工作是否完成。`处理状态='已完成'` 只说明人物志已经写作并发布。

## 推荐 SQL

查可配图文档：

```sql
SELECT rowid,
       "First Name" || ' ' || "Last Name" AS person_name,
       Firm,
       Title,
       来源文档,
       COALESCE(人物配图状态, '未配图') AS image_status
FROM people
WHERE 处理状态 = '已完成'
  AND 来源文档 IS NOT NULL
  AND 来源文档 <> ''
ORDER BY rowid
LIMIT 20;
```

查进行中：

```sql
SELECT rowid,
       "First Name" || ' ' || "Last Name" AS person_name,
       Firm,
       人物配图状态,
       人物配图开始时间,
       人物配图worker_id,
       人物配图session_id
FROM people
WHERE 人物配图状态 = '配图中'
ORDER BY 人物配图开始时间;
```

查失败：

```sql
SELECT rowid,
       "First Name" || ' ' || "Last Name" AS person_name,
       Firm,
       人物配图错误信息,
       人物配图重试次数
FROM people
WHERE 人物配图状态 = '配图失败'
ORDER BY 人物配图最近处理日期 DESC;
```

## 认领原则

可认领：

- `处理状态='已完成'`
- `来源文档` 非空
- `人物配图状态` 为空、`未配图`、`配图失败且重试次数未超限`
- 或 `人物配图状态='配图中'` 且超过锁定超时时间

不可认领：

- 人物研究还没完成
- 没有飞书 URL
- 已经 `已配图`
- 正在被未超时 worker 处理

## 完成原则

完成前必须：

1. 飞书封面已设置
2. 正文图片数量达到要求
3. 无重复图片
4. 信息来源之后无图片
5. `validate_person_images.py` 通过

然后才运行：

```bash
python3 /Users/x/.codex/skills/family-office-person-image-enrichment/scripts/person_image_researcher.py complete <rowid> --cover-url "<cover>" --image-count <n>
```
