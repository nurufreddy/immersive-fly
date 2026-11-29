"""Head tracking end to end, on a running bridge and SITL with its simulated gimbal.
Skipped unless FLY_LIVE_HEAD is set.

    docker compose up -d
    FLY_LIVE_HEAD=1 uv run pytest tests/test_live_head.py -v

The test plays the head tracker: it sends head packets (interfaces/head.schema.json) to
the bridge on UDP 8767. It watches the gimbal on SITL's spare port, TCP 5763, where
GIMBAL_DEVICE_ATTITUDE_STATUS says where the camera points. It checks that the camera
follows the head, that the bridge's frames say the same (gimbal_pitch_rad,
gimbal_yaw_rad and the "head" key), and that the camera is centered again when the
head angles stop, are lost, or the tracker stops. CI runs it against the stack in
Docker.

Settings: FLY_HEAD_ADDR (default 127.0.0.1:8767), FLY_SITL_SPARE_URL (default
tcp:127.0.0.1:5763), FLY_BRIDGE_WS_URL (default ws://127.0.0.1:8765).
"""

from __future__ import annotations

import asyncio
import json
import math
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
    not os.environ.get("FLY_LIVE_HEAD"),
    reason="set FLY_LIVE_HEAD=1 to check head tracking on a running stack",
)

HOST, _, PORT = os.environ.get("FLY_HEAD_ADDR", "127.0.0.1:8767").rpartition(":")
SPARE_URL = os.environ.get("FLY_SITL_SPARE_URL", "tcp:127.0.0.1:5763")
WS_URL = os.environ.get("FLY_BRIDGE_WS_URL", "ws://127.0.0.1:8765")
SCHEMA = Path(__file__).parents[3] / "interfaces" / "head.schema.json"
M = mavutil.mavlink

LOOK = (math.radians(35), math.radians(-20))  # yaw right, pitch down
TOLERANCE = math.radians(1.5)
# The bridge centers the camera after 0.5 s of silence; the gimbal then needs to turn.
CENTER_WITHIN_S = 3.0


class Head:
    """Sends head packets 50 times per second, like a head tracker."""

    def __init__(self) -> None:
        with open(SCHEMA, encoding="utf-8") as f:
            self._validator = Draft202012Validator(json.load(f))
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._session = secrets.token_hex(8)
        self._sequence = 0
        self._state: tuple | None = None
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def look(self, yaw: float, pitch: float) -> None:
        with self._lock:
            self._state = ("active", yaw, pitch, None)

    def set(self, state: str, detail: str) -> None:
        with self._lock:
            self._state = (state, None, None, detail)

    def silence(self) -> None:
        with self._lock:
            self._state = None

    def send_once(self, state: str, yaw, pitch, detail) -> None:
        packet = {
            "type": "head",
            "version": 1,
            "session": self._session,
            "sequence": self._sequence,
            "state": state,
            "yaw_rad": yaw,
            "pitch_rad": pitch,
            "detail": detail,
        }
        assert list(self._validator.iter_errors(packet)) == []
        self._sequence += 1
        self._socket.sendto(json.dumps(packet).encode(), (HOST, int(PORT)))

    def _loop(self) -> None:
        while not self._done.wait(0.02):
            with self._lock:
                if self._state is not None:
                    self.send_once(*self._state)

    def close(self) -> None:
        self._done.set()
        self._thread.join()
        self._socket.close()


