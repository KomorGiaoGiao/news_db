import json

from tools.build_firecrawl_needed import build_firecrawl_needed
from tools.common.jsonl import read_jsonl


def test_build_firecrawl_needed_includes_only_failed_sources(tmp_path):
    attempts = tmp_path / "attempts.jsonl"
    out = tmp_path / "needed.jsonl"
    summary_out = tmp_path / "summary.json"
    attempts.write_text(
        '{"domain":"failed.example","status":"failed","entrypoints":["https://failed.example/","https://failed.example/news/"],"failure_reason":"HTTP 403","pages_read":0}\n'
        '{"domain":"readable.example","status":"success_no_relevant","entrypoints":["https://readable.example/"],"pages_read":2}\n',
        encoding="utf-8",
    )

    summary = build_firecrawl_needed(str(attempts), str(out), str(summary_out))

    rows = list(read_jsonl(out))
    assert summary["requests_failed_sources"] == 1
    assert summary["firecrawl_candidate_sources"] == 1
    assert summary["first_pass_firecrawl_calls"] == 1
    assert [row["primary_entrypoint"] for row in rows] == ["https://failed.example/"]
    assert rows[0]["entrypoints"] == ["https://failed.example/", "https://failed.example/news/"]
    assert all(row["decision"] == "pending_user_approval" for row in rows)
    assert json.loads(summary_out.read_text(encoding="utf-8"))["requests_readable_sources"] == 1
