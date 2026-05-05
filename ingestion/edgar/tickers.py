"""Resolve ticker → CIK against EDGAR's `company_tickers.json`.

This is the prerequisite for every other EDGAR adapter: the SEC's URLs are
all keyed by zero-padded 10-digit CIK, not ticker. We deliberately don't
store CIKs in the seed (see ADR-0002) — they get resolved here at ingest
time and propagated to both Postgres (`companies_meta`) and Neo4j
(`Company.cik`)."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from ingestion.base import BaseAdapter, http_retry

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEED_CSV = Path(__file__).resolve().parents[2] / "schema" / "seed" / "sp100_tickers.csv"

_UPSERT_META = """
INSERT INTO companies_meta (ticker, cik, sec_name, updated_at)
VALUES (%s, %s, %s, NOW())
ON CONFLICT (ticker) DO UPDATE
   SET cik = EXCLUDED.cik,
       sec_name = EXCLUDED.sec_name,
       updated_at = NOW()
"""

_UPDATE_COMPANY_CIK = """
MATCH (c:Company {ticker: $ticker})
SET c.cik = $cik
"""


class EdgarTickerAdapter(BaseAdapter):
    name = "edgar.tickers"

    @http_retry()
    def _fetch_universe(self) -> dict[str, dict[str, Any]]:
        r = self.http.get(TICKERS_URL)
        r.raise_for_status()
        # SEC returns {"0": {cik_str, ticker, title}, "1": {...}, ...}
        # We invert it to {TICKER: {cik, title}} for O(1) lookup.
        out: dict[str, dict[str, Any]] = {}
        for entry in r.json().values():
            out[entry["ticker"].upper()] = {
                "cik": str(entry["cik_str"]).zfill(10),
                "title": entry["title"],
            }
        return out

    def _seed_tickers(self) -> list[str]:
        with SEED_CSV.open() as fh:
            return [row["ticker"].upper() for row in csv.DictReader(fh)]

    def run(self) -> dict[str, int]:
        universe = self._fetch_universe()
        seed = self._seed_tickers()
        self.log.info("edgar_universe_loaded", remote_count=len(universe), seed_count=len(seed))

        rows: list[tuple[str, str, str]] = []
        missing: list[str] = []
        for ticker in seed:
            entry = universe.get(ticker)
            if entry is None:
                missing.append(ticker)
                continue
            rows.append((ticker, entry["cik"], entry["title"]))

        if missing:
            self.log.warning("edgar_tickers_unresolved", tickers=missing)

        if rows:
            self.pg.executemany(_UPSERT_META, rows)
            with self.kg.session() as s:
                for ticker, cik, _name in rows:
                    s.run(_UPDATE_COMPANY_CIK, ticker=ticker, cik=cik)

        self.log.info("edgar_tickers_resolved", resolved=len(rows), missing=len(missing))
        return {"resolved": len(rows), "missing": len(missing)}
