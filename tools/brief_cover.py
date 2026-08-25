"""Deterministic cover-image resolution for the public daily-brief gallery.

The resolver is intentionally program-owned: it never asks an LLM to choose
an image.  Article metadata is preferred; Wikimedia Commons is a licensed,
neutral fallback for records without an original image.
"""
from __future__ import annotations

import json
import re
import time
from http.client import IncompleteRead
from dataclasses import asdict, dataclass
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "FamilyOfficeIntel/1.0 (daily brief cover resolver)"
ACCEPTED_LICENSES = ("CC0", "Public domain", "CC BY", "CC BY-SA")
SENSITIVE_CATEGORIES = frozenset({"家族纠纷与继承争议", "诉讼、监管与争议"})
# A publisher must never wait indefinitely on a slow origin image.  The
# per-read timeout bounds a stalled socket; the deadline bounds the entire
# download, including a server which trickles bytes forever.
COVER_DOWNLOAD_TIMEOUT_SECONDS = 25
COVER_READ_TIMEOUT_SECONDS = 5
COVER_RESOLUTION_TIMEOUT_SECONDS = 90
COVER_MAX_BYTES = 15_000_000
COVER_CHUNK_BYTES = 64 * 1024

# Ordered on purpose.  Queries must not be invented per article by a model.
CATEGORY_QUERIES: dict[str, tuple[str, ...]] = {
    "人员与团队变动": ("office interior", "business conference room"),
    "家办 / 家族企业结构变化": ("corporate headquarters", "boardroom interior"),
    "传承与治理": ("family business", "boardroom interior"),
    "家族纠纷与继承争议": ("courthouse building", "justice building"),
    "信托、税务与财富结构": ("legal documents desk", "historic bank building"),
    "税务居民、身份与跨境规划": ("international airport terminal", "world map"),
    "慈善、基金会与影响力": ("community volunteering", "charity event"),
    "诉讼、监管与争议": ("courthouse building", "government building"),
    "投资与配置动向": ("financial district skyline", "stock exchange building"),
    "区域迁移与生态变化": ("financial district skyline", "city skyline"),
    "其他家办相关资讯": ("financial district skyline", "office interior"),
}
# A category query may legitimately return no landscape editorial image on a
# given day.  These fixed neutral concepts are the final deterministic fallback
# (not model-selected and not article-specific) for gallery cards.
NEUTRAL_FALLBACK_QUERIES = ("financial district skyline", "office interior", "business conference room")
REJECT_TITLE = re.compile(r"\b(logo|icon|flag|map|diagram|chart|graph|coat of arms|portrait|headshot)\b", re.I)


@dataclass(frozen=True)
class CoverAsset:
    strategy: str
    image_url: str
    title: str
    commons_page_url: str | None = None
    artist: str | None = None
    license: str | None = None
    license_url: str | None = None

    def ledger(self) -> dict[str, str | None]:
        return asdict(self)


class CoverDownloadError(OSError):
    """A cover could not be fetched within the bounded publisher budget."""


def _http_url(url: str) -> str:
    """Percent-encode non-ASCII URL components before opening an image."""
    parts = urlsplit(url)
    return urlunsplit((
        parts.scheme,
        parts.netloc.encode("idna").decode("ascii") if parts.netloc else parts.netloc,
        quote(parts.path, safe="/%:@"),
        quote(parts.query, safe="=&%:@/?+,"),
        parts.fragment,
    ))


def original_metadata_cover(url: str, *, timeout: int = 20) -> CoverAsset | None:
    """Return an article's own social-card image, if its current HTML exposes one."""
    try:
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout) as response:
            html = response.read(2_000_000).decode("utf-8", errors="ignore")
    except OSError:
        return None
    for property_name in ("og:image", "twitter:image"):
        match = re.search(
            rf"<meta\b[^>]*(?:property|name)=[\"']{re.escape(property_name)}[\"'][^>]*content=[\"'](?P<url>https?://[^\"']+)",
            html, re.I,
        )
        if not match:
            match = re.search(
                rf"<meta\b[^>]*content=[\"'](?P<url>https?://[^\"']+)[\"'][^>]*(?:property|name)=[\"']{re.escape(property_name)}[\"']",
                html, re.I,
            )
        if match:
            return CoverAsset("original_metadata", unescape(match.group("url")), "Article metadata image")
    return None


