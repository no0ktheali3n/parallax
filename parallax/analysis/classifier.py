"""
Trend classification from velocity and acceleration component scores (each 0-100).
"""


def classify_trend(velocity: float, acceleration: float) -> tuple[str, str]:
    """
    Classify a topic's trend from its velocity and acceleration scores.

    Returns (growth_class, speed_class).

    growth_class:
        "exploding"  velocity > 75 and acceleration > 50
        "peaked"     velocity > 40 and acceleration < 20
        "declining"  velocity < 30
        "regular"    everything else

    speed_class:
        "exponential"  acceleration > 60
        "linear"       20 < acceleration <= 60
        "stationary"   acceleration <= 20
    """
    # Growth classification
    if velocity > 75 and acceleration > 50:
        growth = "exploding"
    elif velocity < 30:
        growth = "declining"
    elif velocity > 40 and acceleration < 20:
        growth = "peaked"
    else:
        growth = "regular"

    # Speed classification
    if acceleration > 60:
        speed = "exponential"
    elif acceleration > 20:
        speed = "linear"
    else:
        speed = "stationary"

    return growth, speed
