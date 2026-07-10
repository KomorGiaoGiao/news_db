---
name: article-to-lark-doc
description: "Create one Feishu/Lark cloud document from a verified news article: a Chinese executive summary, paragraph-aligned Chinese translation with the corresponding original-language paragraph in quote blocks, and clearly separated family-office analysis. Use when the user asks to turn an article URL or extracted article text into a bilingual Feishu news document, article card, translation-and-commentary document, or single-item intelligence note."
---

# Article To Lark Doc

Create a readable, auditable document for one specific article. Chinese is the reading language; the source-language paragraph is evidence, not a second full article.

## Required Inputs

Require a concrete article URL and readable source text. Prefer the project article cache and its extraction artifact; otherwise read the URL with the project's requests-first, Firecrawl-scrape fallback.

Before writing, retain these fields:

- title, source URL, publisher/domain, published date, fetched date, fetch method, and evidence level;
- extracted source-language paragraphs in their original order;
- raw-page evidence path and extraction method/status.

Do not use a homepage, category/list page, PDF, paywall preview, or a large unvalidated source-patrol cache record as article text. If the article is unavailable or extraction is unreliable, state that in the document and do not fabricate a full translation.

## Writing Rules

- Write a 3-5 bullet Chinese summary before the translation. Distinguish the article's reported facts from the analyst's inference.
- Split source text into semantic paragraphs. Combine only very short adjacent paragraphs when necessary for a natural Chinese paragraph.
- For every translated paragraph, write the Chinese translation first, then place only its corresponding source paragraph in a `<blockquote>`.
- Translate faithfully. Preserve names, figures, currencies, dates, attribution, uncertainty, and allegations. Do not add facts, interpretation, or omitted context to the translation.
- Preserve the original language in quote blocks. For English sources, do not translate the quote block back into English paraphrase.
- Put all judgment in the final `观点与解读` section. Mark source uncertainty, unresolved claims, and material assumptions.
- Do not present a claim as fact when the source merely attributes, alleges, forecasts, or speculates. Follow `docs/evidence-policy.md` for sensitive information.
- Do not dump raw HTML, navigation text, boilerplate, or a full PDF into the document. Store raw evidence separately and link to the original URL.
- When the full original is unavailable due to a paywall or access restriction, quote only the lawfully obtained/extracted passages and summarize the access limitation.

## Document Structure

Use this order and omit empty optional fields:

```text
<title>[中文判断式标题]｜[来源]</title>

<p><b>来源</b>：[publisher]｜<a href="[url]">原文链接</a></p>
<p><b>日期</b>：发布 [published date]｜抓取 [fetched date]｜证据等级 [A-E]</p>
<p><b>获取</b>：[requests / Firecrawl / cached]｜正文抽取：[trafilatura / readability / BeautifulSoup]</p>

<h1>摘要</h1>
<ul>
  <li>[中文事实摘要]</li>
  <li>[中文事实摘要]</li>
  <li>[这件事对家办或家族资本的直接相关性]</li>
</ul>

<h1>原文对照</h1>
<p>[中文译文第 1 段]</p>
<blockquote>[对应英文或原始语言第 1 段]</blockquote>
<p>[中文译文第 2 段]</p>
<blockquote>[对应英文或原始语言第 2 段]</blockquote>

<h1>观点与解读</h1>
<p><b>家办视角</b>：[对资产配置、治理、传承、监管、区域布局或服务商选择的含义]</p>
<p><b>需要继续核验</b>：[待二跳证实的主体、数字或敏感 claim；没有则省略]</p>
<p><b>后续观察</b>：[最值得跟踪的触发点或时间节点]</p>

<h1>来源与证据</h1>
<p><a href="[url]">[article title]</a></p>
<p>原始页面证据：[local artifact path or Drive attachment]；正文抽取状态：[status]</p>
```

Keep the document visually restrained. Use ordinary headings, paragraphs, lists, and quote blocks. Do not add a generic introduction, a decorative cover, or a separate complete English section.

## Feishu Execution

Use the `lark-doc` skill for every Feishu create or edit action. Before calling `lark-cli docs`, read:

1. `/Users/x/.agents/skills/lark-shared/SKILL.md`
2. `/Users/x/.agents/skills/lark-doc/SKILL.md`
3. `/Users/x/.agents/skills/lark-doc/references/lark-doc-xml.md`
4. `/Users/x/.agents/skills/lark-doc/references/style/lark-doc-style.md`
5. `/Users/x/.agents/skills/lark-doc/references/style/lark-doc-create-workflow.md`

Create as the user identity unless the user specifies another identity. Use XML; escape text content but never XML tags. For long articles, create the title and section headings first, then append the bilingual paragraphs in bounded batches, preserving Chinese-then-quote order. Fetch the completed document once to verify that every translation paragraph is followed by its matching quote block.

## Completion Check

- The summary is Chinese and contains no unsupported inference.
- Every translation paragraph has exactly one immediately following matching source quote.
- The source URL, dates, evidence level, fetch method, and extraction status are visible.
- Analysis is clearly separate from translation.
- Raw evidence is retained outside the readable document and is traceable from it.
