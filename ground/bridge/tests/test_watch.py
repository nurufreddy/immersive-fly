import re

import pytest
from helpers import load_records

from fly_bridge.telemetry import TelemetryState
from fly_bridge.watch import format_frame, main


def test_empty_frame():
    line = format_frame(TelemetryState("sitl").frame(1.0, 0.0))
    assert line == (
        "LINK LOST | --* --* | vtol --* | roll --*° pitch --*° | heading --* | alt --* m"
        " | airspeed --* m/s | climb --* m/s | battery --* V --*%"
    )


def test_frame_from_a_recorded_takeoff():
    state = TelemetryState("sitl")
    records = load_records()
    for r in records:
        state.update(r)
    line = format_frame(state.frame(records[-1]["t_mono"], 0.0))
    assert line.startswith("link ok | QHOVER armed | vtol multicopter | roll ")
    assert " | alt 8.6 m | " in line
    # SITL has no battery monitor: unknown, but not stale.
    assert line.endswith(" | battery -- V --%")
    assert "*" not in line


def test_stale_values_get_a_star():
    # Replay up to the last HEARTBEAT, then look 1.5 s later: the streams are
    # stale (limit 1 s), but the HEARTBEAT fields are not (limit 2 s).
    state = TelemetryState("sitl")
    records = load_records()
    last_heartbeat = max(i for i, r in enumerate(records) if r["type"] == "HEARTBEAT")
    for r in records[: last_heartbeat + 1]:
        state.update(r)
    line = format_frame(state.frame(records[last_heartbeat]["t_mono"] + 1.5, 0.0))
    assert line.startswith("link ok | QHOVER armed | vtol multicopter* | ")
    assert re.search(r" \| alt \d+\.\d\* m \| ", line)


def test_link_lost_after_two_seconds_without_heartbeat():
    state = TelemetryState("sitl")
    records = load_records()
    for r in records:
        state.update(r)
    last_heartbeat = max(r["t_mono"] for r in records if r["type"] == "HEARTBEAT")
    line = format_frame(state.frame(last_heartbeat + 2.1, 0.0))
    assert line.startswith("LINK LOST | QHOVER* armed* | ")


def test_bad_count_is_rejected():
    with pytest.raises(SystemExit):
        main(["--count", "0"])
