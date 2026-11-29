"""fly-replay: reading logs, timing, frames, the server and the command line."""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import time
from pathlib import Path

import pytest
from helpers import (
    attitude_fields,
    heartbeat_fields,
    load_records,
    record,
    schema_validator,
)
from websockets.asyncio.client import connect

from fly_bridge import replay as replay_module
from fly_bridge.records import to_json
from fly_bridge.replay import (
    Replay,
    choose_log,
    clock,
    describe,
    last_vehicle_time,
    list_logs,
    log_files,
    parse_args,
    parse_time,
    read_records,
    run_replay,
    scan_log,
)
from fly_bridge.server import TelemetryServer
from fly_bridge.telemetry import CORE_MESSAGES as TELEMETRY_MESSAGES
from fly_bridge.watch import format_frame

QHOVER = 18
SIM_SPEEDUP = {
    "param_id": "SIM_SPEEDUP",
    "param_value": 1.0,
    "param_type": 9,
    "param_count": 1546,
    "param_index": 65535,
}


def event(name: str, t: float) -> dict:
    return {
        "t_mono": t,
        "t_unix": 1_800_000_000.0 + t,
        "dir": "event",
        "event": name,
        "detail": "test",
    }


def flight(*, simulator: bool = True, tail: int = 2, gap: bool = False) -> list[dict]:
    """A 5 s log as the bridge writes it, starting at t_mono 100.

    Connected at 100.00, first HEARTBEAT at 100.02 (QHOVER, disarmed), armed from
    102.02, ATTITUDE every 0.1 s with roll rising 0.01 rad each time, the last message
    from the vehicle at 105.02, then the link drops and `tail` reconnect attempts follow.
    With gap, the link is down from 103.5 to 104.0.
    """
    records = [
        event("connected", 100.0),
        {
            "t_mono": 100.01,
            "t_unix": 1_800_000_100.01,
            "dir": "out",
            "type": "PARAM_REQUEST_READ",
            "allowed": True,
            "fields": {"param_id": "SIM_SPEEDUP", "param_index": -1},
        },
    ]
    if simulator:
        records.append(record("PARAM_VALUE", SIM_SPEEDUP, 100.03))
    for k in range(6):
        t = 100.02 + k
        records.append(record("HEARTBEAT", heartbeat_fields(QHOVER, armed=t > 102), t))
    for k in range(50):
        t = round(100.05 + 0.1 * k, 3)
        records.append(
            record("ATTITUDE", attitude_fields(roll=0.01 * k, boot_ms=1000 + k), t)
        )
    if gap:
        records += [event("disconnected", 103.5), event("connected", 104.0)]
    records.append(event("disconnected", 105.5))
    records += [event("connect_failed", 107.5 + 2 * n) for n in range(tail)]
    return sorted(records, key=lambda r: r["t_mono"])


def write_log(path: Path, records: list[dict], extra: str = "") -> Path:
    path.write_text(
        "".join(to_json(r) + "\n" for r in records) + extra, encoding="utf-8"
    )
    return path


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    return write_log(tmp_path / "bridge-20261128T120000Z.jsonl", flight())


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def started(path: Path, **options) -> tuple[Replay, FakeClock]:
    now = FakeClock()
    r = Replay(scan_log(path), now=now, **options)
    r.start_pass(r.prepare())
    r.feed_until(r.log_now())
    return r, now


# Reading logs


def test_scan_finds_the_start_the_end_and_the_source(log_path):
    info = scan_log(log_path)
    assert info.first_t == 100.0
    assert info.start_t == 100.02
    assert info.end_t == pytest.approx(105.02)
    assert info.duration_s == pytest.approx(5.02)
    assert info.source == "sitl"
    assert info.has_telemetry
    assert info.unix_at(101.0) == pytest.approx(1_800_000_101.0)


def test_a_log_without_the_simulator_answer_is_from_the_aircraft(tmp_path):
    info = scan_log(write_log(tmp_path / "a.jsonl", flight(simulator=False)))
    assert info.source == "vehicle"


def test_a_log_without_telemetry(tmp_path):
    path = write_log(
        tmp_path / "bridge-20261128T120000Z.jsonl", [event("connect_failed", 5.0)]
    )
    info = scan_log(path)
    assert not info.has_telemetry
    assert info.start_t is None and info.end_t is None
    with pytest.raises(LookupError, match="no telemetry"):
        choose_log(path)


def test_a_cut_off_last_line_is_skipped(tmp_path):
    path = write_log(
        tmp_path / "a.jsonl", flight(), extra='{"t_mono":110.0,"t_unix":18'
    )
    assert len(list(read_records(path))) == len(flight())
    assert scan_log(path).end_t == pytest.approx(105.02)


