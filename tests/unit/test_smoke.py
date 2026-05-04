"""Phase-0 smoke tests. Verify the package wires up without touching external services."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from common.config import AppSettings, get_settings
from kg.bootstrap import _split_statements


def test_settings_load_with_defaults() -> None:
    s = get_settings()
    assert isinstance(s, AppSettings)
    assert s.neo4j.uri.startswith(("bolt://", "neo4j+s://", "neo4j://"))
    assert s.postgres.dsn.startswith("postgresql://")


def test_constraints_file_parses() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    constraints = repo_root / "schema" / "constraints.cypher"
    assert constraints.exists()
    statements = _split_statements(constraints.read_text())
    # Source doc §18 lists ~20 baseline constraints + indexes.
    assert len(statements) >= 15
    assert all(s.upper().startswith(("CREATE CONSTRAINT", "CREATE INDEX")) for s in statements), (
        "every statement should be a CREATE CONSTRAINT or CREATE INDEX"
    )


def test_api_app_importable() -> None:
    from api.main import app

    # Basic sanity: app exposes /health.
    routes = {r.path for r in app.routes}  # type: ignore[attr-defined]
    assert "/health" in routes


def test_health_endpoint_responds_without_neo4j(monkeypatch: pytest.MonkeyPatch) -> None:
    """Health should respond 200 (degraded) even when Neo4j is unreachable."""
    from api.main import app

    # Force unreachable URI to simulate "no Neo4j running".
    monkeypatch.setenv("NEO4J_URI", "bolt://127.0.0.1:1")  # closed port
    get_settings.cache_clear()  # reset memoised settings

    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["version"] == "0.0.1"
