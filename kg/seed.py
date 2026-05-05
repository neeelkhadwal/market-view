"""Load static seed data into Neo4j.

The seed defines the *static spine* of the graph — taxonomies that don't change
day-to-day:

  - 11 GICS sectors (+ a subset of industry-groups / industries / sub-industries)
  - 6 macro regimes (+ the active 2026 hybrid)
  - ~50-entry indicator catalogue
  - ~100 S&P-100 large-cap companies
  - 7 sector factor maps (Indicator → Sector edges with sign + magnitude + lag)

Idempotent: every write uses MERGE, so re-running just refreshes properties.
Run `python -m kg.seed apply` after `kg.bootstrap`.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from common.logging import configure_logging, get_logger
from kg.client import Neo4jClient

SEED_DIR = Path(__file__).resolve().parent.parent / "schema" / "seed"

ALLOWED_EDGE_TYPES = {
    "CAUSAL",
    "CORRELATIONAL",
    "REFLEXIVE",
    "AMPLIFYING",
    "INHIBITORY",
    "SUBSTITUTIVE",
}
ALLOWED_SIGNS = {"+", "-"}
ALLOWED_MAGNITUDES = {"low", "medium", "high"}
ALLOWED_GICS_LEVELS = {"SECTOR", "INDUSTRY_GROUP", "INDUSTRY", "SUB_INDUSTRY"}

log = get_logger(__name__)


# ----------------------------- data containers -----------------------------


@dataclass
class SeedBundle:
    sectors: list[dict[str, Any]] = field(default_factory=list)
    regimes: list[dict[str, Any]] = field(default_factory=list)
    indicators: list[dict[str, Any]] = field(default_factory=list)
    companies: list[dict[str, Any]] = field(default_factory=list)
    sector_maps: list[dict[str, Any]] = field(default_factory=list)


# ----------------------------- file loading --------------------------------


def _load_yaml_list(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a YAML list at the root")
    return data


def _load_csv(path: Path) -> list[dict[str, Any]]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def load_seeds(seed_dir: Path = SEED_DIR) -> SeedBundle:
    return SeedBundle(
        sectors=_load_yaml_list(seed_dir / "gics_sectors.yaml"),
        regimes=_load_yaml_list(seed_dir / "regimes.yaml"),
        indicators=_load_yaml_list(seed_dir / "indicators.yaml"),
        companies=_load_csv(seed_dir / "sp100_tickers.csv"),
        sector_maps=_load_yaml_list(seed_dir / "sector_maps.yaml"),
    )


# ----------------------------- validation ----------------------------------


def validate_seeds(bundle: SeedBundle) -> list[str]:
    """Return a list of validation errors (empty list => valid)."""
    errors: list[str] = []

    sector_codes = {s["gics_code"] for s in bundle.sectors}
    top_sector_codes = {s["gics_code"] for s in bundle.sectors if s["level"] == "SECTOR"}
    indicator_ids = {i["id"] for i in bundle.indicators}
    regime_ids = {r["id"] for r in bundle.regimes}

    # gics_sectors: parent FKs + level enum
    for s in bundle.sectors:
        if s["level"] not in ALLOWED_GICS_LEVELS:
            errors.append(f"sector {s['gics_code']}: invalid level {s['level']!r}")
        parent = s.get("parent")
        if parent is not None and parent not in sector_codes:
            errors.append(f"sector {s['gics_code']}: unknown parent {parent!r}")

    # regimes: co_active_with FK
    for r in bundle.regimes:
        co = r.get("co_active_with")
        if co is not None and co not in regime_ids:
            errors.append(f"regime {r['id']}: unknown co_active_with {co!r}")

    # indicators: required fields, no duplicate ids
    seen_ids: set[str] = set()
    for i in bundle.indicators:
        iid = i.get("id")
        if not iid:
            errors.append(f"indicator missing id: {i!r}")
            continue
        if iid in seen_ids:
            errors.append(f"indicator {iid}: duplicate id")
        seen_ids.add(iid)

    # companies: sector_gics FK to top-level
    for c in bundle.companies:
        sg = c.get("sector_gics")
        if sg not in top_sector_codes:
            errors.append(f"company {c.get('ticker')}: unknown top-level sector_gics {sg!r}")

    # sector_maps: edge FKs + enums
    for sm in bundle.sector_maps:
        sgics = sm.get("sector_gics")
        if sgics not in top_sector_codes:
            errors.append(f"sector_map: unknown sector_gics {sgics!r}")
        for e in sm.get("edges") or []:
            if e["indicator_id"] not in indicator_ids:
                errors.append(f"sector_map[{sgics}]: unknown indicator_id {e['indicator_id']!r}")
            if e["edge_type"] not in ALLOWED_EDGE_TYPES:
                errors.append(
                    f"sector_map[{sgics}/{e['indicator_id']}]: bad edge_type {e['edge_type']!r}"
                )
            if e["sign"] not in ALLOWED_SIGNS:
                errors.append(f"sector_map[{sgics}/{e['indicator_id']}]: bad sign {e['sign']!r}")
            if e["magnitude"] not in ALLOWED_MAGNITUDES:
                errors.append(
                    f"sector_map[{sgics}/{e['indicator_id']}]: bad magnitude {e['magnitude']!r}"
                )
            for rid in e.get("regime_conditional") or []:
                if rid not in regime_ids:
                    errors.append(
                        f"sector_map[{sgics}/{e['indicator_id']}]: unknown regime {rid!r}"
                    )

    return errors


# ----------------------------- apply (MERGE) -------------------------------

# Cypher templates. Each MERGE keys on the natural unique field so reruns
# refresh the SET clause without duplicating nodes/edges.

_UPSERT_SECTOR = """
MERGE (s:Sector {gics_code: $gics_code})
SET s.name = $name, s.level = $level
"""

_LINK_SECTOR_PARENT = """
MATCH (c:Sector {gics_code: $child}), (p:Sector {gics_code: $parent})
MERGE (c)-[:CHILD_OF]->(p)
"""

_UPSERT_REGIME = """
MERGE (r:Regime {id: $id})
SET r.name = $name,
    r.category = $category,
    r.active = $active,
    r.started = $started,
    r.ended = $ended,
    r.description = $description
