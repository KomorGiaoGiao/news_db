import json

from tools.brief_publish import GALLERY_FIELDS, _record_id_from_response, canonical_source_url, ensure_daily_detail_folder, ensure_daily_gallery_view, publish
from tools.common.jsonl import write_jsonl
from tools.sync_feishu_detail_docs import _load_detail_briefs, render_single_brief_xml


def _detail(item_id: str, url: str) -> dict:
    return {
        "status": "ok", "item_id": item_id, "title_zh": "测" * 18,
        "quicklook_zh": "快" * 150,
        "keywords": ["投资与配置动向", "投资配置", "财富管理"],
        "paragraphs": [{"zh": "中文正文。", "original": "English body."}],
        "commentary_zh": ["评" * 110, "论" * 110],
        "source": {"name": "example.com", "url": url},
    }


def _structure(item_id: str, url: str) -> dict:
    return {
        "item_id": item_id,
        "source_url": url,
        "events": [{
            "event_name": "示例机构完成战略投资",
            "event_type": "投资 / 融资",
            "event_date": "2026-07-08",
            "event_status": "已宣布",
            "event_region": ["美国"],
            "theme_tags": ["投资配置"],
            "action_tags": ["投资"],
            "sector": ["AI"],
            "asset_class": ["风险投资"],
            "round": "A轮",
            "amount_original": 1000000,
            "currency": "USD",
            "amount_usd": 1000000,
            "amount_type": "投资额",
            "amount_precision": "确切金额",
            "fx_date": None,
            "core_entities": [{
                "name": "Example Capital",
                "entity_type": "投资机构",
                "regions": ["美国"],
                "sectors": ["AI"],
                "family": "",
                "note": "",
            }],
            "object_entities": [{
                "name": "Demo AI Inc.",
                "entity_type": "被投公司",
                "regions": ["美国"],
                "sectors": ["AI"],
                "family": "",
                "note": "",
            }],
        }],
    }


def _seed_run(run, url: str):
    write_jsonl(run / "reviewed_articles.jsonl", [{
        "item_id": "article_1", "source_url": url, "source_name": "example.com", "title_original": "Story",
        "published_date": "2026-07-08", "date_evidence": "datePublished", "category": "投资与配置动向",
        "region_tags": ["美国"], "content_shape": "具体事件", "raw_text": "Body.",
    }])
    write_jsonl(run / "detail_briefs.jsonl", [_detail("article_1", url)])
    write_jsonl(run / "event_structures.jsonl", [_structure("article_1", url)])


def _env(monkeypatch):
    monkeypatch.setenv("FOI_BASE_TOKEN", "base")
    monkeypatch.setenv("FOI_NEWS_TABLE_ID", "table")
    monkeypatch.setenv("FOI_ENTITY_TABLE_ID", "entity-table")
    monkeypatch.setenv("FOI_EVENT_TABLE_ID", "event-table")
    monkeypatch.setenv("FOI_DETAIL_PARENT_TOKEN", "parent")


def _month_and_index_tables():
    return {"data": {"tables": [
        {"id": "table", "name": "资讯-26-07"},
        {"id": "global-index", "name": "资讯索引"},
    ]}}


def _month_table_fields():
    return {"data": {"fields": [{"name": name, "id": name} for name in (
        "标题", "分类", "主题标签", "涉及地区", "要点", "详情文档", "来源名称", "原文URL",
        "发布日期", "封面", "内容形态", "严格日期已核", "是否敏感", "可统计事件",
    )]}}


def test_family_wealth_report_slug_is_reduced_to_stable_id_url():
    url = "https://www.familywealthreport.com/article.php/Deals%3F-Thing?id=208185"
    assert canonical_source_url(url) == "https://www.familywealthreport.com/article.php?id=208185"


def test_markdown_url_from_feishu_is_normalized_before_matching():
    value = "[https://example.com/story](https://example.com/story)"
    assert canonical_source_url(value) == "https://example.com/story"


