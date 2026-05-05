"""In-memory test doubles for PgClient and Neo4jClient.

Adapters use these via dependency injection in tests so we can assert on
SQL/Cypher and parameter shape without a real database. They are NOT
production-grade — they don't simulate transactions, types, or constraints —
they just record what was asked.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any


class FakePg:
    def __init__(self) -> None:
        self.execute_calls: list[tuple[str, tuple[Any, ...] | None]] = []
        self.executemany_calls: list[tuple[str, list[tuple[Any, ...]]]] = []
        self.fetchone_returns: dict[str, dict[str, Any] | None] = {}
        self.fetchall_returns: dict[str, list[dict[str, Any]]] = {}

    def verify_connectivity(self) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> int:
        self.execute_calls.append((sql, params))
        return 1

    def executemany(self, sql: str, params_seq: Iterable[tuple[Any, ...]]) -> int:
        params = list(params_seq)
        self.executemany_calls.append((sql, params))
        return len(params)

    def fetchone(self, sql: str, params: tuple[Any, ...] | None = None) -> dict[str, Any] | None:
        return self.fetchone_returns.get(sql)

    def fetchall(self, sql: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        return self.fetchall_returns.get(sql, [])


class _FakeSession:
    def __init__(self, sink: list[tuple[str, dict[str, Any]]]) -> None:
        self._sink = sink

    def run(self, cypher: str, **params: Any) -> None:
        self._sink.append((cypher, params))


class FakeNeo4j:
    def __init__(self) -> None:
        self.runs: list[tuple[str, dict[str, Any]]] = []
        self.closed = False

    @contextmanager
    def session(self) -> Iterator[_FakeSession]:
        yield _FakeSession(self.runs)

    def verify_connectivity(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True
