"""Tests for CollectorGuard (rate limiter + circuit breaker)."""
import pytest

import pybreaker

from parallax.collectors.rate_limiter import CollectorGuard


def test_guard_instantiation():
    guard = CollectorGuard("test_source", rate_limit=2.0, fail_max=3, reset_timeout=30)
    assert guard.source_name == "test_source"


def test_guard_starts_closed():
    guard = CollectorGuard("test_source")
    assert guard.is_open is False


def test_record_success_keeps_breaker_closed():
    guard = CollectorGuard("test_source", fail_max=5)
    guard.record_success()
    guard.record_success()
    assert guard.is_open is False


def test_record_failure_increments_counter():
    guard = CollectorGuard("test_source", fail_max=5)
    guard.record_failure()
    assert guard.breaker.fail_counter == 1


def test_breaker_opens_after_fail_max():
    guard = CollectorGuard("test_source", fail_max=3)
    for _ in range(3):
        guard.record_failure()
    assert guard.is_open is True


@pytest.mark.asyncio
async def test_acquire_raises_when_open():
    guard = CollectorGuard("test_source", fail_max=3)
    for _ in range(3):
        guard.record_failure()
    assert guard.is_open is True
    with pytest.raises(pybreaker.CircuitBreakerError):
        await guard.acquire()


@pytest.mark.asyncio
async def test_acquire_succeeds_when_closed():
    guard = CollectorGuard("test_source", rate_limit=1000.0)  # high limit for test
    # Should not raise
    await guard.acquire()
