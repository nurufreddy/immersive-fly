import itertools
import math
import socket
import threading

import pytest
from pymavlink import mavutil

from fly_bridge import read_attitude as ra
from fly_bridge.attitude import AttitudeDegrees, attitude_degrees
from fly_bridge.flight_mode import VehicleState

M = mavutil.mavlink
VEHICLE = (1, 1)


def received(msg, source=VEHICLE):
    """Pack and parse a message, as if it arrived over MAVLink from `source`."""
    sender = M.MAVLink(None, srcSystem=source[0], srcComponent=source[1])
    return M.MAVLink(None).parse_char(msg.pack(sender))


def heartbeat(custom_mode=18, *, armed=False, source=VEHICLE):
    base_mode = M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
    if armed:
        base_mode |= M.MAV_MODE_FLAG_SAFETY_ARMED
    msg = M.MAVLink_heartbeat_message(
        M.MAV_TYPE_FIXED_WING,
        M.MAV_AUTOPILOT_ARDUPILOTMEGA,
        base_mode,
        custom_mode,
        M.MAV_STATE_STANDBY,
        3,
    )
    return received(msg, source)


def attitude(roll, pitch, yaw, source=VEHICLE, boot_ms=0):
    return received(
        M.MAVLink_attitude_message(boot_ms, roll, pitch, yaw, 0.0, 0.0, 0.0), source
    )


class FakeLink:
    """Stands in for a pymavlink connection. A None in `messages` is a quiet read."""

    def __init__(self, messages):
        self._messages = list(messages)
        self.commands = []
        self.mav = self

    def recv_match(self, type=None, blocking=False, timeout=None):
        while self._messages:
            msg = self._messages.pop(0)
            if msg is None:
                return None
            if type is None or msg.get_type() in type:
                return msg
        return None

    def command_long_send(self, *args):
        self.commands.append(args)


def fake_clock(step=0.5):
    """A clock that moves `step` seconds every time it is read."""
    ticks = itertools.count()
    return lambda: next(ticks) * step


# Output formatting


def test_format_state():
    assert ra.format_state(VehicleState("QHOVER", True)) == "Mode QHOVER, armed"
    assert ra.format_state(VehicleState("FBWA", False)) == "Mode FBWA, disarmed"


def test_format_attitude():
    line = ra.format_attitude(AttitudeDegrees(roll=12.34, pitch=-5.0, yaw=354.27))
    assert line == "roll  +12.3°  pitch   -5.0°  yaw 354.3°"


def test_format_attitude_never_shows_minus_zero_or_360():
    line = ra.format_attitude(AttitudeDegrees(roll=-0.04, pitch=-0.0, yaw=359.96))
    assert line == "roll   +0.0°  pitch   +0.0°  yaw   0.0°"


# Rate request


@pytest.mark.parametrize(
    ("rate_hz", "interval_us"), [(5.0, 200_000), (20.0, 50_000), (3.0, 333_333)]
)
def test_request_attitude_rate(rate_hz, interval_us):
    link = FakeLink([])
    ra.request_attitude_rate(link, 1, 1, rate_hz)
    assert link.commands == [
        (
            1,
            1,
            M.MAV_CMD_SET_MESSAGE_INTERVAL,
            0,
            M.MAVLINK_MSG_ID_ATTITUDE,
            interval_us,
            0,
            0,
            0,
            0,
            0,
        )
    ]


# Streaming


def test_stream_prints_state_changes_and_attitude(capsys):
    link = FakeLink(
        [
            heartbeat(18),
            attitude(0.1, 0.05, -0.1),
            heartbeat(18),  # same state, nothing printed
            heartbeat(18, armed=True),
            attitude(0.1, 0.05, -0.1),
        ]
    )
    printed = ra.stream(link, VEHICLE, 5.0, count=2, clock=fake_clock())
    assert printed == 2
    assert capsys.readouterr().out.splitlines() == [
        "Mode QHOVER, disarmed",
        "roll   +5.7°  pitch   +2.9°  yaw 354.3°",
        "Mode QHOVER, armed",
        "roll   +5.7°  pitch   +2.9°  yaw 354.3°",
    ]


def test_stream_does_not_repeat_the_state_it_was_given(capsys):
    # run() prints the state from the first HEARTBEAT, then passes it in.
    link = FakeLink([heartbeat(18), attitude(0.0, 0.0, 0.0), heartbeat(20)])
    ra.stream(
        link, VEHICLE, 5.0, clock=fake_clock(), state=VehicleState("QHOVER", False)
    )
    lines = capsys.readouterr().out.splitlines()
    assert "Mode QHOVER, disarmed" not in lines
    assert lines[:2] == [
        "roll   +0.0°  pitch   +0.0°  yaw   0.0°",
        "Mode QLAND, disarmed",
    ]


