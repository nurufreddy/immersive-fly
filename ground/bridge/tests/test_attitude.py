import math

import pytest

from fly_bridge.attitude import attitude_degrees, wrap_360


@pytest.mark.parametrize(
    ("angle", "expected"),
    [
        (0.0, 0.0),
        (90.0, 90.0),
        (359.5, 359.5),
        (360.0, 0.0),
        (725.0, 5.0),
        (-90.0, 270.0),
        (-180.0, 180.0),
        (-360.0, 0.0),
    ],
)
def test_wrap_360_examples(angle, expected):
    assert wrap_360(angle) == pytest.approx(expected)


def test_wrap_360_tiny_negative_angle_is_zero_not_360():
    # Plain % gives exactly 360.0 here because of float rounding.
    assert -1e-15 % 360.0 == 360.0
    assert wrap_360(-1e-15) == 0.0


def test_wrap_360_negative_zero_is_positive_zero():
    result = wrap_360(-0.0)
    assert result == 0.0
    assert math.copysign(1.0, result) == 1.0


def test_wrap_360_nan_stays_nan():
    assert math.isnan(wrap_360(math.nan))


def test_wrap_360_always_in_range():
    for step in range(-3600, 3601):
        for nudge in (-1e-12, 0.0, 1e-12):
            assert 0.0 <= wrap_360(step * 0.5 + nudge) < 360.0


def test_attitude_degrees_converts_roll_pitch_and_wraps_yaw():
    att = attitude_degrees(math.radians(10.0), math.radians(-5.0), math.radians(-10.0))
    assert att.roll == pytest.approx(10.0)
    assert att.pitch == pytest.approx(-5.0)
    assert att.yaw == pytest.approx(350.0)


@pytest.mark.parametrize(
    ("yaw_rad", "expected_deg"),
    [
        (0.0, 0.0),
        (math.pi / 2, 90.0),
        (-math.pi / 2, 270.0),
        (math.pi, 180.0),
        (-math.pi, 180.0),
        (-0.1, 354.2704220486918),
        (-1e-17, 0.0),
    ],
)
def test_attitude_degrees_yaw_from_mavlink_range(yaw_rad, expected_deg):
    # MAVLink ATTITUDE sends yaw from -pi to pi.
    assert attitude_degrees(0.0, 0.0, yaw_rad).yaw == pytest.approx(expected_deg)