"""

_LINK_REGIME_COACTIVE = """
MATCH (a:Regime {id: $a}), (b:Regime {id: $b})
MERGE (a)-[:CO_ACTIVE_WITH]->(b)
"""

_UPSERT_INDICATOR = """
MERGE (i:Indicator {id: $id})
SET i.name = $name,
    i.category = $category,
    i.subcategory = $subcategory,
    i.unit = $unit,
    i.frequency = $frequency,
    i.source = $source,
    i.observability = $observability,
    i.reversibility = $reversibility,
    i.sign_stable = $sign_stable,
    i.description = $description
"""

_UPSERT_COMPANY = """
MERGE (c:Company {ticker: $ticker})
SET c.name = $name
WITH c
MATCH (s:Sector {gics_code: $sector_gics})
MERGE (c)-[:BELONGS_TO]->(s)
"""

# Relationship type can't be parameterised; we build the query string per
# edge_type. The natural key for an edge is (indicator, sector, edge_type,
# regime_conditional, sign) — encoded into edge.key for idempotent MERGE,
# since the same (indicator, sector, edge_type) can have two regime-gated
# rows with opposite signs (e.g. Fed Funds → Banks).
_UPSERT_EDGE_TEMPLATE = """
MATCH (i:Indicator {{id: $iid}}), (s:Sector {{gics_code: $sgics}})
MERGE (i)-[e:{edge_type} {{key: $key}}]->(s)
SET e.sign = $sign,
    e.magnitude = $magnitude,
    e.lag_days = $lag_days,
    e.regime_conditional = $regime_conditional,
    e.rationale = $rationale
