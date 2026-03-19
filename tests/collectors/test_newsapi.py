"""Tests for the NewsAPI collector."""
import math
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.newsapi import NewsAPICollector

_ARTICLE = {
    "title": "LLM Agents reshape enterprise workflows",
    "source": {"id": "techcrunch", "name": "TechCrunch"},
    "publishedAt": "2024-01-15T10:00:00Z",
    "url": "https://techcrunch.com/example",
}

_NEWS_RESPONSE = {
    "status": "ok",
    "totalResults": 2,
    "articles": [
        _ARTICLE,
        {**_ARTICLE, "source": {"id": "wired", "name": "Wired"}},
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
    assert NewsAPICollector().normalize([]) == []


def test_normalize_skips_missing_slug():
    assert NewsAPICollector().normalize([{"topic_slug": "", "articles": [_ARTICLE]}]) == []


def test_normalize_produces_two_signals_per_topic():
    entry = {"topic_slug": "llm-agents", "articles": [_ARTICLE]}
    signals = NewsAPICollector().normalize([entry])
    assert len(signals) == 2
    types = {s.signal_type for s in signals}
    assert types == {"newsapi_article_count", "newsapi_source_count"}


def test_normalize_article_count_value():
    entry = {"topic_slug": "llm-agents", "articles": _NEWS_RESPONSE["articles"]}
    signals = NewsAPICollector().normalize([entry])
    count_sig = next(s for s in signals if s.signal_type == "newsapi_article_count")
    assert count_sig.value == 2.0


def test_normalize_source_count_value():
    entry = {"topic_slug": "llm-agents", "articles": _NEWS_RESPONSE["articles"]}
    signals = NewsAPICollector().normalize([entry])
    src_sig = next(s for s in signals if s.signal_type == "newsapi_source_count")
    assert src_sig.value == 2.0  # TechCrunch + Wired


def test_normalize_source_count_deduplicates():
    # Same source name twice → count = 1
    same_source = [_ARTICLE, _ARTICLE]
    entry = {"topic_slug": "llm-agents", "articles": same_source}
    signals = NewsAPICollector().normalize([entry])
    src_sig = next(s for s in signals if s.signal_type == "newsapi_source_count")
    assert src_sig.value == 1.0


def test_normalize_empty_articles_produces_zero_signals():
    entry = {"topic_slug": "llm-agents", "articles": []}
    signals = NewsAPICollector().normalize([entry])
    assert len(signals) == 2
    for s in signals:
        assert s.value == 0.0


def test_normalize_values_finite():
    entry = {"topic_slug": "llm-agents", "articles": [_ARTICLE]}
    for s in NewsAPICollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_source_name():
    entry = {"topic_slug": "llm-agents", "articles": [_ARTICLE]}
    for s in NewsAPICollector().normalize([entry]):
        assert s.source == "newsapi"


def test_normalize_timestamp_tz_aware():
    entry = {"topic_slug": "llm-agents", "articles": [_ARTICLE]}
    for s in NewsAPICollector().normalize([entry]):
        assert s.timestamp.tzinfo is not None


def test_normalize_timestamp_from_article():
    entry = {"topic_slug": "llm-agents", "articles": [_ARTICLE]}
    signals = NewsAPICollector().normalize([entry])
    for s in signals:
        assert s.timestamp.year == 2024
        assert s.timestamp.month == 1


def test_normalize_bad_date_falls_back():
    bad = {**_ARTICLE, "publishedAt": "not-a-date"}
    entry = {"topic_slug": "llm-agents", "articles": [bad]}
    signals = NewsAPICollector().normalize([entry])
    for s in signals:
        assert s.timestamp.tzinfo is not None


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_empty_without_api_key(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.newsapi.settings.newsapi_key", "")
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NewsAPICollector().fetch(["llm-agents"])
    assert results == []
    mock_client.get.assert_not_called()


@pytest.mark.asyncio
async def test_fetch_returns_articles(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.newsapi.settings.newsapi_key", "testkey")
    mock_client.get = AsyncMock(return_value=_mock_resp(_NEWS_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NewsAPICollector().fetch(["llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"
    assert len(results[0]["articles"]) == 2


@pytest.mark.asyncio
async def test_fetch_stops_on_401(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.newsapi.settings.newsapi_key", "badkey")
    mock_client.get = AsyncMock(return_value=_mock_resp({}, status=401))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NewsAPICollector().fetch(["llm-agents", "mlops"])
    assert results == []
    mock_client.get.assert_called_once()


@pytest.mark.asyncio
async def test_fetch_skips_http_error(mock_client, monkeypatch):
    import httpx
    monkeypatch.setattr("parallax.collectors.newsapi.settings.newsapi_key", "testkey")
    mock_client.get = AsyncMock(
        side_effect=[httpx.HTTPError("timeout"), _mock_resp(_NEWS_RESPONSE)]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await NewsAPICollector().fetch(["bad-topic", "llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert NewsAPICollector.SOURCE_NAME == "newsapi"


def test_tier():
    assert NewsAPICollector.TIER == 2


def test_requires_auth():
    assert NewsAPICollector.REQUIRES_AUTH is True
