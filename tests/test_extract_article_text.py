from tools.common.jsonl import read_jsonl
from tools.common.schema import validate_jsonl_file
from tools.extract_article_text import extract_articles
from pathlib import Path


def test_extract_articles_identifies_language_and_writes_failures(tmp_path):
    html_ok = tmp_path / "ok.html"
    html_short = tmp_path / "short.html"
    input_path = tmp_path / "html.jsonl"
    out = tmp_path / "articles.jsonl"
    failures_out = tmp_path / "extract.failures.jsonl"
    html_ok.write_text(
        "<html><body><article><p>Family office investment acquisition lawsuit context with enough English text for extraction and language detection.</p></article></body></html>",
        encoding="utf-8",
    )
    html_short.write_text("<html><body><p>short</p></body></html>", encoding="utf-8")
    input_path.write_text(
        f'{{"run_id":"extract-run","url":"https://example.com/en","title":"English","query":"family office","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":200,"html_path":"{html_ok}","fetch_status":"ok","error":null}}\n'
        f'{{"run_id":"extract-run","url":"https://example.com/short","title":"Short","query":"family office","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":200,"html_path":"{html_short}","fetch_status":"ok","error":null}}\n'
        f'{{"run_id":"extract-run","url":"https://example.com/fail","title":"Fail","query":"family office","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":403,"html_path":"{tmp_path / "missing.html"}","fetch_status":"failed","error":"403"}}\n',
        encoding="utf-8",
    )

    count, skipped = extract_articles(
        "extract-run",
        str(input_path),
        str(out),
        min_text_length=50,
        failures_out=str(failures_out),
    )

    records = list(read_jsonl(out))
    failures = list(read_jsonl(failures_out))
    assert count == 1
    assert skipped == 2
    assert records[0]["article_id"].startswith("article_")
    assert records[0]["text_hash"]
    assert records[0]["language"] == "en"
    assert len(failures) == 2
    assert {failure["reason"] for failure in failures} == {"text_too_short", "fetch_status_failed"}
    schema_result = validate_jsonl_file("schemas/article.schema.json", out)
    assert schema_result.errors == []


def test_extract_articles_identifies_chinese_language(tmp_path):
    html_path = tmp_path / "zh.html"
    input_path = tmp_path / "html.jsonl"
    out = tmp_path / "articles.jsonl"
    html_path.write_text(
        "<html><body><article><p>家族办公室宣布新的投资安排，富豪家族控股平台发生变化，这是一段足够长的中文正文用于语言识别和抽取。</p></article></body></html>",
        encoding="utf-8",
    )
    input_path.write_text(
        f'{{"run_id":"extract-zh","url":"https://example.com/zh","title":"中文","query":"家办 投资","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":200,"html_path":"{html_path}","fetch_status":"ok","error":null}}\n',
        encoding="utf-8",
    )

    count, skipped = extract_articles("extract-zh", str(input_path), str(out), min_text_length=20)

    records = list(read_jsonl(out))
    assert count == 1
    assert skipped == 0
    assert records[0]["language"] == "zh"


def test_extract_articles_uses_canonical_link(tmp_path):
    html_path = tmp_path / "canonical.html"
    input_path = tmp_path / "html.jsonl"
    out = tmp_path / "articles.jsonl"
    html_path.write_text(
        """
        <html>
          <head><link rel="canonical" href="https://example.com/canonical-story"></head>
          <body><article><p>Family office acquisition article with enough text to pass extraction and preserve canonical URL.</p></article></body>
        </html>
        """,
        encoding="utf-8",
    )
    input_path.write_text(
        f'{{"run_id":"extract-canonical","url":"https://example.com/tracking?x=1","title":"Canonical","query":"family office","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":200,"html_path":"{html_path}","fetch_status":"ok","error":null}}\n',
        encoding="utf-8",
    )

    extract_articles("extract-canonical", str(input_path), str(out), min_text_length=50)

    records = list(read_jsonl(out))
    assert records[0]["canonical_url"] == "https://example.com/canonical-story"


