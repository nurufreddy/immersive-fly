"""MAVLink connection shared by the bridge and the tools."""

from __future__ import annotations

from pymavlink import mavutil

_MAV = mavutil.mavlink

# Our MAVLink identity. QGroundControl is system 255, and ArduPilot only takes
# stick input from that ID (parameter MAV_GCS_SYSID), so our programs use 254.
SOURCE_SYSTEM = 254
# Each program has its own component ID, so ArduPilot can tell them apart.
READER_COMPONENT = _MAV.MAV_COMP_ID_MISSIONPLANNER  # 190: read-attitude
BRIDGE_COMPONENT = _MAV.MAV_COMP_ID_USER1  # 25: the telemetry bridge


def connect(url: str, source_component: int):
    """Open a MAVLink connection that raises OSError when the link closes.

    pymavlink's TCP link can reconnect by itself, but it then retries in a tight
    loop that prints a line per try, and the new session never hears our rate
    requests. Here a closed link raises instead, so the caller reconnects at its
    own pace and asks for its messages again on every new connection.
    """
    try:
        conn = mavutil.mavlink_connection(
            url,
            source_system=SOURCE_SYSTEM,
            source_component=source_component,
            retries=0,  # one try per call; the caller waits between tries
        )
    except ValueError as exc:
        raise SystemExit(f"Cannot use {url}: {exc}") from exc

    def closed() -> None:
        raise ConnectionError("the connection was closed")

    # pymavlink calls these on a TCP link when the other side closes or resets it.
    conn.handle_eof = closed
    conn.handle_disconnect = closed
    return conn
