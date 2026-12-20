"""Helpers shared by the tests."""

from __future__ import annotations

import io
import json
import math
import socket
from pathlib import Path

import aiohttp
from jsonschema import Draft202012Validator
from PIL import Image

TESTS = Path(__file__).parent
REPO = TESTS.parents[2]
VIDEO_SCHEMA = REPO / "interfaces" / "video.schema.json"
TELEMETRY_SCHEMA = REPO / "interfaces" / "telemetry.schema.json"
TIME_UNIX_S = 1_800_000_000.0


def load_schema(path: Path = VIDEO_SCHEMA) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def validator(path: Path = VIDEO_SCHEMA) -> Draft202012Validator:
    return Draft202012Validator(load_schema(path))


def header_errors(header: dict) -> list[str]:
    return [e.message for e in validator().iter_errors(header)]


def telemetry_frame(
    *,
    t: float = 100.0,
    yaw: float | None = 0.0,
    heading: float | None = None,
    pitch: float = 0.0,
    roll: float = 0.0,
    altitude: float | None = 50.0,
    groundspeed: float | None = 0.0,
    gimbal: tuple[float, float] | None = None,
    lost: bool = False,
    stale: bool = False,
) -> dict:
    """A telemetry frame as the bridge sends it (interfaces/telemetry.schema.json), with
    every field the schema lists. `t` is the bridge's monotonic clock. `gimbal` is
    (pitch, yaw) in radians; None means the vehicle has no gimbal."""
    names = load_schema(TELEMETRY_SCHEMA)["properties"]["fields"]["required"]
    fields = {name: {"value": None, "stale": True} for name in names}

    def put(name: str, v) -> None:
        fields[name] = {"value": v, "stale": stale}

    put("roll_rad", roll)
    put("pitch_rad", pitch)
    put("yaw_rad", yaw)
    if heading is not None:
        put("heading_rad", heading)
    put("altitude_rel_m", altitude)
    put("groundspeed_m_s", groundspeed)
    if gimbal is not None:
        put("gimbal_pitch_rad", gimbal[0])
        put("gimbal_yaw_rad", gimbal[1])
    return {
        "type": "telemetry",
        "version": 1,
        "time_monotonic_s": t,
        "time_unix_s": TIME_UNIX_S + t,
        "source": "sitl",
        "link": {"connected": not lost, "lost": lost, "heartbeat_age_s": 0.5},
        "fields": fields,
    }


def decode_jpeg(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


async def read_part(content: aiohttp.StreamReader) -> tuple[dict, bytes]:
    """One part of a multipart/x-mixed-replace stream: its headers and its body."""
    boundary = await content.readline()
    assert boundary == b"--frame\r\n"
    headers = {}
    while (line := await content.readline()) != b"\r\n":
        name, _, value = line.decode("ascii").partition(":")
        headers[name] = value.strip()
    body = await content.readexactly(int(headers["Content-Length"]))
    assert await content.readexactly(2) == b"\r\n"
    return headers, body


def free_port() -> int:
    """A TCP port that nothing listens on, for a moment."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def angle_between(a: float, b: float) -> float:
    """The smallest difference between two directions, in radians, 0 to pi."""
    return abs(math.remainder(a - b, 2 * math.pi))