def test_lines_that_are_not_records_are_skipped(tmp_path):
    junk = 'not json\n[1, 2]\n{"t_mono": "soon", "dir": "in"}\n{"t_mono": 1, "t_unix": 1}\n'
    path = write_log(tmp_path / "a.jsonl", flight(), extra=junk)
    assert len(list(read_records(path))) == len(flight())


def test_the_end_is_found_behind_a_long_tail_of_reconnect_attempts(tmp_path):
    path = write_log(tmp_path / "a.jsonl", flight(tail=3000))
    assert path.stat().st_size > 4 * 64 * 1024  # several blocks from the end
    assert last_vehicle_time(path) == pytest.approx(105.02)


def test_the_recorded_takeoff_fixture_reads(tmp_path):
    records = load_records()
    path = write_log(tmp_path / "takeoff.jsonl", records)
    info = scan_log(path)
    assert info.has_telemetry
    assert info.end_t == pytest.approx(
        max(r["t_mono"] for r in records if r["dir"] == "in")
    )


def test_a_pass_starts_when_all_telemetry_has_arrived(tmp_path):
    # The recorded takeoff: the bridge connected, then the messages it asked for came in.
    records = load_records()
    path = write_log(tmp_path / "takeoff.jsonl", records)
    info = scan_log(path)
    first_hb = info.start_t
    arrivals = {}
    for r in records:
        if r["dir"] == "in" and r["t_mono"] >= first_hb:
            arrivals.setdefault(r["type"], r["t_mono"])
    assert info.ready_t == max(arrivals[kind] for kind in TELEMETRY_MESSAGES)
    assert info.ready_t > info.start_t

    r, _ = started(path)
    assert r.begin_t == info.ready_t
    frame = r.frame()
    stale = [name for name, field in frame["fields"].items() if field["stale"]]
    # A loop never starts with a grey HUD. This flight was recorded before the
    # simulator had a gimbal, so only the gimbal fields are unknown.
    assert stale == ["gimbal_pitch_rad", "gimbal_yaw_rad"]
    for name in (
        "roll_rad",
        "airspeed_m_s",
        "altitude_rel_m",
        "vtol_state",
        "flight_mode",
    ):
        assert frame["fields"][name]["value"] is not None, name


def test_start_zero_is_the_ready_moment(tmp_path):
    path = write_log(tmp_path / "takeoff.jsonl", load_records())
    info = scan_log(path)
    assert Replay(info, start_s=0.0).begin_t == info.ready_t


def test_a_log_where_some_telemetry_never_came_starts_at_the_heartbeat(log_path):
    info = scan_log(log_path)  # only HEARTBEAT and ATTITUDE in it
    assert info.ready_t is None
    assert Replay(info).begin_t == info.start_t


def test_log_files_are_newest_first(tmp_path):
    for name in [
        "bridge-20261128T120000Z.jsonl",
        "bridge-20261128T130000Z.jsonl",
        "bridge-20261128T130000Z-1.jsonl",
        "notes.jsonl",
        "bridge-old.txt",
    ]:
        (tmp_path / name).write_text("", encoding="utf-8")
    assert [p.name for p in log_files(tmp_path)] == [
        "bridge-20261128T130000Z-1.jsonl",
        "bridge-20261128T130000Z.jsonl",
        "bridge-20261128T120000Z.jsonl",
    ]


def test_a_folder_gives_its_newest_log_with_telemetry(tmp_path):
    write_log(tmp_path / "bridge-20261128T120000Z.jsonl", flight())
    write_log(
        tmp_path / "bridge-20261128T130000Z.jsonl", [event("connect_failed", 1.0)]
    )
    assert choose_log(tmp_path).path.name == "bridge-20261128T120000Z.jsonl"


def test_choose_log_says_what_is_missing(tmp_path):
    with pytest.raises(LookupError, match="No such file or folder"):
        choose_log(tmp_path / "missing")
    with pytest.raises(LookupError, match="No bridge logs"):
        choose_log(tmp_path)
    write_log(
        tmp_path / "bridge-20261128T120000Z.jsonl", [event("connect_failed", 1.0)]
    )
    with pytest.raises(LookupError, match="has telemetry"):
        choose_log(tmp_path)


# Times


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("83", 83.0),
        ("83.5", 83.5),
        ("1:23", 83.0),
        ("1:02:03", 3723.0),
        (" 0:05 ", 5.0),
    ],
)
def test_parse_time(text, seconds):
    assert parse_time(text) == seconds


@pytest.mark.parametrize(
    "text", ["", "-5", "1:60", "1.5:00", "1:2:3:4", "a:b", "1::2", "nan"]
)
def test_parse_time_rejects(text):
    with pytest.raises(ValueError, match="not a time"):
        parse_time(text)


def test_clock():
    assert clock(0) == "0:00"
    assert clock(83.9) == "1:23"
    assert clock(3723) == "1:02:03"
    assert clock(-1) == "0:00"