def commons_cover(
    category: str, *, content_anchors: list[str] | None = None, region_tags: list[str] | None = None,
    excluded_titles: set[str] | None = None, require_content_anchor: bool = False,
) -> CoverAsset | None:
    """Select a relevant, reusable Commons image from evidenced content anchors.

    Category terms deliberately come last.  They are a visual-safety fallback,
    not a substitute for the article's subject, institution, or location.
    """
    anchor_queries = tuple(_safe_anchor_queries(content_anchors or ()))
    if require_content_anchor and not anchor_queries:
        return None
    if require_content_anchor:
        queries = anchor_queries
    else:
        queries = CATEGORY_QUERIES.get(category, CATEGORY_QUERIES["其他家办相关资讯"])
        queries = tuple(dict.fromkeys([*anchor_queries, *queries]))
    # A region only narrows skyline-like location imagery; no free-form article terms.
    if not require_content_anchor and category == "区域迁移与生态变化" and region_tags:
        queries = tuple(f"{region} skyline" for region in region_tags[:1]) + queries
    generic_queries = () if require_content_anchor or category in SENSITIVE_CATEGORIES else NEUTRAL_FALLBACK_QUERIES
    started_at = time.monotonic()
    for query in tuple(dict.fromkeys([*queries, *generic_queries])):
        remaining = COVER_RESOLUTION_TIMEOUT_SECONDS - (time.monotonic() - started_at)
        if remaining <= 0:
            raise CoverDownloadError(
                f"Wikimedia Commons cover resolution exceeded {COVER_RESOLUTION_TIMEOUT_SECONDS}s"
            )
        candidates = _commons_search(query)
        for item in candidates:
            if _usable(item) and str(item.get("title") or "") not in (excluded_titles or set()):
                return _asset_from_commons(item)
    return None


def resolve_cover(
    source_url: str, category: str, *, content_anchors: list[str] | None = None,
    region_tags: list[str] | None = None, excluded_titles: set[str] | None = None,
) -> CoverAsset | None:
    return original_metadata_cover(source_url) or commons_cover(
        category, content_anchors=content_anchors, region_tags=region_tags, excluded_titles=excluded_titles,
    )


def download_resolved_cover(
    source_url: str, category: str, target: Path, *, region_tags: list[str] | None = None,
    content_anchors: list[str] | None = None, excluded_titles: set[str] | None = None, skip_original: bool = False,
    require_content_anchor: bool = False,
) -> tuple[CoverAsset, Path]:
    """Download an article image, falling back to Commons if it is not an image.

    Open Graph tags occasionally point to an opaque download such as ``.bin``.
    A URL in metadata is not enough evidence that Feishu can render it.
    When ``skip_original`` is true (cover collision / forced regenerate), only
    Wikimedia Commons is considered.
    """
    if not skip_original:
        original = original_metadata_cover(source_url)
        if original is not None:
            try:
                return original, download_cover(original, target)
            except (OSError, ValueError, IncompleteRead):
                pass
    fallback = commons_cover(
        category, content_anchors=content_anchors, region_tags=region_tags, excluded_titles=excluded_titles,
        require_content_anchor=require_content_anchor,
    )
    if fallback is None:
        raise ValueError("no usable original or Wikimedia Commons cover")
    return fallback, download_cover(fallback, target)


def _safe_anchor_queries(anchors: list[str] | tuple[str, ...]) -> list[str]:
    """Return bounded factual search strings supplied by the writing artifact."""
    queries: list[str] = []
    for anchor in anchors:
        query = " ".join(str(anchor).split()).strip()
        if 2 <= len(query) <= 120 and query not in queries:
            queries.append(query)
        if len(queries) == 4:
            break
    return queries


