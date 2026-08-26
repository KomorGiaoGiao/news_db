#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


STOP_SECTION_KEYWORDS = ["信息来源", "来源汇总", "适用人群", "信息风险", "加入家办圈", "会员"]
IMPORTANT_H2_KEYWORDS = ["核心人物", "职业经历", "投资版图", "核心成就", "争议", "公众形象", "个人生活", "慈善"]
PORTRAIT_SECTION_KEYWORDS = ["人物", "画像", "职业经历", "公众形象", "个人生活", "慈善"]


def run_cmd(cmd: list[str]) -> str:
    env = os.environ.copy()
    env.setdefault("LARKSUITE_CLI_NO_UPDATE_NOTIFIER", "1")
    env.setdefault("LARKSUITE_CLI_NO_SKILLS_NOTIFIER", "1")
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def fetch_json(doc: str, scope: str | None = None, start_block_id: str | None = None) -> dict:
    cmd = ["lark-cli", "docs", "+fetch", "--as", "user", "--doc", doc, "--detail", "with-ids"]
    if scope:
        cmd.extend(["--scope", scope])
    if start_block_id:
        cmd.extend(["--start-block-id", start_block_id])
    if scope == "outline":
        cmd.extend(["--max-depth", "3"])
    return json.loads(run_cmd(cmd))


def wrap_xml(xml_text: str) -> ET.Element:
    return ET.fromstring(f"<root>{xml_text}</root>")


def text(elem: ET.Element) -> str:
    return "".join(elem.itertext()).strip()


def has_any(value: str, keywords: list[str]) -> bool:
    return any(k in value for k in keywords)


def image_nodes(root: ET.Element) -> list[ET.Element]:
    return [elem for elem in root.iter() if elem.tag == "img"]


