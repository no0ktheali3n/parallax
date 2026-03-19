"""Tests for the NPM download statistics collector."""
import math
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.npm_stats import NpmStatsCollector, TOPIC_PACKAGES

_NPM_RESPONSE = {
    "start": "2024-01-01",
    "end": "2024-01-31",
    "package": "typescript",
    "downloads": [
        {"day": "2024-01-01", "downloads": 5_000_000},
        {"day": "2024-01-02", "downloads": 4_800_000},
        {"day": "2024-01-03", "downloads": 5_100_000},
    ],
}


def _mock_resp(json_data, status=200):
    m = MagicMock()
    m.json.return_value = json_data
    m.raise_for_status = MagicMock()
    m.status_code = status
    return m


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


# ── normalize() contract ──────────────────────────────────────────────────────

def test_normalize_empty():
    assert NpmStatsCollector().normalize([]) == []


def test_normalize_single_package():
    entry = {
        "topic_slug": "typescript",
        "package": "typescript",
        "data": _NPM_RESPONSE,
    }
    signals = NpmStatsCollector().normalize([entry])
    assert len(signals) == 1
    s = signals[0]
    assert s.source == "npm"
    assert s.signal_type == "npm_monthly_downloads"
    assert s.topic_slug == "typescript"
    assert s.value == 5_000_000 + 4_800_000 + 5_100_000


def test_normalize_aggregates_multiple_packages():
    entries = [
        {"topic_slug": "llm-agents", "package": "langchain", "data": {**_NPM_RESPONSE, "downloads": [{"day": "2024-01-01", "downloads": 100_000}]}},
        {"topic_slug": "llm-agents", "package": "@langchain/core", "data": {**_NPM_RESPONSE, "downloads": [{"day": "2024-01-01", "downloads": 200_000}]}},
    ]
    signals = NpmStatsCollector().normalize(entries)
    assert len(signals) == 1
    assert signals[0].value == 300_000.0


def test_normalize_skips_entry_without_slug():
    entry = {"topic_slug": "", "package": "foo", "data": _NPM_RESPONSE}
    assert NpmStatsCollector().normalize([entry]) == []


def test_normalize_value_is_finite():
    entry = {"topic_slug": "typescript", "package": "typescript", "data": _NPM_RESPONSE}
    for s in NpmStatsCollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_timestamp_from_end_date():
    entry = {"topic_slug": "typescript", "package": "typescript", "data": _NPM_RESPONSE}
    s = NpmStatsCollector().normalize([entry])[0]
    assert s.timestamp.year == 2024
    assert s.timestamp.month == 1
    assert s.timestamp.tzinfo is not None


def test_normalize_bad_date_falls_back():
    bad_data = {**_NPM_RESPONSE, "end": "not-a-date"}
    entry = {"topic_slug": "typescript", "package": "typescript", "data": bad_data}
    s = NpmStatsCollector().normalize([entry])[0]
    assert s.timestamp.tzinfo is not None


def test_normalize_raw_data_has_packages():
    entries = [
        {"topic_slug": "llm-agents", "package": "langchain", "data": {**_NPM_RESPONSE, "downloads": [{"day": "2024-01-01", "downloads": 50_000}]}},
    ]
    s = NpmStatsCollector().normalize(entries)[0]
    assert "langchain" in s.raw_data["packages"]


# ── _packages_for() ───────────────────────────────────────────────────────────

def test_packages_for_known_topic():
    c = NpmStatsCollector()
    assert c._packages_for("typescript") == ["typescript"]


def test_packages_for_unknown_topic_uses_slug():
    c = NpmStatsCollector()
    result = c._packages_for("some-new-topic")
    assert result == ["some-new-topic"]


def test_packages_for_rust_is_empty():
    c = NpmStatsCollector()
    # rust has no npm package
    assert c._packages_for("rust") == []


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_results(mock_client):
    mock_client.get = AsyncMock(return_value=_mock_resp(_NPM_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NpmStatsCollector().fetch(["typescript"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "typescript"
    assert results[0]["package"] == "typescript"


@pytest.mark.asyncio
async def test_fetch_skips_404(mock_client):
    not_found = _mock_resp({}, status=404)
    not_found.raise_for_status = MagicMock()  # 404 handled via status_code check
    mock_client.get = AsyncMock(return_value=not_found)
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NpmStatsCollector().fetch(["typescript"])
    assert results == []


@pytest.mark.asyncio
async def test_fetch_skips_topics_with_no_packages(mock_client):
    # "rust" maps to empty package list
    mock_client.get = AsyncMock(return_value=_mock_resp(_NPM_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NpmStatsCollector().fetch(["rust"])
    # No HTTP calls made, no results
    mock_client.get.assert_not_called()
    assert results == []


@pytest.mark.asyncio
async def test_fetch_skips_http_error(mock_client):
    import httpx
    mock_client.get = AsyncMock(
        side_effect=[httpx.HTTPError("500"), _mock_resp(_NPM_RESPONSE)]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NpmStatsCollector().fetch(["typescript", "webassembly"])
    # typescript failed, webassembly succeeded
    assert len(results) == 1


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert NpmStatsCollector.SOURCE_NAME == "npm"


def test_tier():
    assert NpmStatsCollector.TIER == 2
