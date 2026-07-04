import json

from tools.common.jsonl import read_jsonl, write_jsonl


def test_jsonl_round_trip(tmp_path):
    path = tmp_path / "items.jsonl"
    records = [{"run_id": "r1", "value": 1}, {"run_id": "r1", "value": 2}]

    write_jsonl(path, records)

    assert list(read_jsonl(path)) == records


def test_jsonl_reader_reports_bad_line(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text('{"ok": true}\nnot-json\n', encoding="utf-8")

    try:
        list(read_jsonl(path))
    except ValueError as exc:
        assert "line 2" in str(exc)
    else:
        raise AssertionError("bad JSONL line should raise")