def test_chinese_source_renders_original_only_without_bilingual_blockquote(tmp_path):
    path = tmp_path / "detail_briefs.jsonl"
    row = _detail("article_cn", "https://example.com/cn")
    row["paragraphs"] = [{"zh": "这是一段中文原文。", "original": None}]
    write_jsonl(path, [row])

    brief = _load_detail_briefs(path)["article_cn"]
    xml = render_single_brief_xml(brief, fallback_title="备用标题")

    assert "<h2>📖 原文全文</h2>" in xml
    assert "中英对照" not in xml
    assert "<blockquote>" not in xml
    assert "这是一段中文原文。" in xml


def test_publish_writes_fixed_doc_and_public_base_row(tmp_path, monkeypatch):
    run = tmp_path / "data" / "daily_brief" / "2026-07-08"
    run.mkdir(parents=True)
    url = "https://example.com/story"
    _seed_run(run, url)
    _env(monkeypatch)
    calls = []
    created = {"entity": 0, "event": 0, "news": 0}

    def fake_lark(args):
        calls.append(args)
        if args[0:2] == ["base", "+table-list"]:
            return _month_and_index_tables()
        if args[0:2] == ["base", "+field-list"]:
            return _month_table_fields()
        if args[0:2] == ["wiki", "+node-get"]:
            return {"data": {"node": {"space_id": "space-1", "node_token": "parent"}}}
        if args[0:2] == ["wiki", "+node-list"]:
            return {"data": {"nodes": []}}
        if args[0:2] == ["wiki", "+node-create"]:
            return {"data": {"node": {"node_token": "date-folder", "title": "2026.07.08"}}}
        if args[0:2] == ["base", "+record-list"]:
            return {"data": {"data": [], "fields": [], "field_id_list": [], "record_id_list": [], "has_more": False}}
        if args[0:2] == ["base", "+view-list"]:
            return {"data": {"views": []}}
        if args[0:2] == ["base", "+view-create"]:
            return {"data": {"views": [{"id": "view-1"}]}}
        if args[0:2] == ["docs", "+create"]:
            return {"data": {"document": {"url": "https://feishu/docx/a"}}}
        if args[0:2] == ["base", "+record-upsert"]:
            table = args[args.index("--table-id") + 1]
            if "--record-id" in args:
                return {"data": {"record": {"record_id": args[args.index("--record-id") + 1]}}}
            if table == "entity-table":
                created["entity"] += 1
                return {"data": {"record": {"record_id": f"ent{created['entity']}"}}}
            if table == "event-table":
                created["event"] += 1
                return {"data": {"record": {"record_id": f"evt{created['event']}"}}}
            created["news"] += 1
            return {"data": {"record": {"record_id": f"news{created['news']}"}}}
        return {"data": {"record": {"record_id": "rec1"}}}

    monkeypatch.setattr("tools.brief_publish._lark", fake_lark)
    monkeypatch.setattr("tools.brief_publish._ensure_cover", lambda *args, **kwargs: {"strategy": "none"})
    stats = publish(run)
    assert stats == {
        "items": 1, "created_docs": 1, "updated_docs": 0, "created_rows": 1, "updated_rows": 0,
        "created_entities": 2, "reused_entities": 0, "created_events": 1, "updated_events": 0,
        "gallery_view_id": "view-1", "gallery_view_name": "7/8",
        "news_table_id": "table", "news_table_name": "资讯-26-07", "news_table_created": False,
        "date_folder_title": "2026.07.08", "date_folder_node_token": "date-folder", "date_folder_created": True,
    }
    doc_create = next(args for args in calls if args[:2] == ["docs", "+create"])
    assert doc_create[doc_create.index("--parent-token") + 1] == "date-folder"
    content = doc_create[doc_create.index("--content") + 1]
    assert 'emoji="📌"' in content and "<h2>💡 家办评论</h2>" in content
    base_upsert = next(args for args in calls if args[:2] == ["base", "+record-upsert"] and args[args.index("--table-id") + 1] == "table")
    payload = json.loads(base_upsert[base_upsert.index("--json") + 1])
    assert payload["详情文档"] == "https://feishu/docx/a"
    assert payload["原文URL"] == url
    global_upsert = next(args for args in calls if args[:2] == ["base", "+record-upsert"] and args[args.index("--table-id") + 1] == "global-index")
    assert json.loads(global_upsert[global_upsert.index("--json") + 1])["原月表记录ID"] == "news1"
    filter_call = next(args for args in calls if args[:2] == ["base", "+view-set-filter"])
    assert json.loads(filter_call[filter_call.index("--json") + 1]) == {
        "logic": "and", "conditions": [["发布日期", "==", "ExactDate(2026-07-08)"]],
    }
    fields_call = next(args for args in calls if args[:2] == ["base", "+view-set-visible-fields"])
    assert json.loads(fields_call[fields_call.index("--json") + 1]) == {"visible_fields": GALLERY_FIELDS}


