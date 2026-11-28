"""Checks a running bridge, or fly-replay. Skipped unless FLY_BRIDGE_WS_URL is set.

    docker compose up -d
    FLY_BRIDGE_WS_URL=ws://127.0.0.1:8765 uv run pytest tests/test_live.py -v

Set FLY_EXPECT_REPLAY=1 when fly-replay serves the WebSocket. CI runs it against the
bridge and the simulator in Docker, then against fly-replay with the simulator off.
"""

import asyncio
import json
import os
import time

import pytest
from helpers import schema_validator
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidHandshake

URL = os.environ.get("FLY_BRIDGE_WS_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="set FLY_BRIDGE_WS_URL to check a running bridge"
)


async def connect_when_ready(url: str, wait_s: float = 30.0):
    """Connect, retrying while the server starts. Right after a container starts,
    Docker can accept a connection and then reset it, before the server listens."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return await connect(url, open_timeout=10)
        except (OSError, TimeoutError, InvalidHandshake):
            if time.monotonic() > deadline:
                raise
            await asyncio.sleep(1.0)


def test_running_bridge_sends_fresh_valid_frames_20_times_per_second():
    validator = schema_validator()

    def check(frame):
        errors = [e.message for e in validator.iter_errors(frame)]
        assert errors == [], errors

    async def scenario():
        async with await connect_when_ready(URL) as ws:
            # The simulator may still be starting: wait up to 90 s for fresh telemetry.
            deadline = time.monotonic() + 90
            while True:
                frame = json.loads(await asyncio.wait_for(ws.recv(), 5))
                check(frame)
                fresh = (
                    not frame["link"]["lost"]
                    and not frame["fields"]["roll_rad"]["stale"]
                )
                if fresh:
                    break
                assert time.monotonic() < deadline, (
                    f"no fresh telemetry: {frame['link']}"
                )
            count, end = 0, time.monotonic() + 2.0
            while time.monotonic() < end:
                frame = json.loads(await asyncio.wait_for(ws.recv(), 5))
                check(frame)
                count += 1
        return frame, count

    frame, count = asyncio.run(scenario())
    assert frame["source"] == os.environ.get("FLY_EXPECT_SOURCE", "sitl")
    # FLY_EXPECT_REPLAY=1 checks fly-replay instead of the bridge: its frames say so.
    if os.environ.get("FLY_EXPECT_REPLAY"):
        assert frame["replay"]["log"].startswith("bridge-")
    else:
        assert "replay" not in frame
    assert frame["link"]["connected"] is True
    assert frame["fields"]["flight_mode"]["value"]
    for name in ("roll_rad", "airspeed_m_s", "altitude_rel_m", "vtol_state"):
        assert frame["fields"][name]["stale"] is False, name
    assert 30 <= count <= 50  # about 20 per second for 2 s
