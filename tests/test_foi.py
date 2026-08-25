import sys

from tools import foi


def _write_profile(home, name, content):
    directory = home / ".codex"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{name}.env").write_text(content, encoding="utf-8")


def test_staged_run_uses_discovery_profile_then_downstream_profile(tmp_path, monkeypatch):
    _write_profile(tmp_path, "cf-fan", 'export CF_FAN_API_KEY="deepseek-key"\n')
    _write_profile(tmp_path, "yuren", 'export YUREN_API_KEY="grok-key"\n')
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FOI_CODEX_PROFILE", "yuren")
    monkeypatch.setattr(sys, "argv", [
        "foi", "run", "--date", "2026-08-06", "--workspace", str(tmp_path),
        "--model", "grok-4.5", "--discovery-model", "deepseek-v4-flash",
        "--downstream-profile", "yuren", "--fresh", "--stop-after", "review",
    ])
    calls = []

    def fake_run(*_args, **kwargs):
        calls.append({
            **kwargs,
            "profile": foi.os.environ["FOI_CODEX_PROFILE"],
            "cf_key": foi.os.environ.get("CF_FAN_API_KEY"),
            "yuren_key": foi.os.environ.get("YUREN_API_KEY"),
        })
        return {"state": "partial"}

    monkeypatch.setattr(foi, "run", fake_run)

    assert foi.main() == 0
    assert calls == [
        {
            "workspace": str(tmp_path), "model": "deepseek-v4-flash", "fresh": True,
            "search_workers": 7, "search_rounds": 1, "stop_after": "discovery",
            "profile": "cf-fan", "cf_key": "deepseek-key", "yuren_key": None,
        },
        {
            "workspace": str(tmp_path), "model": "grok-4.5", "fresh": False,
            "search_workers": 7, "search_rounds": 1, "stop_after": "review",
            "profile": "yuren", "cf_key": None, "yuren_key": "grok-key",
        },
    ]


def test_staged_run_stops_after_discovery_without_downstream_call(tmp_path, monkeypatch):
    _write_profile(tmp_path, "cf-fan", 'CF_FAN_API_KEY="deepseek-key"\n')
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", [
        "foi", "run", "--date", "2026-08-06", "--workspace", str(tmp_path),
        "--discovery-model", "deepseek-v4-flash", "--stop-after", "discovery",
    ])
    calls = []
    monkeypatch.setattr(foi, "run", lambda *_args, **kwargs: calls.append(kwargs) or {"state": "partial"})
    monkeypatch.setattr(foi, "status", lambda *_args, **_kwargs: {"state": "partial"})

    assert foi.main() == 0
    assert calls == [{
        "workspace": str(tmp_path), "model": "deepseek-v4-flash", "fresh": False,
        "search_workers": 7, "search_rounds": 1, "stop_after": "discovery",
    }]
