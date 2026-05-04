"""pytest fixtures shared across the suite."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent tests from accidentally hitting a real Neo4j / Postgres / S3.

    Tests that *do* want a live container should use the integration-test
    fixtures in tests/integration/conftest.py and the `integration` marker.
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    # Force defaults that are guaranteed not to reach real infra.
    os.environ.setdefault("APP_ENV", "ci")
