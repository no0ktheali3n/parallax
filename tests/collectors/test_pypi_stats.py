"""Tests for the PyPI download statistics collector."""
import math
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.pypi_stats import PypiStatsCollector, TOPIC_PACKAGES

_PYPI_RESPONSE = {
    "data": {
        "last_day": 50_000,
        "last_week": 300_000,
        "last_month": 1_200_000,
    },
    "package": "langchain",
    "type": "recent_downloads",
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
    assert PypiStatsCollector().normalize([]) == []


def test_normalize_single_package():
    entry = {
        "topic_slug": "llm-agents",
        "package": "langchain",
        "data": _PYPI_RESPONSE,
    }
    signals = PypiStatsCollector().normalize([entry])
    assert len(signals) == 1
    s = signals[0]
    assert s.source == "pypi_stats"
    assert s.signal_type == "pypi_monthly_downloads"
    assert s.topic_slug == "llm-agents"
    assert s.value == 1_200_000.0


def test_normalize_aggregates_multiple_packages():
    entries = [
        {
            "topic_slug": "llm-agents",
            "package": "langchain",
            "data": {**_PYPI_RESPONSE, "data": {"last_month": 1_000_000}},
        },
        {
            "topic_slug": "llm-agents",
            "package": "langchain-core",
            "data": {**_PYPI_RESPONSE, "data": {"last_month": 500_000}},
        },
    ]
    signals = PypiStatsCollector().normalize(entries)
    assert len(signals) == 1
    assert signals[0].value == 1_500_000.0


def test_normalize_skips_empty_slug():
    entry = {"topic_slug": "", "package": "foo", "data": _PYPI_RESPONSE}
    assert PypiStatsCollector().normalize([entry]) == []


def test_normalize_values_finite():
    entry = {"topic_slug": "mlops", "package": "mlflow", "data": _PYPI_RESPONSE}
    for s in PypiStatsCollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_timestamp_tz_aware():
    entry = {"topic_slug": "mlops", "package": "mlflow", "data": _PYPI_RESPONSE}
    s = PypiStatsCollector().normalize([entry])[0]
    assert s.timestamp.tzinfo is not None


def test_normalize_raw_data_has_packages():
    entry = {"topic_slug": "mlops", "package": "mlflow", "data": _PYPI_RESPONSE}
    s = PypiStatsCollector().normalize([entry])[0]
    assert "mlflow" in s.raw_data["packages"]


def test_normalize_missing_last_month_defaults_to_zero():
    entry = {
        "topic_slug": "privacy",
        "package": "cryptography",
        "data": {"data": {}},  # no last_month key
    }
    s = PypiStatsCollector().normalize([entry])[0]
    assert s.value == 0.0


# ── _packages_for() ───────────────────────────────────────────────────────────

def test_packages_for_known_topic():
    c = PypiStatsCollector()
    assert "langchain" in c._packages_for("llm-agents")


def test_packages_for_unknown_topic_uses_slug():
    c = PypiStatsCollector()
    assert c._packages_for("my-new-topic") == ["my-new-topic"]


def test_packages_for_rust_is_empty():
    c = PypiStatsCollector()
    assert c._packages_for("rust") == []


def test_packages_for_python_is_empty():
    c = PypiStatsCollector()
    assert c._packages_for("python") == []


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_results(mock_client):
    mock_client.get = AsyncMock(return_value=_mock_resp(_PYPI_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await PypiStatsCollector().fetch(["mlops"])
    assert len(results) >= 1
    assert results[0]["topic_slug"] == "mlops"


@pytest.mark.asyncio
async def test_fetch_skips_404(mock_client):
    not_found = _mock_resp({}, status=404)
    mock_client.get = AsyncMock(return_value=not_found)
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await PypiStatsCollector().fetch(["llm-agents"])
    assert results == []


@pytest.mark.asyncio
async def test_fetch_skips_topics_with_no_packages(mock_client):
    mock_client.get = AsyncMock(return_value=_mock_resp(_PYPI_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await PypiStatsCollector().fetch(["rust"])
    mock_client.get.assert_not_called()
    assert results == []


@pytest.mark.asyncio
async def test_fetch_skips_http_error(mock_client):
    import httpx
    mock_client.get = AsyncMock(
        side_effect=[httpx.HTTPError("500"), _mock_resp(_PYPI_RESPONSE), _mock_resp(_PYPI_RESPONSE)]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        # mlops has 3 packages; first fails, rest succeed
        results = await PypiStatsCollector().fetch(["mlops"])
    assert len(results) >= 1


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert PypiStatsCollector.SOURCE_NAME == "pypi_stats"


def test_tier():
    assert PypiStatsCollector.TIER == 2
