#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


DEFAULT_CRITICAL_H3_KEYWORDS = [
    "人物",
    "画像",
    "时间线",
    "传承",
    "转型",
    "资产配置",
    "治理演变",
    "模式演进",
]

PORTRAIT_SECTION_KEYWORDS = [
    "人物",
    "画像",
    "创始人",
    "家族成员",
]


def run_cmd(cmd):
    env = os.environ.copy()
    env.setdefault("LARKSUITE_CLI_NO_UPDATE_NOTIFIER", "1")
    env.setdefault("LARKSUITE_CLI_NO_SKILLS_NOTIFIER", "1")
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{result.stderr.strip()}")
    return result.stdout


def fetch_json(doc, scope=None, start_block_id=None):
    cmd = [
        "lark-cli",
        "docs",
        "+fetch",
        "--as",
        "user",
        "--doc",
        doc,
        "--detail",
        "with-ids",
    ]
    if scope:
        cmd.extend(["--scope", scope])
    if start_block_id:
        cmd.extend(["--start-block-id", start_block_id])
    if scope == "outline":
        cmd.extend(["--max-depth", "3"])
    return json.loads(run_cmd(cmd))


def wrap_xml(xml_text):
    return ET.fromstring(f"<root>{xml_text}</root>")


def get_title_text(elem):
    return "".join(elem.itertext()).strip()


def has_keyword(text, keywords):
    return any(keyword in text for keyword in keywords)


def image_nodes(root):
    return [elem for elem in root.iter() if elem.tag == "img"]


def validate_cover(doc):
    with tempfile.TemporaryDirectory(dir=os.getcwd()) as tmpdir:
        output = os.path.join(os.path.basename(tmpdir), "cover_check")
        cmd = [
            "lark-cli",
            "docs",
            "+resource-download",
            "--as",
            "user",
            "--doc",
            doc,
            "--type",
            "cover",
            "--output",
            output,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        return result.returncode == 0


def main():
    parser = argparse.ArgumentParser(description="Validate Feishu article image enrichment with hard-coded rules.")
    parser.add_argument("--doc", required=True, help="Feishu wiki/docx URL or doc id")
    parser.add_argument("--min-total-images", type=int, default=None, help="Override minimum total body images")
    parser.add_argument("--max-image-height", type=int, default=700, help="Fail if displayed image height exceeds this")
    parser.add_argument("--require-cover", action="store_true", help="Require a cover image")
    args = parser.parse_args()

    failures = []
    summary = []

    outline_json = fetch_json(args.doc, scope="outline")
    outline_content = outline_json["data"]["document"]["content"]
    document_id = outline_json["data"]["document"]["document_id"]
    outline_root = wrap_xml(outline_content)

    h2_sections = []
    critical_h3_sections = []
    for elem in outline_root.iter():
        if elem.tag == "h2":
            h2_sections.append((elem.attrib.get("id", ""), get_title_text(elem)))
        elif elem.tag == "h3":
            title = get_title_text(elem)
            if has_keyword(title, DEFAULT_CRITICAL_H3_KEYWORDS):
                critical_h3_sections.append((elem.attrib.get("id", ""), title))

    if args.require_cover and not validate_cover(args.doc):
        failures.append("missing cover image")

    if not h2_sections:
        failures.append("no h2 sections found in outline")

    section_image_counts = {}
    total_images = 0
    seen_image_ids = set()

    for block_id, title in h2_sections:
        section_json = fetch_json(args.doc, scope="section", start_block_id=block_id)
        section_root = wrap_xml(section_json["data"]["document"]["content"])
        imgs = image_nodes(section_root)
        unique_imgs = []
        for img in imgs:
            img_id = img.attrib.get("id", "")
            if img_id and img_id not in seen_image_ids:
                seen_image_ids.add(img_id)
                unique_imgs.append(img)
        section_image_counts[block_id] = len(imgs)
        total_images += len(unique_imgs)
        if len(imgs) == 0:
            failures.append(f"h2 section has no image: {title}")

        for img in imgs:
            width = int(img.attrib.get("width", "0") or "0")
            height = int(img.attrib.get("height", "0") or "0")
            name = img.attrib.get("name", "")
            if width <= 0 or height <= 0:
                failures.append(f"image missing width/height in section: {title} ({name})")
                continue
            if height > args.max_image_height:
                failures.append(f"image height too large ({height}px) in section: {title} ({name})")
            is_portrait = height > width
            if is_portrait and not has_keyword(title, PORTRAIT_SECTION_KEYWORDS):
                failures.append(f"portrait image used in non-portrait section: {title} ({name})")

    for block_id, title in critical_h3_sections:
        section_json = fetch_json(args.doc, scope="section", start_block_id=block_id)
        section_root = wrap_xml(section_json["data"]["document"]["content"])
        imgs = image_nodes(section_root)
        if len(imgs) == 0:
            failures.append(f"critical h3 section has no image: {title}")

    min_total_images = args.min_total_images if args.min_total_images is not None else max(len(h2_sections), 8)
    if total_images < min_total_images:
        failures.append(f"total images too few: {total_images} < {min_total_images}")

    summary.append(f"document_id={document_id}")
    summary.append(f"h2_sections={len(h2_sections)}")
    summary.append(f"critical_h3_sections={len(critical_h3_sections)}")
    summary.append(f"total_images={total_images}")
    summary.append(f"min_total_images={min_total_images}")

    print("VALIDATION SUMMARY")
    for line in summary:
        print(f"- {line}")

    if failures:
        print("\nVALIDATION FAILED")
        for item in failures:
            print(f"- {item}")
        sys.exit(1)

    print("\nVALIDATION PASSED")


if __name__ == "__main__":
    main()
