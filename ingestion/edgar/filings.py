"""Pull recent EDGAR filings for every company that has a CIK.

The submissions endpoint returns the latest ~1000 filings inline plus a list
of paginated history files. Phase 2 only ingests the inline batch — that's
enough to cover the last 4-6 years for a typical large cap. Older filings
land in a follow-up if the demo wants them.

We intentionally narrow the form-type allowlist; full breadth is overkill
and bloats the table."""

from __future__ import annotations

from typing import Any

from ingestion.base import BaseAdapter, RateLimiter, http_retry

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"

# The form types worth tracking for fundamentals + governance + corporate
# actions. Everything else is noise for this project.
FORMS_OF_INTEREST = frozenset(
    {
        "10-K",
        "10-K/A",
        "10-Q",
        "10-Q/A",
        "8-K",
        "8-K/A",
        "DEF 14A",
        "DEFA14A",
        "S-1",
        "S-1/A",
        "S-3",
        "S-3/A",
        "13F-HR",
        "13F-HR/A",
        "SC 13D",
        "SC 13D/A",
        "SC 13G",
        "SC 13G/A",
        "20-F",
        "20-F/A",
        "6-K",
    }
)

_UPSERT_FILING = """
INSERT INTO filings
    (cik, accession, form, filed_date, report_date,
     primary_doc, primary_doc_url, is_xbrl, is_inline_xbrl)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (cik, accession) DO NOTHING
"""

_LIST_CIKS = "SELECT ticker, cik FROM companies_meta WHERE cik IS NOT NULL"


def _doc_url(cik: str, accession: str, primary_doc: str | None) -> str | None:
    """EDGAR archive URLs strip the dashes from the accession number."""
    if not primary_doc:
        return None
    bare = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{bare}/{primary_doc}"


class EdgarFilingAdapter(BaseAdapter):
    name = "edgar.filings"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._limiter = RateLimiter(self.settings.edgar_request_per_second)

    @http_retry()
    def _fetch_submissions(self, cik: str) -> dict[str, Any]:
        self._limiter.wait()
        url = SUBMISSIONS_URL.format(cik=cik)
        r = self.http.get(url)
        r.raise_for_status()
        return dict(r.json())

    def _parse_recent(self, cik: str, payload: dict[str, Any]) -> list[tuple[Any, ...]]:
        recent = payload.get("filings", {}).get("recent", {})
        if not recent:
            return []
        cols = (
            recent.get("accessionNumber", []),
            recent.get("form", []),
            recent.get("filingDate", []),
            recent.get("reportDate", []),
            recent.get("primaryDocument", []),
            recent.get("isXBRL", []),
            recent.get("isInlineXBRL", []),
        )
        rows: list[tuple[Any, ...]] = []
        for accession, form, filed, report, prim, xbrl, ixbrl in zip(*cols, strict=False):
            if form not in FORMS_OF_INTEREST:
                continue
            rows.append(
                (
                    cik,
                    accession,
                    form,
                    filed or None,
                    report or None,
                    prim or None,
                    _doc_url(cik, accession, prim),
                    bool(xbrl),
                    bool(ixbrl),
                )
            )
        return rows

    def run(self) -> dict[str, int]:
        ciks = self.pg.fetchall(_LIST_CIKS)
        self.log.info("edgar_filings_universe", count=len(ciks))
        if not ciks:
            self.log.warning("edgar_filings_no_ciks", hint="run `ingest tickers` first")
            return {"companies": 0, "filings": 0}

        total = 0
        for row in ciks:
            ticker, cik = row["ticker"], row["cik"]
            try:
                payload = self._fetch_submissions(cik)
            except Exception as e:
                self.log.warning("edgar_filing_fetch_failed", ticker=ticker, cik=cik, error=str(e))
                continue
            parsed = self._parse_recent(cik, payload)
            if parsed:
                self.pg.executemany(_UPSERT_FILING, parsed)
                total += len(parsed)
            self.log.info("edgar_filings_ingested", ticker=ticker, count=len(parsed))

        self.log.info("edgar_filings_done", companies=len(ciks), filings=total)
        return {"companies": len(ciks), "filings": total}
