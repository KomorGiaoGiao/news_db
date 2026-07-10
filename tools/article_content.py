from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


MAX_ARTICLE_CONTENT_CHARS = 5_000_000
NON_ARTICLE_SUFFIXES = {
    ".7z", ".avi", ".csv", ".doc", ".docx", ".epub", ".gif", ".gz", ".jpeg",
    ".jpg", ".mobi", ".mov", ".mp3", ".mp4", ".pdf", ".png", ".ppt", ".pptx",
    ".rar", ".tar", ".tif", ".tiff", ".webp", ".xls", ".xlsx", ".zip",
}


@dataclass(frozen=True)
class ContentInspection:
    content_format: str
    content_type: str | None
    content_length: int
    page_type: str
    cacheable: bool
    reason: str | None = None


def infer_content_format(content: str, declared_format: str | None = None) -> str:
    if declared_format in {"html", "markdown"}:
        return declared_format
    sample = (content or "").lstrip().lower()
    if sample.startswith(("<!doctype html", "<html", "<head", "<body", "<article", "<main")):
        return "html"
    return "markdown"


def classify_page_type(url: str) -> str:
    path = urlparse(url).path.rstrip("/").lower()
    if not path:
        return "homepage"
    if path in {"/news", "/latest", "/insights", "/articles", "/blog", "/press-releases", "/media"}:
        return "listing"
    if any(marker in path.split("/") for marker in {"archive", "author", "category", "search", "tag", "tags"}):
        return "listing"
    return "article_candidate"


def inspect_article_content(
    url: str,
    content: str,
    *,
    content_format: str | None = None,
    content_type: str | None = None,
    max_content_chars: int = MAX_ARTICLE_CONTENT_CHARS,
) -> ContentInspection:
    normalized_type = content_type.lower().split(";", 1)[0].strip() if content_type else None
    resolved_format = infer_content_format(content, content_format)
    content_length = len(content or "")
    path = urlparse(url).path.lower()
    sample = (content or "").lstrip()[:16]
    page_type = classify_page_type(url)

    if path.endswith(tuple(NON_ARTICLE_SUFFIXES)):
        return ContentInspection(resolved_format, normalized_type, content_length, "binary", False, "non_html_url")
    if sample.startswith("%PDF-") or normalized_type == "application/pdf":
        return ContentInspection(resolved_format, normalized_type, content_length, "binary", False, "pdf_content")
    if normalized_type and not normalized_type.startswith("text/") and normalized_type not in {"application/xhtml+xml"}:
        return ContentInspection(resolved_format, normalized_type, content_length, "binary", False, "unsupported_content_type")
    if not content or not content.strip():
        return ContentInspection(resolved_format, normalized_type, content_length, page_type, False, "empty_content")
    if content_length > max_content_chars:
        return ContentInspection(resolved_format, normalized_type, content_length, page_type, False, "body_too_large")
    if page_type != "article_candidate":
        return ContentInspection(resolved_format, normalized_type, content_length, page_type, False, "non_article_page")
    return ContentInspection(resolved_format, normalized_type, content_length, page_type, True)
