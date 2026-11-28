"""Flight mode and armed state from a MAVLink HEARTBEAT.

The functions ending in _fields work on a plain dict of HEARTBEAT fields, as
stored in the bridge log and the test fixtures. The others take a pymavlink
message.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from pymavlink import mavutil

_MAV = mavutil.mavlink


@dataclass(frozen=True)
class VehicleState:
    """What the vehicle reports in its HEARTBEAT."""

    mode: str  # mode name from pymavlink, for example "QHOVER"
    armed: bool


def mode_name(vehicle_type: int, base_mode: int, custom_mode: int) -> str:
    """Name of an ArduPilot flight mode, like pymavlink's mode_string_v10.

    The name comes from pymavlink's ArduPilot mode table for the vehicle type.
    ArduPlane reports MAV_TYPE_FIXED_WING, or a VTOL type if Q_MAV_TYPE is set,
    and both use the ArduPlane table: 18 is QHOVER, 20 is QLAND. A number that
    is not in the table comes back as "Mode(N)".
    """
    if not base_mode & _MAV.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED:
        return f"Mode(0x{base_mode:08x})"
    table = mavutil.mode_mapping_bynumber(vehicle_type)
    if table and custom_mode in table:
        return table[custom_mode]
    return f"Mode({custom_mode})"


def is_autopilot_heartbeat_fields(fields: Mapping) -> bool:
    """Return True for the fields of a HEARTBEAT sent by an ArduPilot autopilot.

    Other programs on the link, such as ground stations, also send HEARTBEATs.
    Those are skipped.
    """
    return (
        fields.get("autopilot") == _MAV.MAV_AUTOPILOT_ARDUPILOTMEGA
        and fields.get("type") != _MAV.MAV_TYPE_GCS
    )


def vehicle_state_from_fields(fields: Mapping) -> VehicleState:
    """Decode the flight mode and armed state from the fields of a HEARTBEAT."""
    base_mode = fields["base_mode"]
    return VehicleState(
        mode=mode_name(fields["type"], base_mode, fields["custom_mode"]),
        armed=bool(base_mode & _MAV.MAV_MODE_FLAG_SAFETY_ARMED),
    )


def is_autopilot_heartbeat(msg) -> bool:
    """Return True for a pymavlink HEARTBEAT sent by an ArduPilot autopilot."""
    return msg.get_type() == "HEARTBEAT" and is_autopilot_heartbeat_fields(
        {"autopilot": msg.autopilot, "type": msg.type}
    )


def vehicle_state(heartbeat) -> VehicleState:
    """Decode the flight mode and armed state from a pymavlink HEARTBEAT."""
    return vehicle_state_from_fields(
        {
            "type": heartbeat.type,
            "base_mode": heartbeat.base_mode,
            "custom_mode": heartbeat.custom_mode,
        }
    )
