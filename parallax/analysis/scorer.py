"""
Composite opportunity scoring.

compute_composite:        weighted sum of component scores → 0-100
compute_confidence:       cross-source signal concordance → 0-1
build_component_scores:   derive all six components from raw signal history
"""
from __future__ import annotations

from collections import Counter


def compute_composite(
    components: dict[str, float],
    weights: dict[str, float],
) -> float:
    """
    Weighted sum of component scores.

    Components and weights must use the same keys.
    Missing components are skipped (not penalised).
    Returns composite score clamped to [0.0, 100.0].
    """
    score = sum(
        components[key] * weights[key]
        for key in weights
        if key in components
    )
    return round(min(max(score, 0.0), 100.0), 2)


def compute_confidence(
    topic_signals: dict[str, list[float]],
    min_sources: int = 3,
) -> float:
    """
    Cross-validation confidence: fraction of independent sources that agree
    on the direction of the most recent data point vs. prior mean.

    Returns 0.0–1.0. Requires at least min_sources sources with ≥2 values.
    """
    if len(topic_signals) < min_sources:
        return 0.0

    directions: list[int] = []
    for values in topic_signals.values():
        if len(values) < 2:
            continue
        prior_mean = sum(values[:-1]) / len(values[:-1])
        directions.append(1 if values[-1] > prior_mean else -1)

    if not directions:
        return 0.0

    counts = Counter(directions)
    majority = counts.most_common(1)[0][1]
    return majority / len(directions)


def build_component_scores(
    signal_history: list[float],
    texts: list[str] | None = None,
    competition_inverse: float = 50.0,
    volume_signals: list[float] | None = None,
) -> dict[str, float]:
    """
    Derive all six component scores from raw signal history.

    Args:
        signal_history:       Time-ordered list of aggregated signal values.
        texts:                Text snippets for VADER sentiment analysis.
        competition_inverse:  Pre-computed competition score (0-100, higher = less crowded).
        volume_signals:       Values used for volume_significance (defaults to signal_history).

    Returns a dict with keys matching the default scoring weight keys.
    """
    from parallax.analysis.trend import compute_trend_velocity, compute_acceleration
    from parallax.analysis.anomaly import compute_anomaly_score
    from parallax.analysis.sentiment import compute_sentiment_score
    from parallax.analysis.normalizer import log_then_percentile

    trend_velocity = compute_trend_velocity(signal_history)
    acceleration = compute_acceleration(signal_history)
    anomaly_score = compute_anomaly_score(signal_history)
    sentiment_score = compute_sentiment_score(texts or [])

    vol_series = volume_signals if volume_signals is not None else signal_history
    if vol_series:
        percentiles = log_then_percentile(vol_series)
        volume_significance = percentiles[-1] if percentiles else 50.0
    else:
        volume_significance = 50.0

    return {
        "trend_velocity": trend_velocity,
        "acceleration": acceleration,
        "volume_significance": volume_significance,
        "anomaly_score": anomaly_score,
        "sentiment_score": sentiment_score,
        "competition_inverse": competition_inverse,
    }
