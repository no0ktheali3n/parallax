"""
Sentiment aggregation using VADER.

Aggregates VADER compound scores from social/news text and maps to [0, 100]:
  0   = maximally negative
  50  = neutral
  100 = maximally positive
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def _analyzer():
    """Lazy-load VADER SentimentIntensityAnalyzer (downloads lexicon once)."""
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    return SentimentIntensityAnalyzer()


def _compound_to_score(compound: float) -> float:
    """Map VADER compound [-1, 1] → [0, 100]."""
    return (compound + 1.0) * 50.0


def score_text(text: str) -> float:
    """
    VADER sentiment score for a single piece of text.
    Returns a value in [0.0, 100.0].
    """
    if not text or not text.strip():
        return 50.0
    compound = _analyzer().polarity_scores(text)["compound"]
    return _compound_to_score(compound)


def compute_sentiment_score(texts: list[str]) -> float:
    """
    Average VADER sentiment across a list of text snippets.

    Empty or whitespace-only strings are excluded.
    Returns 50.0 (neutral) when no valid texts are provided.
    Returns a value in [0.0, 100.0].
    """
    valid = [t for t in texts if t and t.strip()]
    if not valid:
        return 50.0

    scores = [score_text(t) for t in valid]
    return sum(scores) / len(scores)


def aggregate_sentiment(
    social_signals: dict[str, list[str]],
    source_weights: dict[str, float] | None = None,
) -> float:
    """
    Weighted average sentiment across multiple text sources.

    Args:
        social_signals:  Mapping of source name → list of text snippets.
        source_weights:  Optional per-source weight. Defaults to equal weight.

    Returns a value in [0.0, 100.0]. Returns 50.0 if no text is available.
    """
    if not social_signals:
        return 50.0

    # Default to equal weights
    if source_weights is None:
        source_weights = {src: 1.0 for src in social_signals}

    total_weight = 0.0
    weighted_sum = 0.0

    for source, texts in social_signals.items():
        if not texts:
            continue
        weight = source_weights.get(source, 1.0)
        score = compute_sentiment_score(texts)
        weighted_sum += score * weight
        total_weight += weight

    if total_weight == 0.0:
        return 50.0

    return weighted_sum / total_weight
