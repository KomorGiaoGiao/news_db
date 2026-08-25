import json

from tools.brief_fetch import fetch


def test_fetch_returns_empty_body_when_direct_request_and_firecrawl_are_unavailable(monkeypatch):
    def raise_url_error(*_args, **_kwargs):
        raise OSError("offline")

    monkeypatch.setattr("tools.brief_fetch.urlopen", raise_url_error)
    result = fetch("https://example.com", firecrawl_api_key=None)
    assert result == {"content": "", "content_format": "html", "fetch_method": "http"}


def test_paywalled_http_page_falls_back_to_usable_firecrawl_body(monkeypatch):
    calls = []

    class Response:
        def __init__(self, *, content: bytes, content_type: str = "text/html"):
            self.status = 200
            self.headers = {"content-type": content_type}
            self._content = content

        def read(self):
            return self._content

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(request, **_kwargs):
        calls.append(request.full_url)
        if request.full_url == "https://api.firecrawl.dev/v2/scrape":
            return Response(
                content=json.dumps({"data": {"markdown": "# Recovered\n\n" + "recovered body " * 120}}).encode(),
                content_type="application/json",
            )
        return Response(content=b"<html><body><article><p>Summary. Subscribe to continue.</p></article></body></html>")

    monkeypatch.setattr("tools.brief_fetch.urlopen", fake_urlopen)

    result = fetch("https://example.com/paywalled", firecrawl_api_key="test-key")

    assert calls == ["https://example.com/paywalled", "https://api.firecrawl.dev/v2/scrape"]
    assert result["fetch_method"] == "firecrawl"
    assert result["content_format"] == "markdown"
    assert "recovered body" in result["content"]
