from __future__ import annotations

import typer

from common.config import get_settings
from common.logging import configure_logging, get_logger
from kg.bootstrap import apply_constraints
from kg.seed import run_apply as seed_apply
from kg.seed import run_validate as seed_validate

app = typer.Typer(help="market-view command-line interface", no_args_is_help=True)
seed_app = typer.Typer(help="Static seed loader (sectors, regimes, indicators, companies, maps)")
app.add_typer(seed_app, name="seed")
ingest_app = typer.Typer(help="Data-source adapters (EDGAR, FRED, prices)")
app.add_typer(ingest_app, name="ingest")
log = get_logger(__name__)


@app.callback()
def _root() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)


@app.command("bootstrap")
def bootstrap_cmd() -> None:
    """Apply schema constraints + indexes to the configured Neo4j."""
    apply_constraints()


@app.command("pg-bootstrap")
def pg_bootstrap_cmd() -> None:
    """Apply Postgres baseline migrations (timescale hypertables, EDGAR archives)."""
    from ingestion.store.bootstrap import apply_migrations

    apply_migrations()


@seed_app.command("validate")
def seed_validate_cmd() -> None:
    """Parse + cross-reference all seed files. No DB required. Exits non-zero on error."""
    raise typer.Exit(code=seed_validate())


@seed_app.command("apply")
def seed_apply_cmd() -> None:
    """Validate then idempotently MERGE every seed entity into Neo4j."""
    seed_apply()


def _run_adapter(adapter_cls: type) -> None:
    """Instantiate, run, close. Shared by every `ingest *` subcommand."""
    a = adapter_cls()
    try:
        result = a.run()
        log.info("ingest_done", adapter=getattr(a, "name", adapter_cls.__name__), **result)
    finally:
        a.close()


@ingest_app.command("tickers")
def ingest_tickers_cmd() -> None:
    """Resolve EDGAR CIKs for the seed universe + write companies_meta + Company.cik."""
    from ingestion.edgar.tickers import EdgarTickerAdapter

    _run_adapter(EdgarTickerAdapter)


@ingest_app.command("filings")
def ingest_filings_cmd() -> None:
    """Pull recent EDGAR filings (10-K/Q/8-K/etc) for every company with a CIK."""
    from ingestion.edgar.filings import EdgarFilingAdapter

    _run_adapter(EdgarFilingAdapter)


@ingest_app.command("fred")
def ingest_fred_cmd() -> None:
    """Pull FRED observations for every indicator with a FRED:* source."""
    from ingestion.fred.series import FredAdapter

    _run_adapter(FredAdapter)


@ingest_app.command("prices")
def ingest_prices_cmd() -> None:
    """Pull daily OHLCV from yfinance for every ticker in companies_meta."""
    from ingestion.prices.yfinance_adapter import PricesAdapter

    _run_adapter(PricesAdapter)


@ingest_app.command("all")
def ingest_all_cmd() -> None:
    """Run every adapter in dependency order: tickers → filings → fred → prices."""
    ingest_tickers_cmd()
    ingest_filings_cmd()
    ingest_fred_cmd()
    ingest_prices_cmd()


@app.command("env")
def env_cmd() -> None:
    """Print the resolved settings (with secrets redacted)."""
    settings = get_settings()
    safe = settings.model_dump()
    for section in ("neo4j", "postgres", "s3", "llm", "ingestion"):
        if "password" in safe[section]:
            safe[section]["password"] = "***"
        for k in (
            "anthropic_api_key",
            "openai_api_key",
            "openrouter_api_key",
            "secret_key",
            "fred_api_key",
        ):
            if k in safe[section] and safe[section][k]:
                safe[section][k] = "***"
    typer.echo(safe)


if __name__ == "__main__":
    app()
