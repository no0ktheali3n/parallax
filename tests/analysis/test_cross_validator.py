"""Tests for the cross-source signal validator."""
import pytest

from parallax.analysis.cross_validator import compute_confidence, concordance_score


# ── compute_confidence() ──────────────────────────────────────────────────────

def test_confidence_returns_zero_with_no_sources():
    assert compute_confidence({}) == 0.0


def test_confidence_returns_zero_below_min_sources():
    signals = {
        "reddit": [10.0, 20.0],
        "github": [100.0, 150.0],
    }
    # 2 sources but min_sources=3
    assert compute_confidence(signals) == 0.0


def test_confidence_returns_zero_when_sources_have_single_value():
    signals = {
        "reddit": [10.0],
        "github": [100.0],
        "npm": [5000.0],
    }
    # Can't determine direction with only 1 value
    assert compute_confidence(signals) == 0.0


def test_confidence_perfect_agreement_all_up():
    signals = {
        "reddit":  [10.0, 20.0, 30.0],  # going up
        "github":  [100.0, 200.0],       # going up
        "npm":     [1000.0, 2000.0],     # going up
    }
    assert compute_confidence(signals) == 1.0


def test_confidence_perfect_agreement_all_down():
    signals = {
        "reddit":  [30.0, 20.0, 10.0],  # going down
        "github":  [200.0, 100.0],      # going down
        "npm":     [2000.0, 1000.0],    # going down
    }
    assert compute_confidence(signals) == 1.0


def test_confidence_split_vote_two_thirds():
    signals = {
        "reddit": [10.0, 20.0],   # up
        "github": [100.0, 200.0], # up
        "npm":    [1000.0, 500.0], # down
    }
    conf = compute_confidence(signals)
    assert conf == pytest.approx(2 / 3, rel=1e-4)


def test_confidence_uses_mean_of_prior_values():
    # Latest=15, prior mean = (10+20)/2 = 15 → not strictly greater → direction=-1
    signals = {
        "reddit":  [10.0, 20.0, 15.0],  # latest == mean, direction -1
        "github":  [5.0, 10.0],          # up → +1
        "npm":     [100.0, 200.0],       # up → +1
    }
    # majority is +1 (2 vs 1); agreeing = 2/3
    conf = compute_confidence(signals)
    assert conf == pytest.approx(2 / 3, rel=1e-4)


def test_confidence_custom_min_sources():
    signals = {
        "reddit": [10.0, 20.0],
        "github": [100.0, 200.0],
    }
    # With min_sources=2, should compute
    conf = compute_confidence(signals, min_sources=2)
    assert conf == 1.0


def test_confidence_returns_float():
    signals = {
        "reddit": [10.0, 20.0],
        "github": [100.0, 200.0],
        "npm":    [500.0, 1000.0],
    }
    assert isinstance(compute_confidence(signals), float)


def test_confidence_skips_empty_source_values():
    signals = {
        "reddit": [],        # skipped — no values
        "github": [100.0, 200.0],
        "npm":    [500.0, 1000.0],
        "pypi":   [50.0, 80.0],
    }
    # Only 3 valid sources; all going up → 1.0
    conf = compute_confidence(signals)
    assert conf == 1.0


# ── concordance_score() ───────────────────────────────────────────────────────

def test_concordance_score_below_min_sources():
    result = concordance_score({"reddit": [10.0, 20.0]})
    assert result["confidence"] == 0.0
    assert result["source_count"] == 1
    assert result["agreeing_count"] == 0


def test_concordance_score_full_agreement():
    signals = {
        "reddit": [10.0, 20.0],
        "github": [100.0, 200.0],
        "npm":    [1000.0, 2000.0],
    }
    result = concordance_score(signals)
    assert result["confidence"] == 1.0
    assert result["source_count"] == 3
    assert result["agreeing_count"] == 3


def test_concordance_score_partial_agreement():
    signals = {
        "reddit": [10.0, 20.0],   # up
        "github": [200.0, 100.0], # down
        "npm":    [1000.0, 2000.0], # up
    }
    result = concordance_score(signals)
    assert result["confidence"] == pytest.approx(2 / 3, rel=1e-4)
    assert result["source_count"] == 3
    assert result["agreeing_count"] == 2


def test_concordance_score_returns_all_keys():
    signals = {
        "a": [1.0, 2.0],
        "b": [3.0, 4.0],
        "c": [5.0, 6.0],
    }
    result = concordance_score(signals)
    assert "confidence" in result
    assert "source_count" in result
    assert "agreeing_count" in result
