import copy
import json

import pytest
from helpers import SCHEMA_PATH, schema_validator
from jsonschema import Draft202012Validator

from fly_bridge.telemetry import FIELD_NAMES, TelemetryState


def frame():
    return TelemetryState("sitl").frame(10.0, 1_800_000_010.0)


def errors(data):
    return [e.message for e in schema_validator().iter_errors(data)]


def test_the_schema_is_valid_json_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        Draft202012Validator.check_schema(json.load(f))


def test_schema_and_code_list_the_same_fields_in_the_same_order():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        schema = json.load(f)
    fields = schema["properties"]["fields"]
    assert fields["required"] == list(FIELD_NAMES)
    assert list(fields["properties"]) == list(FIELD_NAMES)


def test_an_empty_frame_matches():
    assert errors(frame()) == []


def changed(path, value):
    data = copy.deepcopy(frame())
    target = data
    for key in path[:-1]:
        target = target[key]
    if value is DELETE:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return data


DELETE = object()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("source",), "simulator"),
        (("version",), 2),
        (("extra",), True),
        (("link", "lost"), DELETE),
        (("fields", "roll_rad"), DELETE),
        (("fields", "roll_rad", "value"), 4.0),
        (("fields", "roll_rad", "unit"), "rad"),
        (("fields", "heading_rad", "value"), 6.3),
        (("fields", "battery_remaining_percent", "value"), 101),
        (("fields", "battery_remaining_percent", "value"), 87.5),
        (("fields", "armed", "value"), "yes"),
        (("fields", "vtol_state", "value"), "hover"),
        (("fields", "altitude_rel_m", "stale"), DELETE),
    ],
)
def test_broken_frames_are_rejected(path, value):
    assert errors(changed(path, value)) != []


REPLAY = {
    "log": "bridge-20261128T205555Z.jsonl",
    "position_s": 83.2,
    "duration_s": 778.5,
}


def test_a_replayed_frame_matches():
    assert errors(changed(("replay",), dict(REPLAY))) == []


@pytest.mark.parametrize(
    "replay",
    [
        "yes",
        {**REPLAY, "position_s": -1.0},
        {**REPLAY, "speed": 2.0},
        {key: value for key, value in REPLAY.items() if key != "log"},
        {key: value for key, value in REPLAY.items() if key != "duration_s"},
    ],
)
def test_broken_replay_keys_are_rejected(replay):
    assert errors(changed(("replay",), replay)) != []


def test_live_frames_have_no_replay_key():
    assert "replay" not in frame()
