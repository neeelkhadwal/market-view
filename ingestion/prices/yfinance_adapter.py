"""Daily OHLCV via the unofficial Yahoo Finance API (yfinance).

This is the cheapest path to a long history of clean prices for a free demo.
yfinance scrapes Yahoo's public chart endpoint; it's not an SLA-backed feed.
We treat it accordingly:

  - failures are caught per-ticker and logged, never aborting the run;
  - per-ticker incremental: we ask Yahoo only for dates after the latest
    stored close, so a daily cron pulls ~1 day of data per ticker;
  - on cold-start, the backfill window from IngestionSettings is used.

If yfinance breaks (Yahoo has periodically tightened access), the adapter
gracefully reports zero rows; the rest of the system is unaffected.

ADR-0003 lists alternatives if we ever need a more durable source."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from ingestion.base import BaseAdapter

if TYPE_CHECKING:
    import pandas as pd

_LATEST_TS = "SELECT MAX(ts) AS latest FROM security_prices WHERE ticker = %s"

_INSERT_PRICE = """
INSERT INTO security_prices
    (ticker, ts, open, high, low, close, adj_close, volume)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (ticker, ts) DO NOTHING
"""

_UPDATE_COMPANY_LATEST = """
MATCH (c:Company {ticker: $ticker})
SET c.last_close = $close, c.last_close_asof = $asof
"""

_LIST_TICKERS = "SELECT ticker FROM companies_meta ORDER BY ticker"


def _safe_float(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN check; pandas missing-value
        return None
    return f


def _safe_int(v: Any) -> int | None:
    f = _safe_float(v)
    return int(f) if f is not None else None


class PricesAdapter(BaseAdapter):
    name = "prices"

    def _start_date(self, ticker: str) -> date:
        row = self.pg.fetchone(_LATEST_TS, (ticker,))
        latest = row["latest"] if row else None
        if latest is None:
            return datetime.strptime(self.settings.backfill_start_prices, "%Y-%m-%d").date()
        return latest + timedelta(days=1)

    def _download(self, ticker: str, start: date) -> pd.DataFrame:
        # Imported lazily so test environments without yfinance can still
        # import the module (e.g. for parsing tests against a fixture df).
        import yfinance as yf

        return cast(
            "pd.DataFrame",
            yf.download(
                ticker,
                start=start.isoformat(),
                end=None,
                interval="1d",
                auto_adjust=False,
                actions=False,
                progress=False,
                threads=False,
            ),
        )

    def _frame_to_rows(self, ticker: str, df: pd.DataFrame) -> list[tuple[Any, ...]]:
        rows: list[tuple[Any, ...]] = []
        if df is None or df.empty:
            return rows
        # yfinance returns a MultiIndex (Price, Ticker) frame even for 1 ticker
        # in newer versions. Flatten by selecting the ticker level if present.
        try:
            if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                df = df.xs(ticker, axis=1, level=1, drop_level=True)
        except Exception:
            pass

        for ts, row in df.iterrows():
            d = ts.date() if hasattr(ts, "date") else ts
            rows.append(
                (
                    ticker,
                    d,
                    _safe_float(row.get("Open")),
                    _safe_float(row.get("High")),
                    _safe_float(row.get("Low")),
                    _safe_float(row.get("Close")),
                    _safe_float(row.get("Adj Close")),
                    _safe_int(row.get("Volume")),
                )
            )
        return rows

    def _tickers(self) -> list[str]:
        rows = self.pg.fetchall(_LIST_TICKERS)
        return [r["ticker"] for r in rows]

    def run(self) -> dict[str, int]:
        tickers = self._tickers()
        if not tickers:
            self.log.warning("prices_no_tickers", hint="run `ingest tickers` first")
            return {"tickers": 0, "prices": 0}

        total = 0
        ok_count = 0
        for ticker in tickers:
            start = self._start_date(ticker)
            try:
                df = self._download(ticker, start)
            except Exception as e:
                self.log.warning("prices_fetch_failed", ticker=ticker, error=str(e))
                continue
            rows = self._frame_to_rows(ticker, df)
            if rows:
                self.pg.executemany(_INSERT_PRICE, rows)
                total += len(rows)
                last = rows[-1]
                with self.kg.session() as s:
                    s.run(
                        _UPDATE_COMPANY_LATEST,
                        ticker=ticker,
                        close=last[5],
                        asof=last[1].isoformat(),
                    )
                ok_count += 1
            self.log.info("prices_ingested", ticker=ticker, start=str(start), rows=len(rows))

        self.log.info("prices_done", tickers=ok_count, prices=total)
        return {"tickers": ok_count, "prices": total}
