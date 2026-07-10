from __future__ import annotations

import argparse
import re
from pathlib import Path

from bs4 import BeautifulSoup

try:
    import trafilatura
except ImportError:  # pragma: no cover - fallback is tested when dependency unavailable.
    trafilatura = None

try:
    from readability import Document
except ImportError:  # pragma: no cover - optional extraction fallback.
    Document = None

from tools.common.jsonl import read_jsonl, write_jsonl
from tools.common.paths import ensure_parent
from tools.common.text import domain_from_url, normalize_space, stable_id, text_hash
from tools.common.time import utc_now_iso


def _split_paragraphs(text: str) -> list[str]:
    blocks = re.split(r"\n\s*\n+", text or "")
    paragraphs = [normalize_space(block) for block in blocks]
    return [paragraph for paragraph in paragraphs if paragraph]


def _soup_paragraphs(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "form"]):
        tag.decompose()
    article = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs = [normalize_space(node.get_text(" ")) for node in article.find_all(["p", "h1", "h2", "h3", "li"])]
    paragraphs = [paragraph for paragraph in paragraphs if paragraph]
    if paragraphs:
        return paragraphs
    fallback = normalize_space(article.get_text(" "))
    return [fallback] if fallback else []


def extract_html_content(html: str) -> tuple[list[str], str]:
    if trafilatura is not None:
        extracted = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=False,
            include_formatting=True,
        )
        if extracted:
            paragraphs = _split_paragraphs(extracted)
            # Trafilatura can duplicate blocks on short or malformed documents.
            deduplicated: list[str] = []
            for paragraph in paragraphs:
                if paragraph not in deduplicated:
                    deduplicated.append(paragraph)
            paragraphs = deduplicated
            if paragraphs:
                return paragraphs, "trafilatura"
    if Document is not None:
        try:
            readable_html = Document(html).summary(html_partial=True)
            paragraphs = _soup_paragraphs(readable_html)
            if paragraphs:
                return paragraphs, "readability"
        except Exception:
            pass
    return _soup_paragraphs(html), "beautifulsoup"


def html_to_text(html: str) -> str:
    paragraphs, _ = extract_html_content(html)
    return "\n\n".join(paragraphs)


def markdown_to_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown or "", flags=re.S)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s{0,3}>\s?", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)
    return "\n\n".join(_split_paragraphs(text))


def markdown_to_paragraphs(markdown: str) -> list[str]:
    return _split_paragraphs(markdown_to_text(markdown))


def canonical_url_from_html(html: str, fallback_url: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    canonical = soup.find("link", rel=lambda value: value and "canonical" in value.lower())
    href = canonical.get("href") if canonical else None
    return href.strip() if href else fallback_url


def detect_language(text: str) -> str | None:
    if not text:
        return None
    cjk_count = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    alpha_count = sum(1 for char in text if char.isascii() and char.isalpha())
    if cjk_count >= 5 and cjk_count >= alpha_count * 0.2:
        return "zh"
    if alpha_count >= 20:
        return "en"
    return None


def extract_articles(
    run_id: str,
    input_path: str,
    out: str,
    min_text_length: int,
    failures_out: str | None = None,
    text_dir: str | None = None,
) -> tuple[int, int]:
    records: list[dict] = []
    failures: list[dict] = []
    skipped = 0
    if text_dir:
        Path(text_dir).mkdir(parents=True, exist_ok=True)
    for item in read_jsonl(input_path):
        if item.get("fetch_status") != "ok":
            skipped += 1
            failure = dict(item)
            failure["reason"] = "fetch_status_failed"
            failures.append(failure)
            continue
        html_path = item.get("html_path")
        try:
            html = Path(html_path).read_text(encoding="utf-8", errors="ignore")
        except (OSError, TypeError) as exc:
            skipped += 1
            failure = dict(item)
            failure["reason"] = "html_read_failed"
            failure["error"] = str(exc)
            failures.append(failure)
            continue
        content_format = item.get("content_format") or "html"
        if content_format == "markdown":
            paragraphs = markdown_to_paragraphs(html)
            extractor = "markdown"
        elif content_format == "html":
            paragraphs, extractor = extract_html_content(html)
        else:
            skipped += 1
            failure = dict(item)
            failure["reason"] = "unsupported_content_format"
            failures.append(failure)
            continue
        raw_text = "\n\n".join(paragraphs)
        if len(raw_text) < min_text_length:
            skipped += 1
            failure = dict(item)
            failure["reason"] = "text_too_short"
            failure["text_length"] = len(raw_text)
            failures.append(failure)
            continue
        url = item["url"]
        canonical_url = canonical_url_from_html(html, url)
        clean_text_path = None
        if text_dir:
            clean_text_path = str(Path(text_dir) / f"{stable_id('article', url)}.txt")
            Path(clean_text_path).write_text(raw_text + "\n", encoding="utf-8")
        records.append(
            {
                "run_id": run_id,
                "article_id": stable_id("article", url),
                "url": url,
                "canonical_url": canonical_url,
                "title": item.get("title", ""),
                "source_name": domain_from_url(url),
                "domain": domain_from_url(url),
                "published_at": item.get("published_at"),
                "fetched_at": item.get("fetched_at") or utc_now_iso(),
                "language": detect_language(raw_text),
                "html_path": html_path,
                "clean_text_path": clean_text_path,
                "raw_text": raw_text,
                "paragraphs": paragraphs,
                "text_hash": text_hash(raw_text),
                "text_length": len(raw_text),
                "paragraph_count": len(paragraphs),
                "extractor": extractor,
                "quality_status": "accepted",
                "content_format": content_format,
                "content_type": item.get("content_type"),
                "content_length": item.get("content_length", len(html)),
                "search_queries": [item.get("query", "")] if item.get("query") else [],
                "fetch_status": "ok",
                "error": None,
            }
        )
    write_jsonl(out, records)
    if failures:
        write_jsonl(failures_out or f"{out}.failures.jsonl", failures)
    return len(records), skipped


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract article text from fetched HTML.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-text-length", type=int, default=500)
    parser.add_argument("--failures-out")
    parser.add_argument("--text-dir")
    parser.add_argument("--log-file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    ensure_parent(args.out)
    if args.dry_run:
        write_jsonl(args.out, [])
        print("count=0 skipped=0 dry_run=true")
        return 0
    count, skipped = extract_articles(
        args.run_id,
        args.input,
        args.out,
        args.min_text_length,
        args.failures_out,
        args.text_dir,
    )
    print(f"count={count} skipped={skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
