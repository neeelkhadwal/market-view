"""Prices adapter tests. yfinance is stubbed via _download injection so no
network call is made. Focus is on the dataframe → rows conversion and the
incremental-resume start-date logic."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from ingestion.prices.yfinance_adapter import (
    PricesAdapter,
    _safe_float,
    _safe_int,
)
from tests.unit._mocks import FakeNeo4j, FakePg


def _frame(rows: list[tuple[str, float, float, float, float, float, int]]) -> pd.DataFrame:
    """Build a yfinance-style frame: DatetimeIndex + flat OHLCV columns."""
    idx = pd.to_datetime([r[0] for r in rows])
    return pd.DataFrame(
        {
            "Open": [r[1] for r in rows],
            "High": [r[2] for r in rows],
            "Low": [r[3] for r in rows],
            "Close": [r[4] for r in rows],
            "Adj Close": [r[5] for r in rows],
            "Volume": [r[6] for r in rows],
        },
        index=idx,
    )


def _make_adapter(tickers: list[str]) -> PricesAdapter:
    pg = FakePg()
    pg.fetchall_returns["SELECT ticker FROM companies_meta ORDER BY ticker"] = [
        {"ticker": t} for t in tickers
    ]
    return PricesAdapter(pg=pg, kg=FakeNeo4j())  # type: ignore[arg-type]


def test_safe_float_handles_nan_and_garbage() -> None:
    assert _safe_float(1.5) == 1.5
    assert _safe_float("3.14") == 3.14
    assert _safe_float(None) is None
    assert _safe_float("not-a-number") is None
    assert _safe_float(float("nan")) is None


def test_safe_int_handles_nan() -> None:
    assert _safe_int(42) == 42
    assert _safe_int(42.7) == 42
    assert _safe_int(None) is None
    assert _safe_int(float("nan")) is None


def test_frame_to_rows_flat_frame() -> None:
    a = _make_adapter(["AAPL"])
    try:
        df = _frame(
            [
                ("2026-05-01", 170.0, 172.5, 169.0, 171.0, 170.5, 5_000_000),
                ("2026-05-02", 171.0, 173.0, 170.0, 172.0, 171.5, 6_000_000),
            ]
        )
        rows = a._frame_to_rows("AAPL", df)
    finally:
        a.close()

    assert len(rows) == 2
    assert rows[0][:6] == ("AAPL", date(2026, 5, 1), 170.0, 172.5, 169.0, 171.0)
    assert rows[0][6] == 170.5
    assert rows[0][7] == 5_000_000


def test_frame_to_rows_handles_multiindex_columns() -> None:
    """Newer yfinance returns (Price, Ticker) MultiIndex even for one ticker."""
    a = _make_adapter(["MSFT"])
    try:
        idx = pd.to_datetime(["2026-05-01"])
        cols = pd.MultiIndex.from_product(
            [["Open", "High", "Low", "Close", "Adj Close", "Volume"], ["MSFT"]],
            names=["Price", "Ticker"],
        )
        df = pd.DataFrame(
            [[400.0, 405.0, 399.0, 404.0, 403.5, 20_000_000]],
            index=idx,
            columns=cols,
        )
        rows = a._frame_to_rows("MSFT", df)
    finally:
        a.close()

    assert len(rows) == 1
    assert rows[0] == ("MSFT", date(2026, 5, 1), 400.0, 405.0, 399.0, 404.0, 403.5, 20_000_000)


def test_frame_to_rows_empty_frame() -> None:
    a = _make_adapter(["AAPL"])
    try:
        assert a._frame_to_rows("AAPL", pd.DataFrame()) == []
    finally:
        a.close()


def test_run_writes_prices_and_updates_neo4j(monkeypatch: pytest.MonkeyPatch) -> None:
    a = _make_adapter(["AAPL"])
    pg, kg = a.pg, a.kg

    df = _frame(
        [
            ("2026-05-01", 170.0, 172.5, 169.0, 171.0, 170.5, 5_000_000),
            ("2026-05-02", 171.0, 173.0, 170.0, 172.0, 171.5, 6_000_000),
        ]
    )
    monkeypatch.setattr(a, "_download", lambda ticker, start: df)

    try:
        result = a.run()
    finally:
        a.close()

    assert result == {"tickers": 1, "prices": 2}
    sql, rows = pg.executemany_calls[0]  # type: ignore[attr-defined]
    assert "INSERT INTO security_prices" in sql
    assert "ON CONFLICT (ticker, ts) DO NOTHING" in sql
    assert len(rows) == 2
    cypher, params = kg.runs[0]  # type: ignore[attr-defined]
    assert "SET c.last_close" in cypher
    assert params["close"] == 172.0
    assert params["asof"] == "2026-05-02"


def test_run_no_op_without_tickers() -> None:
    a = _make_adapter([])
    try:
        result = a.run()
    finally:
        a.close()
    assert result == {"tickers": 0, "prices": 0}


def test_run_skips_failures_per_ticker(monkeypatch: pytest.MonkeyPatch) -> None:
    a = _make_adapter(["AAA", "BBB"])

    def _flaky(ticker: str, start: date) -> pd.DataFrame:
        if ticker == "AAA":
            raise RuntimeError("yahoo banned us")
        return _frame([("2026-05-01", 1.0, 1.0, 1.0, 1.0, 1.0, 100)])

    monkeypatch.setattr(a, "_download", _flaky)
    try:
        result = a.run()
    finally:
        a.close()
    assert result["tickers"] == 1, "BBB succeeds, AAA fails but does not abort"
    assert result["prices"] == 1
