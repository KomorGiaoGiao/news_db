from tools.brief_body import assess_body


def test_rejects_paywall_before_article_body():
    result = assess_body("Headline By Author To continue reading this article Subscribe Latest news elsewhere.")
    assert (result.status, result.reason) == ("unusable", "paywall_before_body")


def test_trims_recommendations_after_a_complete_body():
    article = "A" * 1000
    result = assess_body(article + " To continue reading this article Read next: unrelated story")
    assert (result.status, result.reason) == ("usable", "ok")
    assert result.raw_text == article


def test_trims_recommendations_even_without_a_paywall_marker():
    article = "B" * 1000
    result = assess_body(article + " Related articles: unrelated item")
    assert (result.status, result.reason) == ("usable", "ok")
    assert result.raw_text == article


def test_trims_times_recommendation_rails_after_a_complete_body():
    article = "C" * 1000
    result = assess_body(article + " Most commented 1. Unrelated story Top stories 1. Another story")
    assert (result.status, result.reason) == ("usable", "ok")
    assert result.raw_text == article


def test_extracts_visible_dateline_with_weekday_but_no_comma():
    article = "Thursday July 16 2026, 5.00am BST " + "C" * 1000
    result = assess_body(article)
    assert result.visible_date_text == "Thursday July 16 2026"
    assert result.date_evidence_type == "article_dateline"


def test_prefers_structured_metadata_over_dates_in_article_body():
    html = '<meta property="article:published_time" content="2026-07-16T09:00:00Z"><article><p>On July 8, 2026, history happened.</p></article>'
    result = assess_body("July 8, 2026 " + "A" * 1000, html)
    assert (result.date_published, result.date_evidence_type) == ("2026-07-16", "meta_article_published_time")


def test_extracts_chinatax_pubdate_metadata():
    html = '<meta name="PubDate" content="2026-07-24 16:49:21">'
    result = assess_body("正文" * 500, html)
    assert (result.date_published, result.date_evidence_type) == ("2026-07-24", "meta_pubdate")
