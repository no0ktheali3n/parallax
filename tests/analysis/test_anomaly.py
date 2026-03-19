"""Tests for the anomaly and breakout detection module."""
import pytest

from parallax.analysis.anomaly import compute_anomaly_score, compute_breakout_magnitude


# ── compute_anomaly_score ─────────────────────────────────────────────────────

def test_anomaly_empty_returns_50():
    assert compute_anomaly_score([]) == 50.0


def test_anomaly_single_value_returns_50():
    assert compute_anomaly_score([42.0]) == 50.0


def test_anomaly_constant_series_returns_50():
    signals = [10.0] * 20
    assert compute_anomaly_score(signals) == 50.0


def test_anomaly_value_at_mean_returns_50():
    # Last value equals mean of baseline
    baseline = [10.0, 10.0, 10.0, 10.0]
    signals = baseline + [10.0]
    assert compute_anomaly_score(signals) == 50.0


def test_anomaly_positive_spike_above_50():
    # Baseline ~10, latest is a huge spike
    baseline = [10.0] * 20
    spike = baseline + [100.0]
    score = compute_anomaly_score(spike)
    assert score > 50.0


def test_anomaly_negative_spike_below_50():
    baseline = [100.0] * 20
    drop = baseline + [0.0]
    score = compute_anomaly_score(drop)
    assert score < 50.0


def test_anomaly_returns_in_0_to_100():
    # Extreme positive spike
    signals = [1.0] * 50 + [1_000_000.0]
    score = compute_anomaly_score(signals)
    assert 0.0 <= score <= 100.0

    # Extreme negative spike
    signals2 = [1_000_000.0] * 50 + [0.0]
    score2 = compute_anomaly_score(signals2)
    assert 0.0 <= score2 <= 100.0


def test_anomaly_extreme_positive_spike_near_100():
    baseline = [0.0] * 50
    signals = baseline + [1_000_000.0]
    score = compute_anomaly_score(signals)
    assert score == 100.0


def test_anomaly_extreme_negative_spike_near_0():
    baseline = [1_000_000.0] * 50
    signals = baseline + [0.0]
    score = compute_anomaly_score(signals)
    assert score == 0.0


def test_anomaly_uses_window():
    # Long history of 100, recent history of 10 (baseline becomes the last 90)
    old = [100.0] * 10
    recent_baseline = [10.0] * 90
    latest = [50.0]
    signals = old + recent_baseline + latest
    # baseline window=90 → mean ≈ 10, latest=50 → positive z
    score = compute_anomaly_score(signals, window=90)
    assert score > 50.0


def test_anomaly_two_values_no_spike():
    # [10, 10] → no anomaly
    assert compute_anomaly_score([10.0, 10.0]) == 50.0


# ── compute_breakout_magnitude ────────────────────────────────────────────────

def test_breakout_empty_returns_0():
    assert compute_breakout_magnitude([]) == 0.0


def test_breakout_constant_returns_0():
    assert compute_breakout_magnitude([5.0] * 10) == 0.0


def test_breakout_positive_spike_nonzero():
    baseline = [10.0] * 20
    signals = baseline + [100.0]
    assert compute_breakout_magnitude(signals) > 0.0


def test_breakout_negative_spike_also_nonzero():
    baseline = [100.0] * 20
    signals = baseline + [0.0]
    assert compute_breakout_magnitude(signals) > 0.0


def test_breakout_clamped_to_100():
    baseline = [0.0] * 50
    signals = baseline + [1_000_000.0]
    assert compute_breakout_magnitude(signals) == 100.0


def test_breakout_returns_in_0_to_100():
    import random
    random.seed(42)
    signals = [random.gauss(50, 10) for _ in range(50)] + [200.0]
    score = compute_breakout_magnitude(signals)
    assert 0.0 <= score <= 100.0
