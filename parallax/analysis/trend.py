"""
Trend detection: velocity, acceleration, and STL decomposition.

All public functions return scores in [0.0, 100.0]:
  50  = no trend (flat)
  >50 = positive / accelerating
  <50 = negative / decelerating
"""
from __future__ import annotations

import math
from statistics import mean, stdev
from typing import Optional


def _safe_stdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    try:
        return stdev(values)
    except Exception:
        return 0.0


def _ols_slope(xs: list[float], ys: list[float]) -> float:
    """Ordinary-least-squares slope (rise-over-run)."""
    n = len(xs)
    if n < 2:
        return 0.0
    x_mean = mean(xs)
    y_mean = mean(ys)
    num = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    denom = sum((x - x_mean) ** 2 for x in xs)
    return num / denom if denom != 0.0 else 0.0


def _slope_to_score(slope: float, series_std: float) -> float:
    """
    Map a raw OLS slope to [0, 100], centred at 50 (flat trend).

    Normalises by the series std so that the score is scale-invariant.
    One std-per-step shift ≈ ±25 points; anything beyond ±2 std/step is
    clamped to [0, 100].
    """
    if series_std < 1e-9:
        return 50.0
    relative = slope / series_std          # slope expressed in stdev units / step
    score = 50.0 + relative * 25.0
    return max(0.0, min(100.0, score))


def compute_trend_velocity(signals: list[float], window: int = 90) -> float:
    """
    Linear regression slope over the most recent ``window`` values.

    Returns a score in [0.0, 100.0]:
      - 50 = flat
      - >50 = upward trend
      - <50 = downward trend
    Returns 50.0 for insufficient data.
    """
    if len(signals) < 2:
        return 50.0

    series = signals[-window:]
    xs = list(range(len(series)))
    slope = _ols_slope(xs, series)
    return _slope_to_score(slope, _safe_stdev(series))


def compute_acceleration(
    signals: list[float],
    window_short: int = 30,
) -> float:
    """
    Second derivative of the signal: slope-of-slope.

    Compares the OLS slope of the recent half-window against the older half.
    Returns a score in [0.0, 100.0]:
      - 50 = constant velocity (no acceleration)
      - >50 = trend is speeding up
      - <50 = trend is slowing down / reversing
    Returns 50.0 for insufficient data.
    """
    if len(signals) < 4:
        return 50.0

    half = max(2, window_short // 2)
    recent = signals[-half:]
    older = signals[-window_short:-half] if len(signals) >= window_short else signals[:-half]

    if len(older) < 2 or len(recent) < 2:
        return 50.0

    slope_recent = _ols_slope(list(range(len(recent))), recent)
    slope_older = _ols_slope(list(range(len(older))), older)

    acceleration = slope_recent - slope_older
    series_std = _safe_stdev(signals[-window_short:])
    return _slope_to_score(acceleration, series_std)


def decompose_trend(
    signals: list[float],
    period: int = 7,
) -> Optional[list[float]]:
    """
    STL decomposition via statsmodels — returns the trend component.

    Returns None if statsmodels is unavailable or data is insufficient.
    Requires at least 2 full periods of data.
    """
    if len(signals) < period * 2:
        return None

    try:
        from statsmodels.tsa.seasonal import STL  # lazy import

        result = STL(signals, period=period, robust=True).fit()
        return list(result.trend)
    except Exception:
        return None
