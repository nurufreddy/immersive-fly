import asyncio
import itertools

import pytest
from helpers import M, received

from fly_bridge.guard import FlightCommandRefused, SimOnlyGuard
from fly_bridge.vehicle_link import MESSAGE_RATES_HZ, VehicleLink


class FakeMav(M.MAVLink):
    """Encodes like pymavlink, but keeps sent messages in a list."""

    def __init__(self):
        super().__init__(None, srcSystem=254, srcComponent=25)
        self.sent = []

    def send(self, msg, force_mavlink1=False):
        self.sent.append(msg)


class FakeConn:
    """Plays queued messages. A None is a quiet read. At the end the link closes."""

    def __init__(self, items):
        self.items = list(items)
        self.mav = FakeMav()
        self.closed = False

    def recv_match(self, blocking=False, timeout=None):
        if not self.items:
            raise ConnectionError("the connection was closed")
        return self.items.pop(0)

    def close(self):
        self.closed = True


class Done(Exception):
    """Ends a test run: the fake connect has nothing left to give."""


def run_link(*connections, source="sitl"):
    """Run a VehicleLink over fake connections. An OSError in the list is a failed connect."""
    remaining = iter(connections)

    def connect_fn(url, component):
        item = next(remaining, None)
        if item is None:
            raise Done
        if isinstance(item, OSError):
            raise item
        return item

    ticks = itertools.count()
    records = []
    guard = SimOnlyGuard(source)
    link = VehicleLink(
        "tcp:test:5762",
        guard,
        records.append,
        connect_fn=connect_fn,
        clock=lambda: next(ticks) * 0.1,  # every clock read moves 0.1 s
        wall=lambda: 1_800_000_000.0,
        retry_delay_s=0,
    )
    with pytest.raises(Done):
        asyncio.run(link.run())
    return records, guard


def heartbeat(custom_mode=18):
    msg = M.MAVLink_heartbeat_message(
        M.MAV_TYPE_FIXED_WING,
        M.MAV_AUTOPILOT_ARDUPILOTMEGA,
        M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,
        custom_mode,
        M.MAV_STATE_STANDBY,
        3,
    )
    return received(msg)


def gcs_heartbeat():
    msg = M.MAVLink_heartbeat_message(
        M.MAV_TYPE_GCS, M.MAV_AUTOPILOT_INVALID, 0, 0, M.MAV_STATE_ACTIVE, 3
    )
    return received(msg, (255, 190))


def attitude(boot_ms):
    return received(M.MAVLink_attitude_message(boot_ms, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0))


def param_value(name):
    msg = M.MAVLink_param_value_message(
        name.encode(), 1.0, M.MAV_PARAM_TYPE_REAL32, 1, 0
    )
    return received(msg)


def rate_requests(conn):
    """(message ID, interval in microseconds) of every SET_MESSAGE_INTERVAL sent."""
    return [
        (int(m.param1), int(m.param2))
        for m in conn.mav.sent
        if m.get_type() == "COMMAND_LONG"
        and m.command == M.MAV_CMD_SET_MESSAGE_INTERVAL
    ]


EXPECTED_REQUESTS = [
    (getattr(M, f"MAVLINK_MSG_ID_{name}"), round(1_000_000 / hz))
    for name, hz in MESSAGE_RATES_HZ.items()
]


def test_first_vehicle_heartbeat_requests_every_stream_and_the_simulator_check():
    conn = FakeConn([gcs_heartbeat(), heartbeat(), attitude(1000)])
    run_link(conn)
    assert rate_requests(conn) == EXPECTED_REQUESTS
    assert EXPECTED_REQUESTS == [
        (30, 50_000),
        (74, 100_000),
        (33, 100_000),
        (1, 500_000),
        (245, 500_000),
        (285, 100_000),
    ]
    param_reads = [m for m in conn.mav.sent if m.get_type() == "PARAM_REQUEST_READ"]
    assert [m.param_id for m in param_reads] == ["SIM_SPEEDUP"]
    assert conn.closed


