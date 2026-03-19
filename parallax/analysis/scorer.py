"""
Composite opportunity scoring.

compute_composite: weighted sum of component scores → 0-100
compute_confidence: cross-source signal concordance → 0-1
"""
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
