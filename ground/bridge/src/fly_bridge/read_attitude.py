"""Print the flight mode and live attitude of an ArduPilot vehicle (milestone M2).

Connects to the vehicle (by default the SITL bridge port, TCP 5762), waits for
its HEARTBEAT, asks for ATTITUDE at a fixed rate on this link, and prints the
flight mode, the armed state and the attitude in degrees. Run it from
ground/bridge:

    uv run read-attitude

It sends no flight commands. The only command it sends is the telemetry rate
request (MAV_CMD_SET_MESSAGE_INTERVAL), which ArduPilot applies to this link only.
"""

from __future__ import annotations

import argparse
import functools
import time
from collections.abc import Callable

from pymavlink import mavutil

from fly_bridge.attitude import AttitudeDegrees, attitude_degrees
from fly_bridge.flight_mode import VehicleState, is_autopilot_heartbeat, vehicle_state

_MAV = mavutil.mavlink

DEFAULT_URL = "tcp:127.0.0.1:5762"
DEFAULT_RATE_HZ = 5.0
MAX_RATE_HZ = 50.0

# Our MAVLink identity. QGroundControl is system 255, and ArduPilot only takes
# stick input from that ID (parameter MAV_GCS_SYSID), so our tools use 254.
SOURCE_SYSTEM = 254
SOURCE_COMPONENT = _MAV.MAV_COMP_ID_MISSIONPLANNER  # 190, a ground station program

HEARTBEAT_TIMEOUT_S = 3.0  # ArduPilot sends a HEARTBEAT every second
ATTITUDE_TIMEOUT_S = 3.0
RETRY_DELAY_S = 2.0

# Print right away, also when the output goes to a pipe or a file.
_print = functools.partial(print, flush=True)


def format_state(state: VehicleState) -> str:
    """One line for a change of flight mode or armed state."""
    return f"Mode {state.mode}, {'armed' if state.armed else 'disarmed'}"


def _tenths(value: float) -> float:
    """Round to 0.1. Adding 0.0 turns -0.0 into 0.0, so the display never shows -0.0."""
    return round(value, 1) + 0.0


def format_attitude(att: AttitudeDegrees) -> str:
    """One line of attitude in degrees."""
    # A heading just below 360 rounds up to 360.0, which on a compass is 0.0.
    heading = _tenths(att.yaw) % 360.0
    return (
        f"roll {_tenths(att.roll):+6.1f}°  "
        f"pitch {_tenths(att.pitch):+6.1f}°  "
        f"yaw {heading:5.1f}°"
    )


def _enum_name(enum: str, value: int) -> str:
    entry = _MAV.enums[enum].get(value)
    return entry.name if entry is not None else f"{enum}({value})"


def request_attitude_rate(
    conn, target_system: int, target_component: int, rate_hz: float
) -> None:
    """Ask the vehicle to send ATTITUDE rate_hz times per second on this link."""
    conn.mav.command_long_send(
        target_system,
        target_component,
        _MAV.MAV_CMD_SET_MESSAGE_INTERVAL,
        0,  # confirmation
        _MAV.MAVLINK_MSG_ID_ATTITUDE,  # param1: the message to send
        round(1_000_000 / rate_hz),  # param2: interval in microseconds
        0,  # params 3 to 7 are not used here
        0,
        0,
        0,
        0,
    )


def wait_for_autopilot(conn, clock: Callable[[], float] = time.monotonic):
    """Wait for the first HEARTBEAT from an ArduPilot autopilot and return it."""
    next_note = clock() + 5.0
    while True:
        msg = conn.recv_match(type="HEARTBEAT", blocking=True, timeout=1)
        if msg is not None and is_autopilot_heartbeat(msg):
            return msg
        if clock() >= next_note:
            _print("Still waiting for a HEARTBEAT from the vehicle.")
            next_note = clock() + 5.0


