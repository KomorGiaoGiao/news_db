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
    assert "Caproasia" in handles
    assert "FOXexchange" in handles
    assert "andsimpleco" in handles
    assert "future_office" in handles
    assert "agreusgroup" in handles
    assert "Fopromedia" in handles
    assert "familyofficemag" in handles
    assert "hkmagovhk" in handles
    assert "MAS_sg" in handles
    assert "ADGlobalMarket" in handles
    assert "DIFC" in handles
    assert "SecComMalaysia" in handles
    assert "BNM_official" in handles
    assert "hkimrhk" in handles
    assert "TFOA_SFO" in handles
    assert "DCfinance" in handles
    assert "MarketsGrp" in handles
    assert "AsianInvestor" in handles
    assert "hubbisnews" in handles
    assert "PEI_news" in handles
    assert "Preqin" in handles
    assert "FinStbBoard" in handles
    assert "CentralBanking_" in handles
    assert "AdvPerspectives" in handles
    assert "cerulli_assoc" in handles
    assert "company/invest-hong-kong" in handles
    assert "company/mas" in handles
    assert "company/seccommalaysia" in handles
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
    assert payload["accounts"] >= 110
    assert any(row["handle"] == "MrFamilyOffice" for row in payload["rows"])