# Playing


def test_a_pass_starts_at_the_first_heartbeat(log_path):
    r, _ = started(log_path)
    frame = r.frame()
    assert frame["link"] == {"connected": True, "lost": False, "heartbeat_age_s": 0.0}
    assert frame["fields"]["flight_mode"]["value"] == "QHOVER"
    assert frame["fields"]["armed"]["value"] is False
    assert frame["replay"] == {
        "log": "bridge-20261128T120000Z.jsonl",
        "position_s": 0.02,
        "duration_s": 5.02,
    }


def test_records_apply_when_the_replay_clock_reaches_them(log_path):
    r, now = started(log_path)
    now.t = 2.5  # log time 102.52
    r.feed_until(r.log_now())
    frame = r.frame()
    assert frame["fields"]["armed"]["value"] is True
    assert frame["fields"]["roll_rad"]["value"] == pytest.approx(
        0.24
    )  # ATTITUDE at 102.45
    assert frame["replay"]["position_s"] == pytest.approx(2.52)


def test_frames_match_the_schema(log_path):
    r, now = started(log_path)
    validator = schema_validator()
    for t in (0.0, 1.3, 2.5, 4.9, 9.0):
        now.t = t
        r.feed_until(r.log_now())
        assert [e.message for e in validator.iter_errors(r.frame())] == []


def test_the_replay_clock_stops_at_the_end(log_path):
    r, now = started(log_path)
    now.t = 60.0
    assert r.feed_until(r.log_now()) is None
    assert r.log_now() == pytest.approx(105.02)
    frame = r.frame()
    assert frame["replay"]["position_s"] == pytest.approx(5.02)
    # The disconnect after the last message is past the end, so it is not played.
    assert frame["link"]["connected"] is True


def test_speed(log_path):
    r, now = started(log_path, speed=2.0)
    now.t = 1.0
    assert r.log_now() == pytest.approx(102.02)


def test_start_reads_everything_before_it(log_path):
    r, _ = started(log_path, start_s=3.0)
    assert r.begin_t == pytest.approx(103.0)
    frame = r.frame()
    assert frame["fields"]["armed"]["value"] is True
    assert frame["fields"]["flight_mode"]["value"] == "QHOVER"
    assert frame["link"]["connected"] is True
    assert frame["replay"]["position_s"] == pytest.approx(3.0)


def test_start_before_the_first_heartbeat_starts_at_it(log_path):
    assert Replay(scan_log(log_path), start_s=0.0).begin_t == 100.02


def test_start_past_the_end_is_refused(log_path):
    with pytest.raises(ValueError, match="past the end"):
        Replay(scan_log(log_path), start_s=6.0)


def test_a_link_drop_in_the_middle_is_played(tmp_path):
    r, now = started(write_log(tmp_path / "a.jsonl", flight(gap=True)))
    now.t = 3.55  # log time 103.57, inside the gap
    r.feed_until(r.log_now())
    assert r.frame()["link"]["connected"] is False
    now.t = 4.2
    r.feed_until(r.log_now())
    assert r.frame()["link"]["connected"] is True


def test_run_plays_to_the_end(log_path):
    r = Replay(scan_log(log_path), speed=50.0)
    asyncio.run(asyncio.wait_for(r.run(), timeout=10))
    assert r.passes == 1
    assert r.frame()["replay"]["position_s"] == pytest.approx(5.02)
    assert r.frame()["fields"]["roll_rad"]["value"] == pytest.approx(0.49)


def test_loop_plays_again_from_the_start(log_path):
    async def scenario() -> Replay:
        r = Replay(scan_log(log_path), speed=50.0, loop=True)
        task = asyncio.create_task(r.run())
        for _ in range(500):
            if r.passes >= 2:
                break
            await asyncio.sleep(0.01)
        task.cancel()
        return r

    assert asyncio.run(scenario()).passes >= 2


def test_the_server_sends_replayed_frames(log_path):
    async def scenario() -> list[dict]:
        r = Replay(scan_log(log_path), speed=5.0, loop=True)
        r.start_pass(r.prepare())
        server = TelemetryServer("127.0.0.1", 0, r.frame)
        tasks = [asyncio.create_task(r.run()), asyncio.create_task(server.run())]
        await asyncio.wait_for(server.ready.wait(), 5)
        async with connect(f"ws://127.0.0.1:{server.port}") as ws:
            frames = [
                json.loads(await asyncio.wait_for(ws.recv(), 5)) for _ in range(10)
            ]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        return frames

    frames = asyncio.run(scenario())
    validator = schema_validator()
    for frame in frames:
        assert [e.message for e in validator.iter_errors(frame)] == []
        assert frame["source"] == "sitl"
        assert frame["replay"]["log"] == "bridge-20261128T120000Z.jsonl"
    positions = [f["replay"]["position_s"] for f in frames]
    assert positions == sorted(positions)


