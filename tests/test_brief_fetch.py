from tools.brief_fetch import fetch


def test_fetch_returns_empty_body_when_direct_request_and_firecrawl_are_unavailable(monkeypatch):
    def raise_url_error(*_args, **_kwargs):
        raise OSError("offline")

    monkeypatch.setattr("tools.brief_fetch.urlopen", raise_url_error)
    result = fetch("https://example.com", firecrawl_api_key=None)
    assert result == {"content": "", "content_format": "html", "fetch_method": "http"}