def test_publish_never_replaces_an_existing_cover(tmp_path, monkeypatch):
    run = tmp_path / "data" / "daily_brief" / "2026-07-08"
    run.mkdir(parents=True)
    url = "https://example.com/story"
    _seed_run(run, url)
    _env(monkeypatch)
    calls = []
    seq = {"entity": 0, "event": 0}

    def fake_lark(args):
        calls.append(args)
        if args[:2] == ["base", "+table-list"]:
            return _month_and_index_tables()
        if args[:2] == ["base", "+field-list"]:
            return _month_table_fields()
        if args[:2] == ["wiki", "+node-get"]:
            return {"data": {"node": {"space_id": "space-1", "node_token": "parent"}}}
        if args[:2] == ["wiki", "+node-list"]:
            return {"data": {"nodes": [{"title": "2026.07.08", "node_token": "date-folder"}]}}
        if args[:2] == ["base", "+record-list"]:
            table = args[args.index("--table-id") + 1]
            if table == "table":
                return {"data": {"data": [{"record_id": "rec1", "fields": {"原文URL": url, "封面": [{"file_token": "x"}]}}], "has_more": False}}
            return {"data": {"data": [], "fields": [], "field_id_list": [], "record_id_list": [], "has_more": False}}
        if args[:2] == ["base", "+view-list"]:
            return {"data": {"views": [{"id": "v", "name": "2026.7.8 快览", "type": "gallery"}]}}
        if args[:2] == ["docs", "+create"]:
            return {"data": {"document": {"url": "https://feishu/docx/a"}}}
        if args[:2] == ["base", "+record-upsert"]:
            table = args[args.index("--table-id") + 1]
            if "--record-id" in args:
                return {"data": {"record": {"record_id": args[args.index("--record-id") + 1]}}}
            if table == "entity-table":
                seq["entity"] += 1
                return {"data": {"record": {"record_id": f"ent{seq['entity']}"}}}
            if table == "event-table":
                seq["event"] += 1
                return {"data": {"record": {"record_id": f"evt{seq['event']}"}}}
            return {"data": {"record": {"record_id": "rec1"}}}
        return {"data": {"record": {"record_id": "rec1"}}}

    monkeypatch.setattr("tools.brief_publish._lark", fake_lark)

    def fail_if_resolved(*args, **kwargs):
        raise AssertionError("existing cover must be retained")

    monkeypatch.setattr("tools.brief_publish.download_resolved_cover", fail_if_resolved)
    publish(run)
    assert not any(args[:2] == ["base", "+record-upload-attachment"] for args in calls)


def test_daily_gallery_reuses_existing_gallery_view(monkeypatch):
    calls = []

    def fake_lark(args):
        calls.append(args)
        if args[:2] == ["base", "+view-list"]:
            return {"data": {"views": [{"id": "old-view", "name": "2026.7.8 快览", "type": "gallery"}]}}
        return {"ok": True}

    monkeypatch.setattr("tools.brief_publish._lark", fake_lark)
    result = ensure_daily_gallery_view("base", "table", "2026-07-08")
    assert result == {"view_id": "old-view", "name": "7/8"}
    assert not any(args[:2] == ["base", "+view-create"] for args in calls)


