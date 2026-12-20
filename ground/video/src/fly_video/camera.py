"""Where the simulated camera is and where it points, from the bridge's telemetry frames
(interfaces/telemetry.schema.json).

The camera points along the gimbal when the drone has one: its yaw from the nose and its
pitch from the horizon, held level (no roll) like the real gimbal. Without a gimbal it looks
straight out of the nose, with the drone's own pitch and roll. The headset's stand-in uses
the same rule (vr_app/Assets/Scripts/Core/StandIn.cs).

The telemetry has no position, so the drone's place comes from its ground speed and heading
(dead reckoning). The heading is not the track over the ground (wind blows the drone
sideways), so this is only good enough to move the picture.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fly_video.render import MIN_HEIGHT_M, Pose

# Telemetry older than this does not count. The simulated camera then says so in the
# picture instead of drawing a world it cannot see.
FRESH_S = 1.0
# A gap longer than this between two frames (a reconnect, a pause) moves the drone nowhere,
# like the headset's smoothing (Smoother.MaxStepS).
MAX_STEP_S = 0.25

TWO_PI = 2 * math.pi
HALF_PI = math.pi / 2


def wrap_two_pi(angle: float) -> float:
    """The same direction as a number from 0 up to 2 pi."""
    wrapped = math.fmod(angle, TWO_PI)
    if wrapped < 0:
        wrapped += TWO_PI
    return 0.0 if wrapped >= TWO_PI else wrapped


def wrap_pi(angle: float) -> float:
    """The same angle as a number from -pi to pi."""
    return math.remainder(angle, TWO_PI)


def clamp_pitch(angle: float) -> float:
    """A pitch held between straight down and straight up, -pi/2 to pi/2."""
    return max(-HALF_PI, min(HALF_PI, angle))


@dataclass(frozen=True)
class Aim:
    """Where the camera points, in radians."""

    yaw_rad: float  # clockwise from north, 0 up to 2 pi
    pitch_rad: float  # up from the horizon
    roll_rad: float  # right side down


def number(v) -> float | None:
    """`v` when it is a finite number, else None. Python's JSON reader accepts NaN and
    Infinity, and they must not get into a picture header (JSON has no such numbers)."""
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        return None
    return float(v)


def value(fields: dict, name: str) -> float | None:
    """A telemetry field's value as a number, or None when it is missing or unknown."""
    field = fields.get(name)
    return number(field.get("value")) if isinstance(field, dict) else None


def live(fields: dict, name: str) -> float | None:
    """A telemetry field's value when it is known and fresh (not stale), else None."""
    field = fields.get(name)
    if not isinstance(field, dict) or field.get("stale") is not False:
        return None
    return value(fields, name)


def vehicle_yaw(fields: dict) -> float | None:
    """Which way the nose points, clockwise from north: ATTITUDE's yaw, which is exact, or
    VFR_HUD's heading (whole degrees) when there is no yaw."""
    yaw = value(fields, "yaw_rad")
    return yaw if yaw is not None else value(fields, "heading_rad")


def aim_from(fields: dict) -> Aim | None:
    """Where the camera points, or None when the telemetry does not say which way the drone
    faces."""
    yaw = vehicle_yaw(fields)
    if yaw is None:
        return None
    gimbal_pitch = value(fields, "gimbal_pitch_rad")
    gimbal_yaw = value(fields, "gimbal_yaw_rad")
    if gimbal_pitch is not None and gimbal_yaw is not None:
        return Aim(wrap_two_pi(yaw + gimbal_yaw), clamp_pitch(gimbal_pitch), 0.0)
    pitch = value(fields, "pitch_rad")
    roll = value(fields, "roll_rad")
    return Aim(
        wrap_two_pi(yaw),
        clamp_pitch(pitch) if pitch is not None else 0.0,
        wrap_pi(roll) if roll is not None else 0.0,
    )


@dataclass(frozen=True)
class Snapshot:
    """What the simulated camera needs to take one picture."""

    pose: Pose
    aim: Aim
    telemetry_time_unix_s: float | None  # the telemetry frame it comes from


class TelemetryState:
    """The newest telemetry frame from the bridge, and the drone's place worked out from it.

    `update()` takes every frame as it arrives. `snapshot()` says where the camera is now,
    or None when there is no fresh telemetry; `reason()` then says why, for the picture.
    Times are this computer's monotonic clock, in seconds.
    """

    def __init__(self) -> None:
        self.connected = False  # the WebSocket to the bridge is open
        self.frames = 0
        self.north_m = 0.0
        self.east_m = 0.0
        self._frame: dict | None = None
        self._received_at: float | None = None
        self._last_bridge_time: float | None = None

    def update(self, frame: dict, now: float) -> None:
        if not isinstance(frame, dict) or frame.get("type") != "telemetry":
            return
        fields = frame.get("fields")
        if not isinstance(fields, dict):
            return
        bridge_time = number(frame.get("time_monotonic_s"))
        if bridge_time is not None and self._last_bridge_time is not None:
            self._advance(fields, bridge_time - self._last_bridge_time)
        self._last_bridge_time = bridge_time
        self._frame = frame
        self._received_at = now
        self.frames += 1

    def _advance(self, fields: dict, dt: float) -> None:
        speed = live(fields, "groundspeed_m_s")
        heading = vehicle_yaw(fields)
        if speed is None or heading is None or not 0 < dt <= MAX_STEP_S:
            return
        self.north_m += speed * math.cos(heading) * dt
        self.east_m += speed * math.sin(heading) * dt

    def age(self, now: float) -> float | None:
        """Seconds since the newest frame arrived, or None before the first."""
        return None if self._received_at is None else max(0.0, now - self._received_at)

    def snapshot(self, now: float) -> Snapshot | None:
        if self.reason(now) is not None:
            return None
        fields = self._frame["fields"]
        aim = aim_from(fields)
        height = value(fields, "altitude_rel_m")
        pose = Pose(
            north_m=self.north_m,
            east_m=self.east_m,
            height_m=max(MIN_HEIGHT_M, height if height is not None else 0.0),
            yaw_rad=aim.yaw_rad,
            pitch_rad=aim.pitch_rad,
            roll_rad=aim.roll_rad,
        )
        t = number(self._frame.get("time_unix_s"))
        return Snapshot(pose=pose, aim=aim, telemetry_time_unix_s=t)

    def reason(self, now: float) -> str | None:
        """Why there is no picture of the world, or None when there is one."""
        if self._frame is None:
            return "Waiting for telemetry from the bridge"
        age = self.age(now)
        if age is not None and age > FRESH_S:
            return "No telemetry from the bridge"
        link = self._frame.get("link")
        if not isinstance(link, dict) or link.get("lost") is not False:
            return "The bridge lost the link to the simulator"
        if aim_from(self._frame["fields"]) is None:
            return "The telemetry does not say which way the drone faces"
        return None
