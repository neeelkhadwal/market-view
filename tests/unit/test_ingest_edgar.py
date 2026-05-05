"""EDGAR adapter tests with respx-mocked HTTP."""

from __future__ import annotations

import httpx
import pytest
import respx

from ingestion.edgar.filings import FORMS_OF_INTEREST, EdgarFilingAdapter, _doc_url
from ingestion.edgar.tickers import TICKERS_URL, EdgarTickerAdapter
from tests.unit._mocks import FakeNeo4j, FakePg

# Minimal SEC company_tickers.json shape (keyed by string indices).
TICKERS_FIXTURE = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corp."},
    "2": {"cik_str": 1018724, "ticker": "AMZN", "title": "Amazon.com Inc."},
}


def _make_ticker_adapter() -> EdgarTickerAdapter:
    pg = FakePg()
    kg = FakeNeo4j()
    http = httpx.Client()
    a = EdgarTickerAdapter(http=http, pg=pg, kg=kg)  # type: ignore[arg-type]
    return a


@respx.mock
def test_ticker_adapter_resolves_seed_universe() -> None:
    respx.get(TICKERS_URL).mock(return_value=httpx.Response(200, json=TICKERS_FIXTURE))
    a = _make_ticker_adapter()
    pg, kg = a.pg, a.kg
    try:
        # Subset to two known tickers so we don't fight the real seed file.
        a._seed_tickers = lambda: ["AAPL", "MSFT", "FAKETICKER"]  # type: ignore[method-assign]
        result = a.run()
    finally:
        a.close()

    assert result == {"resolved": 2, "missing": 1}
    # Two upserts batched into a single executemany call.
    assert len(pg.executemany_calls) == 1  # type: ignore[attr-defined]
    sql, rows = pg.executemany_calls[0]  # type: ignore[attr-defined]
    assert "INSERT INTO companies_meta" in sql
    assert ("AAPL", "0000320193", "Apple Inc.") in rows
    assert ("MSFT", "0000789019", "Microsoft Corp.") in rows
    # Two Neo4j updates (one per resolved ticker).
    assert len(kg.runs) == 2  # type: ignore[attr-defined]
    cyphers = {c for c, _ in kg.runs}  # type: ignore[attr-defined]
    assert any("MATCH (c:Company {ticker: $ticker})" in c for c in cyphers)


@respx.mock
def test_ticker_adapter_pads_cik_to_ten_digits() -> None:
    respx.get(TICKERS_URL).mock(return_value=httpx.Response(200, json=TICKERS_FIXTURE))
    a = _make_ticker_adapter()
    try:
        a._seed_tickers = lambda: ["AAPL"]  # type: ignore[method-assign]
        a.run()
    finally:
        a.close()

    _, rows = a.pg.executemany_calls[0]  # type: ignore[attr-defined]
    assert rows[0][1] == "0000320193", "CIK must be zero-padded to 10 digits"


def test_doc_url_strips_dashes_from_accession() -> None:
    url = _doc_url("0000320193", "0000320193-25-000001", "aapl-10k.htm")
    assert url == "https://www.sec.gov/Archives/edgar/data/320193/000032019325000001/aapl-10k.htm"


def test_doc_url_returns_none_when_primary_doc_missing() -> None:
    assert _doc_url("0000320193", "0000320193-25-000001", None) is None


def test_filings_adapter_filters_to_forms_of_interest() -> None:
    pg = FakePg()
    kg = FakeNeo4j()
    pg.fetchall_returns["SELECT ticker, cik FROM companies_meta WHERE cik IS NOT NULL"] = [
        {"ticker": "AAPL", "cik": "0000320193"},
    ]
    a = EdgarFilingAdapter(http=httpx.Client(), pg=pg, kg=kg)  # type: ignore[arg-type]

    fixture = {
        "filings": {
            "recent": {
                "accessionNumber": ["a-1", "a-2", "a-3", "a-4"],
                "form": ["10-K", "8-K", "4", "RW"],  # 4 and RW are noise
                "filingDate": ["2026-01-15", "2026-02-01", "2026-02-02", "2026-02-03"],
                "reportDate": ["2025-12-31", "2026-02-01", None, None],
                "primaryDocument": ["aapl-10k.htm", "aapl-8k.htm", "form4.xml", "rw.htm"],
                "isXBRL": [1, 0, 0, 0],
                "isInlineXBRL": [1, 0, 0, 0],
            }
        }
    }
    a._fetch_submissions = lambda cik: fixture  # type: ignore[method-assign]

    try:
        result = a.run()
    finally:
        a.close()

    assert result["filings"] == 2, "only 10-K and 8-K should be ingested"
    _sql, rows = pg.executemany_calls[0]
    forms = {r[2] for r in rows}
    assert forms == {"10-K", "8-K"}
    for r in rows:
        assert r[2] in FORMS_OF_INTEREST


def test_filings_adapter_no_op_when_universe_empty() -> None:
    pg = FakePg()
    pg.fetchall_returns["SELECT ticker, cik FROM companies_meta WHERE cik IS NOT NULL"] = []
    a = EdgarFilingAdapter(http=httpx.Client(), pg=pg, kg=FakeNeo4j())  # type: ignore[arg-type]
    try:
        result = a.run()
    finally:
        a.close()
    assert result == {"companies": 0, "filings": 0}


@pytest.mark.parametrize(
    "form,kept",
    [
        ("10-K", True),
        ("10-K/A", True),
        ("10-Q", True),
        ("8-K", True),
        ("DEF 14A", True),
        ("4", False),
        ("3", False),
        ("RW", False),
        ("UPLOAD", False),
    ],
)
def test_form_allowlist_membership(form: str, kept: bool) -> None:
    assert (form in FORMS_OF_INTEREST) is kept
