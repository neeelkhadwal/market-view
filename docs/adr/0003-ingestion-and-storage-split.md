# ADR 0003 — Ingestion adapters and the time-series / graph storage split

- **Status:** Accepted
- **Date:** 2026-05-04
- **Decision drivers:** FR-7 to FR-10 (EDGAR / FRED / prices ingestion), the AuraDB Free 200 k node ceiling, and the goal that a daily cron should run on free-tier infrastructure without operator intervention.

## Context

Phase 0 produced an empty schema; Phase 1 loaded the static spine. Phase 2 brings the graph to life — but most of what we ingest is *time series*, not *relationships*. Storing daily indicator values and price candles in Neo4j as nodes would burn through the AuraDB Free node budget in weeks; storing them as properties on existing nodes destroys queryability. We need a clean split.

A second concern: every external feed has its own quirks (SEC fair-use rate limits, FRED API keys, yfinance scraping fragility). They must not infect each other or the rest of the codebase.

## Decisions

### 1. Time-series live in Postgres + TimescaleDB; the graph keeps only the latest cached value

| Data shape | Lives in |
|---|---|
| Daily indicator observations (full history) | `indicator_observations` Timescale hypertable |
| Daily security OHLCV (full history) | `security_prices` Timescale hypertable |
| EDGAR filings index | `filings` table |
| Per-company SEC metadata (CIK, SIC, etc.) | `companies_meta` table |
| `Indicator.latest_value` / `latest_value_asof` | Neo4j (refreshed each adapter run) |
| `Company.last_close` / `last_close_asof` | Neo4j (refreshed each adapter run) |
| `Company.cik` | Neo4j (set once after EDGAR resolution) |
| Indicator → Sector edges, Company → Sector edges, regimes, etc. | Neo4j |

The KG holds **structure plus the most recent state**; Postgres holds the historical record the LLM reasons over. This is a hard rule, not an optimisation: if a question requires a time-series scan, the orchestrator queries Postgres. If it requires a graph traversal, it queries Neo4j. Most reasoning patterns will hit both — the orchestrator (Phase 3) will compose them.

### 2. Each adapter is a single `BaseAdapter.run()` call; no orchestration in the adapter layer

Adapters know how to talk to one source and write to two stores. They do *not* know about each other and they do *not* implement scheduling. The CLI runs them in dependency order (`tickers → filings → fred → prices`); the GitHub Actions workflow runs the CLI. This keeps the adapter layer trivially testable and the orchestration layer cron-shaped (next phase).

Idempotency is non-negotiable. Every Postgres write uses `ON CONFLICT DO NOTHING` (or DO UPDATE for mutable columns); every Neo4j write uses `MERGE`. A daily cron that misses a day costs nothing the next day.

### 3. Incremental by default; backfill only on cold-start

Each adapter consults `MAX(ts)` for its target table and resumes from `latest + 1`. The configured backfill window (`backfill_start_indicators` / `backfill_start_prices`, default `2000-01-01`) is only consulted when the table is empty. This means:

- The first run of `ingest fred` pulls ~25 years × ~30 series ≈ ~200 k observations.
- Every subsequent run pulls ~30 series × 1-3 new observations per series.
- The same logic holds for prices: ~25 years × 100 tickers ≈ ~600 k rows on cold start; ~100 rows/day after.

Total Postgres footprint after cold-start backfill is roughly 800 k rows + ~30 k filings ≈ <300 MB compressed via Timescale. Comfortably inside Supabase Free's 500 MB.

### 4. yfinance is acknowledged as fragile; prices are best-effort

yfinance is unofficial Yahoo scraping. Yahoo has periodically tightened access and the library has a history of breakage. We accept this for the demo because:

- the alternative free options (Alpha Vantage, Stooq, Tiingo Free) all have meaningful tradeoffs (Alpha Vantage is rate-limited to 25 req/day, Stooq is sparse, Tiingo requires registration);
- the prices adapter catches per-ticker failures and continues the run;
- if yfinance breaks entirely, the rest of the system (graph, FRED, EDGAR) keeps working — we lose recency on prices but not the analytical capability.

Migration paths if/when yfinance becomes untenable: (a) Tiingo Free with a 500 req/h cap on a longer-than-daily cron; (b) Stooq end-of-day CSVs as a fallback; (c) accept paid (Polygon Stock Starter $30/mo) if the project ever needs intraday.

### 5. Cron scheduling shipped as a stub

`.github/workflows/ingest-daily.yml` ships with `workflow_dispatch:` enabled but the `schedule:` block commented out. Reasons:

- the workflow needs five repository secrets to function (NEO4J_*, POSTGRES_URL, FRED_API_KEY, SEC_USER_AGENT). A scheduled run would fail every weekday until those are in place — noisy and wasteful.
- a clone of the repo would otherwise immediately schedule background work without the cloner's consent.

The workflow file documents exactly which secrets are needed and how to enable the schedule. One uncomment + a commit flips it on.

### 6. EDGAR User-Agent is mandatory; FRED API key is optional

EDGAR enforces a User-Agent header naming a contact email under its fair-use policy. We default to a placeholder string that flags itself as needing replacement, and the EDGAR adapter sends it on every request. FRED is access-controlled by API key; the adapter detects a missing key and exits cleanly with a warning rather than failing the run.

## Consequences

- **Two storage systems for ingestion to keep healthy.** Postgres ops + Neo4j ops. The base adapter encapsulates both; CLI flags would let us run "Postgres only" for environments where Neo4j is unavailable, but that's a YAGNI for now.
- **Cold-start time is non-trivial.** The first `ingest all` will run for 5-15 minutes (mostly yfinance throughput) and produce ~800 k Postgres rows. Documented in quickstart.
- **No event-driven ingestion yet.** A new EDGAR 8-K won't reach the graph until the next cron tick (worst case ~24 h). Real-time webhook ingestion is out of scope until Phase 4.
- **No data quality framework.** We accept whatever the source returns. Missing values are dropped (`"."` in FRED, NaN in yfinance); duplicate dates are absorbed by `ON CONFLICT DO NOTHING`. A separate `eval/` package will add great-expectations-style checks in Phase 5.

## Open questions deferred

- Indicators with no automated source (NARRATIVE composites like `IND_AI_CAPEX_NARRATIVE`, manual scoring like `IND_TAIWAN_STRAIT_TENSION`). These are intentionally inert in Phase 2; populating them needs either a scoring loop (LLM-driven) or manual curation, both Phase 5+.
- BLS, BEA, Treasury TIC. Adding more `*Adapter` classes is mechanical once the FRED adapter pattern is established.
- Backpressure if Supabase Free quota is hit. Today the adapters will simply error; a smarter version would compress old observations into Timescale continuous aggregates.