"""


def _edge_key(iid: str, sgics: str, edge_type: str, regimes: list[str], sign: str) -> str:
    regime_part = ",".join(sorted(regimes)) if regimes else "general"
    return f"{iid}|{sgics}|{edge_type}|{regime_part}|{sign}"


def apply_seeds(bundle: SeedBundle, client: Neo4jClient) -> dict[str, int]:
    """Apply the seed bundle to Neo4j. Returns counts per entity."""
    counts = {
        "sectors": 0,
        "sector_parents": 0,
        "regimes": 0,
        "regime_coactive": 0,
        "indicators": 0,
        "companies": 0,
        "edges": 0,
    }

    # Sectors first (referenced by everything else).
    for s in bundle.sectors:
        client.execute_write(_UPSERT_SECTOR, **s)
        counts["sectors"] += 1
    for s in bundle.sectors:
        if s.get("parent"):
            client.execute_write(_LINK_SECTOR_PARENT, child=s["gics_code"], parent=s["parent"])
            counts["sector_parents"] += 1

    # Regimes.
    for r in bundle.regimes:
        client.execute_write(
            _UPSERT_REGIME,
            id=r["id"],
            name=r["name"],
            category=r["category"],
            active=r["active"],
            started=str(r["started"]) if r.get("started") else None,
            ended=str(r["ended"]) if r.get("ended") else None,
            description=r.get("description"),
        )
        counts["regimes"] += 1
    for r in bundle.regimes:
        if r.get("co_active_with"):
            client.execute_write(_LINK_REGIME_COACTIVE, a=r["id"], b=r["co_active_with"])
            counts["regime_coactive"] += 1

    # Indicators.
    for i in bundle.indicators:
        client.execute_write(
            _UPSERT_INDICATOR,
            id=i["id"],
            name=i["name"],
            category=i["category"],
            subcategory=i.get("subcategory"),
            unit=i.get("unit"),
            frequency=i.get("frequency"),
            source=i.get("source"),
            observability=i.get("observability"),
            reversibility=i.get("reversibility"),
            sign_stable=bool(i.get("sign_stable", False)),
            description=i.get("description"),
        )
        counts["indicators"] += 1

    # Companies.
    for c in bundle.companies:
        client.execute_write(
            _UPSERT_COMPANY,
            ticker=c["ticker"],
            name=c["name"],
            sector_gics=c["sector_gics"],
        )
        counts["companies"] += 1

    # Sector-map edges.
    for sm in bundle.sector_maps:
        sgics = sm["sector_gics"]
        for e in sm.get("edges") or []:
            regimes = list(e.get("regime_conditional") or [])
            key = _edge_key(e["indicator_id"], sgics, e["edge_type"], regimes, e["sign"])
            cypher = _UPSERT_EDGE_TEMPLATE.format(edge_type=e["edge_type"])
            client.execute_write(
                cypher,
                iid=e["indicator_id"],
                sgics=sgics,
                key=key,
                sign=e["sign"],
                magnitude=e["magnitude"],
                lag_days=int(e.get("lag_days", 0)),
                regime_conditional=regimes,
                rationale=e.get("rationale"),
            )
            counts["edges"] += 1

    return counts


# ----------------------------- entry points --------------------------------


def run_apply() -> dict[str, int]:
    """Load + validate + apply. Used by the CLI and by `python -m kg.seed`."""
    bundle = load_seeds()
    errors = validate_seeds(bundle)
    if errors:
        for e in errors:
            log.error("seed_validation_error", error=e)
        raise ValueError(f"seed validation failed with {len(errors)} error(s)")

    log.info(
        "seed_validated",
        sectors=len(bundle.sectors),
        regimes=len(bundle.regimes),
        indicators=len(bundle.indicators),
        companies=len(bundle.companies),
        sector_maps=len(bundle.sector_maps),
    )

    client = Neo4jClient()
    try:
        client.verify_connectivity()
        counts = apply_seeds(bundle, client)
    finally:
        client.close()

    log.info("seed_applied", **counts)
    return counts


def run_validate() -> int:
    """Load + validate only. Returns 0 on success, 1 on validation errors."""
    bundle = load_seeds()
    errors = validate_seeds(bundle)
    if errors:
        for e in errors:
            log.error("seed_validation_error", error=e)
        return 1
    log.info(
        "seed_validated",
        sectors=len(bundle.sectors),
        regimes=len(bundle.regimes),
        indicators=len(bundle.indicators),
        companies=len(bundle.companies),
        sector_maps=len(bundle.sector_maps),
    )
    return 0


if __name__ == "__main__":
    import sys

    configure_logging()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "apply"
    if cmd == "validate":
        sys.exit(run_validate())
    elif cmd == "apply":
        run_apply()
    else:
        print(f"unknown subcommand: {cmd}; expected 'validate' or 'apply'", file=sys.stderr)
        sys.exit(2)
