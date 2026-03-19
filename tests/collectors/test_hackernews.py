"""Tests for the HackerNews collector."""
import math
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.hackernews import HackerNewsCollector


def _mock_response(json_data):
    m = MagicMock()
    m.json.return_value = json_data
    m.raise_for_status = MagicMock()
    return m


STORY = {
    "id": 42,
    "title": "Show HN: LLM Agents framework",
    "score": 245,
    "time": 1700000000,
    "by": "hn_user",
    "url": "https://example.com/llm-agents",
    "descendants": 88,
}


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


# ── normalize() contract ──────────────────────────────────────────────────────

def test_normalize_empty():
    assert HackerNewsCollector().normalize([]) == []


def test_normalize_skips_story_without_title():
    signals = HackerNewsCollector().normalize([{"id": 1, "score": 100, "time": 0}])
    assert signals == []


def test_normalize_single_story():
    signals = HackerNewsCollector().normalize([STORY])
    assert len(signals) == 1
    s = signals[0]
    assert s.source == "hackernews"
    assert s.signal_type == "hn_story_score"
    assert s.value == 245.0
    assert math.isfinite(s.value)
    assert s.topic_slug  # non-empty
    assert s.topic_name == STORY["title"]
    assert s.timestamp.tzinfo is not None


def test_normalize_nan_score_becomes_zero():
    story = {**STORY, "score": float("nan")}
    signals = HackerNewsCollector().normalize([story])
    assert signals[0].value == 0.0


def test_normalize_none_score_becomes_zero():
    story = {**STORY, "score": None}
    signals = HackerNewsCollector().normalize([story])
    assert signals[0].value == 0.0


def test_normalize_raw_data_populated():
    signals = HackerNewsCollector().normalize([STORY])
    rd = signals[0].raw_data
    assert rd["id"] == 42
    assert rd["descendants"] == 88


def test_slugify_basic():
    assert HackerNewsCollector._slugify("LLM Agents") == "llm-agents"


def test_slugify_long_title():
    long = "a" * 200
    assert len(HackerNewsCollector._slugify(long)) <= 100


def test_slugify_empty_string():
    assert HackerNewsCollector._slugify("") == "unknown"


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_stories(mock_client):
    mock_client.get = AsyncMock(
        side_effect=[
            _mock_response([42]),  # topstories
            _mock_response(STORY),  # item/42
        ]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        stories = await HackerNewsCollector().fetch([])
    assert len(stories) == 1
    assert stories[0]["id"] == 42


@pytest.mark.asyncio
async def test_fetch_skips_failed_item(mock_client):
    import httpx

    mock_client.get = AsyncMock(
        side_effect=[
            _mock_response([1, 2]),  # topstories
            httpx.HTTPError("timeout"),  # item/1 fails
            _mock_response(STORY),  # item/2 succeeds
        ]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        stories = await HackerNewsCollector().fetch([])
    # item 2 gets STORY, but STORY has id=42 not 2 — the collector doesn't filter by id
    assert len(stories) == 1


@pytest.mark.asyncio
async def test_collect_end_to_end(mock_client):
    mock_client.get = AsyncMock(
        side_effect=[
            _mock_response([42]),
            _mock_response(STORY),
        ]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        signals = await HackerNewsCollector().collect(["llm-agents"])
    assert len(signals) == 1
    s = signals[0]
    assert s.source == "hackernews"
    assert math.isfinite(s.value)
    assert s.timestamp.tzinfo is not None
