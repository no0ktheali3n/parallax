"""Tests for the ProductHunt collector."""
import math
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.producthunt import ProductHuntCollector

_POST = {
    "id": "123",
    "name": "AgentKit Pro",
    "tagline": "Build LLM agents fast",
    "votesCount": 450,
    "commentsCount": 78,
    "createdAt": "2024-01-10T09:00:00Z",
    "topics": {"edges": [{"node": {"slug": "artificial-intelligence", "name": "AI"}}]},
}

_GQL_RESPONSE = {
    "data": {
        "posts": {
            "edges": [
                {"node": _POST},
                {"node": {**_POST, "votesCount": 200, "commentsCount": 30}},
            ]
        }
    }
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
    assert ProductHuntCollector().normalize([]) == []


def test_normalize_skips_missing_slug():
    assert ProductHuntCollector().normalize([{"topic_slug": "", "posts": [_POST]}]) == []


def test_normalize_produces_two_signals_per_topic():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    signals = ProductHuntCollector().normalize([entry])
    assert len(signals) == 2
    types = {s.signal_type for s in signals}
    assert types == {"ph_launch_count", "ph_upvote_count"}


def test_normalize_launch_count_value():
    entry = {"topic_slug": "llm-agents", "posts": [_POST, _POST]}
    signals = ProductHuntCollector().normalize([entry])
    count_sig = next(s for s in signals if s.signal_type == "ph_launch_count")
    assert count_sig.value == 2.0


def test_normalize_upvote_count_value():
    entry = {"topic_slug": "llm-agents", "posts": _GQL_RESPONSE["data"]["posts"]["edges"]}
    # posts is a list of edge nodes here — let's use proper post dicts
    entry = {"topic_slug": "llm-agents", "posts": [_POST, {**_POST, "votesCount": 200}]}
    signals = ProductHuntCollector().normalize([entry])
    vote_sig = next(s for s in signals if s.signal_type == "ph_upvote_count")
    assert vote_sig.value == 650.0


def test_normalize_empty_posts_produces_zero_signals():
    entry = {"topic_slug": "llm-agents", "posts": []}
    signals = ProductHuntCollector().normalize([entry])
    assert len(signals) == 2
    for s in signals:
        assert s.value == 0.0


def test_normalize_values_finite():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    for s in ProductHuntCollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_source_name():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    for s in ProductHuntCollector().normalize([entry]):
        assert s.source == "producthunt"


def test_normalize_timestamp_tz_aware():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    for s in ProductHuntCollector().normalize([entry]):
        assert s.timestamp.tzinfo is not None


def test_normalize_timestamp_from_post():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    signals = ProductHuntCollector().normalize([entry])
    for s in signals:
        assert s.timestamp.year == 2024
        assert s.timestamp.month == 1


def test_normalize_bad_date_falls_back():
    bad = {**_POST, "createdAt": "not-a-date"}
    entry = {"topic_slug": "llm-agents", "posts": [bad]}
    signals = ProductHuntCollector().normalize([entry])
    for s in signals:
        assert s.timestamp.tzinfo is not None


def test_normalize_raw_data_launch_count_in_upvote_signal():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    signals = ProductHuntCollector().normalize([entry])
    vote_sig = next(s for s in signals if s.signal_type == "ph_upvote_count")
    assert vote_sig.raw_data["launch_count"] == 1


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_empty_without_token(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.producthunt.settings.producthunt_token", "")
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await ProductHuntCollector().fetch(["llm-agents"])
    assert results == []
    mock_client.post.assert_not_called()


@pytest.mark.asyncio
async def test_fetch_returns_posts(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.producthunt.settings.producthunt_token", "tok123")
    mock_client.post = AsyncMock(return_value=_mock_resp(_GQL_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await ProductHuntCollector().fetch(["llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"
    assert len(results[0]["posts"]) == 2


@pytest.mark.asyncio
async def test_fetch_stops_on_401(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.producthunt.settings.producthunt_token", "badtok")
    mock_client.post = AsyncMock(return_value=_mock_resp({}, status=401))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await ProductHuntCollector().fetch(["llm-agents", "mlops"])
    assert results == []
    mock_client.post.assert_called_once()


@pytest.mark.asyncio
async def test_fetch_skips_graphql_errors(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.producthunt.settings.producthunt_token", "tok123")
    error_resp = {"errors": [{"message": "Unauthorized"}], "data": None}
    ok_resp = _GQL_RESPONSE
    mock_client.post = AsyncMock(
        side_effect=[_mock_resp(error_resp), _mock_resp(ok_resp)]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await ProductHuntCollector().fetch(["bad-topic", "llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"


@pytest.mark.asyncio
async def test_fetch_skips_http_error(mock_client, monkeypatch):
    import httpx
    monkeypatch.setattr("parallax.collectors.producthunt.settings.producthunt_token", "tok123")
    mock_client.post = AsyncMock(
        side_effect=[httpx.HTTPError("timeout"), _mock_resp(_GQL_RESPONSE)]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await ProductHuntCollector().fetch(["bad-topic", "llm-agents"])
    assert len(results) == 1


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert ProductHuntCollector.SOURCE_NAME == "producthunt"


def test_tier():
    assert ProductHuntCollector.TIER == 2


def test_requires_auth():
    assert ProductHuntCollector.REQUIRES_AUTH is True
