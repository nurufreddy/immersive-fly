"""The normalized telemetry state, and the frames the bridge publishes.

TelemetryState takes records from the vehicle (see records.py) and keeps the
latest value of every field in SI units. frame() turns it into the message the
bridge sends over WebSocket. interfaces/telemetry.schema.json describes it.

Staleness: a field is stale when the message that carries it has not arrived for
more than STALE_AFTER_S. The HEARTBEAT fields (flight_mode, armed) use
LINK_LOST_AFTER_S instead: HEARTBEAT comes once per second, so a 1 s limit would
flag it stale between two beats. A stale field keeps its last value, so a
display can grey it out. A field that never arrived is null and stale, for example
the gimbal fields on a vehicle without a gimbal.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from pymavlink import mavutil

from fly_bridge.flight_mode import (
    is_autopilot_heartbeat_fields,
    vehicle_state_from_fields,
)

_MAV = mavutil.mavlink

FRAME_VERSION = 1
STALE_AFTER_S = 1.0
LINK_LOST_AFTER_S = 2.0
UINT16_MAX = 65535

VTOL_STATES = {
    _MAV.MAV_VTOL_STATE_UNDEFINED: "undefined",
    _MAV.MAV_VTOL_STATE_TRANSITION_TO_FW: "transition_to_fixed_wing",
    _MAV.MAV_VTOL_STATE_TRANSITION_TO_MC: "transition_to_multicopter",
    _MAV.MAV_VTOL_STATE_MC: "multicopter",
    _MAV.MAV_VTOL_STATE_FW: "fixed_wing",
}
LANDED_STATES = {
    _MAV.MAV_LANDED_STATE_UNDEFINED: "undefined",
    _MAV.MAV_LANDED_STATE_ON_GROUND: "on_ground",
    _MAV.MAV_LANDED_STATE_IN_AIR: "in_air",
    _MAV.MAV_LANDED_STATE_TAKEOFF: "takeoff",
    _MAV.MAV_LANDED_STATE_LANDING: "landing",
}


@dataclass(frozen=True)
class Field:
    name: str
    message: str  # the MAVLink message that carries it
    decimals: int | None = None  # rounding of float values in frames


FIELDS = (
    Field("roll_rad", "ATTITUDE", 5),
    Field("pitch_rad", "ATTITUDE", 5),
    Field("yaw_rad", "ATTITUDE", 5),
    Field("roll_rate_rad_s", "ATTITUDE", 4),
    Field("pitch_rate_rad_s", "ATTITUDE", 4),
    Field("yaw_rate_rad_s", "ATTITUDE", 4),
    Field("airspeed_m_s", "VFR_HUD", 3),
    Field("groundspeed_m_s", "VFR_HUD", 3),
    Field("climb_rate_m_s", "VFR_HUD", 3),
    Field("heading_rad", "VFR_HUD", 5),
    Field("throttle_percent", "VFR_HUD"),
    Field("altitude_rel_m", "GLOBAL_POSITION_INT", 3),
    Field("battery_voltage_v", "SYS_STATUS", 3),
    Field("battery_current_a", "SYS_STATUS", 2),
    Field("battery_remaining_percent", "SYS_STATUS"),
    Field("flight_mode", "HEARTBEAT"),
    Field("armed", "HEARTBEAT"),
    Field("vtol_state", "EXTENDED_SYS_STATE"),
    Field("landed_state", "EXTENDED_SYS_STATE"),
    Field("gimbal_pitch_rad", "GIMBAL_DEVICE_ATTITUDE_STATUS", 4),
    Field("gimbal_yaw_rad", "GIMBAL_DEVICE_ATTITUDE_STATUS", 4),
)
FIELD_NAMES = tuple(field.name for field in FIELDS)
MESSAGES = frozenset(field.message for field in FIELDS)
# Only a vehicle with a camera gimbal sends these. The others come from every ArduPilot.
OPTIONAL_MESSAGES = frozenset({"GIMBAL_DEVICE_ATTITUDE_STATUS"})
CORE_MESSAGES = MESSAGES - OPTIONAL_MESSAGES
# The primary gimbal. ArduPilot numbers its mounts from 1 (MNT1 is 1). A gimbal that
# reports for itself, as its own MAVLink component, sends 0.
PRIMARY_GIMBAL_IDS = (0, 1)


def _finite(value) -> float | None:
    """A float, or None for a missing, NaN or infinite value."""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _wrap_pi(angle: float) -> float:
    """The same angle, -pi to pi."""
    return math.remainder(angle, math.tau)


def _pitch_yaw(q) -> tuple[float | None, float | None]:
    """Pitch and yaw in radians from a quaternion (w, x, y, z). None when unknown."""
    if not q or len(q) != 4 or any(_finite(v) is None for v in q):
        return None, None
    w, x, y, z = (float(v) for v in q)
    pitch = math.asin(max(-1.0, min(1.0, 2.0 * (w * y - z * x))))
    yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
    return pitch, yaw


class TelemetryState:
    """Latest telemetry from one vehicle. Feed it records with update()."""

    def __init__(self, source: str) -> None:
        self.source = source  # "sitl" or "vehicle"
        self.connected = False  # the MAVLink connection is open
        self.vehicle: tuple[int, int] | None = None  # (system, component) we follow
        self.last_heartbeat: float | None = None  # t_mono of the last HEARTBEAT
        self._values: dict[str, object] = dict.fromkeys(FIELD_NAMES)
        self._received: dict[str, float] = {}  # message type: t_mono of the latest

    def update(self, record: Mapping) -> None:
        """Apply one record. Records that are not telemetry from our vehicle are ignored.

        The bridge follows the first ArduPilot autopilot that sends a HEARTBEAT.
        Messages from other systems or components, and anything before that first
        HEARTBEAT, are ignored.
        """
        if record.get("dir") != "in" or record["type"] not in MESSAGES:
            return
        kind = record["type"]
        fields = record["fields"]
        source = tuple(record["src"])
        if kind == "HEARTBEAT":
            if not is_autopilot_heartbeat_fields(fields):
                return
            if self.vehicle is None:
                self.vehicle = source
        if source != self.vehicle:
            return
        getattr(self, f"_{kind.lower()}")(fields)
        self._received[kind] = record["t_mono"]
        if kind == "HEARTBEAT":
            self.last_heartbeat = record["t_mono"]

    def _heartbeat(self, f: Mapping) -> None:
        state = vehicle_state_from_fields(f)
        self._values.update(flight_mode=state.mode, armed=state.armed)

    def _attitude(self, f: Mapping) -> None:
        self._values.update(
            roll_rad=_finite(f["roll"]),
            pitch_rad=_finite(f["pitch"]),
            yaw_rad=_finite(f["yaw"]),
            roll_rate_rad_s=_finite(f["rollspeed"]),
            pitch_rate_rad_s=_finite(f["pitchspeed"]),
            yaw_rate_rad_s=_finite(f["yawspeed"]),
        )

    def _vfr_hud(self, f: Mapping) -> None:
        # VFR_HUD heading is whole degrees, 0 to 360 with 0 north. Stored in radians.
        self._values.update(
            airspeed_m_s=_finite(f["airspeed"]),
            groundspeed_m_s=_finite(f["groundspeed"]),
            climb_rate_m_s=_finite(f["climb"]),
            heading_rad=math.radians(f["heading"] % 360),
            throttle_percent=f["throttle"],
        )

    def _global_position_int(self, f: Mapping) -> None:
        self._values["altitude_rel_m"] = f["relative_alt"] / 1000.0  # mm to m

    def _sys_status(self, f: Mapping) -> None:
        voltage_mv = f["voltage_battery"]
        current_ca = f["current_battery"]
        remaining = f["battery_remaining"]
        self._values.update(
            # MAVLink sends UINT16_MAX when the voltage is not known. ArduPilot sends
            # 0 when no battery monitor is set up (seen in SITL). Both mean unknown.
            battery_voltage_v=None
            if voltage_mv in (0, UINT16_MAX)
            else voltage_mv / 1000.0,
            battery_current_a=None if current_ca == -1 else current_ca / 100.0,
            battery_remaining_percent=None if remaining == -1 else remaining,
        )

    def _extended_sys_state(self, f: Mapping) -> None:
        self._values.update(
            vtol_state=VTOL_STATES.get(f["vtol_state"]),
            landed_state=LANDED_STATES.get(f["landed_state"]),
        )

    def _gimbal_device_attitude_status(self, f: Mapping) -> None:
        # The attitude is a quaternion (w, x, y, z). Pitch is always relative to the
        # horizon. Yaw is relative to the nose or to north, as the flags say (MAVLink
        # common.xml, GIMBAL_DEVICE_ATTITUDE_STATUS). Frames always give it relative
        # to the nose, which is what a pilot turning their head means by left and right.
        if f.get("gimbal_device_id") not in PRIMARY_GIMBAL_IDS:
            return
        pitch, yaw = _pitch_yaw(f["q"])
        flags = f["flags"]
        earth_frame = bool(flags & _MAV.GIMBAL_DEVICE_FLAGS_YAW_IN_EARTH_FRAME) or (
            not flags & _MAV.GIMBAL_DEVICE_FLAGS_YAW_IN_VEHICLE_FRAME
            and bool(flags & _MAV.GIMBAL_DEVICE_FLAGS_YAW_LOCK)
        )
        if earth_frame and yaw is not None:
            vehicle_yaw = self._values["yaw_rad"]
            yaw = None if vehicle_yaw is None else _wrap_pi(yaw - vehicle_yaw)
        self._values.update(gimbal_pitch_rad=pitch, gimbal_yaw_rad=yaw)

    def frame(self, now_mono: float, now_unix: float) -> dict:
        """The telemetry frame at time `now_mono`, ready for JSON."""
        fields = {}
        for spec in FIELDS:
            limit = LINK_LOST_AFTER_S if spec.message == "HEARTBEAT" else STALE_AFTER_S
            received = self._received.get(spec.message)
            value = self._values[spec.name]
            if spec.decimals is not None and value is not None:
                value = round(value, spec.decimals) + 0.0  # + 0.0 turns -0.0 into 0.0
            fields[spec.name] = {
                "value": value,
                "stale": received is None or now_mono - received > limit,
            }
        age = (
            None
            if self.last_heartbeat is None
            else max(0.0, now_mono - self.last_heartbeat)
        )
        return {
            "type": "telemetry",
            "version": FRAME_VERSION,
            "time_monotonic_s": round(now_mono, 3),
            "time_unix_s": round(now_unix, 3),
            "source": self.source,
            "link": {
                "connected": self.connected,
                "lost": age is None or age > LINK_LOST_AFTER_S,
                "heartbeat_age_s": None if age is None else round(age, 3),
            },
            "fields": fields,
        }
