"""
Cross-source signal validation.

Computes concordance confidence scores that measure how well independent
sources agree on the direction of a topic's trend. High confidence means
multiple unrelated data sources are all signalling the same thing.
"""
from __future__ import annotations

import statistics


def compute_confidence(
    topic_signals: dict[str, list[float]],
    min_sources: int = 3,
) -> float:
    """
    Measure cross-source directional concordance for a topic.

    Args:
        topic_signals: Mapping of source name → list of recent signal values
                       (oldest first). Needs at least 2 values per source to
                       determine direction.
        min_sources:   Minimum number of sources required to compute a
                       meaningful confidence score. Returns 0.0 if fewer
                       sources are present.

    Returns:
        Float in [0.0, 1.0]. Higher = stronger multi-source agreement.
        Returns 0.0 when there is insufficient data.
    """
    directions: list[int] = []

    for source, values in topic_signals.items():
        if not values or len(values) < 2:
            continue
        latest = values[-1]
        prior_mean = statistics.mean(values[:-1])
        directions.append(1 if latest > prior_mean else -1)

    if len(directions) < min_sources:
        return 0.0

    majority = 1 if sum(directions) >= 0 else -1
    agreeing = sum(1 for d in directions if d == majority)
    return round(agreeing / len(directions), 4)


def concordance_score(
    topic_signals: dict[str, list[float]],
    min_sources: int = 3,
) -> dict[str, float]:
    """
    Extended concordance report with per-source direction breakdown.

    Returns a dict with:
        confidence:      overall concordance (0-1)
        source_count:    number of sources with sufficient data
        agreeing_count:  number of sources pointing in majority direction
    """
    directions: dict[str, int] = {}

    for source, values in topic_signals.items():
        if not values or len(values) < 2:
            continue
        latest = values[-1]
        prior_mean = statistics.mean(values[:-1])
        directions[source] = 1 if latest > prior_mean else -1

    source_count = len(directions)
    if source_count < min_sources:
        return {"confidence": 0.0, "source_count": source_count, "agreeing_count": 0}

    majority = 1 if sum(directions.values()) >= 0 else -1
    agreeing = sum(1 for d in directions.values() if d == majority)
    confidence = round(agreeing / source_count, 4)

    return {
        "confidence": confidence,
        "source_count": source_count,
        "agreeing_count": agreeing,
    }
