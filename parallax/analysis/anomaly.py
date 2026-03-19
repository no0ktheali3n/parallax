"""
Anomaly and breakout detection.

Detects unusual spikes or drops in a signal series using z-score statistics.
Returns a score in [0.0, 100.0]:
  - 50 = latest value is at the mean (no anomaly)
  - >50 = positive spike (breakout)
  - <50 = negative spike (drop)
  - 100 / 0 = extreme positive / negative anomaly
"""
from __future__ import annotations

from statistics import mean, stdev


def _safe_stdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    try:
        return stdev(values)
    except Exception:
        return 0.0


def compute_anomaly_score(
    signals: list[float],
    window: int = 90,
) -> float:
    """
    Z-score of the latest value compared to the rolling baseline window.

    Maps z-score to [0, 100]:
      z = (latest - baseline_mean) / baseline_std
      score = clamp(50 + z * 10, 0, 100)

    A z-score of +5 ≈ score 100 (extreme positive breakout).
    A z-score of -5 ≈ score 0 (extreme negative drop).

    Returns 50.0 when:
      - fewer than 2 values are present (no baseline)
      - baseline std is effectively zero (constant series)
    """
    if len(signals) < 2:
        return 50.0

    latest = signals[-1]
    baseline = signals[-window:-1] if len(signals) > window else signals[:-1]

    if not baseline:
        return 50.0

    baseline_mean = mean(baseline)
    baseline_std = _safe_stdev(baseline)

    if baseline_std < 1e-9:
        # Constant baseline: any deviation is a maximal anomaly
        if latest > baseline_mean + 1e-9:
            return 100.0
        if latest < baseline_mean - 1e-9:
            return 0.0
        return 50.0

    z = (latest - baseline_mean) / baseline_std
    score = 50.0 + z * 10.0
    return max(0.0, min(100.0, score))


def compute_breakout_magnitude(
    signals: list[float],
    window: int = 90,
) -> float:
    """
    Absolute z-score magnitude: how far is the latest value from baseline?

    Returns 0-100 where 100 = extreme deviation in either direction.
    Useful for detecting *any* anomaly regardless of direction.
    """
    if len(signals) < 2:
        return 0.0

    latest = signals[-1]
    baseline = signals[-window:-1] if len(signals) > window else signals[:-1]

    if not baseline:
        return 0.0

    baseline_mean = mean(baseline)
    baseline_std = _safe_stdev(baseline)

    if baseline_std < 1e-9:
        # Constant baseline: any deviation is a maximal breakout
        return 100.0 if abs(latest - baseline_mean) > 1e-9 else 0.0

    z_abs = abs(latest - baseline_mean) / baseline_std
    return min(100.0, z_abs * 20.0)  # z=5 → 100
