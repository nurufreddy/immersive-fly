"""Helpers shared by the tests."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from pymavlink import mavutil

from fly_bridge.guard import SimOnlyGuard

M = mavutil.mavlink
TESTS = Path(__file__).parent
REPO = TESTS.parents[2]
SCHEMA_PATH = REPO / "interfaces" / "telemetry.schema.json"
# Recorded by the bridge from SITL: QHOVER, arm, climb to 8.6 m. 10 s, 451 records.
TAKEOFF_FIXTURE = TESTS / "fixtures" / "sitl_qhover_takeoff.jsonl"
# Recorded by the bridge from SITL with its simulated gimbal (M7), during the live head
# test: the camera turned to 35 degrees right and 20 down, was centered when the head
# angles stopped, turned the other way, and was centered again. 3.2 s, 218 records:
# the telemetry the bridge uses, and the GIMBAL_MANAGER_SET_PITCHYAW messages it sent.
GIMBAL_FIXTURE = TESTS / "fixtures" / "sitl_gimbal_head.jsonl"
VEHICLE = (1, 1)


def load_records(path: Path = TAKEOFF_FIXTURE) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def schema_validator() -> Draft202012Validator:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return Draft202012Validator(json.load(f))


def received(msg, source=VEHICLE):
    """Pack and parse a pymavlink message, as if it arrived from `source`."""
    sender = M.MAVLink(None, srcSystem=source[0], srcComponent=source[1])
    return M.MAVLink(None).parse_char(msg.pack(sender))


def record(kind: str, fields: dict, t: float = 0.0, source=VEHICLE) -> dict:
    """A record as the bridge logs it, for a message from `source` at time `t`."""
    return {
        "t_mono": t,
        "t_unix": 1_800_000_000.0 + t,
        "dir": "in",
        "src": list(source),
        "type": kind,
        "fields": fields,
    }


def heartbeat_fields(
    custom_mode=18, *, armed=False, vehicle_type=None, autopilot=None
) -> dict:
    base_mode = M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
    if armed:
        base_mode |= M.MAV_MODE_FLAG_SAFETY_ARMED
    return {
        "type": M.MAV_TYPE_FIXED_WING if vehicle_type is None else vehicle_type,
        "autopilot": M.MAV_AUTOPILOT_ARDUPILOTMEGA if autopilot is None else autopilot,
        "base_mode": base_mode,
        "custom_mode": custom_mode,
        "system_status": M.MAV_STATE_STANDBY,
        "mavlink_version": 3,
    }


def attitude_fields(roll=0.0, pitch=0.0, yaw=0.0, boot_ms=1000) -> dict:
    return {
        "time_boot_ms": boot_ms,
        "roll": roll,
        "pitch": pitch,
        "yaw": yaw,
        "rollspeed": 0.0,
        "pitchspeed": 0.0,
        "yawspeed": 0.0,
    }


class FakeLink:
    """Stands in for VehicleLink: records what it sends, through a real guard."""

    def __init__(self, guard: SimOnlyGuard, target=VEHICLE, fail=None) -> None:
        self.guard = guard
        self.target = target
        self.fail = fail
        self.sent = []

    def send(self, msg) -> None:
        self.guard.check(msg)
        if self.fail is not None:
            raise self.fail
        self.sent.append(msg)


def confirmed_guard(source="sitl") -> SimOnlyGuard:
    guard = SimOnlyGuard(source)
    guard.confirm_simulator("SIM_SPEEDUP")
    return guard
