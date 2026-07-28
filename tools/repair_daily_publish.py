"""Bounded, item-level recovery for a completed daily publish stage.

It invokes the same ``brief_publish.publish`` function used by ``foi publish``.
The only difference is process supervision: an external Feishu call that hangs
can fail one item without preventing the remaining durable daily artifacts from
being republished.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from tools.brief_dedupe import load_keep_ids
from tools.brief_publish import _remote_by_source_url, canonical_source_url, resolve_cover_field_id
from tools.common.jsonl import read_jsonl


def _source_env(root: Path) -> None:
    for line in (root / ".env").read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _terminate_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--item-timeout-seconds", type=int, default=75)
    parser.add_argument("--covers-only", action="store_true")
    parser.add_argument("--rebuild-ledger", action="store_true")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    _source_env(root)
    run_dir = root / "data" / "daily_brief" / args.date
    base_token = os.environ["FOI_BASE_TOKEN"]
    table_id = next(
        row["id"] if "id" in row else row["table_id"]
        for row in __import__("tools.brief_publish", fromlist=["_list_base_tables"])._list_base_tables(base_token)
        if row.get("name") == f"资讯-{args.date[2:4]}-{args.date[5:7]}"
    )
    reviewed = {row["item_id"]: row for row in read_jsonl(run_dir / "reviewed_articles.jsonl")}
    keep_ids = load_keep_ids(run_dir) or set()
    remote = _remote_by_source_url(base_token, table_id)
    if args.rebuild_ledger:
        response = _run = subprocess.run(
            ["lark-cli", "base", "+record-list", "--as", "user", "--base-token", base_token,
             "--table-id", table_id, "--limit", "200", "--offset", "0", "--format", "json"],
            cwd=root, text=True, capture_output=True, check=True,
        )
        data = json.loads(response.stdout).get("data") or {}
        fields = {name: index for index, name in enumerate(data.get("fields") or [])}
        records = data.get("record_id_list") or []
        by_source = {
            canonical_source_url(str(row[fields["原文URL"]] or "")): (index, row)
            for index, row in enumerate(data.get("data") or [])
        }
        ledger = []
        for item_id in sorted(keep_ids):
            source = canonical_source_url(str(reviewed[item_id]["source_url"]))
            index, row = by_source[source]
            event_value = row[fields["可统计事件"]] if "可统计事件" in fields else []
            detail_doc = str(row[fields["详情文档"]] or "")
            markdown_url = re.fullmatch(r"\[[^]]*\]\((https?://[^)]+)\)", detail_doc)
            ledger.append({
                "item_id": item_id,
                "source_url": source,
                "detail_doc_url": markdown_url.group(1) if markdown_url else detail_doc,
                "feishu_record_id": str(records[index]),
                "cover": {"strategy": "existing"},
                "event_record_ids": [str(value.get("id")) for value in (event_value or []) if isinstance(value, dict) and value.get("id")],
                "entity_record_ids": [],
            })
        with (run_dir / "published.jsonl").open("w", encoding="utf-8") as handle:
            for row in ledger:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps({"rebuild_ledger": len(ledger)}, ensure_ascii=False))
        return 0
    receipt = run_dir / "publish_repair_receipts.jsonl"
    if args.covers_only:
        published = {row["item_id"]: row for row in read_jsonl(run_dir / "published.jsonl")}
        cover_field_id = resolve_cover_field_id(base_token, table_id)
        pending_covers = []
        for item_id in keep_ids:
            entry = published.get(item_id) or {}
            source = canonical_source_url(str(entry.get("source_url") or reviewed[item_id]["source_url"]))
            remote_entry = remote.get(source) or {}
            if not remote_entry.get("record_id") or remote_entry.get("has_cover"):
                continue
            image = next(
                (path for suffix in (".jpg", ".jpeg", ".png", ".webp", ".img")
                 if (path := (run_dir / "covers" / item_id).with_suffix(suffix)).is_file()),
                None,
            )
            pending_covers.append((item_id, str(remote_entry["record_id"]), image))
        for item_id, record_id, image in pending_covers:
            if image is None:
                record = {"item_id": item_id, "outcome": "missing_local_cover", "at": time.time()}
            else:
                child = subprocess.run(
                    ["lark-cli", "base", "+record-upload-attachment", "--as", "user", "--base-token", base_token,
                     "--table-id", table_id, "--record-id", record_id, "--field-id", cover_field_id,
                     "--file", str(image.relative_to(root)), "--format", "json"],
                    cwd=root, text=True, capture_output=True, timeout=args.item_timeout_seconds,
                )
                record = {"item_id": item_id, "outcome": "cover_uploaded" if child.returncode == 0 else "cover_failed",
                          "stdout": child.stdout[-1000:], "stderr": child.stderr[-1000:], "at": time.time()}
            with receipt.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(json.dumps(record, ensure_ascii=False), flush=True)
        return 0
    pending = sorted(
        item_id for item_id in keep_ids
        if canonical_source_url(str(reviewed[item_id]["source_url"])) not in remote
    )
    for item_id in pending:
        code = (
            "from pathlib import Path\n"
            "from tools.brief_publish import publish\n"
            f"print(publish(Path({str(run_dir)!r}), refresh_existing_docs=False, item_ids={{{item_id!r}}}))\n"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", code], cwd=root, env=os.environ.copy(), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )
        try:
            stdout, stderr = child.communicate(timeout=args.item_timeout_seconds)
            outcome = "published" if child.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            _terminate_group(child)
            stdout, stderr, outcome = "", "item publish timeout", "timeout"
        record = {"item_id": item_id, "outcome": outcome, "stdout": stdout[-1000:], "stderr": stderr[-1000:], "at": time.time()}
        with receipt.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(json.dumps(record, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
