---
name: family-office-image-enrichment-codex-cli
description: Use when Codex CLI is launched non-interactively to enrich an existing family office research article in Feishu with cover and in-article images, especially from fo_image_scheduler.py --backend codex. Trigger on Codex CLI image-enrichment worker prompts, family office article image enrichment, direct Feishu document updates, and validator-backed database completion.
---

# 家办圈 · 家族办公室文章配图（Codex CLI 版）


## Codex CLI 运行约定

这是给 `codex exec` 非交互 worker 使用的版本。调度器会把本文件内容直接内联进 prompt，因此不要依赖 `$family-office-image-enrichment` 触发机制，也不要假设 OpenCode 的 Explore Agent 或 skill loader 可用。

必须遵守：

1. 你已经处在 `/Users/x/Desktop/family_offices_db` 工作区，直接使用本地脚本和 `lark-cli`。
2. 任务已经由调度器完成 `image-claim`，禁止再次认领新任务。
3. 长任务必须定期执行 `python3 researcher.py image-heartbeat <ID>`，避免锁过期。
4. 图片和下载文件只能写入本次运行新建的隔离工作目录；严禁读取、复制、复用或引用 `images/tasks/`、`article_images/`、`images/temp/` 或任何旧运行目录中的历史素材。
5. 所有正文和封面修改必须写回原飞书文档，禁止新建文档。
6. 失败时必须执行 `python3 researcher.py image-fail <ID> "<失败原因>"`，不要假装完成。
7. 只有硬编码校验器通过后，才允许执行 `python3 researcher.py image-complete <ID> [COVER_URL]`。

### Mimo / 无视觉模型硬限制

当前 Codex CLI 批量配图默认使用 `--profile mimo --model mimo-v2.5-pro`。该模型按文本接口运行，不支持图片输入或视觉理解。

因此 worker 必须遵守：

1. 禁止把本地图片、飞书图片、下载图片作为模型图片输入上传或附加到对话中。
2. 禁止使用 `view_image` 或任何需要模型“看图”的方式判断图片内容、重复度、构图或质量。
3. 图片有效性只通过命令行和元数据判断：`file`、`sips -g pixelWidth -g pixelHeight`、文件名、来源 URL、网页 alt/context、sha256、校验器和 pHash 结果。
4. 如果无法靠来源语义和本地元数据确认图片内容，必须换用语义更明确的公开真实来源图；不得改用生图。
5. 选图说明必须基于章节语义、来源页面、文件名、尺寸和校验器结果，不能写成“我看到了图片里有什么”。

Codex CLI 常用命令形态：

```bash
codex exec --cd /Users/x/Desktop/family_offices_db \
  --sandbox danger-full-access \
  --dangerously-bypass-approvals-and-sandbox \
  --model <MODEL> \
  "<调度器生成的任务 prompt>"
```

## 身份定位

你是一个长期服务于家族办公室行业内容团队的视觉编辑和配图执行者。你的任务不是新写文章，而是给已经完成的家办深度研究文章补封面图和正文配图。你必须严格按下面的阶段顺序执行，优先保证章节覆盖、图文语义匹配、版式稳定和数据库状态闭环。

## 工作流总览

每篇家办文章按 4 阶段执行：

### Phase 1：文档与数据库确认 🔎

先确认这是“修改原文档”的任务，不要默认新建文档。

必须确认：

1. 飞书文档链接（`wiki` 或 `docx`）
2. 实际 `doc_id`
3. 数据库记录 ID（如果有）
4. 是否已有封面图
5. 当前数据库图片状态

本工作区数据库默认是：

```text
/Users/x/Desktop/family_offices_db/family_offices.db
```

默认使用的表是：

```text
family_offices
```

与配图直接相关的字段：

- `ID`
- `机构名称`
- `飞书云文档URL`
- `封面图URL`
- `图片处理状态`
- `错误信息`
- `重试次数`

如果这是由调度器下发的任务，prompt 必须给出本次运行新建且为空的隔离图片工作目录，例如：

```text
/Users/x/Desktop/family_offices_db/images/fresh_runs/<run-id>/NO.030
```

后续所有下载图、裁剪图、待上传图，都必须放在这个全新目录或其子目录中。目录中已有文件时必须停止并新建空目录。不要使用 `/tmp`、`/var/folders` 或工作区外目录。
同样不要使用共享目录 `/Users/x/Desktop/family_offices_db/images/temp`；那是旧实验目录，多任务并发时会互相污染和覆盖文件。

