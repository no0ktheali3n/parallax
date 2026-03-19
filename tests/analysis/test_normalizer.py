import math

import pytest

from parallax.analysis.normalizer import (
    log_then_percentile,
    log_transform,
    normalize_to_range,
    percentile_rank,
    zscore_normalize,
)


# ── zscore_normalize ──────────────────────────────────────────────────────────

def test_zscore_empty():
    assert zscore_normalize([]) == []


def test_zscore_single_value():
    assert zscore_normalize([42.0]) == [50.0]


def test_zscore_constant_series():
    assert zscore_normalize([5.0, 5.0, 5.0]) == [50.0, 50.0, 50.0]


def test_zscore_output_in_range():
    values = [1.0, 2.0, 3.0, 100.0, -5.0]
    result = zscore_normalize(values)
    assert all(0.0 <= v <= 100.0 for v in result)


def test_zscore_median_near_50():
    # Symmetric series — middle value should be near 50
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    result = zscore_normalize(values)
    assert abs(result[2] - 50.0) < 1.0


def test_zscore_preserves_order():
    values = [10.0, 20.0, 30.0]
    result = zscore_normalize(values)
    assert result[0] < result[1] < result[2]


def test_zscore_all_finite():
    values = [0.0, 1.0, 1000.0, -500.0]
    for v in zscore_normalize(values):
        assert math.isfinite(v)


# ── percentile_rank ───────────────────────────────────────────────────────────

def test_percentile_empty():
    assert percentile_rank([]) == []


def test_percentile_single():
    assert percentile_rank([99.0]) == [50.0]


def test_percentile_two_values():
    result = percentile_rank([1.0, 2.0])
    assert result[0] < result[1]
    assert result[0] == 0.0
    assert result[1] == 100.0


def test_percentile_output_in_range():
    values = [5.0, 1.0, 3.0, 7.0, 2.0]
    result = percentile_rank(values)
    assert all(0.0 <= v <= 100.0 for v in result)


def test_percentile_preserves_order():
    values = [10.0, 20.0, 30.0, 40.0]
    result = percentile_rank(values)
    assert result == sorted(result)


def test_percentile_ties_same_rank():
    result = percentile_rank([5.0, 5.0, 5.0])
    assert result[0] == result[1] == result[2]


# ── log_transform ─────────────────────────────────────────────────────────────

def test_log_transform_zero():
    assert log_transform([0.0]) == [0.0]


def test_log_transform_positive():
    result = log_transform([1.0])
    assert abs(result[0] - math.log1p(1.0)) < 1e-9


def test_log_transform_negative_clamped_to_zero():
    result = log_transform([-100.0])
    assert result[0] == 0.0


def test_log_transform_preserves_order():
    values = [0.0, 1.0, 10.0, 100.0]
    result = log_transform(values)
    assert result == sorted(result)


# ── normalize_to_range ────────────────────────────────────────────────────────

def test_normalize_to_range_empty():
    assert normalize_to_range([]) == []


def test_normalize_to_range_constant():
    result = normalize_to_range([7.0, 7.0, 7.0])
    assert result == [50.0, 50.0, 50.0]


def test_normalize_to_range_min_max():
    result = normalize_to_range([0.0, 50.0, 100.0])
    assert result[0] == 0.0
    assert result[2] == 100.0
    assert result[1] == 50.0


def test_normalize_to_range_custom_bounds():
    result = normalize_to_range([0.0, 10.0], low=10.0, high=20.0)
    assert result[0] == 10.0
    assert result[1] == 20.0


# ── log_then_percentile ───────────────────────────────────────────────────────

def test_log_then_percentile_output_range():
    values = [1.0, 10.0, 100.0, 1000.0]
    result = log_then_percentile(values)
    assert all(0.0 <= v <= 100.0 for v in result)


def test_log_then_percentile_preserves_order():
    values = [1.0, 10.0, 100.0]
    result = log_then_percentile(values)
    assert result == sorted(result)
