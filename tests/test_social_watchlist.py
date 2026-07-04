import json
import subprocess
import sys

from tools.social_watchlist import flatten_accounts


def test_social_watchlist_includes_core_family_office_accounts():
    rows = flatten_accounts("configs/social_watchlist.yaml")
    handles = {row["handle"] for row in rows}

    assert "MrFamilyOffice" in handles
    assert "WealthBriefing" in handles
    assert "asianpvtbanker" in handles
    assert "CampdenWealth" in handles
    assert "FOXexchange" in handles
    assert "andsimpleco" in handles
    assert "future_office" in handles
    assert "agreusgroup" in handles
    assert all(row["evidence_policy"] == "social_signal_only" for row in rows)


def test_foi_social_watchlist_json():
    completed = subprocess.run(
        [sys.executable, "-m", "tools.foi", "social-watchlist", "--json"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert payload["accounts"] >= 35
    assert any(row["handle"] == "MrFamilyOffice" for row in payload["rows"])