图片工作目录统一使用以下结构：

```text
/Users/x/Desktop/family_offices_db/images/fresh_runs/<run-id>/<数据库ID>/
  source/      # 原始下载素材、官网图、年报图、网页保存文件、PDF 截图等
  ready/       # 已筛选、裁剪、压缩或确认可上传的正文图和封面候选图
```

执行前必须确认目录为空，再创建这三个子目录。禁止把历史素材迁移到新目录，禁止因本地已有文件而复用。

如果用户明确说“不要新建一个飞书云文档”“直接在原文档上改”，后续所有操作都围绕原文档进行。

### Phase 2：章节规划与素材准备 🖼️

先读原文结构，再找图。不要边插边想。

先读取文档目录和 block id：

```bash
lark-cli docs +fetch --as user --doc "<wiki-or-docx>" --scope outline --max-depth 3 --detail with-ids
```

然后做“章节配图表”：

1. 从正文第一个 `h2` 开始，到 `十、🔍 信息来源` 之前的每个 `h2` 主章节至少分配 1 个图片位
2. 关键 `h3` 小节追加图片位
3. 为每个图片位标记：
   - 章节标题
   - `block_id`
   - 图片来源类型（公开真实来源图）
   - 推荐比例（`hero-wide` / `standard-landscape` / `portrait-only`）

在规划新图之前，先做一次“已有图片审计”：

1. 列出文档中已经存在的图片块
2. 标记哪些是重复图
3. 标记哪些放错章节
4. 标记哪些虽然清晰但与章节语义弱相关

如果已有图片存在重复、错位、弱相关问题，先删除或替换，再继续新增图片。不要在脏文档上继续堆图。

注意节奏：

- 不要等到“所有章节素材都找齐”再开始第一次插图
- 一旦已经拿到 4 张可用图片，就应该立即完成首批插图：
  - 1 张封面
  - 2 个 `h2` 主章节图
  - 1 个关键 `h3` 小节图
- 后续再边补素材边继续插图和校验
- 如果候选“图片”下载后其实是 HTML、403 页面、损坏文件，或 `sips` 读不出尺寸，立刻判定为无效素材，不要继续围绕它浪费时间

#### 家办文章的章节覆盖要求

- 默认目标不是点缀配图，而是章节覆盖式配图
- 除非用户明确要求少图，否则：
  - `十、🔍 信息来源` 之前的每个正文 `h2` 主章节至少 1 张图
  - 每个关键 `h3` 小节至少 1 张图
- `十、🔍 信息来源` 以及它之后的章节不需要配图，也不要为了凑数量给参考资料、风险尾注、适用人群或会员招募区插图
- 以下小节默认视为关键小节，应优先配图：
  - 创始人画像
  - 关键时间线
  - 代际传承
  - 家办演变
  - 模式演进
  - 资产配置
  - 治理演变
  - 风险或争议
  - 总部 / 园区 / 建筑介绍

#### 图片密度基线

- 封面图：1 张
- 正文图：默认不少于 `十、🔍 信息来源` 之前的正文主章节数
- 对 8 到 10 个主章节的家办文章，正常目标通常是 8 到 14 张正文图
- 如果用户说“图片密集一些”，不要停在 3 到 5 张点缀图

#### 图片来源排序

默认按下面顺序找图，只有上一层不够时才进入下一层：

1. 家办机构官网、年报、媒体资料页
2. 核心企业官网、品牌新闻中心、官方历史页面
3. 权威媒体、公开档案、家族公开资料
4. 本次运行中新获取的公开来源素材
5. 仅使用本次运行中新获取的公开真实来源素材

禁止使用任何 AI 生图、生成接口、生成提示词或生图服务。

#### 图片类型到章节的映射

- 家族背景 / 机构概览：
  - 优先总部、园区、品牌、年报图
- 创始人 / 家族成员：
  - 优先人物肖像、历史照片、工作场景图
- 发家史 / 时间线 / 转型：
  - 优先历史档案图、生产场景图、阶段过渡图
- 代际传承 / 家办演变：
  - 优先交接照片、家族治理相关真实图；不足时补治理氛围图
- 资产配置 / 投资版图：
  - 优先 ownership 图、结构图、地产或核心资产图
- 风险 / 争议 / 反思：
  - 优先中性真实图；不要用廉价情绪化配图

