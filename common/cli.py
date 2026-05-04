from __future__ import annotations

import typer

from common.config import get_settings
from common.logging import configure_logging, get_logger
from kg.bootstrap import apply_constraints

app = typer.Typer(help="market-view command-line interface", no_args_is_help=True)
log = get_logger(__name__)


@app.callback()
def _root() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)


@app.command("bootstrap")
def bootstrap_cmd() -> None:
    """Apply schema constraints + indexes to the configured Neo4j."""
    apply_constraints()


@app.command("env")
def env_cmd() -> None:
    """Print the resolved settings (with secrets redacted)."""
    settings = get_settings()
    safe = settings.model_dump()
    for section in ("neo4j", "postgres", "s3", "llm"):
        if "password" in safe[section]:
            safe[section]["password"] = "***"
        for k in ("anthropic_api_key", "openai_api_key", "openrouter_api_key", "secret_key"):
            if k in safe[section] and safe[section][k]:
                safe[section][k] = "***"
    typer.echo(safe)


if __name__ == "__main__":
    app()