def test_daily_detail_folder_reuses_existing_date_node(monkeypatch):
    calls = []

    def fake_lark(args):
        calls.append(args)
        if args[:2] == ["base", "+table-list"]:
            return {"data": {"tables": [
                {"id": "table", "name": "资讯-26-07"},
                {"id": "global-index", "name": "资讯索引"},
            ]}}
        if args[:2] == ["wiki", "+node-get"]:
            return {"data": {"node": {"space_id": "space-1"}}}
        if args[:2] == ["wiki", "+node-list"]:
            return {"data": {"nodes": [{"title": "2026.07.08", "node_token": "existing-date"}]}}
        raise AssertionError(f"unexpected call: {args}")

    monkeypatch.setattr("tools.brief_publish._lark", fake_lark)
    result = ensure_daily_detail_folder("db-node", "2026-07-08")
    assert result == {"title": "2026.07.08", "node_token": "existing-date", "created": False}
    assert not any(args[:2] == ["wiki", "+node-create"] for args in calls)


def test_daily_detail_folder_creates_missing_date_node(monkeypatch):
    calls = []

    def fake_lark(args):
        calls.append(args)
        if args[:2] == ["base", "+table-list"]:
            return _month_and_index_tables()
        if args[:2] == ["base", "+field-list"]:
            return _month_table_fields()
        if args[:2] == ["wiki", "+node-get"]:
            return {"data": {"node": {"space_id": "space-1"}}}
        if args[:2] == ["wiki", "+node-list"]:
            return {"data": {"nodes": []}}
        if args[:2] == ["wiki", "+node-create"]:
            return {"data": {"node": {"node_token": "new-date", "title": "2026.07.16"}}}
        raise AssertionError(f"unexpected call: {args}")

    monkeypatch.setattr("tools.brief_publish._lark", fake_lark)
    result = ensure_daily_detail_folder("db-node", "2026-07-16")
    assert result == {"title": "2026.07.16", "node_token": "new-date", "created": True}
    create = next(args for args in calls if args[:2] == ["wiki", "+node-create"])
    assert create[create.index("--parent-node-token") + 1] == "db-node"
    assert create[create.index("--title") + 1] == "2026.07.16"


def test_entity_name_normalization_dedupes_legal_suffix_variants():
    from tools.brief_structure import normalize_entity_name
    assert normalize_entity_name("Blue Origin Inc.") == normalize_entity_name("blue origin")
    assert normalize_entity_name("Demo AI, LLC") == normalize_entity_name("Demo AI")


def test_entity_name_normalization_keeps_names_made_only_of_legal_tokens():
    from tools.brief_structure import normalize_entity_name
    # Real firm name composed of legal-form tokens must not collapse to empty.
    assert normalize_entity_name("Partners Group") == "partners"
    assert normalize_entity_name("Partners Group AG") == "partners"
    assert normalize_entity_name("  Partners Group  ") == normalize_entity_name("Partners Group")
    assert normalize_entity_name("Group") == "group"


def test_publish_reuses_existing_entity_by_normalized_name(tmp_path, monkeypatch):
    run = tmp_path / "data" / "daily_brief" / "2026-07-08"
    run.mkdir(parents=True)
    url = "https://example.com/story"
    _seed_run(run, url)
    _env(monkeypatch)
    calls = []

    def fake_lark(args):
        calls.append(args)
        if args[:2] == ["base", "+table-list"]:
            return _month_and_index_tables()
        if args[:2] == ["base", "+field-list"]:
            return _month_table_fields()
        if args[:2] == ["wiki", "+node-get"]:
            return {"data": {"node": {"space_id": "space-1"}}}
        if args[:2] == ["wiki", "+node-list"]:
            return {"data": {"nodes": [{"title": "2026.07.08", "node_token": "date-folder"}]}}
        if args[:2] == ["base", "+record-list"]:
            table = args[args.index("--table-id") + 1]
            if table == "entity-table":
                return {"data": {
                    "data": [
                        ["Example Capital", None, "", "", ["投资机构"], ["美国"], None, None],
                        ["Demo AI", None, "", "", ["被投公司"], ["美国"], None, None],
                    ],
                    "fields": ["主体名称", "行业 / 赛道", "备注", "所属家族", "主体类型", "主要地区", "作为对象主体的事件", "作为核心主体的事件"],
                    "field_id_list": ["a", "b", "c", "d", "e", "f", "g", "h"],
                    "record_id_list": ["ent-existing-1", "ent-existing-2"],
                    "has_more": False,
                }}
            return {"data": {"data": [], "fields": [], "field_id_list": [], "record_id_list": [], "has_more": False}}
        if args[:2] == ["base", "+view-list"]:
            return {"data": {"views": [{"id": "v", "name": "2026.7.8 快览", "type": "gallery"}]}}
        if args[:2] == ["docs", "+create"]:
            return {"data": {"document": {"url": "https://feishu/docx/a"}}}
        if args[:2] == ["base", "+record-upsert"]:
            table = args[args.index("--table-id") + 1]
            if table == "entity-table":
                if "--record-id" not in args:
                    raise AssertionError("existing normalized entities must be reused, not recreated")
                return {"data": {"record": {"record_id": args[args.index("--record-id") + 1]}}}
            if table == "event-table":
                return {"data": {"record": {"record_id": "evt1"}}}
            if "--record-id" in args:
                return {"data": {"record": {"record_id": args[args.index("--record-id") + 1]}}}
            return {"data": {"record": {"record_id": "news1"}}}
        return {"ok": True}

    monkeypatch.setattr("tools.brief_publish._lark", fake_lark)
    monkeypatch.setattr("tools.brief_publish._ensure_cover", lambda *args, **kwargs: {"strategy": "none"})
    stats = publish(run)
    assert stats["created_entities"] == 0
    assert stats["reused_entities"] == 2
    assert stats["created_events"] == 1


