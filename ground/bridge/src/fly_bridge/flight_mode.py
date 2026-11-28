"""Flight mode and armed state from a MAVLink HEARTBEAT."""

from __future__ import annotations

from dataclasses import dataclass

from pymavlink import mavutil

_MAV = mavutil.mavlink


@dataclass(frozen=True)
class VehicleState:
    """What the vehicle reports in its HEARTBEAT."""

    mode: str  # mode name from pymavlink, for example "QHOVER"
    armed: bool


def is_autopilot_heartbeat(msg) -> bool:
    """Return True for a HEARTBEAT sent by an ArduPilot autopilot.

    Other programs on the link, such as ground stations, also send HEARTBEATs.
    Those are skipped.
    """
    return (
        msg.get_type() == "HEARTBEAT"
        and msg.autopilot == _MAV.MAV_AUTOPILOT_ARDUPILOTMEGA
        and msg.type != _MAV.MAV_TYPE_GCS
    )


def vehicle_state(heartbeat) -> VehicleState:
    """Decode the flight mode and armed state from an autopilot HEARTBEAT.

    The mode name comes from pymavlink's ArduPilot mode table for the vehicle
    type. ArduPlane reports MAV_TYPE_FIXED_WING, or a VTOL type if Q_MAV_TYPE
    is set, and both use the ArduPlane table: 18 is QHOVER, 20 is QLAND.
    A number that is not in the table comes back as "Mode(N)".
    """
    return VehicleState(
        mode=mavutil.mode_string_v10(heartbeat),
        armed=bool(heartbeat.base_mode & _MAV.MAV_MODE_FLAG_SAFETY_ARMED),
    )
