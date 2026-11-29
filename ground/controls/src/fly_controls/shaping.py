"""From a raw stick position to an RC channel value.

A joystick axis reads -1 to 1. Before it becomes an RC channel value (PWM, 1000 to
2000 microseconds, 1500 centered) it can be inverted and get:

- a deadband: a small zone around the center that reads exactly 0, so a stick at
  rest does not make the plane drift;
- expo: less movement near the center for fine control, full movement at the ends.
"""

from __future__ import annotations

import math

PWM_MIN = 1000
PWM_CENTER = 1500
PWM_MAX = 2000


def deadband(value: float, width: float) -> float:
    """0 inside -width to width, then rising smoothly to 1, so there is no jump."""
    if width <= 0:
        return value
    size = abs(value)
    if size <= width:
        return 0.0
    return math.copysign((size - width) / (1.0 - width), value)


def expo(value: float, amount: float) -> float:
    """A blend of straight and cubic: 0 is straight, 1 is fully cubic. -1, 0 and 1 stay."""
    return (1.0 - amount) * value + amount * value**3


def shape(
    raw: float,
    *,
    invert: bool = False,
    deadband_width: float = 0.0,
    expo_amount: float = 0.0,
) -> float:
    """A raw axis reading, limited to -1 to 1, inverted, with deadband, then expo."""
    value = raw if math.isfinite(raw) else 0.0
    value = max(-1.0, min(1.0, value))
    if invert:
        value = -value
    return expo(deadband(value, deadband_width), expo_amount)


def to_pwm(value: float) -> int:
    """-1 to 1 as PWM: 1000 to 2000, 1500 centered."""
    value = max(-1.0, min(1.0, value))
    return round(PWM_CENTER + value * (PWM_MAX - PWM_CENTER))
