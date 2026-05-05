"""FRED adapter tests with respx-mocked HTTP."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import respx

from common.config import IngestionSettings
from ingestion.fred.series import (
    _LATEST_TS,
    OBSERVATIONS_URL,
    FredAdapter,
    _fred_series_id,
)
from kg.seed import SeedBundle
from tests.unit._mocks import FakeNeo4j, FakePg


def test_fred_series_id_extracts_only_fred_sources() -> None:
    assert _fred_series_id("FRED:FEDFUNDS") == "FEDFUNDS"
    assert _fred_series_id("FRED:DGS10") == "DGS10"
    assert _fred_series_id("derived:DGS10-DGS2") is None
    assert _fred_series_id("ISM") is None
    assert _fred_series_id(None) is None
    assert _fred_series_id("") is None


def _make_adapter(*, api_key: str | None) -> FredAdapter:
    settings = IngestionSettings(fred_api_key=api_key)
    return FredAdapter(
        http=httpx.Client(),
        pg=FakePg(),
        kg=FakeNeo4j(),
        settings=settings,
    )  # type: ignore[arg-type]


def test_fred_no_op_when_api_key_missing() -> None:
    a = _make_adapter(api_key=None)
    try:
        result = a.run()
    finally:
        a.close()
    assert result["skipped_no_key"] == 1
    assert result["observations"] == 0


@respx.mock
def test_fred_inserts_clean_rows_skips_dot_values(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    a = _make_adapter(api_key="test-key")
    pg, kg = a.pg, a.kg

    # Stub out the seed-loader so we can inject a single FRED-mapped indicator.
    bundle = SeedBundle(
        indicators=[
            {
                "id": "IND_FED_FUNDS_RATE",
                "name": "Fed Funds Rate",
                "category": "MACRO",
                "source": "FRED:FEDFUNDS",
            },
            {
                "id": "IND_DERIVED",
                "name": "Derived",
                "category": "MACRO",
                "source": "derived:foo",  # should be filtered out
            },
        ]
    )
    monkeypatch.setattr("ingestion.fred.series.load_seeds", lambda: bundle)

    # FRED returns "." for missing observations.
    respx.get(OBSERVATIONS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "observations": [
                    {"date": "2026-01-01", "value": "5.33"},
                    {"date": "2026-02-01", "value": "."},  # filtered
                    {"date": "2026-03-01", "value": "5.30"},
                ]
            },
        )
    )

    try:
        result = a.run()
    finally:
        a.close()

    assert result == {"series": 1, "observations": 2}
    sql, rows = pg.executemany_calls[0]  # type: ignore[attr-defined]
    assert "INSERT INTO indicator_observations" in sql
    assert "ON CONFLICT (indicator_id, ts) DO NOTHING" in sql
    assert len(rows) == 2
    assert rows[0] == ("IND_FED_FUNDS_RATE", date(2026, 1, 1), 5.33, "FRED:FEDFUNDS")
    # Latest-value cypher fired with the LAST observation.
    cypher, params = kg.runs[0]  # type: ignore[attr-defined]
    assert "MATCH (i:Indicator {id: $id})" in cypher
    assert params["value"] == 5.30
    assert params["asof"] == "2026-03-01"


def test_fred_start_date_uses_backfill_when_table_empty() -> None:
    a = _make_adapter(api_key="test-key")
    try:
        # FakePg returns None from fetchone unless configured → cold start.
        assert a._start_date("IND_X") == "2000-01-01"
    finally:
        a.close()


def test_fred_start_date_uses_max_plus_one_when_warm() -> None:
    a = _make_adapter(api_key="test-key")
    a.pg.fetchone_returns[_LATEST_TS] = {"latest": date(2026, 4, 30)}  # type: ignore[attr-defined]
    try:
        assert a._start_date("IND_X") == (date(2026, 4, 30) + timedelta(days=1)).isoformat()
    finally:
        a.close()
