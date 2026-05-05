"""Tests for ingestion.base — RateLimiter timing and the http_retry decorator."""

from __future__ import annotations

import time

import httpx
import pytest

from ingestion.base import RateLimiter, http_retry


def test_rate_limiter_spaces_requests() -> None:
    rl = RateLimiter(requests_per_second=20.0)  # 50ms between calls
    rl.wait()  # first call: no delay
    t0 = time.monotonic()
    rl.wait()
    elapsed = time.monotonic() - t0
    # Allow generous tolerance for CI variability.
    assert elapsed >= 0.04, f"expected ≥40ms gap, got {elapsed * 1000:.1f}ms"


def test_rate_limiter_zero_disables() -> None:
    rl = RateLimiter(requests_per_second=0)
    rl.wait()
    rl.wait()  # no exception, no sleep


def test_http_retry_eventually_raises() -> None:
    """A persistent transport error should be raised after the retry budget."""
    attempts = {"n": 0}

    @http_retry()
    def _failing() -> None:
        attempts["n"] += 1
        raise httpx.ConnectError("simulated")

    with pytest.raises(httpx.ConnectError):
        _failing()
    assert attempts["n"] == 5, f"expected 5 attempts, saw {attempts['n']}"


def test_http_retry_does_not_retry_on_value_error() -> None:
    """Non-transport errors short-circuit immediately."""
    attempts = {"n": 0}

    @http_retry()
    def _bug() -> None:
        attempts["n"] += 1
        raise ValueError("not a transport error")

    with pytest.raises(ValueError):
        _bug()
    assert attempts["n"] == 1
