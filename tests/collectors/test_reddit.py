"""Tests for the Reddit collector."""
import math
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.reddit import RedditCollector

_POST = {
    "title": "New LLM agents framework released",
    "score": 350,
    "num_comments": 82,
    "created_utc": 1700000000.0,
    "subreddit": "MachineLearning",
}

_SEARCH_RESPONSE = {
    "data": {
        "children": [
            {"kind": "t3", "data": _POST},
            {"kind": "t3", "data": {**_POST, "score": 120, "num_comments": 30}},
        ]
    }
}


def _mock_resp(json_data):
    m = MagicMock()
    m.json.return_value = json_data
    m.raise_for_status = MagicMock()
    return m


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


# ── normalize() contract ──────────────────────────────────────────────────────

def test_normalize_empty():
    assert RedditCollector().normalize([]) == []


def test_normalize_skips_missing_slug():
    assert RedditCollector().normalize([{"topic_slug": "", "posts": [_POST]}]) == []


def test_normalize_produces_two_signals_per_topic():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    signals = RedditCollector().normalize([entry])
    assert len(signals) == 2
    types = {s.signal_type for s in signals}
    assert types == {"reddit_post_score", "reddit_comment_count"}


def test_normalize_post_score_value():
    entry = {"topic_slug": "llm-agents", "posts": [_POST, {**_POST, "score": 100}]}
    signals = RedditCollector().normalize([entry])
    score_sig = next(s for s in signals if s.signal_type == "reddit_post_score")
    assert score_sig.value == 350.0 + 100.0


def test_normalize_comment_count_value():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    signals = RedditCollector().normalize([entry])
    comment_sig = next(s for s in signals if s.signal_type == "reddit_comment_count")
    assert comment_sig.value == 82.0


def test_normalize_empty_posts_produces_zero_signals():
    entry = {"topic_slug": "llm-agents", "posts": []}
    signals = RedditCollector().normalize([entry])
    # Still emits signals with 0 values
    assert len(signals) == 2
    for s in signals:
        assert s.value == 0.0


def test_normalize_values_finite():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    for s in RedditCollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_source_name():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    for s in RedditCollector().normalize([entry]):
        assert s.source == "reddit"


def test_normalize_timestamps_tz_aware():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    for s in RedditCollector().normalize([entry]):
        assert s.timestamp.tzinfo is not None


def test_normalize_timestamp_from_post():
    entry = {"topic_slug": "llm-agents", "posts": [_POST]}
    signals = RedditCollector().normalize([entry])
    # created_utc = 1700000000 → 2023-11-14
    for s in signals:
        assert s.timestamp.year == 2023


def test_normalize_raw_data_has_post_count():
    entry = {"topic_slug": "llm-agents", "posts": [_POST, _POST]}
    signals = RedditCollector().normalize([entry])
    score_sig = next(s for s in signals if s.signal_type == "reddit_post_score")
    assert score_sig.raw_data["post_count"] == 2


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_results(mock_client):
    mock_client.get = AsyncMock(return_value=_mock_resp(_SEARCH_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await RedditCollector().fetch(["llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"
    assert len(results[0]["posts"]) == 2


@pytest.mark.asyncio
async def test_fetch_skips_non_link_children(mock_client):
    data = {
        "data": {
            "children": [
                {"kind": "t1", "data": _POST},  # comment, not link
                {"kind": "t3", "data": _POST},  # link ✓
            ]
        }
    }
    mock_client.get = AsyncMock(return_value=_mock_resp(data))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await RedditCollector().fetch(["llm-agents"])
    assert len(results[0]["posts"]) == 1


@pytest.mark.asyncio
async def test_fetch_skips_failed_topic(mock_client):
    import httpx
    mock_client.get = AsyncMock(
        side_effect=[httpx.HTTPError("429"), _mock_resp(_SEARCH_RESPONSE)]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await RedditCollector().fetch(["fail-topic", "llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"


@pytest.mark.asyncio
async def test_fetch_uses_oauth_when_credentials_set(mock_client, monkeypatch):
    monkeypatch.setattr("parallax.collectors.reddit.settings.reddit_client_id", "cid")
    monkeypatch.setattr("parallax.collectors.reddit.settings.reddit_client_secret", "sec")
    token_resp = _mock_resp({"access_token": "tok123", "token_type": "bearer"})
    search_resp = _mock_resp(_SEARCH_RESPONSE)
    mock_client.post = AsyncMock(return_value=token_resp)
    mock_client.get = AsyncMock(return_value=search_resp)
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await RedditCollector().fetch(["llm-agents"])
    # OAuth token was fetched
    mock_client.post.assert_called_once()
    assert results[0]["topic_slug"] == "llm-agents"


# ── class attributes ──────────────────────────────────────────────────────────

def test_source_name():
    assert RedditCollector.SOURCE_NAME == "reddit"


def test_tier():
    assert RedditCollector.TIER == 1
