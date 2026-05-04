"""Apply schema constraints + indexes to a Neo4j instance.

Idempotent: safe to run repeatedly. Reads `schema/constraints.cypher`, splits
on semicolons, and runs each statement individually because the Neo4j driver
does not accept multi-statement scripts.

Usage:
    python -m kg.bootstrap
"""

from __future__ import annotations

import re
from pathlib import Path

from common.logging import configure_logging, get_logger
from kg.client import Neo4jClient

CONSTRAINTS_FILE = Path(__file__).resolve().parent.parent / "schema" / "constraints.cypher"

log = get_logger(__name__)


def _split_statements(script: str) -> list[str]:
    """Split a Cypher script into individual statements.

    Strips // comments, splits on ';', drops empties.
    """
    no_comments = re.sub(r"//[^\n]*", "", script)
    return [s.strip() for s in no_comments.split(";") if s.strip()]


def apply_constraints(path: Path = CONSTRAINTS_FILE) -> int:
    """Apply every CREATE CONSTRAINT / CREATE INDEX statement in `path`.

    Returns the number of statements executed.
    """
    if not path.exists():
        raise FileNotFoundError(f"constraints file not found: {path}")

    statements = _split_statements(path.read_text())
    log.info("applying_constraints", path=str(path), count=len(statements))

    client = Neo4jClient()
    try:
        client.verify_connectivity()
        for stmt in statements:
            log.info("applying", cypher=stmt.splitlines()[0][:80])
            client.execute_write(stmt)
    finally:
        client.close()

    log.info("constraints_applied", count=len(statements))
    return len(statements)


if __name__ == "__main__":
    configure_logging()
    apply_constraints()
