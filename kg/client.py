from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from neo4j import Driver, GraphDatabase, Session

from common.config import Neo4jSettings, get_settings


class Neo4jClient:
    """Thin wrapper around the official Neo4j driver.

    Works against both local Docker Neo4j (bolt://) and Neo4j AuraDB Free (neo4j+s://).
    """

    def __init__(self, settings: Neo4jSettings | None = None) -> None:
        self._settings = settings or get_settings().neo4j
        self._driver: Driver | None = None

    @property
    def driver(self) -> Driver:
        if self._driver is None:
            self._driver = GraphDatabase.driver(
                self._settings.uri,
                auth=(self._settings.user, self._settings.password),
            )
        return self._driver

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self.driver.session(database=self._settings.database) as session:
            yield session

    def execute_write(self, cypher: str, **params: Any) -> list[dict[str, Any]]:
        with self.session() as s:
            result = s.run(cypher, **params)
            return [dict(r) for r in result]

    def execute_read(self, cypher: str, **params: Any) -> list[dict[str, Any]]:
        with self.session() as s:
            result = s.run(cypher, **params)
            return [dict(r) for r in result]

    def verify_connectivity(self) -> None:
        self.driver.verify_connectivity()

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None