def stream(
    conn,
    target: tuple[int, int],
    rate_hz: float,
    count: int | None = None,
    clock: Callable[[], float] = time.monotonic,
    state: VehicleState | None = None,
) -> int:
    """Print state changes and attitude lines from the vehicle at `target`.

    `target` is the (system, component) of the autopilot. Messages from other
    senders are ignored. `state` is the state already printed, if any, so it is
    not printed again. Returns the number of attitude lines printed: after
    `count` lines, or when the vehicle sent no HEARTBEAT for HEARTBEAT_TIMEOUT_S.
    """
    printed = 0
    last_heartbeat = last_attitude = clock()
    last_boot_ms: int | None = None
    while True:
        msg = conn.recv_match(
            type=["HEARTBEAT", "ATTITUDE", "COMMAND_ACK"], blocking=True, timeout=0.5
        )
        now = clock()
        if msg is not None and (msg.get_srcSystem(), msg.get_srcComponent()) == target:
            kind = msg.get_type()
            if kind == "HEARTBEAT" and is_autopilot_heartbeat(msg):
                last_heartbeat = now
                new_state = vehicle_state(msg)
                if new_state != state:
                    state = new_state
                    _print(format_state(state))
            elif kind == "ATTITUDE":
                last_attitude = now
                if last_boot_ms is not None and msg.time_boot_ms + 1000 < last_boot_ms:
                    # The vehicle clock went back, so the vehicle restarted and
                    # forgot our rate request. This also happens on a radio link
                    # that stays up while the flight controller reboots.
                    _print("The vehicle restarted. Asking for ATTITUDE again.")
                    request_attitude_rate(conn, *target, rate_hz)
                last_boot_ms = msg.time_boot_ms
                _print(format_attitude(attitude_degrees(msg.roll, msg.pitch, msg.yaw)))
                printed += 1
                if count is not None and printed >= count:
                    return printed
            elif (
                kind == "COMMAND_ACK"
                and msg.command == _MAV.MAV_CMD_SET_MESSAGE_INTERVAL
            ):
                _print(
                    f"ATTITUDE at {rate_hz:g} Hz: {_enum_name('MAV_RESULT', msg.result)}"
                )
        if now - last_heartbeat > HEARTBEAT_TIMEOUT_S:
            _print(f"No HEARTBEAT for {HEARTBEAT_TIMEOUT_S:g} s.")
            return printed
        if now - last_attitude > ATTITUDE_TIMEOUT_S:
            # The vehicle is there but ATTITUDE stopped. Ask again.
            _print(f"No ATTITUDE for {ATTITUDE_TIMEOUT_S:g} s. Asking again.")
            request_attitude_rate(conn, *target, rate_hz)
            last_attitude = now


def connect(url: str):
    """Open a MAVLink connection that raises OSError when the link closes.

    pymavlink's TCP link can reconnect by itself, but it then retries in a tight
    loop that prints a line per try, and the new session never hears our rate
    request. Here a closed link raises instead, so run() reconnects at its own
    pace and asks for ATTITUDE again on every new connection.
    """
    try:
        conn = mavutil.mavlink_connection(
            url,
            source_system=SOURCE_SYSTEM,
            source_component=SOURCE_COMPONENT,
            retries=0,  # one try per call; run() waits between tries
        )
    except ValueError as exc:
        raise SystemExit(f"Cannot use {url}: {exc}") from exc

    def closed() -> None:
        raise ConnectionError("the connection was closed")

    # pymavlink calls these on a TCP link when the other side closes or resets it.
    conn.handle_eof = closed
    conn.handle_disconnect = closed
    return conn


def run(url: str, rate_hz: float, count: int | None = None) -> None:
    """Connect, print, and reconnect when the link drops. Returns after `count` attitude lines."""
    printed = 0
    while True:
        conn = None
        try:
            _print(f"Connecting to {url}")
            conn = connect(url)
            heartbeat = wait_for_autopilot(conn)
            target = (heartbeat.get_srcSystem(), heartbeat.get_srcComponent())
            vehicle = _enum_name("MAV_TYPE", heartbeat.type)
            _print(f"Vehicle: system {target[0]}, component {target[1]}, {vehicle}")
            state = vehicle_state(heartbeat)
            _print(format_state(state))
            request_attitude_rate(conn, *target, rate_hz)
            remaining = None if count is None else count - printed
            printed += stream(conn, target, rate_hz, remaining, state=state)
            if count is not None and printed >= count:
                return
            _print("Reconnecting.")
        except OSError as exc:
            # The simulator is not listening yet, or the connection dropped.
            _print(f"Connection problem: {exc}. Trying again in {RETRY_DELAY_S:g} s.")
            time.sleep(RETRY_DELAY_S)
        finally:
            if conn is not None:
                conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="read-attitude",
        description="Print the flight mode and live attitude of an ArduPilot vehicle.",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"MAVLink connection (default {DEFAULT_URL}, the SITL bridge port)",
    )
    parser.add_argument(
        "--rate",
        type=float,
        default=DEFAULT_RATE_HZ,
        help=f"ATTITUDE messages per second to ask for (default {DEFAULT_RATE_HZ:g}, "
        f"at most {MAX_RATE_HZ:g})",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=None,
        help="stop after this many attitude lines (default: run until Ctrl+C)",
    )
    args = parser.parse_args(argv)
    if not 0 < args.rate <= MAX_RATE_HZ:
        parser.error(f"--rate must be above 0 and at most {MAX_RATE_HZ:g}")
    if args.count is not None and args.count < 1:
        parser.error("--count must be 1 or more")
    try:
        run(args.url, args.rate, args.count)
    except KeyboardInterrupt:
        _print("\nStopped.")
    return 0