def test_extract_articles_records_missing_html_failure(tmp_path):
    input_path = tmp_path / "html.jsonl"
    out = tmp_path / "articles.jsonl"
    failures_out = tmp_path / "failures.jsonl"
    missing = tmp_path / "missing.html"
    input_path.write_text(
        f'{{"run_id":"extract-missing","url":"https://example.com/missing","title":"Missing","query":"family office","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":200,"html_path":"{missing}","fetch_status":"ok","error":null}}\n',
        encoding="utf-8",
    )

    count, skipped = extract_articles(
        "extract-missing",
        str(input_path),
        str(out),
        min_text_length=50,
        failures_out=str(failures_out),
    )

    assert count == 0
    assert skipped == 1
    failures = list(read_jsonl(failures_out))
    assert failures[0]["reason"] == "html_read_failed"


def test_html_to_text_does_not_duplicate_article_paragraphs():
    from tools.extract_article_text import html_to_text

    html = "<article><p>Unique family office paragraph for extraction.</p><p>Second paragraph.</p></article>"

    text = html_to_text(html)

    assert text.count("Unique family office paragraph") == 1
    assert text.count("Second paragraph") == 1


def test_extract_articles_reads_markdown_content(tmp_path):
    markdown_path = tmp_path / "cached.md"
    input_path = tmp_path / "fetch.jsonl"
    out = tmp_path / "articles.jsonl"
    markdown_path.write_text(
        "# Family Office Opens New Office\n\n"
        "A family office opened a new Singapore office with enough detail for article drafting.",
        encoding="utf-8",
    )
    input_path.write_text(
        f'{{"run_id":"extract-md","url":"https://example.com/a","title":"A","query":"family office","published_at":null,"fetched_at":"2026-07-02T00:00:00Z","status_code":200,"html_path":"{markdown_path}","content_format":"markdown","fetch_status":"ok","error":null}}\n',
        encoding="utf-8",
    )

    count, skipped = extract_articles("extract-md", str(input_path), str(out), min_text_length=50)

    records = list(read_jsonl(out))
    assert count == 1
    assert skipped == 0
    assert records[0]["raw_text"].startswith("Family Office Opens New Office")
    assert "Singapore office" in records[0]["raw_text"]


def test_extract_articles_keeps_ordered_paragraphs_and_metadata(tmp_path):
    html_path = tmp_path / "article.html"
    input_path = tmp_path / "fetch.jsonl"
    out = tmp_path / "articles.jsonl"
    html_path.write_text(
        "<html><body><article><p>First paragraph has enough family office detail to be useful.</p>"
        "<p>Second paragraph preserves a separate original-language quote block.</p></article></body></html>",
        encoding="utf-8",
    )
    input_path.write_text(
        f'{{"run_id":"extract-paragraphs","url":"https://example.com/article","title":"Article","fetched_at":"2026-07-02T00:00:00Z","html_path":"{html_path}","content_format":"html","content_type":"text/html","content_length":200,"fetch_status":"ok"}}\n',
        encoding="utf-8",
    )

    count, skipped = extract_articles("extract-paragraphs", str(input_path), str(out), min_text_length=50)

    assert count == 1
    assert skipped == 0
    record = list(read_jsonl(out))[0]
    assert record["paragraph_count"] == 2
    assert record["paragraphs"][0].startswith("First paragraph")
    assert record["paragraphs"][1].startswith("Second paragraph")
    assert record["extractor"] in {"trafilatura", "readability", "beautifulsoup"}
    assert record["quality_status"] == "accepted"


def test_extract_articles_writes_clean_text_artifact(tmp_path):
    markdown_path = tmp_path / "article.md"
    input_path = tmp_path / "fetch.jsonl"
    out = tmp_path / "articles.jsonl"
    text_dir = tmp_path / "clean"
    markdown_path.write_text("# Title\n\nA family office article body with enough material for the text artifact.", encoding="utf-8")
    input_path.write_text(
        f'{{"run_id":"extract-text","url":"https://example.com/article","title":"Article","html_path":"{markdown_path}","content_format":"markdown","fetch_status":"ok"}}\n',
        encoding="utf-8",
    )

    count, skipped = extract_articles("extract-text", str(input_path), str(out), min_text_length=30, text_dir=str(text_dir))

    assert count == 1
    assert skipped == 0
    record = list(read_jsonl(out))[0]
    assert record["clean_text_path"]
    assert Path(record["clean_text_path"]).read_text(encoding="utf-8").startswith("Title")
