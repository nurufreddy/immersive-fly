import math

import pytest
from helpers import TIME_UNIX_S, header_errors, load_schema
from jsonschema import Draft202012Validator

from fly_video.render import View
from fly_video.sources import make_header

GOOD = {
    "type": "video_frame",
    "version": 1,
    "session": "5be0a1c93f2d7e64",
    "sequence": 1834,
    "time_unix_s": TIME_UNIX_S,
    "source": "sim",
    "width": 960,
    "height": 540,
    "fov_h_rad": 1.11701,
    "camera": {"yaw_rad": 6.28318, "pitch_rad": -0.34907, "roll_rad": 0.0},
    "telemetry_time_unix_s": TIME_UNIX_S - 0.05,
}


def test_the_schema_is_valid_json_schema():
    Draft202012Validator.check_schema(load_schema())


def test_schema_and_code_list_the_same_keys():
    schema = load_schema()
    header = make_header(
        source="sim",
        session="s",
        sequence=1,
        time_unix_s=TIME_UNIX_S,
        view=View(960, 540, math.radians(64)),
        camera=None,
        telemetry_time_unix_s=None,
    )
    assert set(header) == set(schema["required"]) == set(schema["properties"])


def test_a_good_header_passes():
    assert header_errors(GOOD) == []
    assert header_errors({**GOOD, "camera": None, "telemetry_time_unix_s": None}) == []


@pytest.mark.parametrize(
    "change",
    [
        {"type": "telemetry"},
        {"version": 2},
        {"session": ""},
        {"sequence": 0},
        {"sequence": 1.5},
        {"source": "camera"},
        {"width": 8},
        {"fov_h_rad": 0},
        {"fov_h_rad": 3.2},
        {"camera": {"yaw_rad": 6.2832, "pitch_rad": 0.0, "roll_rad": 0.0}},
        {"camera": {"yaw_rad": -0.1, "pitch_rad": 0.0, "roll_rad": 0.0}},
        {"camera": {"yaw_rad": 1.0, "pitch_rad": 1.6, "roll_rad": 0.0}},
        {"camera": {"yaw_rad": 1.0, "pitch_rad": 0.0}},
        {"camera": {"yaw_rad": 1.0, "pitch_rad": 0.0, "roll_rad": 0.0, "zoom": 1}},
        {"extra": True},
    ],
)
def test_a_bad_header_fails(change):
    assert header_errors({**GOOD, **change}) != []


def test_a_missing_key_fails():
    for key in GOOD:
        header = {k: v for k, v in GOOD.items() if k != key}
        assert header_errors(header) != [], key
