"""Head tracking (M7): head packets to GIMBAL_MANAGER_SET_PITCHYAW, in SITL only."""

from __future__ import annotations

import asyncio
import copy
import json
import math
import socket

import pytest
from helpers import REPO, FakeLink, confirmed_guard, schema_validator
from jsonschema import Draft202012Validator

from fly_bridge import head
from fly_bridge.bridge import parse_args, run_bridge
from fly_bridge.guard import FlightCommandRefused, SimOnlyGuard
from fly_bridge.head import SILENT, WAITING, HeadForwarder, HeadPacket, parse_head
from fly_bridge.telemetry import TelemetryState
from fly_bridge.vehicle_link import VehicleLink

SCHEMA = REPO / "interfaces" / "head.schema.json"
M = head._MAV


def packet_dict(**changes) -> dict:
    data = {
        "type": "head",
        "version": 1,
        "session": "a1b2c3d4",
        "sequence": 7,
        "state": "active",
        "yaw_rad": 0.7,
        "pitch_rad": -0.5,
        "detail": None,
    }
    data.update(changes)
    return data


def encode(data: dict) -> bytes:
    return json.dumps(data).encode()


def packet(**changes) -> HeadPacket:
    parsed = parse_head(encode(packet_dict(**changes)))
    assert parsed is not None
    return parsed


LOST = {"state": "lost", "yaw_rad": None, "pitch_rad": None, "detail": "Headset off"}
STOPPED = {"state": "stopped", "yaw_rad": None, "pitch_rad": None, "detail": "Bye."}


def schema_errors(data) -> list[str]:
    with open(SCHEMA, encoding="utf-8") as f:
        validator = Draft202012Validator(json.load(f))
    return [e.message for e in validator.iter_errors(data)]


# Packets


def test_the_head_schema_is_valid_json_schema():
    with open(SCHEMA, encoding="utf-8") as f:
        Draft202012Validator.check_schema(json.load(f))


def test_a_packet_is_read():
    assert schema_errors(packet_dict()) == []
    assert packet() == HeadPacket("a1b2c3d4", 7, "active", 0.7, -0.5, None)


@pytest.mark.parametrize("changes", [LOST, STOPPED])
def test_lost_and_stopped_packets_have_no_angles(changes):
    assert schema_errors(packet_dict(**changes)) == []
    read = packet(**changes)
    assert (read.state, read.yaw_rad, read.pitch_rad) == (changes["state"], None, None)
    assert read.detail == changes["detail"]


def test_whole_numbers_are_angles_too_like_the_schema():
    assert schema_errors(packet_dict(yaw_rad=0, pitch_rad=1)) == []
    read = packet(yaw_rad=0, pitch_rad=1)
    assert (read.yaw_rad, read.pitch_rad) == (0.0, 1.0)


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "controls"},
        {"version": 2},
        {"session": ""},
        {"session": "x" * 65},
        {"sequence": -1},
        {"sequence": 7.5},
        {"state": "paused"},
        {"yaw_rad": 3.5},
        {"yaw_rad": -3.5},
        {"pitch_rad": 1.6},
        {"pitch_rad": -1.6},
        {"yaw_rad": "left"},
        {"yaw_rad": True},
        {"yaw_rad": None},
        {"state": "lost", "yaw_rad": 0.1, "pitch_rad": None, "detail": None},
        {"detail": "x" * 201},
        {"extra": 1},
    ],
)
def test_broken_packets_are_refused_like_the_schema(changes):
    data = packet_dict(**changes)
    assert schema_errors(data) != []
    assert parse_head(encode(data)) is None


def test_a_missing_key_is_refused():
    data = packet_dict()
    del data["detail"]
    assert schema_errors(data) != []
    assert parse_head(encode(data)) is None


@pytest.mark.parametrize(
    "data",
    [
        b"not json",
        b"[1, 2]",
        b"\xff\xfe",
        json.dumps(packet_dict()).replace("0.7", "NaN").encode(),
        json.dumps(packet_dict(detail="x" * 3000)).encode(),
    ],
)
def test_other_data_is_refused(data):
    assert parse_head(data) is None


# The forwarder


def forwarder(guard=None, **link_options):
    link = FakeLink(guard or confirmed_guard(), **link_options)
    return HeadForwarder(link, link.guard, clock=lambda: 0.0), link


def is_neutral(msg) -> bool:
    return (
        msg.get_type() == "GIMBAL_MANAGER_SET_PITCHYAW"
        and msg.flags == M.GIMBAL_MANAGER_FLAGS_NEUTRAL
        and math.isnan(msg.pitch)
        and math.isnan(msg.yaw)
    )


def test_nothing_is_sent_before_any_input():
    fw, link = forwarder()
    fw.tick(5.0)
    assert link.sent == []
    assert fw.status() == {"state": "off", "detail": None}


def test_fresh_angles_point_the_gimbal_relative_to_the_nose():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.02)
    [msg] = link.sent
    assert msg.get_type() == "GIMBAL_MANAGER_SET_PITCHYAW"
    assert (msg.target_system, msg.target_component) == (1, 1)
    assert msg.flags == 0  # no YAW_LOCK: yaw follows the nose
    assert msg.gimbal_device_id == 0  # the primary gimbal
    assert (msg.pitch, msg.yaw) == (-0.5, 0.7)
    assert math.isnan(msg.pitch_rate) and math.isnan(msg.yaw_rate)
    assert fw.status() == {"state": "active", "detail": None}
    # It goes on sending the newest angles while they are fresh.
    fw.receive(packet(sequence=8, yaw_rad=-0.2), now=10.03)
    fw.tick(10.04)
    assert link.sent[-1].yaw == pytest.approx(-0.2)


