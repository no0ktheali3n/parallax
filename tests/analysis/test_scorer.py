import pytest

from parallax.analysis.scorer import compute_composite, compute_confidence

DEFAULT_WEIGHTS = {
    "trend_velocity": 0.25,
    "acceleration": 0.20,
    "volume_significance": 0.15,
    "anomaly_score": 0.15,
    "sentiment_score": 0.15,
    "competition_inverse": 0.10,
}

FULL_COMPONENTS = {
    "trend_velocity": 80.0,
    "acceleration": 60.0,
    "volume_significance": 70.0,
    "anomaly_score": 50.0,
    "sentiment_score": 55.0,
    "competition_inverse": 40.0,
}


# ── compute_composite ─────────────────────────────────────────────────────────

def test_composite_with_full_components():
    score = compute_composite(FULL_COMPONENTS, DEFAULT_WEIGHTS)
    expected = round(
        80 * 0.25 + 60 * 0.20 + 70 * 0.15 + 50 * 0.15 + 55 * 0.15 + 40 * 0.10, 2
    )
    assert score == expected


def test_composite_all_100_returns_100():
    components = {k: 100.0 for k in DEFAULT_WEIGHTS}
    assert compute_composite(components, DEFAULT_WEIGHTS) == 100.0


def test_composite_all_zero_returns_zero():
    components = {k: 0.0 for k in DEFAULT_WEIGHTS}
    assert compute_composite(components, DEFAULT_WEIGHTS) == 0.0


def test_composite_clamped_above_100():
    # Even if components exceed 100 (shouldn't happen, but defensive)
    components = {k: 200.0 for k in DEFAULT_WEIGHTS}
    assert compute_composite(components, DEFAULT_WEIGHTS) == 100.0


def test_composite_clamped_below_zero():
    components = {k: -50.0 for k in DEFAULT_WEIGHTS}
    assert compute_composite(components, DEFAULT_WEIGHTS) == 0.0


def test_composite_missing_components_skipped():
    # Only provide 3 of 6 components
    partial = {
        "trend_velocity": 100.0,
        "acceleration": 100.0,
        "volume_significance": 100.0,
    }
    score = compute_composite(partial, DEFAULT_WEIGHTS)
    expected = round(100 * 0.25 + 100 * 0.20 + 100 * 0.15, 2)
    assert score == expected


def test_composite_empty_components_returns_zero():
    assert compute_composite({}, DEFAULT_WEIGHTS) == 0.0


def test_composite_returns_two_decimal_places():
    components = {k: 33.333 for k in DEFAULT_WEIGHTS}
    score = compute_composite(components, DEFAULT_WEIGHTS)
    assert score == round(score, 2)


# ── compute_confidence ────────────────────────────────────────────────────────

def test_confidence_below_min_sources():
    signals = {
        "source_a": [1.0, 2.0, 3.0],
        "source_b": [1.0, 2.0, 3.0],
    }
    assert compute_confidence(signals, min_sources=3) == 0.0


def test_confidence_full_agreement():
    # All sources trending up
    signals = {
        "source_a": [1.0, 2.0, 5.0],
        "source_b": [2.0, 3.0, 8.0],
        "source_c": [0.5, 1.0, 3.0],
    }
    conf = compute_confidence(signals)
    assert conf == 1.0


def test_confidence_full_disagreement():
    # 2 up, 1 down with min_sources=3
    signals = {
        "source_a": [1.0, 2.0, 5.0],
        "source_b": [1.0, 2.0, 5.0],
        "source_c": [10.0, 5.0, 1.0],  # trending down
    }
    conf = compute_confidence(signals)
    assert abs(conf - 2 / 3) < 1e-9


def test_confidence_returns_0_to_1():
    signals = {f"s{i}": [float(i), float(i + 1)] for i in range(5)}
    conf = compute_confidence(signals, min_sources=3)
    assert 0.0 <= conf <= 1.0


def test_confidence_skips_sources_with_single_value():
    signals = {
        "source_a": [5.0],  # only 1 value, skipped
        "source_b": [1.0, 2.0, 3.0],
        "source_c": [1.0, 2.0, 3.0],
        "source_d": [1.0, 2.0, 3.0],
    }
    conf = compute_confidence(signals, min_sources=3)
    # 3 sources with ≥2 values, all trending up → 1.0
    assert conf == 1.0


def test_confidence_empty_signals():
    assert compute_confidence({}) == 0.0
