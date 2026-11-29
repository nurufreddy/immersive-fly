import asyncio
import json
import os
import signal
import socket

import pytest
from websockets.asyncio.client import connect

from fly_bridge.bridge import parse_args, run_bridge


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Settings


def test_source_is_required():
    with pytest.raises(SystemExit):
        parse_args([], env={})


def test_settings_from_the_environment():
    env = {
        "FLY_SOURCE": "sitl",
        "FLY_MAVLINK_URL": "tcp:sim:5762",
        "FLY_WS_HOST": "0.0.0.0",
        "FLY_WS_PORT": "9000",
        "FLY_LOG_DIR": "/data/logs",
    }
    args = parse_args([], env=env)
    assert (args.source, args.url, args.ws_host, args.ws_port, args.log_dir) == (
        "sitl",
        "tcp:sim:5762",
        "0.0.0.0",
        9000,
        "/data/logs",
    )


def test_command_line_wins_over_the_environment():
    args = parse_args(
        ["--source", "vehicle", "--ws-port", "8000"], env={"FLY_SOURCE": "sitl"}
    )
    assert (args.source, args.ws_port) == ("vehicle", 8000)


@pytest.mark.parametrize(
    "argv",
    [["--source", "simulator"], ["--source", "sitl", "--ws-port", "70000"]],
)
def test_bad_settings_are_rejected(argv):
    with pytest.raises(SystemExit):
        parse_args(argv, env={})


def test_bad_port_in_the_environment_is_rejected():
    with pytest.raises(SystemExit):
        parse_args([], env={"FLY_SOURCE": "sitl", "FLY_WS_PORT": "abc"})


# The whole bridge, with no vehicle to talk to


def test_bridge_serves_link_lost_logs_and_stops_on_sigterm(tmp_path):
    ws_port = free_port()
    args = parse_args(
        [
            "--source",
            "sitl",
            "--url",
            f"tcp:127.0.0.1:{free_port()}",  # nothing listens here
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
        for _ in range(50):  # wait for the WebSocket server
            try:
                async with connect(f"ws://127.0.0.1:{ws_port}") as ws:
                    frame = json.loads(await asyncio.wait_for(ws.recv(), 2))
                break
            except OSError:
                await asyncio.sleep(0.1)
        os.kill(os.getpid(), signal.SIGTERM)  # what Docker sends on stop
        return frame, await asyncio.wait_for(bridge, 5)

    frame, exit_code = asyncio.run(scenario())
    assert exit_code == 0
    assert frame["source"] == "sitl"
    assert frame["link"] == {"connected": False, "lost": True, "heartbeat_age_s": None}
    assert frame["controls"] == {"state": "off", "detail": None}
    assert frame["head"] == {"state": "off", "detail": None}
    (log_file,) = tmp_path.glob("bridge-*.jsonl")
    events = [
        json.loads(line).get("event") for line in log_file.read_text().splitlines()
    ]
    assert "connect_failed" in events
