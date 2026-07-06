import yaml


def _load_yaml(path):
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_source_weights_include_expanded_private_wealth_and_regional_sources():
    weights = _load_yaml("configs/source_weights.yaml")["source_weights"]

    expected_domains = {
        "caproasia.com",
        "hkma.gov.hk",
        "investhk.gov.hk",
        "familyofficehk.gov.hk",
        "sc.com.my",
        "bnm.gov.my",
        "mofe.go.kr",
        "bok.or.kr",
        "krx.co.kr",
        "jpmorgan.com",
        "privatebank.jpmorgan.com",
        "juliusbaer.com",
        "pictet.com",
        "asianinvestor.net",
        "globalprivatebanker.net",
        "investmalaysia.gov.my",
        "irs.gov",
        "treasury.gov",
        "cerulli.com",
        "pwc.com",
        "marketsgroup.org",
        "thefopro.com",
        "familyofficemag.com",
        "icemiller.com",
        "alpadis.com",
        "cavenwellgroup.com",
        "advisorperspectives.com",
        "fsb.org",
        "centralbanking.com",
        "outlookbusiness.com",
        "inc42.com",
        "yourstory.com",
    }

    assert expected_domains <= set(weights)
    assert weights["caproasia.com"]["source_type"] == "private_wealth_vertical_media"
    assert weights["hkma.gov.hk"]["base_evidence_level"] == "A"


def test_discovery_queries_include_wide_recall_buckets():
    query_sets = _load_yaml("configs/discovery_queries.yaml")["query_sets"]

    for key in [
        "freeform_open_sprint",
        "private_wealth_macro_en",
        "estate_tax_planning_en",
        "regional_market_structure_en",
        "institutional_research_en",
        "private_banking_people_moves_en",
        "family_office_events_en",
        "emerging_market_family_office_vc_en",
    ]:
        assert key in query_sets
        assert len(query_sets[key]["queries"]) >= 6

    all_queries = "\n".join(
        query
        for query_set in query_sets.values()
        for query in query_set.get("queries", [])
    )
    assert "site:caproasia.com" in all_queries
    assert "site:globalprivatebanker.net" in all_queries
    assert "24-hour currency trading" in all_queries
    assert "site:ubs.com" in all_queries
    assert "site:hkma.gov.hk" in all_queries
    assert "site:irs.gov" in all_queries
    assert "site:investmalaysia.gov.my" in all_queries
    assert "site:thefopro.com" in all_queries
    assert "site:familyofficemag.com" in all_queries
    assert "site:icemiller.com" in all_queries
    assert "site:advisorperspectives.com" in all_queries
    assert "site:centralbanking.com" in all_queries
    assert "site:outlookbusiness.com" in all_queries
    assert "family offices compete with VCs" in all_queries
    assert "Swadharma Source Ventures" in all_queries
    assert "governance technology tax private markets philanthropy cybersecurity" in all_queries
