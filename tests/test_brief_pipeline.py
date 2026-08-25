import json
import signal
import subprocess

import pytest

from tools.brief_pipeline import (
    DEFAULT_SEARCH_WORKERS,
    Paths,
    _codex,
    _has_target_date,
    _rewrite_chinese_detail_as_original,
    _validate_chinese_original_sequence,
    _validate_original_sequence,
    _run_discovery,
    _run_fetch,
    _run_review,
    prepare_stage_rerun,
    run,
)
from tools.common.jsonl import read_jsonl, write_jsonl
from tools.daily_brief_contract import ContractError
from tools.common.text import stable_id

@pytest.fixture(autouse=True)
def _disable_discovery_stagger(monkeypatch):
    """Unit tests should not sleep 15s * worker_index on every discovery run."""
    monkeypatch.setattr("tools.brief_pipeline.DISCOVERY_WORKER_STAGGER_SECONDS", 0.0)


def _quota_discovery_rows(workstation, *, prefix: str | None = None):
    """Write a full per-worker discovery quota of valid URL rows."""
    base = prefix or f"https://example.com/{workstation.name}"
    return [
        {
            "url": f"{base}-{index}",
            "title": f"Story {index}",
            "search_run": workstation.name,
        }
        for index in range(30)
    ]


def test_review_refuses_model_that_changes_cached_body(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    source = "https://example.com/story"
    raw = "A" * 1000
    write_jsonl(paths.bodies, [{
        "url": source, "canonical_url": source, "source_name": "example.com", "fetch_method": "http",
        "raw_text": raw, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
        "date_published": "2026-07-08", "date_evidence_type": None, "title_original": "Story",
    }])

    def fake_codex(workstation, *_args, **_kwargs):
        write_jsonl(workstation / "reviewed_articles.jsonl", [{
            "item_id": stable_id("article", source), "source_url": source, "source_name": "example.com",
            "title_original": "Story", "published_date": "2026-07-08", "date_evidence": "datePublished",
            "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件",
            "raw_text": "model changed it",
        }])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    with pytest.raises(ContractError, match="accepted no strictly dated"):
        _run_review(paths, None)
    rejections = list(read_jsonl(paths.run / "review_rejections.jsonl"))
    assert rejections[0]["reason"] == "review output changed raw_text"


def test_review_refuses_date_that_is_not_exposed_by_fetched_page(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    source = "https://example.com/story"
    raw = "A" * 1000
    write_jsonl(paths.bodies, [{
        "url": source, "canonical_url": source, "source_name": "example.com", "fetch_method": "http",
        "raw_text": raw, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
        "date_published": None, "date_evidence_type": None, "title_original": "Story",
    }])

    def fake_codex(workstation, *_args, **_kwargs):
        write_jsonl(workstation / "reviewed_articles.jsonl", [{
            "item_id": stable_id("article", source), "source_url": source, "source_name": "example.com",
            "title_original": "Story", "published_date": "2026-07-08", "date_evidence": "invented",
            "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件", "raw_text": raw,
        }])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    with pytest.raises(ContractError, match="accepted no strictly dated"):
        _run_review(paths, None)


def test_visible_weekday_dateline_is_sufficient_date_evidence():
    assert _has_target_date({"date_published": None, "visible_date_text": "Thursday July 16 2026"}, "2026-07-16")


def test_visible_abbreviated_month_dateline_is_sufficient_date_evidence():
    assert _has_target_date({"date_published": None, "visible_date_text": "Jul 16, 2026"}, "2026-07-16")


def test_html_date_evidence_must_be_a_literal_page_excerpt():
    source = {"date_published": None, "visible_date_text": None, "raw_text": "", "page_html": "<p>Jul 16, 2026</p>"}
    assert _has_target_date(source, "2026-07-16", "Jul 16, 2026")
    assert not _has_target_date(source, "2026-07-16", "Jul 16, 2026 elsewhere")


def test_html_chinese_iso_date_evidence_is_sufficient_when_literal():
    source = {
        "date_published": None,
        "visible_date_text": None,
        "raw_text": "",
        "page_html": '<span>发布时间：2026-07-24 16:49:21</span>',
    }
    assert _has_target_date(source, "2026-07-24", "发布时间：2026-07-24 16:49:21")
    assert not _has_target_date(source, "2026-07-24", "发布时间：2026-07-25 16:49:21")


def test_html_date_value_is_sufficient_when_chinatax_markup_splits_label_and_value():
    source = {
        "date_published": None,
        "visible_date_text": None,
        "raw_text": "",
        "page_html": '<span>发布时间：<PUBLISHTIME>2026-07-24 16:49:21</PUBLISHTIME></span>',
    }
    assert _has_target_date(source, "2026-07-24", "2026-07-24 16:49:21")


def test_chinese_source_accepts_null_original_paragraphs():
    detail = {"paragraphs": [{"zh": "财政部税务总局发布公告。", "original": None}]}
    _validate_original_sequence(detail, "财政部税务总局发布公告。", "article_cn")
    _validate_chinese_original_sequence(detail, "财政部税务总局发布公告。", "article_cn")


def test_chinese_source_rejects_rewritten_original_paragraphs():
    detail = {"paragraphs": [{"zh": "财政部发布新规。", "original": None}]}
    with pytest.raises(ContractError, match="Chinese original is not an approved body excerpt"):
        _validate_chinese_original_sequence(detail, "财政部税务总局发布公告。", "article_cn")


def test_rewrite_chinese_detail_uses_approved_original_text_without_translation():
    article = {"item_id": "article_cn", "raw_text": "财政部税务总局发布公告。"}
    detail = {"paragraphs": [{"zh": "译文", "original": "财政部税务总局发布公告。"}]}

    rewritten = _rewrite_chinese_detail_as_original(article, detail)

    assert rewritten["paragraphs"] == [{"zh": "财政部税务总局发布公告。", "original": None}]


def test_review_rederives_visible_date_from_cached_body(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-16")
    paths.run.mkdir(parents=True)
    source = "https://example.com/story"
    raw = "Thursday July 16 2026 " + "A" * 1000
    write_jsonl(paths.bodies, [{"url": source, "canonical_url": source, "source_name": "example.com", "fetch_method": "http",
        "raw_text": raw, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
        "date_published": None, "date_evidence_type": None, "title_original": "Story"}])
    def fake_codex(workstation, *_args, **_kwargs):
        body = next(read_jsonl(workstation / "article_bodies.jsonl"))
        assert body["visible_date_text"] == "Thursday July 16 2026"
        write_jsonl(workstation / "reviewed_articles.jsonl", [{"item_id": stable_id("article", source), "source_url": source,
            "source_name": "example.com", "title_original": "Story", "published_date": "2026-07-16", "date_evidence": "visible",
            "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件", "raw_text": raw}])
    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_review(paths, None)
    assert len(list(read_jsonl(paths.reviewed))) == 1


def test_review_rederives_chinatax_pubdate_from_cached_html(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-24")
    paths.run.mkdir(parents=True)
    source = "https://example.com/tax"
    raw = "正文" * 500
    write_jsonl(paths.bodies, [{"url": source, "canonical_url": source, "source_name": "example.com", "fetch_method": "http",
        "raw_text": raw, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
        "date_published": None, "date_evidence_type": None, "title_original": "公告"}])
    raw_html = paths.raw_html
    raw_html.mkdir()
    (raw_html / f"{stable_id('html', source)}.html").write_text(
        '<meta name="PubDate" content="2026-07-24 16:49:21">', encoding="utf-8"
    )

    def fake_codex(workstation, *_args, **_kwargs):
        body = next(read_jsonl(workstation / "article_bodies.jsonl"))
        assert body["date_published"] == "2026-07-24"
        write_jsonl(workstation / "reviewed_articles.jsonl", [{
            "item_id": stable_id("article", source), "source_url": source, "source_name": "example.com",
            "title_original": "公告", "published_date": "2026-07-24", "date_evidence": "2026-07-24 16:49:21",
            "category": "信托、税务与财富结构", "region_tags": ["中国内地"], "content_shape": "政策解读", "raw_text": raw,
        }])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_review(paths, None)
    assert len(list(read_jsonl(paths.reviewed))) == 1


def test_review_isolates_articles_and_keeps_valid_rows_when_one_is_invalid(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    good, bad = "https://example.com/good", "https://example.com/bad"
    bodies = []
    for url in (good, bad):
        bodies.append({"url": url, "canonical_url": url, "source_name": "example.com", "fetch_method": "http",
            "raw_text": "A" * 1000, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
            "date_published": "2026-07-08", "date_evidence_type": None, "title_original": url.rsplit("/", 1)[1]})
    write_jsonl(paths.bodies, bodies)
    def fake_codex(workstation, *_args, **_kwargs):
        body = next(read_jsonl(workstation / "article_bodies.jsonl"))
        row = {"item_id": stable_id("article", body["canonical_url"]), "source_url": body["canonical_url"],
            "source_name": body["source_name"], "title_original": body["title_original"], "published_date": "2026-07-08",
            "date_evidence": "datePublished", "category": "投资与配置动向", "region_tags": ["美国"],
            "content_shape": "具体事件", "raw_text": body["raw_text"]}
        if body["canonical_url"] == bad: row["category"] = "投资"
        write_jsonl(workstation / "reviewed_articles.jsonl", [row])
    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_review(paths, None)
    assert [row["source_url"] for row in read_jsonl(paths.reviewed)] == [good]
    rejected = list(read_jsonl(paths.run / "review_rejections.jsonl"))
    assert rejected == [{"source_url": bad, "reason": "category is not in the 11-category taxonomy"}]


def test_review_writes_an_explicit_rejection_when_worker_leaves_no_receipt(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    source = "https://example.com/story"
    write_jsonl(paths.bodies, [{"url": source, "canonical_url": source, "source_name": "example.com", "fetch_method": "http",
        "raw_text": "A" * 1000, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
        "date_published": "2026-07-08", "date_evidence_type": None, "title_original": "Story"}])
    monkeypatch.setattr("tools.brief_pipeline._codex", lambda *_args, **_kwargs: None)
    with pytest.raises(ContractError, match="accepted no strictly dated"):
        _run_review(paths, None)
    assert list(read_jsonl(paths.run / "review_rejections.jsonl")) == [
        {"source_url": source, "reason": "review worker wrote no receipt"}
    ]


def test_review_resume_skips_existing_receipts(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    accepted_url, pending_url = "https://example.com/accepted", "https://example.com/pending"
    raw = "A" * 1000
    bodies = [{"url": url, "canonical_url": url, "source_name": "example.com", "fetch_method": "http",
        "raw_text": raw, "body_status": "usable", "body_reason": "ok", "visible_date_text": None,
        "date_published": "2026-07-08", "date_evidence_type": None, "title_original": url.rsplit("/", 1)[1]}
        for url in (accepted_url, pending_url)]
    write_jsonl(paths.bodies, bodies)
    existing = {"item_id": stable_id("article", accepted_url), "source_url": accepted_url,
        "source_name": "example.com", "title_original": "accepted", "published_date": "2026-07-08",
        "date_evidence": "datePublished", "category": "投资与配置动向", "region_tags": ["美国"],
        "content_shape": "具体事件", "raw_text": raw}
    write_jsonl(paths.reviewed, [existing])
    calls = []
    def fake_codex(workstation, *_args, **_kwargs):
        body = next(read_jsonl(workstation / "article_bodies.jsonl"))
        calls.append(body["canonical_url"])
        row = {**existing, "item_id": stable_id("article", pending_url), "source_url": pending_url,
            "title_original": "pending"}
        write_jsonl(workstation / "reviewed_articles.jsonl", [row])
    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_review(paths, None)
    assert calls == [pending_url]
    assert [row["source_url"] for row in read_jsonl(paths.reviewed)] == [accepted_url, pending_url]


def test_discovery_runs_independent_workers_and_deduplicates_urls(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        calls.append((workstation.name, search))
        index = workstation.name.rsplit("-", 1)[1]
        rows = [{"url": "https://example.com/shared", "title": "Shared", "search_run": workstation.name}]
        rows.extend(
            {
                "url": f"https://example.com/{index}-{n}",
                "title": f"Story {n}",
                "search_run": workstation.name,
            }
            for n in range(29)
        )
        write_jsonl(workstation / "discovery_urls.jsonl", rows)

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 20, rounds=3)

    rows = list(__import__("tools.common.jsonl", fromlist=["read_jsonl"]).read_jsonl(paths.discovery))
    assert len(calls) == 60
    assert all(search for _, search in calls)
    # 1 shared URL + 20 workers * 29 unique = 581 unique across all rounds (same map each round)
    assert len(rows) == 1 + 20 * 29
    summary = json.loads((paths.run / "discovery_summary.json").read_text(encoding="utf-8"))
    assert summary["total_workers"] == 60 and summary["unique_urls"] == 1 + 20 * 29
    assert all(len(list(read_jsonl(paths.run / f"discovery_round_{round}.jsonl"))) == 1 + 20 * 29 for round in (1, 2, 3))


def test_discovery_respects_search_rounds_parameter(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        calls.append((workstation.name, search, _prompt))
        write_jsonl(workstation / "discovery_urls.jsonl", _quota_discovery_rows(workstation))

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 5, rounds=1)

    rows = list(__import__("tools.common.jsonl", fromlist=["read_jsonl"]).read_jsonl(paths.discovery))
    assert len(calls) == 5
    assert all(search for _, search, _ in calls)
    assert all("第 1/1 轮" in prompt for _, _, prompt in calls)
    assert len(rows) == 5 * 30
    summary = json.loads((paths.run / "discovery_summary.json").read_text(encoding="utf-8"))
    assert summary["rounds"] == 1 and summary["total_workers"] == 5 and summary["unique_urls"] == 5 * 30
    assert (paths.run / "discovery_round_1.jsonl").exists()
    assert not (paths.run / "discovery_round_2.jsonl").exists()


def test_default_discovery_uses_seven_distinct_regional_workstations(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    prompts = []

    def fake_codex(workstation, prompt, _model, *, search=False, **_kwargs):
        prompts.append(prompt)
        write_jsonl(workstation / "discovery_urls.jsonl", _quota_discovery_rows(workstation))

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, DEFAULT_SEARCH_WORKERS, rounds=1)

    assert DEFAULT_SEARCH_WORKERS == 7
    assert len(prompts) == 7
    for responsibility in (
        "中国大陆：政策、监管与司法",
        "中国大陆：家族财富与商业生态",
        "香港、新加坡及亚洲跨境",
        "北美",
        "欧洲、英国与瑞士",
        "中东、阿联酋及新兴财富中心",
        "全球补漏",
    ):
        assert sum(responsibility in prompt for prompt in prompts) == 1
    china_policy_prompt = next(prompt for prompt in prompts if "中国大陆：政策、监管与司法" in prompt)
    assert "mof.gov.cn" in china_policy_prompt
    assert "chinatax.gov.cn" in china_policy_prompt
    assert "离岸信托" in china_policy_prompt


def test_discovery_prompt_requires_30_to_40_urls_and_uses_search_timeout_policy(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, prompt, _model, *, search=False, max_attempts=None, timeout_seconds=None, **_kwargs):
        calls.append({
            "search": search,
            "max_attempts": max_attempts,
            "timeout_seconds": timeout_seconds,
            "prompt": prompt,
        })
        write_jsonl(workstation / "discovery_urls.jsonl", _quota_discovery_rows(workstation))

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 1, rounds=1)
    assert len(calls) == 1
    call = calls[0]
    assert call["search"] is True
    # The worker owns the retry so it can validate the URL artifact after each
    # normal Codex exit; each individual CLI invocation runs once.
    assert call["max_attempts"] == 1
    assert call["timeout_seconds"] == 600
    assert "至少提供 30 条" in call["prompt"]
    assert "最多 40 条" in call["prompt"]
    assert "边搜边落盘" in call["prompt"]
    assert "活动注册、会议日程、课程/网络研讨会" in call["prompt"]
    assert "公司/慈善机构注册查询页" in call["prompt"]
    assert "宁可少于目标数量" not in call["prompt"]


def test_discovery_empty_clean_exit_gets_one_model_continuation(tmp_path, monkeypatch):
    """A clean under-quota exit receives one output-gate feedback call."""
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        calls.append(workstation.name)

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    with pytest.raises(ContractError, match="discovery produced no valid URLs"):
        _run_discovery(paths, None, 1, rounds=1)

    assert calls == ["round-1-worker-01", "round-1-worker-01"]
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(
        row.get("empty_output")
        and row.get("infra_retryable") is False
        and row.get("model_continuation") is True
        for row in failures
    )


def test_discovery_requires_min_urls_quota(tmp_path, monkeypatch):
    """One URL is under-quota and must not be accepted as workstation success."""
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, prompt, _model, *, search=False, **_kwargs):
        calls.append(prompt)
        if len(calls) == 1:
            write_jsonl(workstation / "discovery_urls.jsonl", [
                {"url": "https://example.com/only", "title": "Only", "search_run": workstation.name},
            ])
            return
        existing = list(read_jsonl(workstation / "discovery_urls.jsonl"))
        write_jsonl(workstation / "discovery_urls.jsonl", existing + [
            {
                "url": f"https://example.com/continued-{index}",
                "title": f"Continued {index}",
                "search_run": workstation.name,
            }
            for index in range(29)
        ])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 1, rounds=1)

    assert len(calls) == 2
    assert "输出不足的明确续搜指令" in calls[1]
    assert len(list(read_jsonl(paths.discovery))) == 30
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(
        row.get("thin_output")
        and row.get("url_rows") == 1
        and row.get("model_continuation") is True
        for row in failures
    )


def test_discovery_prompt_requires_in_session_continue_not_process_retry(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    prompts = []

    def fake_codex(workstation, prompt, _model, *, search=False, persist_cli_output=False, attempt_label=None, **_kwargs):
        prompts.append({"prompt": prompt, "persist": persist_cli_output, "label": attempt_label})
        write_jsonl(workstation / "discovery_urls.jsonl", [
            {
                "url": f"https://example.com/story-{index}",
                "title": f"Story {index}",
                "search_run": workstation.name,
            }
            for index in range(30)
        ])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 1, rounds=1)

    assert len(prompts) == 1
    assert prompts[0]["persist"] is True
    assert prompts[0]["label"] == "attempt-1"
    assert "本会话内" in prompts[0]["prompt"]
    assert "不会因为你只写了 0 到 29 条就轻易重跑工位" in prompts[0]["prompt"]
    assert len(list(read_jsonl(paths.discovery))) == 30


def test_discovery_keeps_workstation_after_total_empty_failure(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        (workstation / "codex_attempt-1.stdout.txt").write_text("chat only, no file write", encoding="utf-8")

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    with pytest.raises(ContractError, match="discovery produced no valid URLs"):
        _run_discovery(paths, None, 1, rounds=1)

    workstation = paths.run / "discovery_workstations" / "round-1-worker-01"
    assert workstation.exists()
    assert (workstation / "discovery_urls.jsonl").exists()
    assert (workstation / "codex_attempt-1.stdout.txt").read_text(encoding="utf-8") == "chat only, no file write"
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    # The output gate gets exactly one continuation call before terminal failure.
    assert sum(1 for row in failures if row.get("empty_output")) == 2


def test_discovery_staggers_worker_start(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        write_jsonl(workstation / "discovery_urls.jsonl", [
            {
                "url": f"https://example.com/{workstation.name}-{index}",
                "title": f"Story {index}",
                "search_run": workstation.name,
            }
            for index in range(30)
        ])

    monkeypatch.setattr("tools.brief_pipeline.DISCOVERY_WORKER_STAGGER_SECONDS", 15.0)
    monkeypatch.setattr("tools.brief_pipeline.time.sleep", fake_sleep)
    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 3, rounds=1)

    # worker-01 has stagger 0 and should not sleep; only positive staggers call sleep
    assert sorted(sleeps) == [15.0, 30.0]


def test_codex_persists_cli_output_when_requested(tmp_path, monkeypatch):
    class Process:
        pid = 123
        returncode = 0

        def communicate(self, timeout=None):
            return "hello-stdout", "hello-stderr"

    monkeypatch.setattr(
        "tools.brief_pipeline.subprocess.Popen",
        lambda command, **kwargs: Process(),
    )
    workstation = tmp_path / "ws"
    workstation.mkdir()
    _codex(workstation, "prompt", None, persist_cli_output=True, attempt_label="attempt-1")
    assert (workstation / "codex_attempt-1.stdout.txt").read_text(encoding="utf-8") == "hello-stdout"
    assert (workstation / "codex_attempt-1.stderr.txt").read_text(encoding="utf-8") == "hello-stderr"
    meta = json.loads((workstation / "codex_attempt-1.meta.json").read_text(encoding="utf-8"))
    assert meta["returncode"] == 0
    assert meta["timed_out"] is False
    assert meta["stdout_chars"] == len("hello-stdout")


def test_discovery_partial_harvest_keeps_urls_when_codex_fails(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)

    def fake_codex(workstation, _prompt, _model, *, search=False, max_attempts=None, timeout_seconds=None, **_kwargs):
        write_jsonl(workstation / "discovery_urls.jsonl", [
            {
                "url": f"https://example.com/partial-{index}",
                "title": f"P{index}",
                "search_run": workstation.name,
            }
            for index in range(30)
        ])
        raise RuntimeError("timed out after 600s")

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 1, rounds=1)

    rows = list(read_jsonl(paths.discovery))
    assert len(rows) == 30
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert len(failures) == 1
    assert failures[0]["partial_harvest"] is True
    assert failures[0]["harvested"] == 30
    assert "RuntimeError" in failures[0]["error"]


def test_discovery_infra_timeout_with_thin_output_retries_once(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, prompt, _model, *, search=False, attempt_label=None, **_kwargs):
        calls.append({"label": attempt_label, "infra_note": "基础设施故障" in prompt})
        if len(calls) == 1:
            write_jsonl(workstation / "discovery_urls.jsonl", [
                {"url": "https://example.com/thin", "title": "Thin", "search_run": workstation.name},
            ])
            raise RuntimeError("timed out after 600s")
        write_jsonl(workstation / "discovery_urls.jsonl", [
            {
                "url": f"https://example.com/ok-{index}",
                "title": f"OK {index}",
                "search_run": workstation.name,
            }
            for index in range(30)
        ])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 1, rounds=1)

    assert [c["label"] for c in calls] == ["attempt-1", "attempt-2"]
    assert calls[1]["infra_note"] is True
    assert len(list(read_jsonl(paths.discovery))) == 30
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(row.get("infra_retryable") is True and row.get("thin_output") for row in failures)


def test_discovery_failure_without_urls_still_records_error(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, _prompt, _model, *, search=False, max_attempts=None, timeout_seconds=None, **_kwargs):
        calls.append(workstation.name)
        raise RuntimeError("codex boom")

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    with pytest.raises(ContractError, match="discovery produced no valid URLs"):
        _run_discovery(paths, None, 1, rounds=1)
    # Non-infra errors do not get a casual second process attempt.
    assert calls == ["round-1-worker-01"]
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(row.get("empty_output") and row.get("attempt") == 1 and "codex boom" in str(row.get("error")) for row in failures)
    assert any("codex boom" in str(row.get("error")) and row.get("partial_harvest") is not True for row in failures)
    assert any(row.get("infra_retryable") is False for row in failures)


def test_discovery_retries_after_timeout_with_zero_urls(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, prompt, _model, *, search=False, attempt_label=None, **_kwargs):
        calls.append(attempt_label)
        if len(calls) == 1:
            raise RuntimeError("timed out after 600s")
        write_jsonl(workstation / "discovery_urls.jsonl", _quota_discovery_rows(workstation))

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 1, rounds=1)
    assert calls == ["attempt-1", "attempt-2"]
    assert len(list(read_jsonl(paths.discovery))) == 30
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(row.get("infra_retryable") is True and row.get("empty_output") for row in failures)


def test_discovery_effort_stats_prefers_attempts_file_then_stderr(tmp_path):
    from tools.brief_pipeline import _discovery_effort_stats

    workstation = tmp_path / "ws"
    workstation.mkdir()
    write_jsonl(workstation / "discovery_attempts.jsonl", [
        {"query": "q1", "kept": 0, "rejected_count": 3},
        {"query": "q2", "kept": 1, "rejected_count": 0},
    ])
    (workstation / "codex_attempt-1.stderr.txt").write_text(
        "web search: a\nweb search: b\nweb search: c\nweb search: d\n",
        encoding="utf-8",
    )
    stats = _discovery_effort_stats(workstation, "attempt-1")
    assert stats["search_count"] == 2
    assert stats["search_count_source"] == "attempts_file"

    (workstation / "discovery_attempts.jsonl").write_text("", encoding="utf-8")
    stats = _discovery_effort_stats(workstation, "attempt-1")
    assert stats["search_count"] == 4
    assert stats["search_count_source"] == "stderr_web_search"


def test_discovery_early_stop_gets_model_continuation(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, prompt, _model, *, search=False, attempt_label=None, **_kwargs):
        calls.append({
            "label": attempt_label,
            "must_continue": "排除噪音页不是终点" in prompt or "换 query 继续" in prompt,
            "continuation": "输出不足的明确续搜指令" in prompt,
        })
        # Too few searches + zero URLs => early_stop diagnostic only
        write_jsonl(workstation / "discovery_attempts.jsonl", [
            {"query": "only-one", "kept": 0, "rejected_count": 5},
        ])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    monkeypatch.setattr("tools.brief_pipeline.DISCOVERY_MIN_SEARCH_ATTEMPTS", 10)
    with pytest.raises(ContractError, match="discovery produced no valid URLs"):
        _run_discovery(paths, None, 1, rounds=1)

    assert [c["label"] for c in calls] == ["attempt-1", "attempt-2"]
    assert calls[0]["must_continue"] is True
    assert calls[1]["continuation"] is True
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(
        row.get("early_stop") is True
        and row.get("attempt") == 1
        and row.get("infra_retryable") is False
        and row.get("model_continuation") is True
        for row in failures
    )


def test_discovery_empty_with_enough_searches_gets_model_continuation(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, prompt, _model, *, search=False, attempt_label=None, **_kwargs):
        calls.append(attempt_label)
        write_jsonl(
            workstation / "discovery_attempts.jsonl",
            [{"query": f"q{i}", "kept": 0, "rejected_count": 2} for i in range(12)],
        )
        return

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    monkeypatch.setattr("tools.brief_pipeline.DISCOVERY_MIN_SEARCH_ATTEMPTS", 10)
    with pytest.raises(ContractError, match="produced no valid URLs|need >="):
        _run_discovery(paths, None, 1, rounds=1)
    assert calls == ["attempt-1", "attempt-2"]
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any(row.get("empty_output") and row.get("early_stop") is False and row.get("attempt") == 1 for row in failures)
    assert any("keep searching in-session" in str(row.get("error") or "") or row.get("empty_output") for row in failures)


def test_codex_places_live_search_before_exec(tmp_path, monkeypatch):
    calls = []
    class Process:
        pid = 123
        returncode = 0

        def communicate(self, timeout=None):
            return "", ""

    monkeypatch.setattr("tools.brief_pipeline.subprocess.Popen", lambda command, **kwargs: calls.append(command) or Process())
    _codex(tmp_path, "search", "gpt-5.4", search=True)
    assert calls[0][:3] == ["codex", "--search", "exec"]
    assert "-c" in calls[0]
    config_value = calls[0][calls[0].index("-c") + 1]
    assert 'name="agent-reach"' in config_value
    assert "enabled=false" in config_value


def test_codex_can_skip_skill_disable_via_env(tmp_path, monkeypatch):
    calls = []
    class Process:
        pid = 123
        returncode = 0

        def communicate(self, timeout=None):
            return "", ""

    monkeypatch.setenv("FOI_CODEX_DISABLED_SKILLS", "none")
    monkeypatch.setattr("tools.brief_pipeline.subprocess.Popen", lambda command, **kwargs: calls.append(command) or Process())
    _codex(tmp_path, "search", "gpt-5.4", search=True)
    assert "-c" not in calls[0]


def test_codex_timeout_terminates_process_group_before_retry(tmp_path, monkeypatch):
    processes = []
    killed = []

    class Process:
        returncode = None

        def __init__(self):
            self.pid = 1000 + len(processes)
            self.communications = 0

        def communicate(self, timeout=None):
            self.communications += 1
            if self.communications == 1:
                raise subprocess.TimeoutExpired("codex", timeout)
            self.returncode = -15
            return "", ""

    def fake_popen(*_args, **_kwargs):
        process = Process()
        processes.append(process)
        return process

    monkeypatch.setattr("tools.brief_pipeline.subprocess.Popen", fake_popen)
    monkeypatch.setattr("tools.brief_pipeline.os.killpg", lambda pid, sig: killed.append((pid, sig)))

    with pytest.raises(RuntimeError, match="timed out after 1s"):
        _codex(tmp_path, "write", None, max_attempts=1, timeout_seconds=1)

    assert killed == [(1000, signal.SIGTERM)]
    assert processes[0].communications == 2


def test_fetch_appends_each_completed_url_and_resumes_existing_rows(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    first = "https://example.com/first"
    second = "https://example.com/second"
    write_jsonl(paths.discovery, [
        {"url": first, "title": "First", "search_run": "test"},
        {"url": second, "title": "Second", "search_run": "test"},
    ])
    write_jsonl(paths.bodies, [{"url": first, "canonical_url": first, "source_name": "example.com", "fetch_method": "http",
        "raw_text": "", "body_status": "unusable", "body_reason": "body_missing", "visible_date_text": None,
        "date_published": None, "date_evidence_type": None, "title_original": "First"}])
    calls = []
    monkeypatch.setattr("tools.brief_pipeline.fetch", lambda url, **_kwargs: calls.append(url) or {
        "content": "<article><p>" + "A" * 1000 + "</p></article>", "content_format": "html", "fetch_method": "http"})
    _run_fetch(paths)
    assert calls == [second]
    assert [row["url"] for row in read_jsonl(paths.bodies)] == [first, second]



def test_fetch_isolates_one_url_failure_and_continues(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    good = "https://example.com/good"
    bad = "https://example.com/bad"
    write_jsonl(paths.discovery, [
        {"url": good, "title": "Good", "search_run": "test"},
        {"url": bad, "title": "Bad", "search_run": "test"},
    ])

    def fake_fetch(url, **_kwargs):
        if url == bad:
            raise RuntimeError("boom")
        return {"content": "<article><p>" + "A" * 1000 + "</p></article>", "content_format": "html", "fetch_method": "http"}

    monkeypatch.setattr("tools.brief_pipeline.fetch", fake_fetch)
    _run_fetch(paths)
    rows = list(read_jsonl(paths.bodies))
    assert {row["url"] for row in rows} == {good, bad}
    by_url = {row["url"]: row for row in rows}
    assert by_url[good]["body_status"] == "usable"
    assert by_url[bad]["body_status"] == "unusable"
    failures = list(read_jsonl(paths.run / "fetch_failures.jsonl"))
    assert len(failures) == 1 and failures[0]["url"] == bad


def test_discovery_isolates_one_worker_failure(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    calls = []

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        calls.append(workstation.name)
        if workstation.name.endswith("01"):
            raise RuntimeError("worker-01 exploded")
        write_jsonl(workstation / "discovery_urls.jsonl", _quota_discovery_rows(workstation))

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _run_discovery(paths, None, 3, rounds=1)
    rows = list(read_jsonl(paths.discovery))
    assert len(rows) == 60
    failures = list(read_jsonl(paths.run / "discovery_failures.jsonl"))
    assert any("worker-01" in str(row.get("search_run")) for row in failures)
    # Non-infra worker explosions do not get a casual second process attempt.
    assert calls.count("round-1-worker-01") == 1
    assert calls.count("round-1-worker-02") == 1
    assert calls.count("round-1-worker-03") == 1


def test_fetch_caches_raw_http_html_by_stable_url_id(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    source = "https://example.com/story"
    write_jsonl(paths.discovery, [{"url": source, "title": "Story", "search_run": "test"}])
    html = "<article><p>" + "A" * 1000 + "</p></article>"
    monkeypatch.setattr("tools.brief_pipeline.fetch", lambda *_args, **_kwargs: {
        "content": html, "content_format": "html", "fetch_method": "http"})
    _run_fetch(paths)
    assert (paths.raw_html / f"{stable_id('html', source)}.html").read_text(encoding="utf-8") == html


def test_single_article_writing_retries_a_display_format_error(tmp_path, monkeypatch):
    from tools.brief_pipeline import _write_one

    article = {
        "item_id": "article_1", "source_url": "https://example.com/story", "source_name": "example.com",
        "title_original": "Story", "published_date": "2026-07-08", "date_evidence": "datePublished",
        "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件", "raw_text": "English body.",
    }
    skill = tmp_path / "single-brief-format.md"
    skill.write_text("format", encoding="utf-8")
    calls = []
    def fake_codex(workstation, prompt, *_args, **_kwargs):
        calls.append(prompt)
        if "translation fidelity auditor" in prompt:
            (workstation / "translation_audit.json").write_text(
                '{"status":"pass","issues":[]}', encoding="utf-8"
            )
            return
        title = "短标题" if len(calls) == 1 else "测" * 18
        commentary = ["评"] if len(calls) == 1 else ["评" * 110, "论" * 110]
        write_jsonl(workstation / "detail_briefs.jsonl", [{
            "status": "ok", "item_id": "article_1", "title_zh": title, "quicklook_zh": "快" * 150,
            "keywords": ["投资与配置动向", "投资配置", "财富管理"],
            "paragraphs": [{"zh": "中文正文。", "original": "English body."}],
            "commentary_zh": commentary,
            "source": {"name": "example.com", "url": "https://example.com/story"},
        }])
    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _article, detail, error = _write_one(tmp_path, article, skill, None, 1)
    assert error is None and detail["title_zh"] == "测" * 18 and len(calls) == 3
    assert "结构自检" in calls[1]
    assert "合格范围" not in calls[1]


def test_translation_fidelity_rejects_editorial_rewrite(tmp_path, monkeypatch):
    from tools.brief_pipeline import _validate_translation_fidelity

    detail = {"paragraphs": [{"original": "The firm announced a new fund.", "zh": "该机构借新基金重塑全球资本版图。"}]}
    article = {"item_id": "article_1"}

    def fake_codex(workstation, *_args, **_kwargs):
        (workstation / "translation_audit.json").write_text(
            '{"status":"fail","issues":[{"paragraph_index":1,"type":"rewrite","required_fix":"remove the unsupported global-capital claim"}]}',
            encoding="utf-8",
        )

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)

    with pytest.raises(ContractError, match="translation fidelity failed: paragraph 1: rewrite"):
        _validate_translation_fidelity(tmp_path, detail, article, None)


def test_writing_retries_after_translation_audit_rejects_rewrite(tmp_path, monkeypatch):
    from tools.brief_pipeline import _write_one

    article = {
        "item_id": "article_1", "source_url": "https://example.com/story", "source_name": "example.com",
        "title_original": "Story", "published_date": "2026-07-08", "date_evidence": "datePublished",
        "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件",
        "raw_text": "The firm announced a new fund.",
    }
    skill = tmp_path / "single-brief-format.md"
    skill.write_text("format", encoding="utf-8")
    prompts = []
    audit_calls = 0

    def fake_codex(workstation, prompt, *_args, **_kwargs):
        nonlocal audit_calls
        prompts.append(prompt)
        if "translation fidelity auditor" in prompt:
            audit_calls += 1
            audit = (
                '{"status":"fail","issues":[{"paragraph_index":1,"type":"rewrite",'
                '"required_fix":"remove the unsupported claim"}]}'
                if audit_calls == 1 else '{"status":"pass","issues":[]}'
            )
            (workstation / "translation_audit.json").write_text(audit, encoding="utf-8")
            return
        write_jsonl(workstation / "detail_briefs.jsonl", [{
            "status": "ok", "item_id": "article_1", "title_zh": "测" * 18, "quicklook_zh": "快" * 150,
            "keywords": ["投资与配置动向", "投资配置"],
            "paragraphs": [{"zh": "该公司宣布了一只新基金。", "original": article["raw_text"]}],
            "commentary_zh": ["评" * 110, "论" * 110],
            "source": {"name": "example.com", "url": "https://example.com/story"},
        }])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    _article, detail, error = _write_one(tmp_path, article, skill, None, 1)

    assert error is None and detail is not None and audit_calls == 2
    retry_prompt = prompts[2]
    assert "translation fidelity failed: paragraph 1: rewrite: remove the unsupported claim" in retry_prompt
    assert "逐段重译，不得新增原文没有的事实" in retry_prompt


def test_writing_retry_feedback_reports_structural_guidance_without_length_targets(tmp_path):
    from tools.brief_pipeline import _writing_retry_feedback

    output = tmp_path / "detail_briefs.jsonl"
    write_jsonl(output, [{
        "status": "ok", "item_id": "article_1", "title_zh": "标" * 17,
        "quicklook_zh": "快" * 149, "keywords": ["投资与配置动向", "投资配置"],
        "paragraphs": [{"zh": "中文正文。", "original": "English body."}],
        "commentary_zh": ["评" * 109, "论" * 181],
        "source": {"name": "example.com", "url": "https://example.com/story"},
    }])

    feedback = _writing_retry_feedback(output, "schema validation failed")

    assert "结构自检" in feedback
    assert "字段类型、单段/两段结构" in feedback
    assert "合格范围" not in feedback
    assert "安全目标" not in feedback


def test_detail_brief_accepts_variable_keyword_count(tmp_path):
    from tools.sync_feishu_detail_docs import _load_detail_briefs

    path = tmp_path / "detail_briefs.jsonl"
    write_jsonl(path, [{
        "status": "ok", "item_id": "article_1", "title_zh": "测" * 18, "quicklook_zh": "快" * 150,
        "keywords": ["投资与配置动向", "投资配置", "财富管理", "AI"],
        "paragraphs": [{"zh": "中文正文。", "original": "English body."}],
        "commentary_zh": ["评" * 110, "论" * 110],
        "source": {"name": "example.com", "url": "https://example.com/story"},
    }])
    assert _load_detail_briefs(path)["article_1"]["keywords"][-1] == "AI"


def test_detail_brief_format_does_not_impose_chinese_length_limits():
    from tools.sync_feishu_detail_docs import DetailBriefModel

    brief = {
        "status": "ok", "item_id": "article_1", "title_zh": "短",
        "quicklook_zh": "快览", "keywords": ["投资与配置动向", "投资配置"],
        "paragraphs": [{"zh": "正文", "original": "Body"}],
        "commentary_zh": ["评", "论"],
        "source": {"name": "example.com", "url": "https://example.com/story"},
        "cover_anchors": [],
    }

    assert DetailBriefModel.model_validate(brief).title_zh == "短"


def test_detail_brief_format_still_rejects_line_breaks_in_single_paragraph_fields():
    from tools.sync_feishu_detail_docs import DetailBriefModel

    base = {
        "status": "ok", "item_id": "article_1", "title_zh": "短",
        "quicklook_zh": "快览", "keywords": ["投资与配置动向", "投资配置"],
        "paragraphs": [{"zh": "正文", "original": "Body"}],
        "commentary_zh": ["评", "论"],
        "source": {"name": "example.com", "url": "https://example.com/story"},
        "cover_anchors": [],
    }

    with pytest.raises(ValueError, match="quicklook_zh must be one paragraph"):
        DetailBriefModel.model_validate({**base, "quicklook_zh": "快\n览"})
    with pytest.raises(ValueError, match="commentary paragraphs must not contain line breaks"):
        DetailBriefModel.model_validate({**base, "commentary_zh": ["评\n论", "论"]})


def test_writing_prompt_contains_schema_and_few_shot():
    from tools.brief_pipeline import _writing_prompt

    prompt = _writing_prompt()
    assert "顶层字段必须且只能是" in prompt
    assert '"status":"ok"' in prompt
    assert "禁止输出 Markdown" in prompt


def test_run_can_stop_cleanly_after_review(tmp_path, monkeypatch):
    calls = []

    def fake_discovery(_paths, _model, _workers, _rounds):
        calls.append("discovery")

    def fake_fetch(_paths):
        calls.append("fetch")

    def fake_review(_paths, _model):
        calls.append("review")

    monkeypatch.setattr("tools.brief_pipeline._run_discovery", fake_discovery)
    monkeypatch.setattr("tools.brief_pipeline._run_fetch", fake_fetch)
    monkeypatch.setattr("tools.brief_pipeline._run_review", fake_review)
    monkeypatch.setattr("tools.brief_pipeline._run_writing", lambda *_args: pytest.fail("writing must not run"))

    result = run("2026-07-08", workspace=tmp_path, stop_after="review")

    assert calls == ["discovery", "fetch", "review"]
    assert result["state"] == "partial"
    assert result["stages"] == {
        "discovery": True,
        "fetch": True,
        "review": True,
        "writing": False,
        "dedupe": False,
        "structure": False,
        "publish": False,
    }


def test_run_reaches_publish_through_the_seven_stages(tmp_path, monkeypatch):
    source = "https://example.com/story"
    raw = "July 8, 2026 " + " ".join(["Full article body."] * 80)
    calls = {"search": 0, "review": 0, "writing": 0, "dedupe": 0, "structure": 0, "publish": 0}
    skills = tmp_path / "skills"
    skills.mkdir()
    (skills / "single-brief-format.md").write_text("fixed writing contract", encoding="utf-8")
    (skills / "event-structure-format.md").write_text("fixed structure contract", encoding="utf-8")
    (skills / "slate-dedupe-format.md").write_text("fixed dedupe contract", encoding="utf-8")

    def fake_codex(workstation, _prompt, _model, *, search=False, **_kwargs):
        if search:
            calls["search"] += 1
            write_jsonl(
                workstation / "discovery_urls.jsonl",
                [{"url": source, "title": "Story", "search_run": workstation.name}]
                + [
                    {
                        "url": f"{source}?w={workstation.name}&i={index}",
                        "title": f"Story {index}",
                        "search_run": workstation.name,
                    }
                    for index in range(29)
                ],
            )
        elif workstation.parent.name == "review_workstation":
            calls["review"] += 1
            write_jsonl(workstation / "reviewed_articles.jsonl", [{
                "item_id": stable_id("article", source), "source_url": source, "source_name": "example.com",
                "title_original": "Story", "published_date": "2026-07-08", "date_evidence": "visible date",
                "category": "投资与配置动向", "region_tags": ["美国"], "content_shape": "具体事件", "raw_text": raw,
            }])
        elif "translation fidelity auditor" in _prompt:
            (workstation / "translation_audit.json").write_text(
                '{"status":"pass","issues":[]}', encoding="utf-8"
            )
        elif "writing_workstation" in str(workstation):
            calls["writing"] += 1
            write_jsonl(workstation / "detail_briefs.jsonl", [{
                "status": "ok", "item_id": stable_id("article", source), "title_zh": "测" * 18, "quicklook_zh": "快" * 150,
                "keywords": ["投资与配置动向", "投资配置", "财富管理"],
                    "paragraphs": [
                        {"zh": "中文译文一。", "original": "Full article body. " * 20},
                        {"zh": "中文译文二。", "original": "Full article body. " * 20},
                        {"zh": "中文译文三。", "original": "Full article body. " * 20},
                    ],
                "commentary_zh": ["评" * 110, "论" * 110],
                "source": {"name": "example.com", "url": source},
            }])
        elif workstation.name == "dedupe_workstation":
            calls["dedupe"] += 1
            item_id = stable_id("article", source)
            (workstation / "dedupe_decisions.json").write_text(
                __import__("json").dumps({
                    "date": "2026-07-08",
                    "items": [{
                        "item_id": item_id,
                        "decision": "keep",
                        "primary_item_id": None,
                        "semantic_reason": "独立事件",
                        "cover_action": "keep",
                        "cover_reason": "无冲突",
                    }],
                }, ensure_ascii=False),
                encoding="utf-8",
            )
        else:
            calls["structure"] += 1
            write_jsonl(workstation / "event_structures.jsonl", [{
                "item_id": stable_id("article", source),
                "source_url": source,
                "events": [],
            }])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    monkeypatch.setattr("tools.brief_pipeline.fetch", lambda *_args, **_kwargs: {"content": f"<article><p>{raw}</p></article>", "content_format": "html", "fetch_method": "http"})
    monkeypatch.setattr("tools.brief_pipeline.publish", lambda _path: calls.__setitem__("publish", calls["publish"] + 1) or {"items": 1})
    monkeypatch.setattr(
        "tools.brief_dedupe.fingerprint_cover",
        lambda *_args, **_kwargs: {"cover_status": "no_metadata", "cover_image_url": None, "cover_content_md5": None},
    )

    result = run("2026-07-08", workspace=tmp_path, search_workers=20)
    assert result["state"] == "completed"
    assert result["stages"] == {
        "discovery": True, "fetch": True, "review": True, "writing": True, "dedupe": True, "structure": True, "publish": True,
    }
    assert calls["search"] == 20
    assert calls["review"] >= 1
    assert calls["writing"] >= 1
    assert calls["dedupe"] >= 1
    assert calls["structure"] >= 1
    assert calls["publish"] == 1


def test_stage_rerun_can_start_from_review(tmp_path):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    paths.state.write_text(json.dumps({
        "date": paths.date,
        "stages": {
            "discovery": True, "fetch": True, "review": True, "writing": True,
            "dedupe": True, "structure": True, "publish": False,
        },
    }), encoding="utf-8")
    paths.reviewed.write_text('{"item_id":"old","source_url":"https://example.com/a"}\n', encoding="utf-8")
    (paths.run / "review_rejections.jsonl").write_text(
        '{"source_url":"https://example.com/b","reason":"reject_date"}\n',
        encoding="utf-8",
    )
    paths.details.write_text('{"item_id":"old"}\n', encoding="utf-8")

    state = prepare_stage_rerun(paths, "review", request_token="review-request-1")

    assert state["stages"] == {
        "discovery": True, "fetch": True, "review": False, "writing": False,
        "dedupe": False, "structure": False, "publish": False,
    }
    assert not paths.reviewed.exists()
    assert not (paths.run / "review_rejections.jsonl").exists()
    assert not paths.details.exists()
    backup = paths.run / state["rerun_history"][0]["backup_dir"]
    assert (backup / "reviewed_articles.jsonl").exists()
    assert (backup / "review_rejections.jsonl").exists()
    assert (backup / "detail_briefs.jsonl").exists()


def test_stage_rerun_invalidates_downstream_and_is_idempotent(tmp_path):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    paths.state.write_text(json.dumps({
        "date": paths.date,
        "stages": {
            "discovery": True, "fetch": True, "review": True, "writing": True,
            "dedupe": True, "structure": True, "publish": False,
        },
    }), encoding="utf-8")
    paths.details.write_text('{"item_id":"old"}\n', encoding="utf-8")
    paths.dedupe_decisions.write_text('{"date":"2026-07-08","items":[]}\n', encoding="utf-8")
    paths.structures.write_text('{"item_id":"old","events":[]}\n', encoding="utf-8")
    ledger = paths.run / "published.jsonl"
    ledger.write_text('{"item_id":"old","detail_doc_url":"https://example.com/doc"}\n', encoding="utf-8")
    receipts = paths.run / "publish_receipts.jsonl"
    receipts.write_text('{"item_id":"old","status":"done"}\n', encoding="utf-8")
    reconciliation = paths.run / "publish_reconciliation.json"
    reconciliation.write_text('{"status":"completed","deleted_record_ids":[]}\n', encoding="utf-8")

    state = prepare_stage_rerun(paths, "writing", request_token="request-1")

    assert state["stages"] == {
        "discovery": True, "fetch": True, "review": True, "writing": False,
        "dedupe": False, "structure": False, "publish": False,
    }
    assert not paths.details.exists()
    assert not paths.dedupe_decisions.exists()
    assert not paths.structures.exists()
    assert ledger.exists()
    backup = paths.run / state["rerun_history"][0]["backup_dir"]
    assert (backup / "detail_briefs.jsonl").exists()
    assert (backup / "dedupe_decisions.json").exists()
    assert (backup / "event_structures.jsonl").exists()
    assert (backup / "published.jsonl").exists()
    assert receipts.exists()
    assert not reconciliation.exists()
    assert (backup / "publish_reconciliation.json").exists()

    paths.details.write_text('{"item_id":"partial-retry"}\n', encoding="utf-8")
    repeated = prepare_stage_rerun(paths, "writing", request_token="request-1")

    assert paths.details.read_text(encoding="utf-8") == '{"item_id":"partial-retry"}\n'
    assert len(repeated["rerun_history"]) == 1


def test_stage_rerun_rejects_non_publish_stage_after_live_publish(tmp_path):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    paths.state.write_text(json.dumps({
        "date": paths.date,
        "stages": {stage: True for stage in (
            "discovery", "fetch", "review", "writing", "dedupe", "structure", "publish",
        )},
    }), encoding="utf-8")

    with pytest.raises(ContractError, match="published date only supports rerunning publish"):
        prepare_stage_rerun(paths, "dedupe", request_token="request-2")


def test_published_date_can_rerun_publish_without_removing_ledger(tmp_path, monkeypatch):
    paths = Paths(tmp_path, "2026-07-08")
    paths.run.mkdir(parents=True)
    paths.state.write_text(json.dumps({
        "date": paths.date,
        "stages": {stage: True for stage in (
            "discovery", "fetch", "review", "writing", "dedupe", "structure", "publish",
        )},
    }), encoding="utf-8")
    ledger = paths.run / "published.jsonl"
    ledger.write_text('{"item_id":"old","detail_doc_url":"https://example.com/doc"}\n', encoding="utf-8")
    receipts = paths.run / "publish_receipts.jsonl"
    receipts.write_text('{"item_id":"old","status":"done"}\n', encoding="utf-8")
    calls = []
    monkeypatch.setattr("tools.brief_pipeline.publish", lambda run_dir: calls.append(run_dir) or {"items": 1})

    result = run(
        paths.date, workspace=tmp_path, rerun_stage="publish", rerun_token="publish-request",
    )

    assert result["stages"]["publish"] is True
    assert calls == [paths.run]
    assert ledger.exists()
    assert receipts.exists()
    backup = paths.run / "rerun_backups" / f"publish_{stable_id('request', 'publish-request')}"
    assert (backup / "published.jsonl").exists()


def test_structure_retries_item_id_mismatch_then_succeeds(tmp_path, monkeypatch):
    from tools.brief_pipeline import _structure_one
    from tools.common.jsonl import write_jsonl

    article = {
        "item_id": "article_1",
        "source_url": "https://example.com/a",
        "source_name": "example.com",
        "published_date": "2026-07-16",
        "title_original": "Story",
        "category": "投资与配置动向",
        "region_tags": ["美国"],
        "content_shape": "具体事件",
        "raw_text": "Body",
    }
    skill = tmp_path / "event-structure-format.md"
    skill.write_text("structure skill", encoding="utf-8")
    root = tmp_path / "structure_workstations"
    root.mkdir()
    calls = {"n": 0}

    def fake_codex(workstation, prompt, model, *, search=False, **_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            write_jsonl(workstation / "event_structures.jsonl", [{
                "item_id": "WRONG",
                "source_url": article["source_url"],
                "events": [],
            }])
            return
        write_jsonl(workstation / "event_structures.jsonl", [{
            "item_id": article["item_id"],
            "source_url": article["source_url"],
            "events": [],
        }])

    monkeypatch.setattr("tools.brief_pipeline._codex", fake_codex)
    article_out, structure, error = _structure_one(root, article, skill, "grok-4.5", 1)
    assert error is None
    assert structure["item_id"] == "article_1"
    assert calls["n"] == 2
