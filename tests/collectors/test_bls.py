"""Tests for the BLS labour-market data collector."""
import math
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.bls import BLSCollector, BLS_SERIES

_SERIES_IDS = [s[0] for s in BLS_SERIES]


def _mock_resp(json_data, status=200):
    m = MagicMock()
    m.json.return_value = json_data
    m.raise_for_status = MagicMock()
    m.status_code = status
    return m


def _bls_success(series_ids: list[str], value: str = "3.7"):
    return {
        "status": "REQUEST_SUCCEEDED",
        "Results": {
            "series": [
                {
                    "seriesID": sid,
                    "data": [
                        {
                            "year": "2024",
                            "period": "M01",
                            "periodName": "January",
                            "value": value,
                            "footnotes": [{}],
                        }
                    ],
                }
                for sid in series_ids
            ]
        },
    }


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


# ── normalize() contract ──────────────────────────────────────────────────────

def test_normalize_empty():
    assert BLSCollector().normalize([]) == []


def test_normalize_known_series():
    series_id = "LNS14000000"  # unemployment rate
    raw = [{"seriesID": series_id, "data": [{"year": "2024", "period": "M01", "periodName": "January", "value": "3.7"}]}]
    signals = BLSCollector().normalize(raw)
    assert len(signals) == 1
    s = signals[0]
    assert s.source == "bls"
    assert s.value == 3.7
    assert s.topic_slug == "unemployment"
    assert s.signal_type == "bls_unemployment_rate"
    assert s.timestamp.tzinfo is not None


def test_normalize_unknown_series_skipped():
    raw = [{"seriesID": "UNKNOWNSERIES", "data": [{"year": "2024", "period": "M01", "value": "5.0"}]}]
    assert BLSCollector().normalize(raw) == []


def test_normalize_missing_data_skipped():
    raw = [{"seriesID": "LNS14000000", "data": []}]
    assert BLSCollector().normalize(raw) == []


def test_normalize_non_numeric_value_skipped():
    raw = [{"seriesID": "LNS14000000", "data": [{"year": "2024", "period": "M01", "value": "N.A."}]}]
    assert BLSCollector().normalize(raw) == []


def test_normalize_values_finite():
    raw = [{"seriesID": "LNS14000000", "data": [{"year": "2024", "period": "M01", "value": "3.7"}]}]
    for s in BLSCollector().normalize(raw):
        assert math.isfinite(s.value)


def test_normalize_quarterly_period():
    raw = [{"seriesID": "LNS14000000", "data": [{"year": "2024", "period": "Q01", "periodName": "1st Quarter", "value": "3.7"}]}]
    signals = BLSCollector().normalize(raw)
    assert signals[0].timestamp.month == 1  # Q01 → January


def test_normalize_raw_data_has_series_id():
    raw = [{"seriesID": "LNS14000000", "data": [{"year": "2024", "period": "M03", "periodName": "March", "value": "3.8"}]}]
    s = BLSCollector().normalize(raw)[0]
    assert s.raw_data["series_id"] == "LNS14000000"


# ── fetch() ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_posts_all_series(mock_client):
    mock_client.post = AsyncMock(return_value=_mock_resp(_bls_success(_SERIES_IDS)))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await BLSCollector().fetch([])
    assert len(results) == len(BLS_SERIES)
    posted_payload = mock_client.post.call_args.kwargs["json"]
    assert set(posted_payload["seriesid"]) == set(_SERIES_IDS)


@pytest.mark.asyncio
async def test_fetch_includes_api_key_when_set(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.bls.settings.bls_api_key", "mykey")
    mock_client.post = AsyncMock(return_value=_mock_resp(_bls_success(_SERIES_IDS)))
    with patch("httpx.AsyncClient", return_value=mock_client):
        await BLSCollector().fetch([])
    payload = mock_client.post.call_args.kwargs["json"]
    assert payload.get("registrationkey") == "mykey"


@pytest.mark.asyncio
async def test_fetch_raises_on_api_error(mock_client):
    error_resp = {"status": "REQUEST_FAILED", "message": ["Series not found"]}
    mock_client.post = AsyncMock(return_value=_mock_resp(error_resp))
    with patch("httpx.AsyncClient", return_value=mock_client):
        from parallax.collectors.base import CollectorError
        with pytest.raises(CollectorError, match="BLS API error"):
            await BLSCollector().fetch([])


@pytest.mark.asyncio
async def test_fetch_raises_on_http_error(mock_client):
    import httpx
    mock_client.post = AsyncMock(side_effect=httpx.HTTPError("connection refused"))
    with patch("httpx.AsyncClient", return_value=mock_client):
        from parallax.collectors.base import CollectorError
        with pytest.raises(CollectorError):
            await BLSCollector().fetch([])


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert BLSCollector.SOURCE_NAME == "bls"


def test_tier():
    assert BLSCollector.TIER == 1
