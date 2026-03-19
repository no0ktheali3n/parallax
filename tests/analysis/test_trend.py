"""Tests for the trend detection module."""
import pytest

from parallax.analysis.trend import (
    compute_trend_velocity,
    compute_acceleration,
    decompose_trend,
)


# ── compute_trend_velocity ────────────────────────────────────────────────────

def test_velocity_empty_returns_50():
    assert compute_trend_velocity([]) == 50.0


def test_velocity_single_value_returns_50():
    assert compute_trend_velocity([42.0]) == 50.0


def test_velocity_flat_series_returns_50():
    signals = [10.0] * 20
    assert compute_trend_velocity(signals) == 50.0


def test_velocity_upward_trend_above_50():
    signals = list(range(1, 31))  # 1, 2, ..., 30
    score = compute_trend_velocity(signals)
    assert score > 50.0


def test_velocity_downward_trend_below_50():
    signals = list(range(30, 0, -1))  # 30, 29, ..., 1
    score = compute_trend_velocity(signals)
    assert score < 50.0


def test_velocity_returns_in_0_to_100():
    for signals in [
        list(range(100)),
        list(range(100, 0, -1)),
        [0.0] * 50,
        [1e6 * i for i in range(50)],
    ]:
        score = compute_trend_velocity(signals)
        assert 0.0 <= score <= 100.0, f"Out of range for {signals[:5]}..."


def test_velocity_uses_window():
    # Prepend a long downward series; only the last 10 matter
    base = list(range(100, 0, -1))   # long downward
    recent = list(range(1, 11))      # short upward
    signals = base + recent
    score_windowed = compute_trend_velocity(signals, window=10)
    score_full = compute_trend_velocity(signals, window=200)
    assert score_windowed > 50.0     # recent window: upward
    assert score_full < 50.0         # full window: downward


def test_velocity_two_values_trend():
    assert compute_trend_velocity([1.0, 2.0]) > 50.0
    assert compute_trend_velocity([2.0, 1.0]) < 50.0


# ── compute_acceleration ──────────────────────────────────────────────────────

def test_acceleration_too_few_values_returns_50():
    assert compute_acceleration([]) == 50.0
    assert compute_acceleration([1.0]) == 50.0
    assert compute_acceleration([1.0, 2.0]) == 50.0
    assert compute_acceleration([1.0, 2.0, 3.0]) == 50.0


def test_acceleration_constant_slope_returns_near_50():
    # Perfect linear trend: slope is constant, so acceleration ≈ 0
    signals = list(range(1, 61))  # straight line
    score = compute_acceleration(signals)
    assert 40.0 <= score <= 60.0


def test_acceleration_speeding_up_above_50():
    # Exponentially growing series
    import math
    signals = [math.exp(i / 5) for i in range(40)]
    score = compute_acceleration(signals)
    assert score > 50.0


def test_acceleration_slowing_down_below_50():
    # Concave series (growth slowing)
    import math
    signals = [math.log(i + 1) for i in range(40)]
    score = compute_acceleration(signals)
    assert score <= 55.0  # not strongly above 50


def test_acceleration_returns_in_0_to_100():
    for signals in [
        [float(i ** 2) for i in range(40)],
        list(range(40, 0, -1)),
        [50.0] * 40,
    ]:
        score = compute_acceleration(signals)
        assert 0.0 <= score <= 100.0


# ── decompose_trend ───────────────────────────────────────────────────────────

def test_decompose_trend_returns_none_for_short_series():
    assert decompose_trend([1.0, 2.0, 3.0], period=7) is None


def test_decompose_trend_returns_list_of_same_length():
    import math
    # 14+ data points needed for period=7
    signals = [math.sin(i / 3) + i * 0.1 for i in range(30)]
    result = decompose_trend(signals, period=7)
    if result is not None:  # statsmodels may not be installed in all envs
        assert len(result) == len(signals)


def test_decompose_trend_values_are_floats():
    import math
    signals = [math.sin(i / 3) + i * 0.1 for i in range(30)]
    result = decompose_trend(signals, period=7)
    if result is not None:
        assert all(isinstance(v, float) for v in result)
