from tools.backfill_global_article_analytics import _analytics_from_monthly


def test_monthly_analytics_preserves_only_dashboard_dimensions():
    fields = {
        "分类": ["投资与配置动向"], "主题标签": ["投资配置", "AI"], "涉及地区": ["美国"],
        "内容形态": ["具体事件"], "严格日期已核": True, "是否敏感": False,
    }

    assert _analytics_from_monthly(fields) == {
        "分类": "投资与配置动向", "主题标签": ["投资配置", "AI"], "涉及地区": ["美国"],
        "内容形态": "具体事件", "严格日期已核": True, "是否敏感": False,
    }


def test_monthly_analytics_normalizes_legacy_region_aliases():
    assert _analytics_from_monthly({"涉及地区": ["London", "UK", "中国"]})["涉及地区"] == ["英国", "中国内地"]
