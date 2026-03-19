"""Tests for the BaseCollector ABC and CollectedSignal contract."""
import math
from datetime import datetime, timezone

import pytest

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError


# ── Minimal concrete subclass used throughout these tests ──────────────────────

class _EchoCollector(BaseCollector):
    SOURCE_NAME = "echo"
    RATE_LIMIT = 1.0

    async def fetch(self, topics: list[str]) -> list[dict]:
        return [{"topic": t} for t in topics]

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        now = datetime.now(timezone.utc)
        return [
            CollectedSignal(
                topic_slug=d["topic"],
                topic_name=d["topic"].title(),
                source=self.SOURCE_NAME,
                signal_type="test_signal",
                value=1.0,
                timestamp=now,
            )
            for d in raw_data
        ]


# ── Abstract enforcement ───────────────────────────────────────────────────────

def test_cannot_instantiate_base_directly():
    with pytest.raises(TypeError):
        BaseCollector()  # type: ignore[abstract]


def test_concrete_subclass_instantiates():
    c = _EchoCollector()
    assert c.SOURCE_NAME == "echo"


# ── collect() pipeline ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_collect_empty_topics():
    c = _EchoCollector()
    signals = await c.collect([])
    assert signals == []


@pytest.mark.asyncio
async def test_collect_returns_signals():
    c = _EchoCollector()
    signals = await c.collect(["llm-agents", "mlops"])
    assert len(signals) == 2
    assert all(isinstance(s, CollectedSignal) for s in signals)


# ── Collector contract ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_signals_have_non_empty_source():
    c = _EchoCollector()
    for s in await c.collect(["topic-a"]):
        assert s.source, "source must be non-empty"


@pytest.mark.asyncio
async def test_signals_have_non_empty_signal_type():
    c = _EchoCollector()
    for s in await c.collect(["topic-a"]):
        assert s.signal_type, "signal_type must be non-empty"


@pytest.mark.asyncio
async def test_signals_have_non_empty_topic_slug():
    c = _EchoCollector()
    for s in await c.collect(["topic-a"]):
        assert s.topic_slug, "topic_slug must be non-empty"


@pytest.mark.asyncio
async def test_signal_values_are_finite():
    c = _EchoCollector()
    for s in await c.collect(["topic-a"]):
        assert math.isfinite(s.value), f"value {s.value!r} is not finite"


@pytest.mark.asyncio
async def test_signal_timestamps_are_timezone_aware():
    c = _EchoCollector()
    for s in await c.collect(["topic-a"]):
        assert s.timestamp.tzinfo is not None, "timestamp must be timezone-aware"


def test_normalize_empty_input_does_not_crash():
    c = _EchoCollector()
    assert c.normalize([]) == []


def test_health_check_default_true():
    assert _EchoCollector().health_check() is True


def test_collector_error_is_exception():
    with pytest.raises(CollectorError):
        raise CollectorError("boom")
