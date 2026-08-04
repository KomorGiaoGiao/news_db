"""Day-level semantic/cover dedupe helpers for the FOI pipeline."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.brief_cover import original_metadata_cover, read_cover_bytes
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.daily_brief_contract import ContractError, validate_dedupe_decisions


def build_slate(run_dir: str | Path) -> dict[str, Any]:
    """Build the day-level review slate from writing outputs + cover fingerprints.

    Dedupe only reviews articles that both passed review and successfully produced
    a detail brief. Writing failures stay out of the slate instead of blocking the day.
    """
    run_path = Path(run_dir)
    date = run_path.name
    reviewed = {row["item_id"]: row for row in read_jsonl(run_path / "reviewed_articles.jsonl")}
    details = {row["item_id"]: row for row in read_jsonl(run_path / "detail_briefs.jsonl")}
    orphan_details = sorted(set(details) - set(reviewed))
    if orphan_details:
        raise ContractError(
            "detail briefs exist without matching reviewed articles before dedupe: "
            + ", ".join(orphan_details[:10])
        )
    ready_ids = sorted(set(reviewed) & set(details))
    skipped_without_detail = sorted(set(reviewed) - set(details))
    if not ready_ids:
        raise ContractError("no reviewed articles with detail briefs available for dedupe")
    if skipped_without_detail:
        (run_path / "dedupe_skipped_without_detail.json").write_text(
            json.dumps({
                "date": date,
                "skipped_item_ids": skipped_without_detail,
                "reason": "reviewed but writing failed or missing detail brief",
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    items = []
    for item_id in ready_ids:
        article = reviewed[item_id]
        detail = details[item_id]
        cover = fingerprint_cover(
            article["source_url"],
            cache_target=run_path / "covers" / article["item_id"],
        )
        items.append({
            "item_id": item_id,
            "title_zh": str(detail.get("title_zh") or ""),
            "quicklook_zh": str(detail.get("quicklook_zh") or ""),
            "source_name": article.get("source_name") or detail.get("source", {}).get("name") or "",
            "source_url": article["source_url"],
            "category": article.get("category") or "",
            "region_tags": list(article.get("region_tags") or []),
            "keywords": list(detail.get("keywords") or []),
            "cover_status": cover["cover_status"],
            "cover_image_url": cover["cover_image_url"],
            "cover_content_md5": cover["cover_content_md5"],
        })
    return {"date": date, "items": items}


def fingerprint_cover(
    source_url: str, *, timeout: int = 20, cache_target: Path | None = None,
) -> dict[str, str | None]:
    """Probe original social-card image and content hash when downloadable.

    Use the same bounded reader as publish so a truncated origin image is
    treated as unusable instead of aborting the entire dedupe stage.
    """
    asset = original_metadata_cover(source_url, timeout=timeout)
    if asset is None:
        return {"cover_status": "no_metadata", "cover_image_url": None, "cover_content_md5": None}
    try:
        data, content_type = read_cover_bytes(asset.image_url, timeout=timeout)
        if cache_target is not None:
            _cache_cover_bytes(cache_target, data, content_type)
        return {
            "cover_status": "original_ready",
            "cover_image_url": asset.image_url,
            "cover_content_md5": hashlib.md5(data).hexdigest(),
        }
    except (OSError, UnicodeError, ValueError):
        return {
            "cover_status": "metadata_unusable",
            "cover_image_url": asset.image_url,
            "cover_content_md5": None,
        }


def _cache_cover_bytes(cache_target: Path, data: bytes, content_type: str) -> None:
    """Persist a valid original cover for publish-time reuse when possible."""
    suffix = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }.get(content_type, ".img")
    output = cache_target.with_suffix(suffix)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        for other_suffix in (".jpg", ".jpeg", ".png", ".webp", ".img"):
            other = cache_target.with_suffix(other_suffix)
            if other != output:
                other.unlink(missing_ok=True)
        output.write_bytes(data)
    except OSError:
        # The fingerprint remains useful even if a local cache write fails;
        # publish can safely download the image again as a fallback.
        return


def enforce_cover_collisions(decisions: dict[str, Any], slate: dict[str, Any]) -> dict[str, Any]:
    """Hard-enforce unique covers among keep items after model review."""
    by_id = {row["item_id"]: row for row in slate.get("items") or []}
    items = [dict(row) for row in decisions.get("items") or []]
    keep_ids = [row["item_id"] for row in items if row.get("decision") == "keep"]

    def collide_key(item_id: str) -> str | None:
        card = by_id.get(item_id) or {}
        md5 = card.get("cover_content_md5")
        if md5:
            return f"md5:{md5}"
        url = card.get("cover_image_url")
        if url:
            return f"url:{url}"
        return None

    groups: dict[str, list[str]] = defaultdict(list)
    for item_id in keep_ids:
        key = collide_key(item_id)
        if key:
            groups[key].append(item_id)

    force_regen = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        # keep cover for the first item_id in sorted order; regenerate the rest
        for item_id in sorted(members)[1:]:
            force_regen.add(item_id)

    for row in items:
        if row.get("decision") != "keep":
            row["cover_action"] = "keep"
            continue
        card = by_id.get(row["item_id"]) or {}
        if card.get("cover_status") in {"no_metadata", "metadata_unusable"}:
            row["cover_action"] = "regenerate"
            if not row.get("cover_reason"):
                row["cover_reason"] = "原文封面不可用，改走 Commons 兜底"
        if row["item_id"] in force_regen:
            row["cover_action"] = "regenerate"
            row["cover_reason"] = row.get("cover_reason") or "与其他保留条目封面冲突，强制换图"
    out = dict(decisions)
    out["items"] = items
    return out


def write_dedupe_artifacts(run_dir: str | Path, decisions: dict[str, Any]) -> dict[str, Any]:
    """Persist validated decisions and derived keep/regenerate sets."""
    run_path = Path(run_dir)
    validated = validate_dedupe_decisions(decisions, expected_date=run_path.name)
    write_json(run_path / "dedupe_decisions.json", validated)
    keep_ids = [row["item_id"] for row in validated["items"] if row["decision"] == "keep"]
    suppress = [row for row in validated["items"] if row["decision"] == "suppress_semantic_duplicate"]
    regenerate = [
        row["item_id"] for row in validated["items"]
        if row["decision"] == "keep" and row["cover_action"] == "regenerate"
    ]
    report = {
        "date": validated["date"],
        "total": len(validated["items"]),
        "keep": keep_ids,
        "suppress_count": len(suppress),
        "suppress": suppress,
        "regenerate_cover": regenerate,
    }
    write_json(run_path / "dedupe_report.json", report)
    write_jsonl(run_path / "publish_queue.jsonl", [{"item_id": item_id} for item_id in keep_ids])
    return report


def load_keep_ids(run_dir: str | Path) -> set[str] | None:
    """Return keep set if dedupe artifacts exist; None means legacy unfiltered run."""
    run_path = Path(run_dir)
    queue = run_path / "publish_queue.jsonl"
    decisions = run_path / "dedupe_decisions.json"
    if queue.exists():
        return {row["item_id"] for row in read_jsonl(queue)}
    if decisions.exists():
        data = json.loads(decisions.read_text(encoding="utf-8"))
        return {
            row["item_id"]
            for row in data.get("items") or []
            if row.get("decision") == "keep"
        }
    return None


def load_cover_actions(run_dir: str | Path) -> dict[str, str]:
    """Map item_id -> cover_action for publish-time cover handling."""
    path = Path(run_dir) / "dedupe_decisions.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        str(row["item_id"]): str(row.get("cover_action") or "keep")
        for row in data.get("items") or []
        if row.get("decision") == "keep"
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