def read_cover_bytes(image_url: str, *, timeout: int = COVER_READ_TIMEOUT_SECONDS) -> tuple[bytes, str]:
    """Read one image with bounded socket, size, and total-wall-clock limits.

    ``HTTPResponse.read()`` without an amount may block forever when an origin
    advertises more bytes than it sends.  Read in fixed chunks so a stalled or
    truncated image raises promptly and lets the caller try Commons instead.
    """
    request = Request(_http_url(image_url), headers={"User-Agent": USER_AGENT})
    started_at = time.monotonic()
    chunks: list[bytes] = []
    size = 0
    try:
        with urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            while True:
                if time.monotonic() - started_at >= COVER_DOWNLOAD_TIMEOUT_SECONDS:
                    raise CoverDownloadError(
                        f"cover download exceeded {COVER_DOWNLOAD_TIMEOUT_SECONDS}s"
                    )
                chunk = response.read(COVER_CHUNK_BYTES)
                if not chunk:
                    break
                size += len(chunk)
                if size > COVER_MAX_BYTES:
                    raise CoverDownloadError(
                        f"cover download exceeded {COVER_MAX_BYTES} byte limit"
                    )
                chunks.append(chunk)
    except (OSError, ValueError, EOFError, IncompleteRead) as exc:
        if isinstance(exc, CoverDownloadError):
            raise
        raise CoverDownloadError(f"cover download failed: {exc}") from exc
    data = b"".join(chunks)
    if len(data) < 1_000 or not content_type.startswith("image/"):
        raise ValueError("cover download did not return a usable image")
    return data, content_type


def download_cover(asset: CoverAsset, target: Path) -> Path:
    """Download a cover to disk using the shared bounded image reader."""
    target.parent.mkdir(parents=True, exist_ok=True)
    data, content_type = read_cover_bytes(asset.image_url)
    extension = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(content_type, ".img")
    output = target.with_suffix(extension)
    output.write_bytes(data)
    return output


def _commons_search(query: str, *, timeout: int = 15) -> list[dict]:
    params = {
        # A daily gallery may need dozens of distinct fallback images in the
        # same category.  Twelve candidates exhaust immediately once prior
        # Commons titles are excluded, causing false "no cover" failures.
        "action": "query", "generator": "search", "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": "50",
        "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": "1600", "format": "json", "origin": "*",
    }
    request = Request(f"{COMMONS_API}?{urlencode(params)}", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except (OSError, json.JSONDecodeError):
        return []
    return list((data.get("query") or {}).get("pages", {}).values())


def _usable(page: dict) -> bool:
    info = (page.get("imageinfo") or [{}])[0]
    metadata = info.get("extmetadata") or {}
    title = str(page.get("title") or "")
    license_name = str((metadata.get("LicenseShortName") or {}).get("value") or "")
    width, height = int(info.get("width") or 0), int(info.get("height") or 0)
    return bool(
        (info.get("thumburl") or info.get("url"))
        and any(value in license_name for value in ACCEPTED_LICENSES)
        and width >= 1000 and height >= 700 and width >= height
        and not REJECT_TITLE.search(title)
    )


def _asset_from_commons(page: dict) -> CoverAsset:
    info = (page.get("imageinfo") or [{}])[0]
    metadata = info.get("extmetadata") or {}
    title = str(page["title"])
    filename = title.removeprefix("File:").replace(" ", "_")
    return CoverAsset(
        strategy="wikimedia_commons", image_url=str(info.get("thumburl") or info["url"]), title=title,
        commons_page_url=f"https://commons.wikimedia.org/wiki/{filename}",
        artist=_text_metadata(metadata, "Artist"), license=_text_metadata(metadata, "LicenseShortName"),
        license_url=_text_metadata(metadata, "LicenseUrl"),
    )


def _text_metadata(metadata: dict, key: str) -> str | None:
    value = str((metadata.get(key) or {}).get("value") or "").strip()
    return re.sub(r"<[^>]+>", "", unescape(value)).strip() or None
