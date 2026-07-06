from __future__ import annotations

from tools.common.text import domain_from_url


def weight_for_url(url: str, weights: dict) -> dict:
    domain = domain_from_url(url)
    if domain in {"twitter.com", "x.com", "facebook.com", "reddit.com"} or "forum" in domain:
        return {"source_type": "rumor_or_social", "base_evidence_level": "E", "reliability_score": 0.1}
    for configured, weight in weights.get("source_weights", {}).items():
        if domain == configured or domain.endswith("." + configured):
            return weight
    return weights["default"]