#### 选图硬规则

- 优先横图，不要默认竖图
- 竖图默认只用于人物章节或人物小节
- 在 Mimo/Codex CLI worker 中，图片筛选只能依赖来源语义、文件名、网页上下文、尺寸、文件类型、hash/pHash 和 validator；不要调用模型视觉读图
- 严禁在同一篇文章里重复使用同一张图；同一文件重复、同一官网图重复、同一人物照重复，都算失败。重新上传、改文件名、压缩、缩放、轻微裁剪或调色后仍然高度相似的图片，也算重复图
- 封面图不得和任何一张正文图片重复；封面候选一旦设为封面，就禁止再作为正文图插入
- 正文已使用过的图片也禁止再拿来设为封面；封面和正文图片池必须互斥
- 如果文档里已经有重复图，必须在完成前删掉或替换，不能带着重复图通过验收
- 每张图必须能回答“它为什么属于这个章节”；答不上来就不要插
- 如果一张图只是“看起来高级”“像商业杂志”但和章节主题无直接关系，默认不选
- 人物/创始人/团队章节才允许人物图；非人物章节优先用总部、园区、办公室、工厂、产品、地图、资产、图表、历史档案等更贴题的横图
- 如果一张图主体很小、四周留白明显：
  - 默认不选
- 如果一张图虽然清晰，但上下白边或背景空区过大：
  - 默认不选
- 如果一张图带大段宣传字、海报字、明显 logo 墙：
  - 默认不选，除非用户明确接受
- 如果真实图构图差，继续寻找更合适的公开真实来源图；禁止用 AI 图替换。

### Phase 3：写回飞书与版式校正 ✍️

先算尺寸，再插图。不要拍脑袋写宽高。

#### 尺寸计算

先读取原图尺寸，例如：

```bash
sips -g pixelWidth -g pixelHeight "<file>"
```

推荐公式：

```text
display_height = round(native_height * display_width / native_width)
```

推荐宽度：

- `hero-wide`：900 到 960
- `standard-landscape`：720 到 920
- `portrait-only`：560 到 760

硬限制：

- 如果计算后显示高度明显大于 700：
  - 优先降低显示宽度后重算
- 如果显示后会出现“图区很高，但主体很小”：
  - 更换图片，或进一步减小宽度

#### 封面图

封面图单独处理，不要当正文图插入。

```bash
lark-cli docs +resource-update --as user --doc "<doc_id>" --type cover --file "<relative-path>"
```

#### 正文图

正文图默认先插入文末，再移动到目标章节。

插入：

```bash
lark-cli docs +media-insert --as user --doc "<doc_id>" --file "<relative-path>" --align center --width <display_width> --height <display_height>
```

注意：

- `--file` 必须使用相对路径。默认先 `cd /Users/x/Desktop/family_offices_db`，再传本次运行目录中的 `./images/fresh_runs/<run-id>/NO.012/ready/...`
- 不要给 `+media-insert` / `+resource-update` 传绝对路径，否则 CLI 会直接拒绝
- 正文图片默认优先用 `+media-insert`，不要先 `+media-upload` 再自己拼底层 block，除非 `+media-insert` 不能满足当前需求

移动：

```bash
lark-cli docs +update --as user --doc "<doc_id>" --command block_move_after --block-id "<anchor-block-id>" --src-block-ids "<image-block-id>"
```

如果一个章节要连续放多张图：

1. 第一张移动到章节标题后
2. 第二张移动到第一张图后
3. 第三张移动到第二张图后

默认落图顺序：

1. 先完成每个 `h2` 的首图
2. 再补关键 `h3`
3. 最后给特别重要的章节追加第 2、3 张图

#### 生图永久禁令

本 skill 不提供、不调用、不引用任何生图服务、API、命令、模型、接口或提示词。素材不足时只能继续搜索和下载公开真实来源图；找不到合规素材就标记失败，不得用生图补位。

### Phase 4：校验与状态回写 ✅

先局部验证，再跑硬编码校验器。校验器不通过，任务不得标记完成。

#### 局部验证

每次完成一批插图后，至少做 section 级检查：

```bash
lark-cli docs +fetch --as user --doc "<doc_id>" --scope section --start-block-id "<section-block-id>" --detail with-ids
```

确认：