def test_every_message_and_event_is_recorded_in_order():
    conn = FakeConn([gcs_heartbeat(), heartbeat(), attitude(1000)])
    records, _ = run_link(conn)
    summary = [(r["dir"], r.get("type") or r.get("event")) for r in records]
    assert summary[0] == ("event", "connected")
    assert summary[1:3] == [("in", "HEARTBEAT"), ("in", "HEARTBEAT")]
    assert summary[3:10] == [("out", "COMMAND_LONG")] * 6 + [
        ("out", "PARAM_REQUEST_READ")
    ]
    assert summary[10:] == [("in", "ATTITUDE"), ("event", "disconnected")]
    assert all(r["allowed"] for r in records if r["dir"] == "out")


def test_messages_read_just_before_the_link_closes_are_kept():
    # The close arrives in the same read as these messages. They must still be recorded.
    conn = FakeConn([heartbeat(), attitude(1000), attitude(1050)])
    records, _ = run_link(conn)
    assert [r["type"] for r in records if r["dir"] == "in"] == [
        "HEARTBEAT",
        "ATTITUDE",
        "ATTITUDE",
    ]


def test_a_real_vehicle_gets_no_simulator_check():
    conn = FakeConn([heartbeat()])
    run_link(conn, source="vehicle")
    assert rate_requests(conn) == EXPECTED_REQUESTS
    assert not [m for m in conn.mav.sent if m.get_type() == "PARAM_REQUEST_READ"]


def test_sim_speedup_reply_confirms_the_simulator():
    _, guard = run_link(FakeConn([heartbeat(), param_value("SIM_SPEEDUP")]))
    assert guard.flight_commands_allowed


def test_a_reconnect_must_confirm_the_simulator_again():
    first = FakeConn([heartbeat(), param_value("SIM_SPEEDUP")])
    second = FakeConn([heartbeat()])  # this one never answers the check
    _, guard = run_link(first, second)
    assert not guard.flight_commands_allowed
    probes = [m for m in second.mav.sent if m.get_type() == "PARAM_REQUEST_READ"]
    assert [m.param_id for m in probes] == ["SIM_SPEEDUP"]


def test_other_parameters_do_not_confirm_the_simulator():
    _, guard = run_link(FakeConn([heartbeat(), param_value("Q_ENABLE")]))
    assert not guard.flight_commands_allowed


def test_vehicle_restart_asks_for_telemetry_again():
    conn = FakeConn([heartbeat(), attitude(50_000), attitude(50_200), attitude(1_500)])
    run_link(conn)
    assert rate_requests(conn) == EXPECTED_REQUESTS * 2


def test_link_lost_and_back_asks_for_telemetry_again():
    # 2.5 s without a HEARTBEAT on an open connection, then the vehicle is back.
    conn = FakeConn([heartbeat()] + [None] * 25 + [heartbeat()])
    run_link(conn)
    assert rate_requests(conn) == EXPECTED_REQUESTS * 2


def test_missing_attitude_asks_for_telemetry_again():
    # HEARTBEATs keep the link up for about 5 s, but no ATTITUDE arrives.
    conn = FakeConn([heartbeat()] + ([None] * 10 + [heartbeat()]) * 4)
    run_link(conn)
    assert rate_requests(conn) == EXPECTED_REQUESTS * 2


def test_a_failed_connect_is_retried():
    conn = FakeConn([heartbeat()])
    records, _ = run_link(ConnectionRefusedError("refused"), conn)
    events = [r["event"] for r in records if r["dir"] == "event"]
    assert events == ["connect_failed", "connected", "disconnected"]
    assert rate_requests(conn) == EXPECTED_REQUESTS


def test_bad_data_is_skipped():
    conn = FakeConn([M.MAVLink_bad_data(b"\x00\x01", "bad CRC"), heartbeat()])
    records, _ = run_link(conn)
    assert "BAD_DATA" not in [r.get("type") for r in records]


def test_send_refuses_a_flight_command_and_records_it():
    records = []
    link = VehicleLink("tcp:test:5762", SimOnlyGuard("vehicle"), records.append)
    arm = FakeMav().command_long_encode(
        1, 1, M.MAV_CMD_COMPONENT_ARM_DISARM, 0, 1, 0, 0, 0, 0, 0, 0
    )
    with pytest.raises(FlightCommandRefused):
        link.send(arm)
    assert [(r["dir"], r["type"], r["allowed"]) for r in records] == [
        ("out", "COMMAND_LONG", False)
    ]