def test_stream_asks_again_after_vehicle_restart(capsys):
    # The vehicle clock goes from 50 s back to 1.5 s: it restarted.
    link = FakeLink(
        [
            heartbeat(18),
            attitude(0.0, 0.0, 0.0, boot_ms=50_000),
            attitude(0.0, 0.0, 0.0, boot_ms=50_200),
            attitude(0.0, 0.0, 0.0, boot_ms=1_500),
        ]
    )
    ra.stream(link, VEHICLE, 5.0, count=3, clock=fake_clock())
    assert (
        "The vehicle restarted. Asking for ATTITUDE again." in capsys.readouterr().out
    )
    assert [cmd[2] for cmd in link.commands] == [M.MAV_CMD_SET_MESSAGE_INTERVAL]


def test_stream_ignores_other_senders(capsys):
    link = FakeLink(
        [
            heartbeat(18, source=(255, 190)),  # another ground station
            attitude(1.0, 1.0, 1.0, source=(2, 1)),  # another vehicle
            heartbeat(20),
            attitude(0.0, 0.0, 0.0),
        ]
    )
    assert ra.stream(link, VEHICLE, 5.0, count=1, clock=fake_clock()) == 1
    assert capsys.readouterr().out.splitlines() == [
        "Mode QLAND, disarmed",
        "roll   +0.0°  pitch   +0.0°  yaw   0.0°",
    ]


def test_stream_returns_when_heartbeats_stop(capsys):
    link = FakeLink([heartbeat(18)])
    assert ra.stream(link, VEHICLE, 5.0, clock=fake_clock()) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "No HEARTBEAT for 3 s."


def test_stream_asks_again_when_attitude_stops(capsys):
    # Heartbeats keep coming for 4 s but ATTITUDE does not, then the heartbeats stop
    # too. The fake clock moves 0.5 s per read, so this asks again exactly once.
    link = FakeLink([heartbeat(18), None] * 4)
    ra.stream(link, VEHICLE, 5.0, clock=fake_clock())
    assert "No ATTITUDE for 3 s. Asking again." in capsys.readouterr().out
    assert len(link.commands) == 1
    assert link.commands[0][2] == M.MAV_CMD_SET_MESSAGE_INTERVAL


def test_stream_reports_rate_request_result(capsys):
    ack = received(
        M.MAVLink_command_ack_message(
            M.MAV_CMD_SET_MESSAGE_INTERVAL, M.MAV_RESULT_ACCEPTED
        )
    )
    link = FakeLink([heartbeat(18), ack, attitude(0.0, 0.0, 0.0)])
    ra.stream(link, VEHICLE, 5.0, count=1, clock=fake_clock())
    assert "ATTITUDE at 5 Hz: MAV_RESULT_ACCEPTED" in capsys.readouterr().out


# Connection


def test_connect_raises_when_the_other_side_closes():
    # Like Docker's port forwarder while the simulator restarts: accept, then close.
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]

        def accept_and_close():
            peer, _ = server.accept()
            peer.close()

        thread = threading.Thread(target=accept_and_close)
        thread.start()
        conn = ra.connect(f"tcp:127.0.0.1:{port}")
        thread.join(timeout=5)
        try:
            with pytest.raises(ConnectionError):
                conn.recv_match(blocking=True, timeout=2)
        finally:
            conn.close()


def test_connect_refused_raises_once_without_retry_lines(capsys):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # Nothing listens on that port now.
    with pytest.raises(OSError):
        ra.connect(f"tcp:127.0.0.1:{port}")
    assert capsys.readouterr().out == ""


def test_connect_rejects_a_bad_url():
    with pytest.raises(SystemExit, match="Cannot use tcp:localhost"):
        ra.connect("tcp:localhost")


# Command line


@pytest.mark.parametrize(
    "args", [["--rate", "0"], ["--rate", "51"], ["--rate", "nan"], ["--count", "0"]]
)
def test_main_rejects_bad_arguments(args):
    with pytest.raises(SystemExit) as error:
        ra.main(args)
    assert error.value.code == 2


def test_negative_yaw_shows_as_compass_heading():
    # A MAVLink yaw of -10 degrees shows as 350, as the README says.
    line = ra.format_attitude(attitude_degrees(0.0, 0.0, math.radians(-10.0)))
    assert line.endswith("yaw 350.0°")
