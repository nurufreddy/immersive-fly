"""Cockpit controls end to end, on a running bridge and SITL. Skipped unless
FLY_LIVE_CONTROLS is set.

    docker compose up -d
    FLY_LIVE_CONTROLS=1 uv run pytest tests/test_live_controls.py -v

The test plays fly-controls: it sends controls packets (interfaces/controls.schema.json)
to the bridge on UDP 8766. It watches what the simulator does with them on SITL's spare
port, TCP 5763: RC_CHANNELS has the stick values ArduPilot flies with. It checks that the
sticks reach the simulator, that the bridge gives them back when fly-controls goes silent
(well before ArduPilot's own 3 s override timeout) and when it stops, and that the
WebSocket frames say so in their "controls" key. CI runs it against the stack in Docker.

Settings: FLY_CONTROLS_ADDR (default 127.0.0.1:8766), FLY_SITL_SPARE_URL (default
tcp:127.0.0.1:5763), FLY_BRIDGE_WS_URL (default ws://127.0.0.1:8765).
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
import threading
import time
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pymavlink import mavutil
from websockets.asyncio.client import connect as ws_connect

from fly_bridge.link import READER_COMPONENT
from fly_bridge.link import connect as mavlink_connect

pytestmark = pytest.mark.skipif(
    not os.environ.get("FLY_LIVE_CONTROLS"),
    reason="set FLY_LIVE_CONTROLS=1 to check cockpit controls on a running stack",
)

HOST, _, PORT = os.environ.get("FLY_CONTROLS_ADDR", "127.0.0.1:8766").rpartition(":")
SPARE_URL = os.environ.get("FLY_SITL_SPARE_URL", "tcp:127.0.0.1:5763")
WS_URL = os.environ.get("FLY_BRIDGE_WS_URL", "ws://127.0.0.1:8765")
SCHEMA = Path(__file__).parents[3] / "interfaces" / "controls.schema.json"
M = mavutil.mavlink

STICKS = [1700, 1300, 1200, 1600, None, None, None, None]  # roll, pitch, throttle, yaw
NO_CHANNELS = [None] * 8
RC_CHANNELS_HZ = 20
# ArduPilot drops an override by itself 3 s after the last one (RC_OVERRIDE_TIME). The
# bridge must release first: it stops after 0.5 s of silence.
BRIDGE_RELEASE_S = 2.0


class Sticks:
    """Sends controls packets 50 times per second, like fly-controls."""

    def __init__(self) -> None:
        with open(SCHEMA, encoding="utf-8") as f:
            self._validator = Draft202012Validator(json.load(f))
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._session = secrets.token_hex(8)
        self._sequence = 0
        self._state: tuple[str, list, str | None] | None = None
        self._lock = threading.Lock()
        self._done = threading.Event()
        self.last_sent = 0.0
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def set(self, state: str, channels: list, detail: str | None = None) -> None:
        with self._lock:
            self._state = (state, channels, detail)

    def silence(self) -> None:
        with self._lock:
            self._state = None

    def send_once(self, state: str, channels: list, detail: str | None) -> None:
        packet = {
            "type": "controls",
            "version": 1,
            "session": self._session,
            "sequence": self._sequence,
            "state": state,
            "channels": channels,
            "detail": detail,
        }
        assert list(self._validator.iter_errors(packet)) == []
        self._sequence += 1
        self._socket.sendto(json.dumps(packet).encode(), (HOST, int(PORT)))
        self.last_sent = time.monotonic()

    def _loop(self) -> None:
        while not self._done.wait(0.02):
            with self._lock:
                state = self._state
                if state is not None:
                    self.send_once(*state)

    def close(self) -> None:
        self._done.set()
        self._thread.join()
        self._socket.close()


class Simulator:
    """Reads RC_CHANNELS from SITL's spare port."""

    def __init__(self) -> None:
        self.conn = mavlink_connect(SPARE_URL, READER_COMPONENT)
        heartbeat = self.conn.wait_heartbeat(timeout=60)
        assert heartbeat is not None, f"no heartbeat on {SPARE_URL}"
        self.target = (heartbeat.get_srcSystem(), heartbeat.get_srcComponent())
        self.conn.mav.command_long_send(
            *self.target,
            M.MAV_CMD_SET_MESSAGE_INTERVAL,
            0,
            M.MAVLINK_MSG_ID_RC_CHANNELS,
            1e6 / RC_CHANNELS_HZ,
            0,
            0,
            0,
            0,
            0,
        )

    def sticks(self) -> list[int]:
        """The newest roll, pitch, throttle and yaw values from the simulator."""
        msg = self.conn.recv_match(type="RC_CHANNELS", blocking=True, timeout=5)
        assert msg is not None, "no RC_CHANNELS from the simulator"
        return [msg.chan1_raw, msg.chan2_raw, msg.chan3_raw, msg.chan4_raw]

    def wait_for(self, wanted, timeout: float) -> tuple[list[int], float]:
        """Wait until the sticks match; returns them and when they first did."""
        deadline = time.monotonic() + timeout
        while True:
            values = self.sticks()
            if wanted(values):
                return values, time.monotonic()
            assert time.monotonic() < deadline, f"sticks stayed at {values}"


def bridge_controls() -> dict:
    """The "controls" key of a fresh frame from the bridge."""

    async def read() -> dict:
        async with ws_connect(WS_URL, open_timeout=10) as ws:
            frame = json.loads(await asyncio.wait_for(ws.recv(), 5))
            return frame["controls"]

    return asyncio.run(read())


def wait_for_state(state: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        controls = bridge_controls()
        if controls["state"] == state:
            return controls
        assert time.monotonic() < deadline, f"bridge controls stayed {controls}"
        time.sleep(0.2)


def test_cockpit_sticks_fly_the_simulator_and_give_control_back():
    sim = Simulator()
    sticks = Sticks()
    try:
        baseline, _ = sim.wait_for(lambda values: True, timeout=10)
        assert baseline[:4] != STICKS[:4]

        # The bridge confirms the simulator first, so allow it time after a fresh start.
        sticks.set("active", STICKS)
        sim.wait_for(lambda values: values == STICKS[:4], timeout=30)
        assert wait_for_state("active") == {"state": "active", "detail": None}

        # fly-controls goes silent, as if it crashed: the bridge releases on its own.
        sticks.silence()
        silent_at = sticks.last_sent
        _, released_at = sim.wait_for(lambda v: v == baseline, timeout=5)
        assert released_at - silent_at < BRIDGE_RELEASE_S, (
            f"released after {released_at - silent_at:.2f} s"
        )
        assert wait_for_state("lost")["detail"] == "No input from fly-controls."

        # A device is unplugged: fly-controls sends a failsafe, the bridge releases at once.
        sticks.set("active", STICKS)
        sim.wait_for(lambda values: values == STICKS[:4], timeout=10)
        sticks.set("failsafe", NO_CHANNELS, "Unplugged: Test Stick")
        sim.wait_for(lambda values: values == baseline, timeout=BRIDGE_RELEASE_S)
        assert wait_for_state("lost")["detail"] == "Unplugged: Test Stick"

        # fly-controls stops (Ctrl+C): the bridge says controls are off.
        sticks.silence()
        for _ in range(3):
            sticks.send_once("stopped", NO_CHANNELS, "fly-controls stopped.")
        assert wait_for_state("off") == {
            "state": "off",
            "detail": "fly-controls stopped.",
        }
        assert sim.sticks() == baseline
    finally:
        sticks.close()
        sim.conn.close()