def test_record_id_from_response_accepts_record_id_list():
    legacy = {"data": {"record": {"record_id": "rec_legacy"}}}
    modern = {"data": {"record": {"record_id_list": ["rec_modern"], "data": []}}}
    top = {"data": {"record_id": "rec_top"}}
    assert _record_id_from_response(legacy) == "rec_legacy"
    assert _record_id_from_response(modern) == "rec_modern"
    assert _record_id_from_response(top) == "rec_top"


def test_cover_backfill_records_cover_asset_without_treating_dataclass_as_mapping(tmp_path, monkeypatch):
    from tools.brief_cover import CoverAsset
    from tools.brief_cover_backfill import backfill_daily_covers

    monkeypatch.setenv("FOI_BASE_TOKEN", "base")
    monkeypatch.setenv("FOI_EVENT_TABLE_ID", "events")
    monkeypatch.setattr("tools.brief_cover_backfill.ensure_monthly_news_table", lambda *args, **kwargs: {"table_id": "news", "name": "资讯-26-07"})
    monkeypatch.setattr("tools.brief_cover_backfill.resolve_cover_field_id", lambda *args, **kwargs: "cover")
    monkeypatch.setattr("tools.brief_cover_backfill._lark", lambda args: {"data": {"data": [{"record_id": "rec1", "fields": {"标题": "文章", "分类": "投资与配置动向", "原文URL": "https://example.com", "涉及地区": [], "封面": []}}]}} if args[:2] == ["base", "+record-list"] else {"ok": True})
    image = tmp_path / "image.jpg"
    image.write_bytes(b"x" * 1_000)
    asset = CoverAsset("wikimedia_commons", "https://example.com/image.jpg", "File:Office.jpg")
    monkeypatch.setattr("tools.brief_cover_backfill.download_resolved_cover", lambda *args, **kwargs: (asset, image))

    result = backfill_daily_covers("2026-07-21", workspace=tmp_path)

    assert result[0]["status"] == "uploaded"
    assert result[0]["strategy"] == "wikimedia_commons"


def test_commons_search_requests_a_daily_scale_candidate_pool(monkeypatch):
    from tools import brief_cover

    requested = []

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return b'{"query": {"pages": {}}}'

    def fake_urlopen(request, timeout):
        requested.append(request.full_url)
        return Response()

    monkeypatch.setattr(brief_cover, "urlopen", fake_urlopen)
    assert brief_cover._commons_search("office interior") == []
    assert "gsrlimit=50" in requested[0]


def test_cover_backfill_decodes_feishu_select_list_to_the_real_category():
    from tools.brief_cover_backfill import _decode_rows

    rows = _decode_rows(
        [["文章", ["慈善、基金会与影响力"], "https://example.com", [], []]],
        ["标题", "分类", "原文URL", "涉及地区", "封面"], ["rec1"], cover_field_id="封面",
    )

    assert rows[0]["category"] == "慈善、基金会与影响力"
