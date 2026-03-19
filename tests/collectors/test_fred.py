"""Tests for the FRED economic data collector."""
import math
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.fred import FredCollector, FRED_SERIES


def _mock_resp(json_data, status=200):
    m = MagicMock()
    m.json.return_value = json_data
    m.raise_for_status = MagicMock()
    m.status_code = status
    return m


def _obs_response(value="3.7", date="2024-01-01"):
    return {"observations": [{"date": date, "value": value}]}


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


# ── normalize() contract ──────────────────────────────────────────────────────

def test_normalize_empty():
    assert FredCollector().normalize([]) == []


def test_normalize_single_series():
    entry = {
        "series_id": "UNRATE",
        "topic_slug": "unemployment",
        "topic_name": "Unemployment Rate",
        "category": "enterprise",
        "observation": {"date": "2024-01-01", "value": "3.7"},
    }
    signals = FredCollector().normalize([entry])
    assert len(signals) == 1
    s = signals[0]
    assert s.source == "fred"
    assert s.signal_type == "fred_economic_index"
    assert s.value == 3.7
    assert s.topic_slug == "unemployment"
    assert s.timestamp.tzinfo is not None


def test_normalize_missing_value_skipped():
    entry = {
        "series_id": "GDP",
        "topic_slug": "gdp-growth",
        "topic_name": "US GDP",
        "category": "enterprise",
        "observation": {"date": "2024-01-01", "value": "."},
    }
    assert FredCollector().normalize([entry]) == []


def test_normalize_non_numeric_value_skipped():
    entry = {
        "series_id": "GDP",
        "topic_slug": "gdp-growth",
        "topic_name": "US GDP",
        "category": "enterprise",
        "observation": {"date": "2024-01-01", "value": "N/A"},
    }
    assert FredCollector().normalize([entry]) == []


def test_normalize_values_finite():
    entry = {
        "series_id": "FEDFUNDS",
        "topic_slug": "interest-rates",
        "topic_name": "Federal Funds Rate",
        "category": "fintech",
        "observation": {"date": "2024-01-01", "value": "5.33"},
    }
    for s in FredCollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_raw_data_contains_series_id():
    entry = {
        "series_id": "CPIAUCSL",
        "topic_slug": "inflation",
        "topic_name": "CPI",
        "category": "fintech",
        "observation": {"date": "2024-06-01", "value": "314.5"},
    }
    s = FredCollector().normalize([entry])[0]
    assert s.raw_data["series_id"] == "CPIAUCSL"


def test_normalize_bad_date_falls_back_to_now():
    entry = {
        "series_id": "GDP",
        "topic_slug": "gdp-growth",
        "topic_name": "US GDP",
        "category": "enterprise",
        "observation": {"date": "not-a-date", "value": "27000"},
    }
    s = FredCollector().normalize([entry])[0]
    assert s.timestamp.tzinfo is not None


# ── fetch() ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_empty_without_api_key(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.fred.settings.fred_api_key", "")
    with patch("httpx.AsyncClient", return_value=mock_client):
        result = await FredCollector().fetch([])
    assert result == []
    mock_client.get.assert_not_called()


@pytest.mark.asyncio
async def test_fetch_calls_api_for_each_series(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.fred.settings.fred_api_key", "test_key")
    mock_client.get = AsyncMock(return_value=_mock_resp(_obs_response()))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await FredCollector().fetch([])
    assert mock_client.get.call_count == len(FRED_SERIES)
    assert len(results) == len(FRED_SERIES)


@pytest.mark.asyncio
async def test_fetch_skips_failed_series(mock_client, monkeypatch):
    import httpx
    monkeypatch.setattr("parallax.collectors.fred.settings.fred_api_key", "test_key")
    mock_client.get = AsyncMock(
        side_effect=[httpx.HTTPError("timeout")] + [_mock_resp(_obs_response())] * (len(FRED_SERIES) - 1)
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await FredCollector().fetch([])
    assert len(results) == len(FRED_SERIES) - 1


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert FredCollector.SOURCE_NAME == "fred"


def test_tier():
    assert FredCollector.TIER == 1


def test_requires_auth():
    assert FredCollector.REQUIRES_AUTH is True
