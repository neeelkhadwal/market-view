"""Apply Postgres migrations.

Idempotent. Reads every `*.sql` file in `schema/postgres/migrations/` in
filename order and runs each as a single multi-statement script. Every
migration must be hand-written to be safe under repeated execution
(use `IF NOT EXISTS`, `ON CONFLICT`, etc.); we do not maintain a per-statement
applied/skipped tracker beyond the `_schema_version` row each migration writes.

Usage:
    python -m ingestion.store.bootstrap
"""

from __future__ import annotations

from pathlib import Path

from common.logging import configure_logging, get_logger
from ingestion.store.pg import PgClient

MIGRATIONS_DIR = (
    Path(__file__).resolve().parent.parent.parent / "schema" / "postgres" / "migrations"
)

log = get_logger(__name__)


def discover_migrations(path: Path = MIGRATIONS_DIR) -> list[Path]:
    if not path.exists():
        raise FileNotFoundError(f"migrations dir not found: {path}")
    return sorted(p for p in path.glob("*.sql") if p.is_file())


def apply_migrations(path: Path = MIGRATIONS_DIR) -> int:
    files = discover_migrations(path)
    log.info("applying_pg_migrations", path=str(path), count=len(files))

    client = PgClient()
    client.verify_connectivity()
    with client.connection() as conn:
        with conn.cursor() as cur:
            for f in files:
                log.info("applying_pg_migration", file=f.name)
                cur.execute(f.read_text())
        conn.commit()

    log.info("pg_migrations_applied", count=len(files))
    return len(files)


if __name__ == "__main__":
    configure_logging()
    apply_migrations()