def image_key(img: ET.Element) -> str:
    parts = [
        img.attrib.get("id", ""),
        img.attrib.get("token", ""),
        img.attrib.get("src", ""),
        img.attrib.get("name", ""),
        img.attrib.get("file_token", ""),
    ]
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_cover(doc: str) -> bool:
    with tempfile.TemporaryDirectory(dir=os.getcwd()) as tmpdir:
        output = os.path.join(os.path.basename(tmpdir), "cover_check")
        result = subprocess.run(
            ["lark-cli", "docs", "+resource-download", "--as", "user", "--doc", doc, "--type", "cover", "--output", output],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0


def normalize_manifest_value(value: str) -> str:
    return value.strip().split("#", 1)[0].rstrip("/")


def validate_manifest(path: str) -> tuple[list[str], list[str], int]:
    failures: list[str] = []
    warnings: list[str] = []
    accepted: list[dict] = []
    manifest = Path(path)
    if not manifest.exists():
        return [f"manifest not found: {path}"], warnings, 0

    with manifest.open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                failures.append(f"manifest line {lineno} is not valid JSON: {exc}")
                continue
            if item.get("accepted") is True:
                accepted.append(item)

    covers = [item for item in accepted if item.get("role") == "cover" or item.get("slot") == "cover"]
    bodies = [item for item in accepted if item not in covers]
    if len(covers) != 1:
        failures.append(f"manifest must contain exactly one accepted cover image, found {len(covers)}")
    if not bodies:
        failures.append("manifest contains no accepted body images")

    seen_files: dict[str, str] = {}
    seen_urls: dict[str, str] = {}
    for item in accepted:
        role = item.get("role") or item.get("slot") or "unknown"
        file_value = normalize_manifest_value(str(item.get("file", "")))
        url_value = normalize_manifest_value(str(item.get("source_url", "")))
        if not file_value:
            failures.append(f"manifest accepted image missing file: {item}")
        elif file_value in seen_files:
            failures.append(f"manifest duplicate file: {file_value} used by {seen_files[file_value]} and {role}")
        else:
            seen_files[file_value] = role
        if not url_value:
            warnings.append(f"manifest accepted image missing source_url: {file_value or role}")
        elif url_value in seen_urls:
            failures.append(f"manifest duplicate source_url: {url_value} used by {seen_urls[url_value]} and {role}")
        else:
            seen_urls[url_value] = role

    if covers:
        cover = covers[0]
        cover_file = normalize_manifest_value(str(cover.get("file", "")))
        cover_url = normalize_manifest_value(str(cover.get("source_url", "")))
        for body in bodies:
            body_file = normalize_manifest_value(str(body.get("file", "")))
            body_url = normalize_manifest_value(str(body.get("source_url", "")))
            if cover_file and body_file and cover_file == body_file:
                failures.append(f"cover duplicates body file: {cover_file}")
            if cover_url and body_url and cover_url == body_url:
                failures.append(f"cover duplicates body source_url: {cover_url}")

    return failures, warnings, len(accepted)


def outline_sections(doc: str) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    payload = fetch_json(doc, scope="outline")
    document = payload["data"]["document"]
    root = wrap_xml(document["content"])
    h2_before_stop: list[tuple[str, str]] = []
    h2_after_stop: list[tuple[str, str]] = []
    stopped = False
    for elem in root.iter():
        if elem.tag != "h2":
            continue
        title = text(elem)
        block_id = elem.attrib.get("id", "")
        if has_any(title, STOP_SECTION_KEYWORDS):
            stopped = True
            h2_after_stop.append((block_id, title))
            continue
        if stopped:
            h2_after_stop.append((block_id, title))
        else:
            h2_before_stop.append((block_id, title))
    return document.get("document_id", ""), h2_before_stop, h2_after_stop


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate Feishu key-person image enrichment.")
    parser.add_argument("--doc", required=True)
    parser.add_argument("--require-cover", action="store_true")
    parser.add_argument("--min-total-images", type=int, default=5)
    parser.add_argument("--max-image-height", type=int, default=700)
    parser.add_argument("--manifest", default="", help="Optional evidence/images.jsonl file to validate cover/body source uniqueness")
    parser.add_argument("--manifest-only", action="store_true", help="Only validate the manifest; do not fetch the Feishu document")
    args = parser.parse_args()

    failures: list[str] = []
    warnings: list[str] = []
    seen_keys: dict[str, str] = {}
    total_unique = 0

    document_id = ""
    h2_sections: list[tuple[str, str]] = []
    stop_sections: list[tuple[str, str]] = []
    section_counts: dict[str, int] = {}

    if not args.manifest_only:
        document_id, h2_sections, stop_sections = outline_sections(args.doc)
        if args.require_cover and not validate_cover(args.doc):
            failures.append("missing cover image")
        if not h2_sections:
            failures.append("no body h2 sections before information sources")

        important_missing: list[str] = []

        for block_id, title in h2_sections:
            payload = fetch_json(args.doc, scope="section", start_block_id=block_id)
            root = wrap_xml(payload["data"]["document"]["content"])
            imgs = image_nodes(root)
            section_counts[title] = len(imgs)
            if has_any(title, IMPORTANT_H2_KEYWORDS) and not imgs:
                important_missing.append(title)

            for img in imgs:
                width = int(img.attrib.get("width", "0") or "0")
                height = int(img.attrib.get("height", "0") or "0")
                name = img.attrib.get("name", "") or img.attrib.get("id", "")
                key = image_key(img)
                if key in seen_keys:
                    failures.append(f"duplicate body image: {title} duplicates {seen_keys[key]} ({name})")
                else:
                    seen_keys[key] = title
                    total_unique += 1
                if width <= 0 or height <= 0:
                    failures.append(f"image missing width/height in section: {title} ({name})")
                elif height > args.max_image_height:
                    failures.append(f"image height too large ({height}px) in section: {title} ({name})")
                elif height > width and not has_any(title, PORTRAIT_SECTION_KEYWORDS):
                    failures.append(f"portrait image used in non-person section: {title} ({name})")

        for title in important_missing:
            warnings.append(f"important h2 section has no image: {title}")

        for block_id, title in stop_sections:
            payload = fetch_json(args.doc, scope="section", start_block_id=block_id)
            root = wrap_xml(payload["data"]["document"]["content"])
            imgs = image_nodes(root)
            if imgs:
                failures.append(f"image appears in or after information-source section: {title}")

        if total_unique < args.min_total_images:
            failures.append(f"total body images too few: {total_unique} < {args.min_total_images}")
    elif not args.manifest:
        failures.append("--manifest-only requires --manifest")

    manifest_count = 0
    if args.manifest:
        manifest_failures, manifest_warnings, manifest_count = validate_manifest(args.manifest)
        failures.extend(manifest_failures)
        warnings.extend(manifest_warnings)

    print("VALIDATION SUMMARY")
    print(f"- document_id={document_id}")
    print(f"- body_h2_sections={len(h2_sections)}")
    print(f"- stop_or_tail_h2_sections={len(stop_sections)}")
    print(f"- total_unique_body_images={total_unique}")
    print(f"- min_total_images={args.min_total_images}")
    if args.manifest:
        print(f"- manifest_accepted_images={manifest_count}")
    for title, count in section_counts.items():
        print(f"- section_images[{title}]={count}")

    if warnings:
        print("\nVALIDATION WARNINGS")
        for item in warnings:
            print(f"- {item}")

    if failures:
        print("\nVALIDATION FAILED")
        for item in failures:
            print(f"- {item}")
        sys.exit(1)

    print("\nVALIDATION PASSED")


if __name__ == "__main__":
    main()
