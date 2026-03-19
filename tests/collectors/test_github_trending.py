"""Tests for the GitHub trending collector."""
import math
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from parallax.collectors.github_trending import GitHubTrendingCollector

SEARCH_RESPONSE = {
    "total_count": 1500,
    "items": [
        {"id": 1, "name": "llm-framework", "stargazers_count": 8000},
        {"id": 2, "name": "agent-toolkit", "stargazers_count": 3200},
    ],
}


def _mock_response(json_data):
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
    assert GitHubTrendingCollector().normalize([]) == []


def test_normalize_skips_entry_without_slug():
    signals = GitHubTrendingCollector().normalize([{"topic_slug": "", "items": [], "total_count": 0}])
    assert signals == []


def test_normalize_produces_two_signals_per_topic():
    entry = {"topic_slug": "llm-agents", **SEARCH_RESPONSE}
    signals = GitHubTrendingCollector().normalize([entry])
    assert len(signals) == 2
    types = {s.signal_type for s in signals}
    assert types == {"github_star_count", "github_repo_count"}


def test_normalize_star_count_value():
    entry = {"topic_slug": "llm-agents", **SEARCH_RESPONSE}
    signals = GitHubTrendingCollector().normalize([entry])
    star_sig = next(s for s in signals if s.signal_type == "github_star_count")
    assert star_sig.value == 8000 + 3200


def test_normalize_repo_count_value():
    entry = {"topic_slug": "llm-agents", **SEARCH_RESPONSE}
    signals = GitHubTrendingCollector().normalize([entry])
    count_sig = next(s for s in signals if s.signal_type == "github_repo_count")
    assert count_sig.value == 1500.0


def test_normalize_values_are_finite():
    entry = {"topic_slug": "llm-agents", **SEARCH_RESPONSE}
    for s in GitHubTrendingCollector().normalize([entry]):
        assert math.isfinite(s.value)


def test_normalize_timestamps_are_tz_aware():
    entry = {"topic_slug": "llm-agents", **SEARCH_RESPONSE}
    for s in GitHubTrendingCollector().normalize([entry]):
        assert s.timestamp.tzinfo is not None


def test_normalize_total_count_capped():
    entry = {"topic_slug": "llm-agents", "total_count": 999_999_999, "items": []}
    signals = GitHubTrendingCollector().normalize([entry])
    count_sig = next(s for s in signals if s.signal_type == "github_repo_count")
    assert count_sig.value <= 1_000_000


# ── fetch() with mocked HTTP ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_fetch_returns_results(mock_client):
    mock_client.get = AsyncMock(return_value=_mock_response(SEARCH_RESPONSE))
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await GitHubTrendingCollector().fetch(["llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"
    assert results[0]["total_count"] == 1500


@pytest.mark.asyncio
async def test_fetch_skips_failed_topic(mock_client):
    import httpx

    mock_client.get = AsyncMock(
        side_effect=[
            httpx.HTTPError("rate limited"),
            _mock_response(SEARCH_RESPONSE),
        ]
    )
    with patch("httpx.AsyncClient", return_value=mock_client):
        results = await GitHubTrendingCollector().fetch(["fail-topic", "llm-agents"])
    assert len(results) == 1
    assert results[0]["topic_slug"] == "llm-agents"
