"""Shared infrastructure for the ingestion adapters.

Each adapter is a class with a single `run()` entry point. The base class
provides the dependencies they all need — HTTP client, Postgres client, Neo4j
client, structured logger — plus a tiny rate-limiter and retry decorator so
the same patterns don't get re-invented per adapter.

Design rules every adapter follows:

  - **Idempotent.** Re-running an adapter never duplicates rows.
    Postgres writes use ON CONFLICT DO NOTHING (or DO UPDATE for mutable cols).
    Neo4j writes use MERGE.
  - **Incremental by default.** Each adapter consults the last-seen timestamp
    in Postgres and resumes from there; the IngestionSettings backfill window
    is only used when the table is empty.
  - **Bounded.** Adapters operate on the seed universe (S&P 100 tickers, the
    declared indicator catalogue) — they never auto-discover and balloon.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from common.config import IngestionSettings, get_settings
from common.logging import get_logger
from ingestion.store.pg import PgClient
from kg.client import Neo4jClient


def http_retry() -> Any:
    """Standard retry policy for adapters: 5 attempts, exponential backoff,
    only on transport errors and 5xx — never on 4xx (those are bugs)."""
    return retry(
        retry=retry_if_exception_type(
            (httpx.TransportError, httpx.HTTPStatusError, httpx.TimeoutException)
        ),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        reraise=True,
    )


class RateLimiter:
    """Simple deterministic rate limiter — sleeps to keep req-rate below cap.

    Not thread-safe. Adapters are single-threaded by design (we'd rather take
    longer than risk getting rate-limited or banned by SEC/FRED)."""

    def __init__(self, requests_per_second: float) -> None:
        self._min_interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._last_call: float = 0.0

    def wait(self) -> None:
        if self._min_interval == 0:
            return
        elapsed = time.monotonic() - self._last_call
        sleep_for = self._min_interval - elapsed
        if sleep_for > 0:
            time.sleep(sleep_for)
        self._last_call = time.monotonic()


class BaseAdapter(ABC):
    """Subclass must set `name` and implement `run()`. Override `_default_headers`
    to add per-source headers (e.g. EDGAR's required User-Agent)."""

    name: str = "adapter"

    def __init__(
        self,
        *,
        http: httpx.Client | None = None,
        pg: PgClient | None = None,
        kg: Neo4jClient | None = None,
        settings: IngestionSettings | None = None,
    ) -> None:
        self.settings = settings or get_settings().ingestion
        self.log = get_logger(f"ingestion.{self.name}")
        self._owns_http = http is None
        self._owns_pg = pg is None
        self._owns_kg = kg is None
        self.http = http or httpx.Client(
            headers=self._default_headers(),
            timeout=httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=5.0),
        )
        self.pg = pg or PgClient()
        self.kg = kg or Neo4jClient()

    def _default_headers(self) -> dict[str, str]:
        return {"User-Agent": self.settings.sec_user_agent}

    def close(self) -> None:
        if self._owns_http:
            self.http.close()
        if self._owns_kg:
            self.kg.close()

    @abstractmethod
    def run(self) -> dict[str, int]:
        """Execute the adapter. Return a {category: count} dict for telemetry."""
        ...
