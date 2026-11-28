"""Attitude angles: radians from MAVLink, degrees for display.

MAVLink ATTITUDE gives roll, pitch and yaw in radians, using the aircraft
convention: roll is positive with the right wing down, pitch is positive with
the nose up, and yaw is measured clockwise from north in the range -pi to pi.
The code keeps radians and converts to degrees only for display.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class AttitudeDegrees:
    """Attitude in degrees, for display."""

    roll: float  # -180 to 180, positive with the right wing down
    pitch: float  # -90 to 90, positive with the nose up
    yaw: float  # heading, at least 0 and below 360, clockwise from north


def wrap_360(angle_deg: float) -> float:
    """Wrap an angle in degrees into the range [0, 360)."""
    wrapped = angle_deg % 360.0
    # For a tiny negative angle, float rounding makes % return exactly 360.0,
    # and -0.0 can pass through unchanged. Both point north, which is 0.
    if wrapped == 360.0 or wrapped == 0.0:
        return 0.0
    return wrapped


def attitude_degrees(
    roll_rad: float, pitch_rad: float, yaw_rad: float
) -> AttitudeDegrees:
    """Convert MAVLink ATTITUDE angles in radians to degrees, with yaw wrapped to [0, 360)."""
    return AttitudeDegrees(
        roll=math.degrees(roll_rad),
        pitch=math.degrees(pitch_rad),
        yaw=wrap_360(math.degrees(yaw_rad)),
    )