# Command line


def test_run_replay_ends_with_the_log(log_path, caplog):
    caplog.set_level(logging.INFO)
    args = parse_args([str(log_path), "--speed", "50", "--ws-port", "0"], env={})
    assert asyncio.run(asyncio.wait_for(run_replay(args), timeout=10)) == 0
    assert "Reached the end of the log." in caplog.text
    assert "5.02" not in caplog.text  # times are shown as m:ss
    assert "0:05 of telemetry from the simulator" in caplog.text


def test_run_replay_explains_a_busy_port(log_path, caplog):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        args = parse_args([str(log_path), "--ws-port", str(port)], env={})
        assert asyncio.run(asyncio.wait_for(run_replay(args), timeout=10)) == 1
    assert "The bridge is probably running" in caplog.text


def test_a_stop_while_reading_the_log_ends_cleanly(log_path, monkeypatch):
    def slow_choose_log(target: Path):
        time.sleep(0.5)  # like reading a very long log
        return scan_log(log_path)

    monkeypatch.setattr(replay_module, "choose_log", slow_choose_log)

    async def scenario() -> int:
        stop = asyncio.Event()
        asyncio.get_running_loop().call_later(0.1, stop.set)
        args = parse_args([str(log_path), "--ws-port", "0"], env={})
        return await run_replay(args, stop)

    assert asyncio.run(asyncio.wait_for(scenario(), timeout=10)) == 0


def test_a_stop_while_playing_ends_cleanly(log_path):
    async def scenario() -> int:
        stop = asyncio.Event()
        asyncio.get_running_loop().call_later(0.3, stop.set)
        args = parse_args([str(log_path), "--loop", "--ws-port", "0"], env={})
        return await run_replay(args, stop)

    assert asyncio.run(asyncio.wait_for(scenario(), timeout=10)) == 0


def test_run_replay_explains_a_missing_log(tmp_path, caplog):
    args = parse_args([str(tmp_path / "nothing")], env={})
    assert asyncio.run(run_replay(args)) == 1
    assert "No such file or folder" in caplog.text


def test_settings_come_from_the_environment_like_the_bridge():
    env = {"FLY_LOG_DIR": "/data/logs", "FLY_WS_HOST": "0.0.0.0", "FLY_WS_PORT": "9000"}
    args = parse_args([], env=env)
    assert (args.log, args.ws_host, args.ws_port) == ("/data/logs", "0.0.0.0", 9000)
    assert (args.loop, args.speed, args.start, args.list) == (False, 1.0, None, False)
    args = parse_args(
        ["x.jsonl", "--loop", "--speed", "2.5", "--start", "1:23"], env={}
    )
    assert (args.log, args.loop, args.speed, args.start) == ("x.jsonl", True, 2.5, 83.0)


@pytest.mark.parametrize(
    "argv", [["--speed", "0"], ["--speed", "fast"], ["--start", "1:99"]]
)
def test_bad_settings_are_refused(argv):
    with pytest.raises(SystemExit):
        parse_args(argv, env={})


def test_list_shows_each_log(tmp_path, capsys):
    write_log(tmp_path / "bridge-20261128T120000Z.jsonl", flight())
    write_log(
        tmp_path / "bridge-20261128T130000Z.jsonl", [event("connect_failed", 1.0)]
    )
    assert list_logs(tmp_path) == 0
    out = capsys.readouterr().out
    assert "newest first" in out
    lines = [line.strip() for line in out.splitlines() if "bridge-" in line]
    assert lines[0].startswith("bridge-20261128T130000Z.jsonl") and lines[0].endswith(
        "no telemetry"
    )
    assert lines[1].startswith("bridge-20261128T120000Z.jsonl")
    assert "0:05 from the simulator, armed at 0:02" in lines[1]


def test_describe_names_the_aircraft(tmp_path):
    info = scan_log(write_log(tmp_path / "a.jsonl", flight(simulator=False)))
    assert "from the aircraft" in describe(info)


def test_list_of_a_missing_folder(tmp_path, capsys):
    assert list_logs(tmp_path / "missing") == 1


def test_replay_never_opens_a_vehicle_connection():
    # Safety: replay reads a file and serves frames. It has no MAVLink link at all.
    source = Path(replay_module.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "mavlink_connection",
        "vehicle_link",
        "fly_bridge.link",
        ".send(",
    ):
        assert forbidden not in source, forbidden


def test_watch_telemetry_says_replay(log_path):
    r, now = started(log_path)
    now.t = 2.5
    r.feed_until(r.log_now())
    assert format_frame(r.frame()).startswith(
        "REPLAY 0:02/0:05 | link ok | QHOVER armed | "
    )
