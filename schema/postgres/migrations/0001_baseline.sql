-- Postgres baseline migration. Idempotent (every DDL is IF NOT EXISTS).
-- Apply via `python -m ingestion.store.bootstrap` or `market-view pg-bootstrap`.
--
-- Mirrors schema/migrations/0001_baseline.cypher for the Postgres side.
-- The split (per ADR-0001 and ADR-0003): time-series + EDGAR archives live
-- here; relationships + latest-cached values live in Neo4j.

-- ---- extensions (no-op if missing; docker-compose preinstalls timescale + vector) ----
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

-- ---- migrations bookkeeping ----
CREATE TABLE IF NOT EXISTS _schema_version (
    id          TEXT PRIMARY KEY,
    version     TEXT NOT NULL,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---- indicator observations (FRED + later: BLS, Treasury, vendor scores) ----
CREATE TABLE IF NOT EXISTS indicator_observations (
    indicator_id  TEXT        NOT NULL,
    ts            TIMESTAMPTZ NOT NULL,
    value         DOUBLE PRECISION NOT NULL,
    source        TEXT,
    ingested_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (indicator_id, ts)
);
SELECT create_hypertable('indicator_observations', 'ts', if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS indicator_observations_id_ts_desc_idx
    ON indicator_observations (indicator_id, ts DESC);

-- ---- security prices (yfinance daily OHLCV; later: vendor intraday) ----
CREATE TABLE IF NOT EXISTS security_prices (
    ticker        TEXT     NOT NULL,
    ts            DATE     NOT NULL,
    open          DOUBLE PRECISION,
    high          DOUBLE PRECISION,
    low           DOUBLE PRECISION,
    close         DOUBLE PRECISION,
    adj_close     DOUBLE PRECISION,
    volume        BIGINT,
    ingested_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (ticker, ts)
);
SELECT create_hypertable('security_prices', 'ts', if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS security_prices_ticker_ts_desc_idx
    ON security_prices (ticker, ts DESC);

-- ---- EDGAR company metadata (ticker → CIK + SIC + name) ----
CREATE TABLE IF NOT EXISTS companies_meta (
    ticker            TEXT PRIMARY KEY,
    cik               TEXT,
    sec_name          TEXT,
    sic               TEXT,
    sic_description   TEXT,
    state             TEXT,
    fiscal_year_end   TEXT,
    exchange          TEXT,
    ingested_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS companies_meta_cik_idx ON companies_meta (cik);

-- ---- EDGAR filings (10-K / 10-Q / 8-K / DEF 14A / S-1 / etc) ----
CREATE TABLE IF NOT EXISTS filings (
    cik              TEXT NOT NULL,
    accession        TEXT NOT NULL,
    form             TEXT NOT NULL,
    filed_date       DATE NOT NULL,
    report_date      DATE,
    primary_doc      TEXT,
    primary_doc_url  TEXT,
    is_xbrl          BOOLEAN,
    is_inline_xbrl   BOOLEAN,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (cik, accession)
);
CREATE INDEX IF NOT EXISTS filings_cik_filed_desc_idx
    ON filings (cik, filed_date DESC);
CREATE INDEX IF NOT EXISTS filings_form_filed_desc_idx
    ON filings (form, filed_date DESC);

-- ---- record version once everything above succeeded ----
INSERT INTO _schema_version (id, version)
    VALUES ('market-view', '0001_baseline')
    ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version,
                                   applied_at = NOW();
