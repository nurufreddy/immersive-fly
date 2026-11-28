"""MAVLink messages as plain records, for the log, the telemetry state and the tests.

One record per line in the bridge log (JSONL):

    {"t_mono": 812.5, "t_unix": 1764300000.25, "dir": "in", "src": [1, 1],
     "type": "ATTITUDE", "fields": {"time_boot_ms": 1234, "roll": 0.01, ...}}

"dir" is "in" for messages from the vehicle, "out" for messages the bridge sent
(with "allowed" from the sim_only guard), and "event" for link events. Times are
seconds: t_mono from time.monotonic(), t_unix from time.time().
"""

from __future__ import annotations

import json
import math
from typing import Any


def json_safe(value: Any) -> Any:
    """Make a value strict JSON: NaN and infinity become None, bytes become a list."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (bytes, bytearray)):
        return list(value)
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    return value


def _fields(msg) -> dict:
    fields = msg.to_dict()
    fields.pop("mavpackettype", None)
    return json_safe(fields)


def message_record(msg, t_mono: float, t_unix: float) -> dict:
    """Record for a message received from the vehicle."""
    return {
        "t_mono": round(t_mono, 6),
        "t_unix": round(t_unix, 6),
        "dir": "in",
        "src": [msg.get_srcSystem(), msg.get_srcComponent()],
        "type": msg.get_type(),
        "fields": _fields(msg),
    }


def outgoing_record(msg, t_mono: float, t_unix: float, *, allowed: bool) -> dict:
    """Record for a message the bridge sent, or that the sim_only guard refused."""
    return {
        "t_mono": round(t_mono, 6),
        "t_unix": round(t_unix, 6),
        "dir": "out",
        "type": msg.get_type(),
        "allowed": allowed,
        "fields": _fields(msg),
    }


def event_record(event: str, detail: str, t_mono: float, t_unix: float) -> dict:
    """Record for a link event, such as "connected" or "disconnected"."""
    return {
        "t_mono": round(t_mono, 6),
        "t_unix": round(t_unix, 6),
        "dir": "event",
        "event": event,
        "detail": detail,
    }


def to_json(data: Any) -> str:
    """Compact, strict JSON. Raises ValueError on NaN or infinity."""
    return json.dumps(data, separators=(",", ":"), allow_nan=False)
