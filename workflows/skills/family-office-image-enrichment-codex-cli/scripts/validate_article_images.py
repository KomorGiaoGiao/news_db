#!/usr/bin/env python3
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

try:
    from PIL import Image
except Exception:
    Image = None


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

STOP_REQUIRED_IMAGE_H2_KEYWORDS = [
    "信息来源",
    "加入家办圈会员",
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


def should_stop_required_images(title):
    return has_keyword(title, STOP_REQUIRED_IMAGE_H2_KEYWORDS)


def image_duplicate_key(img):
    for attr in ("name", "file_token", "token", "src"):
        value = (img.attrib.get(attr, "") or "").strip()
        if value:
            return f"{attr}:{value.lower()}"
    return ""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_fingerprints(path):
    return {
        "hash": sha256_file(path),
        "perceptual_hash": perceptual_hash_file(path),
    }


def perceptual_hash_file(path):
    if Image is None:
        return None
    try:
        with Image.open(path) as image:
            image = image.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
            pixels = list(image.tobytes())
    except Exception:
        return None

    rows = [pixels[index * 32 : (index + 1) * 32] for index in range(32)]
    coeffs = []
    for u in range(8):
        for v in range(8):
            total = 0.0
            for x in range(32):
                cos_x = math.cos(((2 * x + 1) * u * math.pi) / 64)
                for y in range(32):
                    total += rows[x][y] * cos_x * math.cos(((2 * y + 1) * v * math.pi) / 64)
            coeffs.append(total)

    low_freq = coeffs[1:]
    median = sorted(low_freq)[len(low_freq) // 2]
    bits = 0
    for value in low_freq:
        bits = (bits << 1) | (1 if value > median else 0)
    return bits


def hamming_distance(left, right):
    return (left ^ right).bit_count()


def first_existing_with_suffix(base_path):
    for suffix in ("", ".jpg", ".jpeg", ".png", ".webp"):
        candidate = base_path + suffix
        if os.path.exists(candidate) and os.path.getsize(candidate) > 0:
            return candidate
    return None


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


def download_cover_fingerprints(doc):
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
        if result.returncode != 0:
            return None
        cover_path = first_existing_with_suffix(output)
        return file_fingerprints(cover_path) if cover_path else None


def image_label(record):
    img = record["img"]
    name = img.attrib.get("name", "") or img.attrib.get("id", "") or "unnamed-image"
    section = record.get("section", "")
    return f"{name} ({section})" if section else name


def download_image_hash_records(records):
    hash_records = []
    with tempfile.TemporaryDirectory(dir=os.getcwd()) as tmpdir:
        for index, record in enumerate(records, 1):
            img = record["img"]
            href = (img.attrib.get("href", "") or "").strip()
            if not href:
                continue
            name = img.attrib.get("name", f"image-{index}")
            output = os.path.join(os.path.basename(tmpdir), f"body_{index}")
            result = subprocess.run(
                ["curl", "-L", "--max-time", "45", "-o", output, href],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                continue
            path = first_existing_with_suffix(output) or output
            if os.path.exists(path) and os.path.getsize(path) > 0:
                fingerprints = file_fingerprints(path)
                hash_records.append(
                    {
                        "img": img,
                        "hash": fingerprints["hash"],
                        "perceptual_hash": fingerprints["perceptual_hash"],
                        "name": name,
                        "section": record.get("section", ""),
                        "id": img.attrib.get("id", ""),
                        "href": href,
                    }
                )
    return hash_records


def main():
    parser = argparse.ArgumentParser(description="Validate Feishu article image enrichment with hard-coded rules.")
    parser.add_argument("--doc", required=True, help="Feishu wiki/docx URL or doc id")
    parser.add_argument("--min-total-images", type=int, default=None, help="Override minimum total body images")
    parser.add_argument("--max-image-height", type=int, default=700, help="Fail if displayed image height exceeds this")
    parser.add_argument(
        "--perceptual-hash-threshold",
        type=int,
        default=6,
        help="Fail near-duplicate body images at or below this pHash Hamming distance; set negative to disable",
    )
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
    in_required_body = True
    for elem in outline_root.iter():
        if elem.tag == "h2":
            title = get_title_text(elem)
            if should_stop_required_images(title):
                in_required_body = False
            if in_required_body:
                h2_sections.append((elem.attrib.get("id", ""), title))
        elif elem.tag == "h3":
            title = get_title_text(elem)
            if in_required_body and has_keyword(title, DEFAULT_CRITICAL_H3_KEYWORDS):
                critical_h3_sections.append((elem.attrib.get("id", ""), title))

    if args.require_cover and not validate_cover(args.doc):
        failures.append("missing cover image")

    if not h2_sections:
        failures.append("no h2 sections found in outline")

    section_image_counts = {}
    total_images = 0
    seen_image_ids = set()
    seen_duplicate_keys = {}
    body_unique_image_records = []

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
                body_unique_image_records.append({"img": img, "section": title})
                duplicate_key = image_duplicate_key(img)
                if duplicate_key:
                    if duplicate_key in seen_duplicate_keys:
                        first_title = seen_duplicate_keys[duplicate_key]
                        name = img.attrib.get("name", duplicate_key)
                        failures.append(f"duplicate image in body: {name} ({first_title} / {title})")
                    else:
                        seen_duplicate_keys[duplicate_key] = title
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

    body_hash_records = download_image_hash_records(body_unique_image_records)
    seen_body_hashes = {}
    seen_body_perceptual_hashes = []
    for record in body_hash_records:
        body_hash = record["hash"]
        exact_duplicate = False
        if body_hash in seen_body_hashes:
            first_record = seen_body_hashes[body_hash]
            failures.append(
                "duplicate image content in body: "
                f"{image_label(first_record)} / {image_label(record)}"
            )
            exact_duplicate = True
        else:
            seen_body_hashes[body_hash] = record
        perceptual_hash = record.get("perceptual_hash")
        if perceptual_hash is not None and args.perceptual_hash_threshold >= 0 and not exact_duplicate:
            for first_record in seen_body_perceptual_hashes:
                distance = hamming_distance(first_record["perceptual_hash"], perceptual_hash)
                if distance <= args.perceptual_hash_threshold:
                    failures.append(
                        "near-duplicate image content in body "
                        f"(pHash distance {distance}): "
                        f"{image_label(first_record)} / {image_label(record)}"
                    )
                    break
            seen_body_perceptual_hashes.append(record)

    if args.require_cover:
        cover_fingerprints = download_cover_fingerprints(args.doc)
        if cover_fingerprints:
            for record in body_hash_records:
                if record["hash"] == cover_fingerprints["hash"]:
                    failures.append(f"cover duplicates body image: {image_label(record)}")
                    continue
                cover_phash = cover_fingerprints.get("perceptual_hash")
                body_phash = record.get("perceptual_hash")
                if (
                    cover_phash is not None
                    and body_phash is not None
                    and args.perceptual_hash_threshold >= 0
                ):
                    distance = hamming_distance(cover_phash, body_phash)
                    if distance <= args.perceptual_hash_threshold:
                        failures.append(
                            "cover near-duplicates body image "
                            f"(pHash distance {distance}): {image_label(record)}"
                        )

    summary.append(f"document_id={document_id}")
    summary.append(f"h2_sections={len(h2_sections)}")
    summary.append(f"critical_h3_sections={len(critical_h3_sections)}")
    summary.append(f"total_images={total_images}")
    summary.append(f"min_total_images={min_total_images}")
    summary.append(f"downloaded_body_images={len(body_hash_records)}")
    summary.append(
        "perceptual_hashed_body_images="
        f"{sum(1 for record in body_hash_records if record.get('perceptual_hash') is not None)}"
    )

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
