"""Cockpit controls in the bridge: packets, the forwarder, the guard, the UDP port."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import signal
import socket

import pytest
from helpers import REPO, FakeLink, confirmed_guard, schema_validator
from jsonschema import Draft202012Validator
from websockets.asyncio.client import connect

from fly_bridge import controls, udp_input
from fly_bridge.bridge import parse_args, run_bridge
from fly_bridge.controls import (
    IGNORE,
    RELEASE,
    SILENT,
    WAITING,
    ControlsForwarder,
    ControlsPacket,
    parse_controls,
)
from fly_bridge.guard import FlightCommandRefused, SimOnlyGuard
from fly_bridge.vehicle_link import VehicleLink

SCHEMA = REPO / "interfaces" / "controls.schema.json"
VEHICLE = (1, 1)
STICKS = [1500, 1700, 1000, 1400, None, None, None, None]


def packet_dict(**changes) -> dict:
    data = {
        "type": "controls",
        "version": 1,
        "session": "a1b2c3d4",
        "sequence": 7,
        "state": "active",
        "channels": list(STICKS),
        "detail": None,
    }
    data.update(changes)
    return data


def encode(data: dict) -> bytes:
    return json.dumps(data).encode()


def packet(**changes) -> ControlsPacket:
    parsed = parse_controls(encode(packet_dict(**changes)))
    assert parsed is not None
    return parsed


def schema_errors(data) -> list[str]:
    with open(SCHEMA, encoding="utf-8") as f:
        validator = Draft202012Validator(json.load(f))
    return [e.message for e in validator.iter_errors(data)]


# Packets


def test_the_controls_schema_is_valid_json_schema():
    with open(SCHEMA, encoding="utf-8") as f:
        Draft202012Validator.check_schema(json.load(f))


def test_a_packet_is_read():
    data = packet_dict()
    assert schema_errors(data) == []
    assert parse_controls(encode(data)) == ControlsPacket(
        "a1b2c3d4", 7, "active", tuple(STICKS), None
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "telemetry"},
        {"version": 2},
        {"version": True},
        {"session": ""},
        {"sequence": -1},
        {"sequence": True},
        {"state": "flying"},
        {"channels": STICKS[:7]},
        {"channels": [999, *STICKS[1:]]},
        {"channels": [2001, *STICKS[1:]]},
        {"channels": [True, *STICKS[1:]]},
        {"channels": [1500.5, *STICKS[1:]]},
        {"sequence": 7.5},
        {"detail": "x" * 201},
        {"extra": 1},
    ],
)
def test_broken_packets_are_refused_like_the_schema(changes):
    data = packet_dict(**changes)
    assert schema_errors(data) != []
    assert parse_controls(encode(data)) is None


def test_whole_numbers_written_as_decimals_are_read_like_the_schema():
    data = packet_dict(version=1.0, sequence=7.0, channels=[1500.0, *STICKS[1:]])
    assert schema_errors(data) == []
    assert parse_controls(encode(data)) == packet()


def test_a_missing_key_is_refused():
    data = packet_dict()
    del data["detail"]
    assert schema_errors(data) != []
    assert parse_controls(encode(data)) is None


@pytest.mark.parametrize("data", [b"", b"not json", b"[1, 2]", b"{" * 3000])
def test_other_data_is_refused(data):
    assert parse_controls(data) is None


# The forwarder


def channels_of(msg) -> list[int]:
    return [getattr(msg, f"chan{i}_raw") for i in range(1, 9)]


def forwarder(guard=None, **link_options):
    link = FakeLink(guard or confirmed_guard(), **link_options)
    return ControlsForwarder(link, link.guard, clock=lambda: 0.0), link


def test_nothing_is_sent_before_any_input():
    fw, link = forwarder()
    fw.tick(1.0)
    assert link.sent == []
    assert fw.status() == {"state": "off", "detail": None}


def test_fresh_input_goes_to_the_vehicle_as_an_rc_override():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.02)
    (msg,) = link.sent
    assert msg.get_type() == "RC_CHANNELS_OVERRIDE"
    assert (msg.target_system, msg.target_component) == VEHICLE
    assert channels_of(msg) == [1500, 1700, 1000, 1400, IGNORE, IGNORE, IGNORE, IGNORE]
    assert fw.status() == {"state": "active", "detail": None}


def test_input_that_stops_is_released_once():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.1)
    fw.tick(10.6)  # 0.6 s without a packet
    fw.tick(10.7)
    assert len(link.sent) == 2
    assert channels_of(link.sent[1]) == [RELEASE] * 4 + [IGNORE] * 4
    assert fw.status() == {"state": "lost", "detail": SILENT}


def test_a_failsafe_packet_releases_at_once():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.receive(
        packet(
            sequence=8, state="failsafe", channels=[None] * 8, detail="Unplugged: Stick"
        ),
        now=10.02,
    )
    fw.tick(10.02)
    assert channels_of(link.sent[-1]) == [RELEASE] * 4 + [IGNORE] * 4
    assert fw.status() == {"state": "lost", "detail": "Unplugged: Stick"}


def test_stopping_fly_controls_releases_and_turns_off():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.receive(packet(sequence=8, state="stopped", channels=[None] * 8), now=10.1)
    fw.tick(10.1)
    assert channels_of(link.sent[-1]) == [RELEASE] * 4 + [IGNORE] * 4
    assert fw.status() == {"state": "off", "detail": "fly-controls stopped."}


def test_only_a_confirmed_simulator_gets_stick_input():
    fw, link = forwarder(guard=SimOnlyGuard("sitl"))  # not confirmed yet
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    assert fw.status() == {"state": "lost", "detail": WAITING}


def test_a_real_vehicle_never_gets_stick_input():
    # Even if something claimed a simulator answer, a "vehicle" bridge refuses.
    fw, link = forwarder(guard=confirmed_guard("vehicle"))
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    with pytest.raises(FlightCommandRefused, match="RC_CHANNELS_OVERRIDE"):
        link.send(controls._MAV.MAVLink_rc_channels_override_message(1, 1, *[1500] * 8))


def test_the_real_vehicle_link_refuses_overrides_on_a_vehicle():
    link = VehicleLink("tcp:127.0.0.1:1", SimOnlyGuard("vehicle"), lambda record: None)
    msg = controls._MAV.MAVLink_rc_channels_override_message(1, 1, *[1500] * 8)
    with pytest.raises(FlightCommandRefused):
        link.send(msg)


def test_no_vehicle_means_nothing_is_sent():
    fw, link = forwarder(target=None)
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    assert fw.status()["state"] == "lost"


def test_a_failed_send_is_reported_not_raised():
    fw, _ = forwarder(fail=ConnectionError("not connected to the vehicle"))
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert fw.status() == {"state": "lost", "detail": WAITING}


def test_late_and_repeated_packets_are_ignored_but_a_new_session_is_taken():
    fw, link = forwarder()
    fw.receive(packet(sequence=5), now=10.0)
    fw.receive(packet(sequence=5, channels=[2000, *STICKS[1:]]), now=10.01)
    fw.receive(packet(sequence=4, channels=[2000, *STICKS[1:]]), now=10.02)
    fw.tick(10.03)
    assert channels_of(link.sent[-1])[0] == 1500
    assert fw.ignored == 2
    fw.receive(
        packet(session="new", sequence=0, channels=[1800, *STICKS[1:]]), now=10.04
    )
    fw.tick(10.05)
    assert channels_of(link.sent[-1])[0] == 1800


def test_release_on_shutdown():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.release()
    assert channels_of(link.sent[-1]) == [RELEASE] * 4 + [IGNORE] * 4
    fw.release()  # nothing left to release
    assert len(link.sent) == 2


def test_frames_with_the_controls_key_match_the_schema():
    from fly_bridge.telemetry import TelemetryState

    validator = schema_validator()
    for status in (
        {"state": "active", "detail": None},
        {"state": "lost", "detail": "Unplugged: Extreme 3D"},
        {"state": "off", "detail": "fly-controls stopped."},
    ):
        frame = TelemetryState("sitl").frame(10.0, 1_800_000_010.0)
        frame["controls"] = status
        assert [e.message for e in validator.iter_errors(frame)] == []
    frame["controls"] = {"state": "flying", "detail": None}
    assert list(validator.iter_errors(frame)) != []


# The UDP port


def test_packets_arrive_over_udp():
    async def scenario():
        fw, _ = forwarder()
        transport = await controls.listen("127.0.0.1", 0, fw, clock=lambda: 5.0)
        port = transport.get_extra_info("sockname")[1]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(b"not a packet", ("127.0.0.1", port))
            sock.sendto(encode(packet_dict()), ("127.0.0.1", port))
            for _ in range(100):
                if fw.latest is not None:
                    break
                await asyncio.sleep(0.01)
        transport.close()
        return fw

    fw = asyncio.run(scenario())
    assert fw.latest == packet()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_vehicle_bridge_does_not_listen_for_controls(tmp_path, caplog):
    caplog.set_level("INFO")
    ws_port = free_port()
    args = parse_args(
        [
            "--source",
            "vehicle",
            "--url",
            f"tcp:127.0.0.1:{free_port()}",
            "--ws-port",
            str(ws_port),
            "--log-dir",
            str(tmp_path),
            "--controls-port",
            "0",
            "--head-port",
            "0",
        ],
        env={},
    )

    async def scenario():
        bridge = asyncio.create_task(run_bridge(args))
        for _ in range(50):
            try:
                async with connect(f"ws://127.0.0.1:{ws_port}") as ws:
                    frame = json.loads(await asyncio.wait_for(ws.recv(), 2))
                break
            except OSError:
                await asyncio.sleep(0.1)
        os.kill(os.getpid(), signal.SIGTERM)
        return frame, await asyncio.wait_for(bridge, 5)

    frame, exit_code = asyncio.run(scenario())
    assert exit_code == 0
    assert "controls" not in frame
    assert "Cockpit controls and head tracking are off" in caplog.text
    assert "Cockpit controls on udp" not in caplog.text


def test_a_controls_port_in_use_stops_the_bridge_cleanly(tmp_path, caplog):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
        taken.bind(("127.0.0.1", 0))
        args = parse_args(
            [
                "--source",
                "sitl",
                "--url",
                f"tcp:127.0.0.1:{free_port()}",
                "--ws-port",
                str(free_port()),
                "--log-dir",
                str(tmp_path),
                "--controls-port",
                str(taken.getsockname()[1]),
                "--head-port",
                "0",
            ],
            env={},
        )
        exit_code = asyncio.run(asyncio.wait_for(run_bridge(args), 5))
    assert exit_code == 1
    assert "Cannot open the cockpit controls port" in caplog.text
    assert "Is another bridge running?" in caplog.text


def test_controls_settings_from_the_environment():
    env = {
        "FLY_SOURCE": "sitl",
        "FLY_CONTROLS_HOST": "0.0.0.0",
        "FLY_CONTROLS_PORT": "9001",
    }
    args = parse_args([], env=env)
    assert (args.controls_host, args.controls_port) == ("0.0.0.0", 9001)
    defaults = parse_args(["--source", "sitl"], env={})
    assert (defaults.controls_host, defaults.controls_port) == ("127.0.0.1", 8766)
    with pytest.raises(SystemExit):
        parse_args(["--source", "sitl", "--controls-port", "70000"], env={})


def test_the_bridge_image_listens_for_controls_on_all_addresses():
    dockerfile = (REPO / "ground" / "bridge" / "Dockerfile").read_text()
    assert "FLY_CONTROLS_HOST=0.0.0.0" in dockerfile
    assert "8766/udp" in dockerfile


def test_packet_dicts_are_not_shared():
    a = packet_dict()
    b = copy.deepcopy(a)
    a["channels"][0] = 2000
    assert b["channels"][0] == 1500


def test_the_log_says_why_in_whole_sentences(caplog):
    fwd, _ = forwarder()
    with caplog.at_level(logging.WARNING, logger="fly_bridge.controls"):
        fwd.receive(packet(state="failsafe", detail="Unplugged: Extreme 3D"), now=0.0)
        fwd.tick(now=0.0)
    assert (
        "Cockpit controls lost: Unplugged: Extreme 3D. Control is back with the radio."
        in caplog.text
    )
    assert (
        udp_input.sentence("No input from fly-controls.")
        == "No input from fly-controls."
    )
    assert udp_input.sentence(None) == "No reason given."


def test_lan_mode_keeps_the_sticks_port_on_this_computer():
    # compose.lan.yaml opens telemetry and head angles to the network for the headset.
    # Stick input must only ever come from the ground PC itself.
    lan = (REPO / "compose.lan.yaml").read_text()
    mappings = [
        line.strip()[2:].strip('"')
        for line in lan.splitlines()
        if line.strip().startswith('- "')
    ]
    assert [m for m in mappings if m.endswith(":8766/udp")] == [
        "127.0.0.1:8766:8766/udp"
    ]
    assert "0.0.0.0:8765:8765" in mappings
    assert "0.0.0.0:8767:8767/udp" in mappings