class Gimbal:
    """Reads where the simulated gimbal points, on SITL's spare port."""

    def __init__(self) -> None:
        self.conn = mavlink_connect(SPARE_URL, READER_COMPONENT)
        heartbeat = None
        while heartbeat is None or heartbeat.get_srcComponent() != 1:
            heartbeat = self.conn.recv_match(
                type="HEARTBEAT", blocking=True, timeout=60
            )
            assert heartbeat is not None, f"no autopilot heartbeat on {SPARE_URL}"
        self.target = (heartbeat.get_srcSystem(), 1)
        self.conn.mav.command_long_send(
            *self.target,
            M.MAV_CMD_SET_MESSAGE_INTERVAL,
            0,
            M.MAVLINK_MSG_ID_GIMBAL_DEVICE_ATTITUDE_STATUS,
            100_000,  # 10 Hz
            0,
            0,
            0,
            0,
            0,
        )

    def pointing(self) -> tuple[float, float]:
        """The newest yaw and pitch, in radians. Yaw is relative to the nose."""
        msg = self.conn.recv_match(
            type="GIMBAL_DEVICE_ATTITUDE_STATUS", blocking=True, timeout=5
        )
        assert msg is not None, "no GIMBAL_DEVICE_ATTITUDE_STATUS: is the gimbal on?"
        assert msg.flags & M.GIMBAL_DEVICE_FLAGS_YAW_IN_VEHICLE_FRAME
        w, x, y, z = msg.q
        pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
        return yaw, pitch

    def wait_for(self, yaw: float, pitch: float, timeout: float) -> float:
        """Wait until the gimbal points at yaw and pitch. Returns when it did."""
        deadline = time.monotonic() + timeout
        while True:
            now_yaw, now_pitch = self.pointing()
            if abs(now_yaw - yaw) < TOLERANCE and abs(now_pitch - pitch) < TOLERANCE:
                return time.monotonic()
            assert time.monotonic() < deadline, (
                f"gimbal at yaw {math.degrees(now_yaw):.1f}, "
                f"pitch {math.degrees(now_pitch):.1f} degrees"
            )


def bridge_frame() -> dict:
    async def read() -> dict:
        async with ws_connect(WS_URL, open_timeout=10) as ws:
            return json.loads(await asyncio.wait_for(ws.recv(), 5))

    return asyncio.run(read())


def wait_for_frame(check, what: str, timeout: float = 10.0) -> dict:
    """The first bridge frame for which check(frame) is true."""
    deadline = time.monotonic() + timeout
    while True:
        frame = bridge_frame()
        if check(frame):
            return frame
        assert time.monotonic() < deadline, f"no frame with {what}: {frame['head']}"
        time.sleep(0.1)


def wait_for_head(state: str, timeout: float = 10.0) -> dict:
    return wait_for_frame(
        lambda f: f["head"]["state"] == state, f"head {state}", timeout
    )


def points_at(frame: dict, yaw: float, pitch: float) -> bool:
    fields = frame["fields"]
    now_yaw, now_pitch = fields["gimbal_yaw_rad"], fields["gimbal_pitch_rad"]
    return (
        not now_yaw["stale"]
        and now_yaw["value"] is not None
        and now_pitch["value"] is not None
        and abs(now_yaw["value"] - yaw) < TOLERANCE
        and abs(now_pitch["value"] - pitch) < TOLERANCE
    )


def test_the_camera_follows_the_head_and_centers_when_it_stops():
    gimbal = Gimbal()
    head = Head()
    try:
        yaw, pitch = LOOK
        # The bridge confirms the simulator first, so allow it time after a fresh start.
        head.look(yaw, pitch)
        gimbal.wait_for(yaw, pitch, timeout=30)
        assert wait_for_head("active")["head"] == {"state": "active", "detail": None}
        # The bridge reports the gimbal 10 times per second, so its frames follow too.
        wait_for_frame(lambda f: points_at(f, yaw, pitch), "the gimbal on the head")

        # The head tracker goes silent, as if it crashed: the bridge centers the camera.
        head.silence()
        silent_at = time.monotonic()
        centered_at = gimbal.wait_for(0.0, 0.0, timeout=CENTER_WITHIN_S + 2)
        assert centered_at - silent_at < CENTER_WITHIN_S
        assert wait_for_head("lost")["head"]["detail"] == (
            "No head angles from the head tracker."
        )

        # The tracker loses the head: centered at once.
        head.look(-yaw, -pitch)
        gimbal.wait_for(-yaw, -pitch, timeout=10)
        head.set("lost", "Headset taken off")
        gimbal.wait_for(0.0, 0.0, timeout=CENTER_WITHIN_S)
        assert wait_for_head("lost")["head"]["detail"] == "Headset taken off"

        # The tracker stops: head tracking is off, the camera stays centered.
        head.silence()
        for _ in range(3):
            head.send_once("stopped", None, None, "fly-look stopped.")
        assert wait_for_head("off")["head"] == {
            "state": "off",
            "detail": "fly-look stopped.",
        }
        gimbal.wait_for(0.0, 0.0, timeout=2)
    finally:
        head.close()
        gimbal.conn.close()
