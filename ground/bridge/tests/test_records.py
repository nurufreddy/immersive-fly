import json
import math

import pytest
from helpers import M, received

from fly_bridge.records import (
    event_record,
    json_safe,
    message_record,
    outgoing_record,
    to_json,
)


def test_json_safe():
    data = {
        "a": math.nan,
        "b": [1.5, math.inf, -math.inf],
        "c": b"\x01\x02",
        "d": "text",
    }
    assert json_safe(data) == {
        "a": None,
        "b": [1.5, None, None],
        "c": [1, 2],
        "d": "text",
    }


def test_message_record():
    msg = received(M.MAVLink_attitude_message(1234, 0.5, -0.25, 1.0, 0.0, 0.0, 0.0))
    rec = message_record(msg, 12.3456789, 1_800_000_000.123456789)
    assert rec["dir"] == "in"
    assert rec["src"] == [1, 1]
    assert rec["type"] == "ATTITUDE"
    assert rec["t_mono"] == 12.345679
    assert "mavpackettype" not in rec["fields"]
    assert rec["fields"]["time_boot_ms"] == 1234
    assert rec["fields"]["roll"] == 0.5
    json.loads(to_json(rec))


def test_outgoing_record_keeps_the_guard_decision():
    mav = M.MAVLink(None, srcSystem=254, srcComponent=25)
    msg = mav.param_request_read_encode(1, 1, b"SIM_SPEEDUP", -1)
    rec = outgoing_record(msg, 1.0, 2.0, allowed=False)
    assert rec["dir"] == "out"
    assert rec["allowed"] is False
    assert rec["type"] == "PARAM_REQUEST_READ"
    assert rec["fields"]["param_id"] == "SIM_SPEEDUP"


def test_event_record():
    assert event_record("connected", "tcp:sim:5762", 1.0, 2.0) == {
        "t_mono": 1.0,
        "t_unix": 2.0,
        "dir": "event",
        "event": "connected",
        "detail": "tcp:sim:5762",
    }


def test_to_json_is_compact_and_strict():
    assert to_json({"a": [1, 2]}) == '{"a":[1,2]}'
    with pytest.raises(ValueError):
        to_json({"a": math.nan})
