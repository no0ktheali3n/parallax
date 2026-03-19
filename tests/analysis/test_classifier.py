import pytest

from parallax.analysis.classifier import classify_trend


# ── Growth class ──────────────────────────────────────────────────────────────

def test_exploding():
    growth, _ = classify_trend(velocity=80.0, acceleration=55.0)
    assert growth == "exploding"


def test_exploding_boundary():
    # Exactly at threshold
    growth, _ = classify_trend(velocity=76.0, acceleration=51.0)
    assert growth == "exploding"


def test_declining():
    growth, _ = classify_trend(velocity=25.0, acceleration=40.0)
    assert growth == "declining"


def test_declining_boundary():
    growth, _ = classify_trend(velocity=29.9, acceleration=50.0)
    assert growth == "declining"


def test_peaked():
    growth, _ = classify_trend(velocity=60.0, acceleration=10.0)
    assert growth == "peaked"


def test_peaked_boundary():
    growth, _ = classify_trend(velocity=41.0, acceleration=19.9)
    assert growth == "peaked"


def test_regular_mid_range():
    growth, _ = classify_trend(velocity=50.0, acceleration=40.0)
    assert growth == "regular"


def test_regular_high_accel_below_exploding_velocity():
    # velocity not > 75 so not exploding
    growth, _ = classify_trend(velocity=70.0, acceleration=60.0)
    assert growth == "regular"


# ── Speed class ───────────────────────────────────────────────────────────────

def test_exponential():
    _, speed = classify_trend(velocity=50.0, acceleration=65.0)
    assert speed == "exponential"


def test_exponential_boundary():
    _, speed = classify_trend(velocity=50.0, acceleration=61.0)
    assert speed == "exponential"


def test_linear():
    _, speed = classify_trend(velocity=50.0, acceleration=40.0)
    assert speed == "linear"


def test_linear_boundary_low():
    _, speed = classify_trend(velocity=50.0, acceleration=21.0)
    assert speed == "linear"


def test_linear_boundary_high():
    _, speed = classify_trend(velocity=50.0, acceleration=60.0)
    assert speed == "linear"


def test_stationary():
    _, speed = classify_trend(velocity=50.0, acceleration=10.0)
    assert speed == "stationary"


def test_stationary_boundary():
    _, speed = classify_trend(velocity=50.0, acceleration=20.0)
    assert speed == "stationary"


# ── Combined output ───────────────────────────────────────────────────────────

def test_returns_tuple_of_two_strings():
    result = classify_trend(50.0, 40.0)
    assert isinstance(result, tuple)
    assert len(result) == 2
    assert all(isinstance(s, str) for s in result)


def test_growth_values_valid():
    valid_growth = {"exploding", "regular", "peaked", "declining"}
    for v in range(0, 101, 10):
        for a in range(0, 101, 10):
            g, _ = classify_trend(float(v), float(a))
            assert g in valid_growth, f"velocity={v}, accel={a} → unexpected growth {g!r}"


def test_speed_values_valid():
    valid_speed = {"exponential", "linear", "stationary"}
    for v in range(0, 101, 10):
        for a in range(0, 101, 10):
            _, s = classify_trend(float(v), float(a))
            assert s in valid_speed, f"velocity={v}, accel={a} → unexpected speed {s!r}"
