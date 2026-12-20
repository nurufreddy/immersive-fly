import math
import time

import numpy as np
import pytest
from helpers import TIME_UNIX_S, decode_jpeg, header_errors, telemetry_frame

from fly_video.camera import TelemetryState
from fly_video.render import View
from fly_video.sources import (
    SimCamera,
    TestPattern,
    clock_text,
    encode_jpeg,
    make_header,
)

VIEW = View(320, 180, math.radians(64))
SESSION = "0123456789abcdef"


def sim_camera(state: TelemetryState) -> SimCamera:
    return SimCamera(state, VIEW, quality=80, threads=1)


def test_clock_text_is_utc_to_the_millisecond():
    assert clock_text(1.5) == "00:00:01.500Z"
    assert clock_text(TIME_UNIX_S + 0.0429) == "08:00:00.042Z"


def test_jpegs_are_baseline_so_every_decoder_reads_them():
    from PIL import Image

    data = encode_jpeg(Image.new("RGB", (32, 16), (10, 200, 30)), quality=80)
    assert data[:2] == b"\xff\xd8"
    image = decode_jpeg(data)
    assert image.size == (32, 16)
    assert not image.info.get("progressive")


def test_without_telemetry_the_simulated_camera_says_why():
    camera = sim_camera(TelemetryState())
    try:
        scene = camera.scene(time.monotonic())
        assert scene.snapshot is None
        assert scene.reason == "Waiting for telemetry from the bridge"
        jpeg, header = camera.draw(scene, 1, SESSION)
    finally:
        camera.close()
    assert header_errors(header) == []
    assert header["source"] == "sim"
    assert header["camera"] is None
    assert header["telemetry_time_unix_s"] is None
    assert decode_jpeg(jpeg).size == (320, 180)


def test_with_telemetry_the_header_says_where_the_camera_pointed():
    state = TelemetryState()
    now = time.monotonic()
    state.update(telemetry_frame(t=7.0, yaw=-0.25, gimbal=(-0.349066, 0.610865)), now)
    camera = sim_camera(state)
    try:
        jpeg, header = camera.draw(camera.scene(now), 42, SESSION)
    finally:
        camera.close()
    assert header_errors(header) == []
    assert header["sequence"] == 42
    assert header["session"] == SESSION
    assert header["camera"] == {
        "yaw_rad": round(0.610865 - 0.25, 5),
        "pitch_rad": -0.34907,
        "roll_rad": 0.0,
    }
    assert header["telemetry_time_unix_s"] == TIME_UNIX_S + 7.0
    assert header["fov_h_rad"] == round(math.radians(64), 5)
    assert (header["width"], header["height"]) == (320, 180)
    image = np.asarray(decode_jpeg(jpeg))
    assert image.shape == (180, 320, 3)


def test_the_test_pattern_moves():
    pattern = TestPattern(VIEW, quality=90)
    first_jpeg, first = pattern.draw(TIME_UNIX_S + 0.25, 1, SESSION)
    second_jpeg, second = pattern.draw(TIME_UNIX_S + 0.75, 2, SESSION)
    for header in (first, second):
        assert header_errors(header) == []
        assert header["source"] == "test"
        assert header["camera"] is None
    a = np.asarray(decode_jpeg(first_jpeg)).astype(int)
    b = np.asarray(decode_jpeg(second_jpeg)).astype(int)
    # The colour bars stay put; the white bar below them has moved.
    bars = slice(40, 110)
    assert np.abs(a[bars] - b[bars]).mean() < 3
    below = slice(130, 180)
    assert np.abs(a[below] - b[below]).max() > 100


def test_header_keys_and_rounding():
    header = make_header(
        source="test",
        session=SESSION,
        sequence=1,
        time_unix_s=TIME_UNIX_S + 0.123456,
        view=VIEW,
        camera=None,
        telemetry_time_unix_s=None,
    )
    assert header["time_unix_s"] == pytest.approx(TIME_UNIX_S + 0.123)
    assert header["type"] == "video_frame"
    assert header["version"] == 1
    assert header_errors(header) == []