def test_angles_that_stop_center_the_gimbal_once():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.tick(10.4)
    assert len(link.sent) == 2  # still fresh
    fw.tick(10.6)
    assert is_neutral(link.sent[-1])
    assert fw.status() == {"state": "lost", "detail": SILENT}
    fw.tick(10.8)
    fw.tick(11.0)
    assert len(link.sent) == 3  # centered once, then quiet


def test_a_lost_head_centers_the_camera_at_once():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.receive(packet(sequence=8, **LOST), now=10.02)
    fw.tick(10.02)
    assert is_neutral(link.sent[-1])
    assert fw.status() == {"state": "lost", "detail": "Headset off"}


def test_stopping_centers_the_camera_and_turns_off():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.receive(packet(sequence=8, **STOPPED), now=10.02)
    fw.tick(10.02)
    assert is_neutral(link.sent[-1])
    assert fw.status() == {"state": "off", "detail": "Bye."}


def test_the_camera_is_only_centered_when_it_followed_us():
    fw, link = forwarder()
    fw.receive(packet(**LOST), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    assert fw.status() == {"state": "lost", "detail": "Headset off"}


def test_only_a_confirmed_simulator_gets_head_angles():
    fw, link = forwarder(guard=SimOnlyGuard("sitl"))  # not confirmed yet
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    assert fw.status() == {"state": "lost", "detail": WAITING}


def test_a_real_vehicle_never_gets_head_angles():
    fw, link = forwarder(guard=confirmed_guard("vehicle"))
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    msg = M.MAVLink_gimbal_manager_set_pitchyaw_message(
        1, 1, 0, 0, 0.1, 0.2, math.nan, math.nan
    )
    with pytest.raises(FlightCommandRefused, match="GIMBAL_MANAGER_SET_PITCHYAW"):
        link.send(msg)


def test_the_real_vehicle_link_refuses_gimbal_messages_on_a_vehicle():
    link = VehicleLink("tcp:127.0.0.1:1", SimOnlyGuard("vehicle"), lambda record: None)
    msg = M.MAVLink_gimbal_manager_set_pitchyaw_message(
        1, 1, 0, 0, 0.1, 0.2, math.nan, math.nan
    )
    with pytest.raises(FlightCommandRefused):
        link.send(msg)


def test_no_vehicle_means_nothing_is_sent():
    fw, link = forwarder(target=None)
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert link.sent == []
    assert fw.status() == {"state": "lost", "detail": WAITING}


def test_a_failed_send_is_reported_not_raised():
    fw, _ = forwarder(fail=ConnectionError("not connected to the vehicle"))
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    assert fw.status() == {"state": "lost", "detail": WAITING}


def test_late_and_repeated_packets_are_ignored_but_a_new_session_is_taken():
    fw, _ = forwarder()
    fw.receive(packet(sequence=7), now=10.0)
    fw.receive(packet(sequence=7, yaw_rad=1.0), now=10.01)
    fw.receive(packet(sequence=6, yaw_rad=1.0), now=10.02)
    assert fw.ignored == 2
    assert fw.latest.yaw_rad == 0.7
    fw.receive(packet(session="new run", sequence=0, yaw_rad=-1.0), now=10.03)
    assert fw.latest.yaw_rad == -1.0


def test_release_on_shutdown_centers_the_camera():
    fw, link = forwarder()
    fw.receive(packet(), now=10.0)
    fw.tick(10.0)
    fw.release()
    assert is_neutral(link.sent[-1])
    fw.release()
    assert len(link.sent) == 2


# Frames, the port, and the settings


def test_frames_with_the_head_key_match_the_schema():
    validator = schema_validator()
    for status in (
        {"state": "active", "detail": None},
        {"state": "lost", "detail": SILENT},
        {"state": "off", "detail": "The head tracker stopped."},
    ):
        frame = TelemetryState("sitl").frame(10.0, 1_800_000_010.0)
        frame["head"] = status
        assert [e.message for e in validator.iter_errors(frame)] == []
    bad = copy.deepcopy(frame)
    bad["head"] = {"state": "looking", "detail": None}
    assert list(validator.iter_errors(bad)) != []


def test_packets_arrive_over_udp():
    async def scenario():
        fw, _ = forwarder()
        transport = await head.listen("127.0.0.1", 0, fw, clock=lambda: 5.0)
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

    assert asyncio.run(scenario()).latest == packet()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_head_port_in_use_stops_the_bridge_cleanly(tmp_path, caplog):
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
                "0",
                "--head-port",
                str(taken.getsockname()[1]),
            ],
            env={},
        )
        exit_code = asyncio.run(asyncio.wait_for(run_bridge(args), 5))
    assert exit_code == 1
    assert "Cannot open the head tracking port" in caplog.text


def test_head_settings_from_the_environment():
    env = {"FLY_SOURCE": "sitl", "FLY_HEAD_HOST": "0.0.0.0", "FLY_HEAD_PORT": "9002"}
    args = parse_args([], env=env)
    assert (args.head_host, args.head_port) == ("0.0.0.0", 9002)
    defaults = parse_args(["--source", "sitl"], env={})
    assert (defaults.head_host, defaults.head_port) == ("127.0.0.1", 8767)
    with pytest.raises(SystemExit):
        parse_args(["--source", "sitl", "--head-port", "70000"], env={})


def test_the_bridge_image_and_compose_open_the_head_port():
    dockerfile = (REPO / "ground" / "bridge" / "Dockerfile").read_text()
    assert "FLY_HEAD_HOST=0.0.0.0" in dockerfile
    assert "8767/udp" in dockerfile
    compose = (REPO / "compose.yaml").read_text()
    assert '"127.0.0.1:8767:8767/udp"' in compose
