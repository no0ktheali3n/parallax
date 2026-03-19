"""Tests for the collector registry."""
import pytest

from parallax.collectors.registry import get_all_collectors, get_collector, _REGISTRY


def test_get_all_collectors_returns_dict():
    collectors = get_all_collectors()
    assert isinstance(collectors, dict)


def test_all_three_collectors_registered():
    collectors = get_all_collectors()
    assert "hackernews" in collectors
    assert "github" in collectors
    assert "google_trends" in collectors


def test_get_collector_returns_correct_class():
    from parallax.collectors.hackernews import HackerNewsCollector
    cls = get_collector("hackernews")
    assert cls is HackerNewsCollector


def test_get_collector_unknown_raises_key_error():
    with pytest.raises(KeyError, match="Unknown collector"):
        get_collector("nonexistent_source")


def test_registered_collectors_have_source_name():
    for name, cls in get_all_collectors().items():
        assert cls.SOURCE_NAME == name


def test_registered_collectors_have_valid_rate_limit():
    for name, cls in get_all_collectors().items():
        assert cls.RATE_LIMIT > 0, f"{name}: RATE_LIMIT must be positive"


def test_registered_collectors_have_valid_tier():
    for name, cls in get_all_collectors().items():
        assert cls.TIER in (1, 2, 3), f"{name}: TIER must be 1, 2, or 3"