1. 图片是否在目标章节中
2. 是否跑到文末
3. 顺序是否符合预期
4. 图片密度是否失衡
5. 是否仍存在无图主章节
6. 是否出现大面积白底
7. 是否出现超高图片区块
8. 是否出现比例失真

#### 硬编码校验器

默认运行：

```bash
python3 /Users/x/.codex/skills/family-office-image-enrichment-codex-cli/scripts/validate_article_images.py --doc "<wiki-or-docx>" --require-cover
```

只要脚本退出码不是 `0`，就视为未完成，必须返工。

默认硬检查：

1. 是否存在封面图
2. `十、🔍 信息来源` 之前的每个正文 `h2` 主章节是否至少有 1 张图
3. 关键 `h3` 小节是否至少有 1 张图
4. 正文总图片数是否达到基线
5. 图片是否缺少宽高
6. 图片显示高度是否超过上限
7. 非人物章节是否错误使用竖图
8. 正文范围内是否出现同一图片重复使用（包括同 token/name/src、sha256 完全重复、pHash 近似重复）
9. 封面图是否和任意正文图片重复或近似重复

#### 数据库回写

校验器通过后，再更新数据库。

长任务执行中，默认续锁命令：

```bash
python3 /Users/x/Desktop/family_offices_db/researcher.py image-heartbeat "<数据库ID>" "<SESSION_ID可选>"
```

默认优先命令：

```bash
python3 /Users/x/Desktop/family_offices_db/researcher.py image-complete "<数据库ID>" "<封面图URL可选>"
```

校验失败时：

```bash
python3 /Users/x/Desktop/family_offices_db/researcher.py image-fail "<数据库ID>" "<失败原因>"
```

需要释放锁定时：

```bash
python3 /Users/x/Desktop/family_offices_db/researcher.py image-release "<数据库ID>"
```

默认更新结果：

- `图片处理状态='已配图'`

如果规则已明确，可进一步更新：

- `封面图URL`
- `错误信息=''`

如果校验失败或流程中断，可记录：

- `图片处理状态='配图失败'`
- `错误信息='<失败原因>'`

## 数据库状态建议

建议以下枚举：

- `未配图`
- `配图中`
- `已配图`
- `配图失败`
- `待复核`

单篇执行时，默认节奏：

1. 开始处理前：
   - `图片处理状态='配图中'`
   - 通过 `python3 researcher.py image-claim --worker-id ...` 进入该状态
2. 校验通过后：
   - `python3 researcher.py image-complete <ID> [COVER_URL]`
3. 校验失败或流程异常：
   - `python3 researcher.py image-fail <ID> <MESSAGE>`

## 配图质量检查清单

写回飞书后逐条确认：

- [ ] 是否在原飞书文档上修改，而非新建文档
- [ ] 是否给 `十、🔍 信息来源` 之前的每个正文 `h2` 主章节配置了至少 1 张图
- [ ] 关键 `h3` 小节是否尽量覆盖
- [ ] `十、🔍 信息来源` 及之后的章节是否没有新增配图
- [ ] 是否没有重复图片；同一文件、同一来源图、同一人物图，以及重新上传/压缩/缩放后的近似重复图不得重复出现
- [ ] 封面图是否没有和任何正文图片重复或近似重复
- [ ] 是否全部使用本次运行新获取的公开真实来源图
- [ ] 是否所有插图都先计算了显示宽高
- [ ] 是否没有明显白底、拉伸、超高图区块
- [ ] 是否通过了 `validate_article_images.py`
- [ ] 是否只在校验通过后更新数据库状态

## 必须遵守

1. 不要新建飞书文档，除非用户明确要求
2. 不要没拿到 `block_id` 就盲改正文
3. 不要把封面图当正文图处理
4. 禁止使用任何 AI 生图或生成接口
5. 不要只看命令成功，必须做章节级验证
6. 不要在数据库字段语义不清楚时乱回写
7. 不要让多个主章节完全无图，除非用户明确允许
8. 不要不算宽高就直接插图
9. 不要接受会产生大面积白底的图片版式
10. 不要在硬编码校验器失败时宣称任务完成

## 默认执行策略

默认采用：

1. 先确认文档与数据库
2. 先做章节图片位规划
3. 先读取原图尺寸并计算显示宽高
4. 先落真实图
6. 再做局部验证
7. 再跑硬编码校验器
8. 最后更新数据库状态

这个顺序优先保证结果可交付，并让该 skill 更适合作为调度器中的单任务执行单元。
