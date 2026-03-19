"""Tests for the PyTrends collector."""
import math
from datetime import timezone
from unittest.mock import MagicMock, patch

import pytest

from parallax.collectors.pytrends import PyTrendsCollector

RAW_ENTRY = {
    "topic_slug": "llm-agents",
    "values": [10.0, 20.0, 35.0, 50.0, 72.0],
    "dates": [
        "2024-10-01",
        "2024-10-08",
        "2024-10-15",
        "2024-10-22",
        "2024-10-29",
    ],
}


# ── normalize() contract ──────────────────────────────────────────────────────

def test_normalize_empty():
    assert PyTrendsCollector().normalize([]) == []


def test_normalize_skips_empty_values():
    entry = {**RAW_ENTRY, "values": [], "dates": []}
    assert PyTrendsCollector().normalize([entry]) == []


def test_normalize_uses_latest_value():
    signals = PyTrendsCollector().normalize([RAW_ENTRY])
    assert len(signals) == 1
    assert signals[0].value == 72.0


def test_normalize_signal_type():
    signals = PyTrendsCollector().normalize([RAW_ENTRY])
    assert signals[0].signal_type == "search_volume_index"


def test_normalize_source_name():
    signals = PyTrendsCollector().normalize([RAW_ENTRY])
    assert signals[0].source == "google_trends"


def test_normalize_value_is_finite():
    for s in PyTrendsCollector().normalize([RAW_ENTRY]):
        assert math.isfinite(s.value)


def test_normalize_nan_value_becomes_zero():
    entry = {**RAW_ENTRY, "values": [10.0, float("nan")]}
    signals = PyTrendsCollector().normalize([entry])
    assert signals[0].value == 0.0


def test_normalize_timestamp_is_tz_aware():
    for s in PyTrendsCollector().normalize([RAW_ENTRY]):
        assert s.timestamp.tzinfo is not None


def test_normalize_timestamp_from_date_string():
    signals = PyTrendsCollector().normalize([RAW_ENTRY])
    assert signals[0].timestamp.year == 2024


def test_normalize_bad_date_falls_back_to_now():
    entry = {**RAW_ENTRY, "dates": ["not-a-date"]}
    signals = PyTrendsCollector().normalize([entry])
    assert signals[0].timestamp.tzinfo is not None


# ── fetch() via mocked _fetch_sync ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_results():
    with patch.object(PyTrendsCollector, "_fetch_sync", return_value=[RAW_ENTRY]):
        results = await PyTrendsCollector().fetch(["llm-agents"])
    assert results == [RAW_ENTRY]


@pytest.mark.asyncio
async def test_fetch_empty_topics_returns_empty():
    with patch.object(PyTrendsCollector, "_fetch_sync", return_value=[]):
        results = await PyTrendsCollector().fetch([])
    assert results == []
