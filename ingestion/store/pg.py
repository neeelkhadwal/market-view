"""Thin Postgres + TimescaleDB client.

Wraps psycopg3 with a context-managed connection and the small handful of
operations the adapters actually need: parameterised execute, executemany,
and a fetchall that returns dicts. All adapters route through this so we
have one place to add tracing, connection pooling, or read-replica routing.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row

from common.config import PostgresSettings, get_settings


class PgClient:
    def __init__(self, settings: PostgresSettings | None = None) -> None:
        self._settings = settings or get_settings().postgres

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[Any]]:
        with psycopg.connect(self._settings.dsn) as conn:
            yield conn

    def verify_connectivity(self) -> None:
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> int:
        """Run a single DML statement; return affected row count."""
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.rowcount

    def executemany(self, sql: str, params_seq: Iterable[tuple[Any, ...]]) -> int:
        """Run a single statement against many parameter tuples in one round-trip."""
        with self.connection() as conn, conn.cursor() as cur:
            cur.executemany(sql, list(params_seq))
            return cur.rowcount

    def fetchall(self, sql: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        with self.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def fetchone(self, sql: str, params: tuple[Any, ...] | None = None) -> dict[str, Any] | None:
        with self.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            return dict(row) if row else None
