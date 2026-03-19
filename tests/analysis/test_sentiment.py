"""Tests for the sentiment aggregation module."""
import pytest

from parallax.analysis.sentiment import (
    score_text,
    compute_sentiment_score,
    aggregate_sentiment,
)


# ── score_text ────────────────────────────────────────────────────────────────

def test_score_text_empty_returns_50():
    assert score_text("") == 50.0
    assert score_text("   ") == 50.0


def test_score_text_positive():
    score = score_text("This is an amazing, fantastic breakthrough!")
    assert score > 50.0


def test_score_text_negative():
    score = score_text("This is terrible, awful, and completely broken.")
    assert score < 50.0


def test_score_text_neutral():
    score = score_text("The library was updated to version 2.0.")
    # Neutral text should be close to 50
    assert 30.0 <= score <= 70.0


def test_score_text_returns_in_0_to_100():
    for text in [
        "Amazing! Incredible! Best thing ever!",
        "Terrible disaster, catastrophic failure.",
        "Nothing happened today.",
    ]:
        assert 0.0 <= score_text(text) <= 100.0


# ── compute_sentiment_score ───────────────────────────────────────────────────

def test_sentiment_empty_list_returns_50():
    assert compute_sentiment_score([]) == 50.0


def test_sentiment_whitespace_only_returns_50():
    assert compute_sentiment_score(["", "  ", "\t"]) == 50.0


def test_sentiment_positive_texts():
    texts = [
        "Absolutely love this! Great work!",
        "Wonderful, excellent improvement.",
        "Best framework I've ever used.",
    ]
    assert compute_sentiment_score(texts) > 50.0


def test_sentiment_negative_texts():
    texts = [
        "Terrible implementation, full of bugs.",
        "Awful performance, completely broken.",
        "Worst library I've ever encountered.",
    ]
    assert compute_sentiment_score(texts) < 50.0


def test_sentiment_mixed_tends_toward_neutral():
    texts = [
        "This is great!",
        "This is terrible!",
    ]
    score = compute_sentiment_score(texts)
    assert 30.0 <= score <= 70.0


def test_sentiment_returns_in_0_to_100():
    texts = ["Incredible!", "Horrible!", "Neutral update."]
    assert 0.0 <= compute_sentiment_score(texts) <= 100.0


def test_sentiment_single_text():
    score = compute_sentiment_score(["Great progress on the new feature."])
    assert 0.0 <= score <= 100.0


def test_sentiment_filters_empty_strings():
    # Mix of valid and empty; result should be same as non-empty only
    texts_clean = ["Great work!", "Excellent!"]
    texts_with_blanks = ["Great work!", "", "Excellent!", "  "]
    assert compute_sentiment_score(texts_clean) == compute_sentiment_score(texts_with_blanks)


# ── aggregate_sentiment ───────────────────────────────────────────────────────

def test_aggregate_empty_sources_returns_50():
    assert aggregate_sentiment({}) == 50.0


def test_aggregate_empty_text_lists_returns_50():
    assert aggregate_sentiment({"reddit": [], "hn": []}) == 50.0


def test_aggregate_single_source():
    signals = {"reddit": ["This is amazing!", "Great results."]}
    score = aggregate_sentiment(signals)
    assert score > 50.0


def test_aggregate_equal_weights_by_default():
    pos_texts = ["Amazing!", "Wonderful!", "Excellent!"]
    neg_texts = ["Terrible!", "Awful!", "Horrible!"]
    signals = {"source_a": pos_texts, "source_b": neg_texts}
    score = aggregate_sentiment(signals)
    # Equal weight → average of positive and negative ≈ 50
    assert 30.0 <= score <= 70.0


def test_aggregate_custom_weights():
    pos_texts = ["Amazing!", "Wonderful!"]
    neg_texts = ["Terrible!", "Awful!"]
    signals = {"positive_source": pos_texts, "negative_source": neg_texts}
    # Weight positive source 3x more
    weights = {"positive_source": 3.0, "negative_source": 1.0}
    score = aggregate_sentiment(signals, source_weights=weights)
    assert score > 50.0  # positive dominates


def test_aggregate_returns_in_0_to_100():
    signals = {
        "reddit": ["Love it!", "Hate it!"],
        "hn": ["Interesting project."],
        "newsapi": ["Mixed results reported."],
    }
    assert 0.0 <= aggregate_sentiment(signals) <= 100.0
