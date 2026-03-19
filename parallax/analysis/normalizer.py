"""
Signal normalization utilities.

All functions return values in [0.0, 100.0] unless noted.
Edge cases (empty list, constant series, single value) return safe defaults.
"""
import math
from statistics import mean, stdev


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def _normal_cdf(z: float) -> float:
    """CDF of the standard normal distribution via math.erf."""
    return (1.0 + math.erf(z / math.sqrt(2.0))) / 2.0


def zscore_normalize(values: list[float]) -> list[float]:
    """
    Convert each value to a z-score then to a percentile (0-100).
    Returns 50.0 for all values if the series is constant or has < 2 points.
    """
    if not values:
        return []
    if len(values) == 1:
        return [50.0]

    m = mean(values)
    try:
        s = stdev(values)  # sample std
    except Exception:
        return [50.0] * len(values)

    if s == 0.0:
        return [50.0] * len(values)

    return [_clamp(_normal_cdf((x - m) / s) * 100.0) for x in values]


def percentile_rank(values: list[float]) -> list[float]:
    """
    Rank-based normalization: each value gets its fractional percentile rank (0-100).
    Ties receive the midpoint rank.
    """
    if not values:
        return []
    n = len(values)
    if n == 1:
        return [50.0]

    sorted_vals = sorted(values)
    result: list[float] = []
    for x in values:
        lower = sum(1 for v in sorted_vals if v < x)
        upper = sum(1 for v in sorted_vals if v <= x) - 1
        rank = (lower + upper) / 2.0
        pct = (rank / (n - 1)) * 100.0
        result.append(_clamp(pct))
    return result


def log_transform(values: list[float]) -> list[float]:
    """Apply log(x + 1) to handle zeros and right-skewed data. Returns raw log values."""
    return [math.log1p(max(0.0, x)) for x in values]


def normalize_to_range(
    values: list[float], low: float = 0.0, high: float = 100.0
) -> list[float]:
    """Min-max normalize to [low, high]. Returns midpoint for constant series."""
    if not values:
        return []
    min_v = min(values)
    max_v = max(values)
    if max_v == min_v:
        mid = (low + high) / 2.0
        return [mid] * len(values)
    span = max_v - min_v
    return [low + (x - min_v) / span * (high - low) for x in values]


def log_then_percentile(values: list[float]) -> list[float]:
    """Log-transform then percentile-rank. Useful for heavy-tailed distributions."""
    return percentile_rank(log_transform(values))
