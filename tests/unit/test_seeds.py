"""Seed-bundle tests. No DB required — purely loads + validates static files."""

from __future__ import annotations

from kg.seed import (
    ALLOWED_EDGE_TYPES,
    ALLOWED_GICS_LEVELS,
    ALLOWED_MAGNITUDES,
    ALLOWED_SIGNS,
    load_seeds,
    validate_seeds,
)


def test_seed_bundle_loads() -> None:
    bundle = load_seeds()
    assert len(bundle.sectors) >= 11, "expected the 11 top-level GICS sectors plus children"
    assert sum(1 for s in bundle.sectors if s["level"] == "SECTOR") == 11
    assert len(bundle.regimes) == 7, "5 base regimes + 2 active hybrids per Stock_Factor_Graph"
    assert any(r["active"] for r in bundle.regimes), "at least one regime must be active"
    assert 40 <= len(bundle.indicators) <= 70, "FR-18 calls for ~50 indicators"
    assert 95 <= len(bundle.companies) <= 105, "S&P-100 bootstrap"
    assert len(bundle.sector_maps) == 7, "FR-19 priority sectors"


def test_seed_bundle_validates_clean() -> None:
    bundle = load_seeds()
    errors = validate_seeds(bundle)
    assert errors == [], "seed validation produced errors:\n  - " + "\n  - ".join(errors)


def test_indicator_ids_unique() -> None:
    bundle = load_seeds()
    ids = [i["id"] for i in bundle.indicators]
    assert len(ids) == len(set(ids))


def test_indicator_categories_in_allowed_set() -> None:
    allowed = {
        "MACRO",
        "POLICY",
        "GEOPOLITICAL",
        "INDUSTRY",
        "NARRATIVE",
        "TECHNICAL",
        "FLOW",
        "EXOGENOUS",
    }
    bundle = load_seeds()
    bad = [i["id"] for i in bundle.indicators if i["category"] not in allowed]
    assert not bad, f"indicators with unexpected category: {bad}"


def test_sector_maps_reference_real_indicators_and_sectors() -> None:
    bundle = load_seeds()
    indicator_ids = {i["id"] for i in bundle.indicators}
    top_sectors = {s["gics_code"] for s in bundle.sectors if s["level"] == "SECTOR"}
    for sm in bundle.sector_maps:
        assert sm["sector_gics"] in top_sectors
        for e in sm["edges"]:
            assert e["indicator_id"] in indicator_ids
            assert e["edge_type"] in ALLOWED_EDGE_TYPES
            assert e["sign"] in ALLOWED_SIGNS
            assert e["magnitude"] in ALLOWED_MAGNITUDES


def test_companies_map_to_top_level_sectors() -> None:
    bundle = load_seeds()
    top_sectors = {s["gics_code"] for s in bundle.sectors if s["level"] == "SECTOR"}
    for c in bundle.companies:
        assert c["sector_gics"] in top_sectors, c


def test_gics_parent_chain_resolves() -> None:
    bundle = load_seeds()
    codes = {s["gics_code"] for s in bundle.sectors}
    for s in bundle.sectors:
        assert s["level"] in ALLOWED_GICS_LEVELS
        if s.get("parent") is not None:
            assert s["parent"] in codes


def test_regime_co_active_pairs_bidirectional() -> None:
    """If A says co_active_with: B, then B should say co_active_with: A."""
    bundle = load_seeds()
    pairs = {(r["id"], r["co_active_with"]) for r in bundle.regimes if r.get("co_active_with")}
    for a, b in pairs:
        assert (b, a) in pairs, f"co_active link {a}->{b} is not reciprocated"


def test_validation_catches_unknown_indicator() -> None:
    """Inject a bogus edge and confirm validate_seeds reports it."""
    bundle = load_seeds()
    bundle.sector_maps[0]["edges"].append(
        {
            "indicator_id": "IND_DOES_NOT_EXIST",
            "edge_type": "CAUSAL",
            "sign": "+",
            "magnitude": "low",
            "lag_days": 0,
            "regime_conditional": [],
            "rationale": "synthetic test injection",
        }
    )
    errors = validate_seeds(bundle)
    assert any("IND_DOES_NOT_EXIST" in e for e in errors), errors
