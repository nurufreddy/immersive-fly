# /// script
# requires-python = ">=3.12"
# dependencies = ["pymavlink==2.4.50"]
# ///
"""Smoke test for the SITL container.

Connects to a SITL TCP port, waits for a HEARTBEAT from the ArduPilot autopilot,
and reads the Q_ENABLE parameter to confirm the quadplane frame. It only reads
data and requests one parameter. It sends no flight commands.

Run it with uv, which installs pymavlink in a temporary environment:

    uv run sim/smoke_test.py               # SERIAL0, TCP 5760
    uv run sim/smoke_test.py --port 5762   # SERIAL1, TCP 5762
"""

from __future__ import annotations

import argparse
import sys
import time

from pymavlink import mavutil

# MAVLink identity of this script. 255 is the usual ground station system id.
SOURCE_SYSTEM = 255
SOURCE_COMPONENT = mavutil.mavlink.MAV_COMP_ID_MISSIONPLANNER


def wait_for_autopilot_heartbeat(conn, deadline: float):
    """Return the first HEARTBEAT sent by an ArduPilot autopilot, or None at the deadline.

    Other ground stations on the same simulator also send HEARTBEATs, so those are skipped.
    """
    while time.monotonic() < deadline:
        msg = conn.recv_match(type="HEARTBEAT", blocking=True, timeout=1)
        if (
            msg is not None
            and msg.autopilot == mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA
        ):
            return msg
    return None


def read_param(
    conn, target_system: int, target_component: int, name: str, deadline: float
):
    """Request one parameter by name and return its value, or None at the deadline."""
    next_request = 0.0
    while time.monotonic() < deadline:
        now = time.monotonic()
        if now >= next_request:
            conn.mav.param_request_read_send(
                target_system, target_component, name.encode(), -1
            )
            next_request = now + 2.0
        msg = conn.recv_match(type="PARAM_VALUE", blocking=True, timeout=1)
        if msg is not None and msg.param_id == name:
            return msg.param_value
    return None


def check(host: str, port: int, timeout: float) -> bool:
    url = f"tcp:{host}:{port}"
    deadline = time.monotonic() + timeout
    print(f"Connecting to {url}, waiting up to {timeout:.0f} s")

    while time.monotonic() < deadline:
        conn = None
        try:
            conn = mavutil.mavlink_connection(
                url,
                source_system=SOURCE_SYSTEM,
                source_component=SOURCE_COMPONENT,
                autoreconnect=True,
            )
            heartbeat = wait_for_autopilot_heartbeat(conn, deadline)
            if heartbeat is None:
                break
            sysid, compid = heartbeat.get_srcSystem(), heartbeat.get_srcComponent()
            vehicle_type = mavutil.mavlink.enums["MAV_TYPE"][heartbeat.type].name
            print(f"HEARTBEAT from system {sysid}, component {compid}: {vehicle_type}")

            q_enable = read_param(conn, sysid, compid, "Q_ENABLE", deadline)
            if q_enable is None:
                print("FAIL: no reply for parameter Q_ENABLE")
                return False
            if round(q_enable) != 1:
                print(f"FAIL: Q_ENABLE is {q_enable:g}, so the quadplane frame is off")
                return False
            print("Q_ENABLE = 1: quadplane frame is on")
            print("PASS")
            return True
        except OSError as exc:
            # The simulator is not listening yet, or the connection dropped. Try again.
            print(f"  not ready yet: {exc}")
            time.sleep(2)
        finally:
            if conn is not None:
                conn.close()

    print("FAIL: no HEARTBEAT from the autopilot before the timeout")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test for the SITL container.")
    parser.add_argument(
        "--host", default="127.0.0.1", help="simulator host (default 127.0.0.1)"
    )
    parser.add_argument(
        "--port", type=int, default=5760, help="SITL TCP port (default 5760)"
    )
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="seconds to wait in total"
    )
    args = parser.parse_args()
    return 0 if check(args.host, args.port, args.timeout) else 1


if __name__ == "__main__":
    sys.exit(main())
