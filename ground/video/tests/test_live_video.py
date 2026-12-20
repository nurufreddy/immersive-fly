"""The camera video end to end, on a running stack: SITL with its simulated gimbal, the
bridge and fly-video. Skipped unless FLY_LIVE_VIDEO is set.

    docker compose up -d
    FLY_LIVE_VIDEO=1 uv run pytest tests/test_live_video.py -v -s

The test plays the head tracker, like the bridge's head test: it sends head packets
(interfaces/head.schema.json) to the bridge on UDP 8767. The bridge turns the gimbal,
and fly-video's pictures must say so: each picture's header
(interfaces/video.schema.json) carries where the camera pointed. The test checks that
the pictures follow the head and come back to the nose when the head packets stop, and
prints how long that took. CI runs it against the stack in Docker.

Settings: FLY_VIDEO_URL (default http://127.0.0.1:8768), FLY_HEAD_ADDR (default
127.0.0.1:8767), FLY_BRIDGE_WS_URL (default ws://127.0.0.1:8765).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import secrets
import socket
import threading
import time

import aiohttp
import pytest
from helpers import (
    REPO,
    angle_between,
    decode_jpeg,
    header_errors,
    read_part,
    validator,
)

pytestmark = pytest.mark.skipif(
    not os.environ.get("FLY_LIVE_VIDEO"),
    reason="set FLY_LIVE_VIDEO=1 to check the camera video on a running stack",
)

VIDEO_URL = os.environ.get("FLY_VIDEO_URL", "http://127.0.0.1:8768").rstrip("/")
HOST, _, PORT = os.environ.get("FLY_HEAD_ADDR", "127.0.0.1:8767").rpartition(":")
WS_URL = os.environ.get("FLY_BRIDGE_WS_URL", "ws://127.0.0.1:8765")
HEAD_SCHEMA = REPO / "interfaces" / "head.schema.json"

LOOK = (math.radians(35), math.radians(-20))  # yaw right, pitch down
TOLERANCE = math.radians(2)
# The gimbal needs time to turn. Right after SITL starts it takes several seconds to answer
# at all (8 s on a fresh stack), so allow 30 s like the bridge's head test. To center, the
# bridge needs 0.5 s of silence and the gimbal time to turn back.
FOLLOW_WITHIN_S = 30.0
CENTER_WITHIN_S = 5.0


class Head:
    """Sends head packets 50 times per second, like a head tracker."""

    def __init__(self) -> None:
        self._validator = validator(HEAD_SCHEMA)
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._session = secrets.token_hex(8)
        self._sequence = 0
        self._look: tuple[float, float] | None = None
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def look(self, yaw: float, pitch: float) -> None:
        with self._lock:
            self._look = (yaw, pitch)

    def silence(self) -> None:
        with self._lock:
            self._look = None

    def _loop(self) -> None:
        while not self._done.wait(0.02):
            with self._lock:
                look = self._look
            if look is None:
                continue
            packet = {
                "type": "head",
                "version": 1,
                "session": self._session,
                "sequence": self._sequence,
                "state": "active",
                "yaw_rad": look[0],
                "pitch_rad": look[1],
                "detail": None,
            }
            assert list(self._validator.iter_errors(packet)) == []
            self._sequence += 1
            self._socket.sendto(json.dumps(packet).encode(), (HOST, int(PORT)))

    def close(self) -> None:
        self._done.set()
        self._thread.join()
        self._socket.close()


async def get_frame(
    http: aiohttp.ClientSession, after: int | None = None, session: str | None = None
) -> tuple[dict, bytes] | None:
    """The next picture after `after`, as (header, jpeg), or None after 2 s without one."""
    params = {"wait": "2"}
    if after is not None:
        params.update(after=str(after), session=session or "")
    async with http.get(VIDEO_URL + "/frame.jpg", params=params) as response:
        if response.status == 204:
            return None
        assert response.status == 200
        header = json.loads(response.headers["X-Fly-Frame"])
        assert header_errors(header) == []
        return header, await response.read()


class Noses:
    """Which way the plane's nose pointed in each telemetry frame from the bridge, by the
    frame's time. fly-video reads the same frames, and each picture's header names the one
    it was drawn from (telemetry_time_unix_s), so the test can tell where the camera
    pointed relative to the nose. One reading of the nose at the start is not enough:
    SITL's heading still moves for a while after it starts."""

    def __init__(self) -> None:
        self._yaw: dict[float, float] = {}

    async def read(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                continue
            frame = json.loads(message.data)
            if frame.get("type") != "telemetry":
                continue
            yaw = frame["fields"]["yaw_rad"]["value"]
            if yaw is not None:
                # Rounded the way fly-video rounds telemetry_time_unix_s in its headers.
                self._yaw[round(frame["time_unix_s"], 3)] = yaw

    def camera_from_nose(self, header: dict) -> tuple[float, float] | None:
        """The camera's yaw from the nose and pitch from the horizon in `header`'s picture,
        or None when the test has not seen the telemetry frame it was drawn from."""
        camera = header["camera"]
        nose = self._yaw.get(header["telemetry_time_unix_s"])
        if camera is None or nose is None:
            return None
        yaw = math.remainder(camera["yaw_rad"] - nose, 2 * math.pi)
        return yaw, camera["pitch_rad"]


@contextlib.asynccontextmanager
async def noses_from_bridge(http: aiohttp.ClientSession):
    async with http.ws_connect(WS_URL) as ws:
        noses = Noses()
        task = asyncio.create_task(noses.read(ws))
        try:
            yield noses
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


async def wait_for_aim(
    http: aiohttp.ClientSession, noses: Noses, yaw: float, pitch: float, timeout: float
) -> dict:
    """Follows the pictures until one shows the camera at `yaw` from the nose and `pitch`
    from the horizon. Returns its header."""
    deadline = time.monotonic() + timeout
    after = session = None
    aim = None
    while time.monotonic() < deadline:
        got = await get_frame(http, after, session)
        if got is None:
            continue
        header = got[0]
        after, session = header["sequence"], header["session"]
        seen = noses.camera_from_nose(header)
        if seen is None:
            continue  # the test missed that telemetry frame; the next picture will do
        aim = seen
        if angle_between(aim[0], yaw) < TOLERANCE and abs(aim[1] - pitch) < TOLERANCE:
            return header
    last = (
        "none matched a telemetry frame"
        if aim is None
        else f"yaw {math.degrees(aim[0]):.1f}, pitch {math.degrees(aim[1]):.1f}"
    )
    pytest.fail(
        f"no picture with the camera at yaw {math.degrees(yaw):.1f} from the nose and "
        f"pitch {math.degrees(pitch):.1f} degrees within {timeout} s; the last: {last}"
    )


async def wait_until_ready(http: aiohttp.ClientSession) -> dict:
    """fly-video's status once it follows the bridge and draws the simulated camera."""
    deadline = time.monotonic() + 30
    while True:
        try:
            async with http.get(VIDEO_URL + "/status") as response:
                status = await response.json()
        except aiohttp.ClientError as error:
            # Until fly-video listens, Docker's port forwarder accepts the connection and
            # then resets it.
            status = f"not answering ({error})"
        else:
            telemetry = status["telemetry"]
            if (
                telemetry is not None
                and telemetry["connected"]
                and telemetry["problem"] is None
            ):
                return status
        assert time.monotonic() < deadline, f"fly-video is not ready: {status}"
        await asyncio.sleep(0.5)


def test_pictures_come_from_the_simulated_camera_with_its_aim():
    async def main():
        async with aiohttp.ClientSession() as http:
            status = await wait_until_ready(http)
            first = await get_frame(http)
            assert first is not None
            header, jpeg = first
            started = time.monotonic()
            following = await get_frame(http, header["sequence"], header["session"])
            took = time.monotonic() - started
        return status, header, jpeg, following, took

    status, header, jpeg, following, took = asyncio.run(main())
    assert status["source"] == "sim"
    assert header["source"] == "sim"
    assert header["camera"] is not None
    assert abs(header["time_unix_s"] - header["telemetry_time_unix_s"]) < 1.0
    assert decode_jpeg(jpeg).size == (header["width"], header["height"])
    assert following is not None
    assert following[0]["sequence"] > header["sequence"]
    assert took < 1.0


def test_the_picture_follows_the_head_and_comes_back_when_it_stops():
    async def main():
        head = Head()
        try:
            async with (
                aiohttp.ClientSession() as http,
                noses_from_bridge(http) as noses,
            ):
                await wait_until_ready(http)
                yaw, pitch = LOOK
                started = time.monotonic()
                head.look(yaw, pitch)
                await wait_for_aim(http, noses, yaw, pitch, FOLLOW_WITHIN_S)
                followed = time.monotonic() - started

                # The head tracker goes silent: the bridge centers the camera on the nose.
                head.silence()
                started = time.monotonic()
                await wait_for_aim(http, noses, 0.0, 0.0, CENTER_WITHIN_S)
                centered = time.monotonic() - started
        finally:
            head.close()
        return followed, centered

    followed, centered = asyncio.run(main())
    # The gimbal turns at a limited speed, so this is not only the video's delay.
    print(f"\nThe picture showed the new aim {followed:.2f} s after the head turned")
    print(f"and was back on the nose {centered:.2f} s after the head packets stopped.")


def test_the_mjpeg_stream_sends_pictures():
    async def main():
        async with (
            aiohttp.ClientSession() as http,
            http.get(VIDEO_URL + "/stream.mjpg") as response,
        ):
            assert response.headers["Content-Type"].startswith(
                "multipart/x-mixed-replace"
            )
            parts = [
                await asyncio.wait_for(read_part(response.content), 5) for _ in range(2)
            ]
        return [json.loads(headers["X-Fly-Frame"]) for headers, _ in parts], parts

    headers, parts = asyncio.run(main())
    assert headers[1]["sequence"] > headers[0]["sequence"]
    for header, (_, jpeg) in zip(headers, parts, strict=True):
        assert header_errors(header) == []
        assert jpeg[:2] == b"\xff\xd8"


def test_the_page_shows_the_stream():
    async def main():
        async with (
            aiohttp.ClientSession() as http,
            http.get(VIDEO_URL + "/") as response,
        ):
            return response.status, await response.text()

    status, page = asyncio.run(main())
    assert status == 200
    assert "<title>Immersive Fly camera video</title>" in page
    assert '<img src="stream.mjpg"' in page
