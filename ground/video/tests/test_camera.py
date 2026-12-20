import math

import pytest
from helpers import TELEMETRY_SCHEMA, TIME_UNIX_S, telemetry_frame, validator

from fly_video.camera import (
    FRESH_S,
    TelemetryState,
    aim_from,
    clamp_pitch,
    live,
    value,
    vehicle_yaw,
    wrap_pi,
    wrap_two_pi,
)
from fly_video.render import MIN_HEIGHT_M


def test_the_test_frames_look_like_the_bridges():
    check = validator(TELEMETRY_SCHEMA)
    check.validate(telemetry_frame())
    check.validate(telemetry_frame(gimbal=(-0.3, 0.6), lost=True, stale=True))


def test_wrapping_angles():
    assert wrap_two_pi(-0.1) == pytest.approx(2 * math.pi - 0.1)
    assert wrap_two_pi(2 * math.pi) == 0.0
    assert wrap_two_pi(7.0) == pytest.approx(7.0 - 2 * math.pi)
    assert 0 <= wrap_two_pi(-1e-18) < 2 * math.pi
    assert wrap_pi(3 * math.pi / 2) == pytest.approx(-math.pi / 2)
    assert wrap_pi(-0.5) == -0.5
    assert clamp_pitch(2.0) == math.pi / 2
    assert clamp_pitch(-2.0) == -math.pi / 2
    assert clamp_pitch(0.3) == 0.3


def test_value_takes_numbers_only():
    fields = {
        "a": {"value": 1, "stale": False},
        "b": {"value": 2.5, "stale": True},
        "c": {"value": True, "stale": False},
        "d": {"value": float("nan"), "stale": False},
        "e": {"value": "QHOVER", "stale": False},
        "f": {"value": None, "stale": False},
        "g": 3.0,
    }
    assert value(fields, "a") == 1.0
    assert value(fields, "b") == 2.5
    for name in ("c", "d", "e", "f", "g", "missing"):
        assert value(fields, name) is None
    # live() also wants a field that is not stale.
    assert live(fields, "a") == 1.0
    assert live(fields, "b") is None


def test_vehicle_yaw_prefers_attitude_then_heading():
    assert vehicle_yaw(telemetry_frame(yaw=-0.5)["fields"]) == -0.5
    fields = telemetry_frame(yaw=None, heading=6.0)["fields"]
    assert vehicle_yaw(fields) == 6.0
    assert vehicle_yaw(telemetry_frame(yaw=None)["fields"]) is None


def test_with_a_gimbal_the_camera_points_along_it_and_stays_level():
    fields = telemetry_frame(
        yaw=-0.2, pitch=0.1, roll=0.4, gimbal=(math.radians(-20), math.radians(35))
    )["fields"]
    aim = aim_from(fields)
    assert aim.yaw_rad == pytest.approx(wrap_two_pi(-0.2 + math.radians(35)))
    assert aim.pitch_rad == pytest.approx(math.radians(-20))
    assert aim.roll_rad == 0.0


def test_without_a_gimbal_the_camera_looks_out_of_the_nose():
    aim = aim_from(telemetry_frame(yaw=-0.2, pitch=0.1, roll=0.4)["fields"])
    assert aim.yaw_rad == pytest.approx(2 * math.pi - 0.2)
    assert aim.pitch_rad == 0.1
    assert aim.roll_rad == 0.4


def test_a_gimbal_with_only_one_angle_does_not_count():
    fields = telemetry_frame(yaw=1.0, pitch=0.1)["fields"]
    fields["gimbal_pitch_rad"] = {"value": -0.5, "stale": False}
    assert aim_from(fields).pitch_rad == 0.1


def test_angles_outside_their_range_are_brought_back():
    fields = telemetry_frame(yaw=1.0, pitch=3.0, roll=4.0)["fields"]
    aim = aim_from(fields)
    assert aim.pitch_rad == math.pi / 2
    assert aim.roll_rad == pytest.approx(4.0 - 2 * math.pi)


def test_no_direction_without_a_yaw():
    assert aim_from(telemetry_frame(yaw=None)["fields"]) is None


def test_reasons_for_no_picture():
    state = TelemetryState()
    assert state.reason(0.0) == "Waiting for telemetry from the bridge"
    assert state.snapshot(0.0) is None
    assert state.age(0.0) is None

    state.update(telemetry_frame(), now=10.0)
    assert state.reason(10.5) is None
    assert state.age(10.5) == pytest.approx(0.5)
    assert state.reason(10.0 + FRESH_S + 0.1) == "No telemetry from the bridge"

    state.update(telemetry_frame(lost=True), now=11.0)
    assert state.reason(11.0) == "The bridge lost the link to the simulator"

    state.update(telemetry_frame(yaw=None), now=12.0)
    assert state.reason(12.0) == "The telemetry does not say which way the drone faces"
    assert state.snapshot(12.0) is None


def test_snapshot_says_where_the_camera_is():
    state = TelemetryState()
    state.update(telemetry_frame(t=5.0, altitude=42.0, gimbal=(-0.3, 0.5)), now=1.0)
    snapshot = state.snapshot(1.0)
    assert snapshot.pose.height_m == 42.0
    assert snapshot.pose.yaw_rad == pytest.approx(0.5)
    assert snapshot.pose.pitch_rad == pytest.approx(-0.3)
    assert snapshot.aim.yaw_rad == snapshot.pose.yaw_rad
    assert snapshot.telemetry_time_unix_s == TIME_UNIX_S + 5.0


@pytest.mark.parametrize("t", [math.nan, math.inf, "soon", True, None])
def test_a_telemetry_time_that_is_not_a_number_is_left_out(t):
    # Python's JSON reader accepts NaN and Infinity; the picture header must not carry them.
    frame = telemetry_frame()
    frame["time_unix_s"] = t
    state = TelemetryState()
    state.update(frame, now=1.0)
    snapshot = state.snapshot(1.0)
    assert snapshot is not None  # the picture is still drawn
    assert snapshot.telemetry_time_unix_s is None


@pytest.mark.parametrize("altitude", [None, -3.0, 0.1])
def test_the_camera_never_goes_below_its_height_on_the_ground(altitude):
    state = TelemetryState()
    state.update(telemetry_frame(altitude=altitude), now=1.0)
    assert state.snapshot(1.0).pose.height_m == MIN_HEIGHT_M


def test_the_drone_moves_with_its_ground_speed_and_heading():
    state = TelemetryState()
    east = math.pi / 2
    state.update(telemetry_frame(t=0.0, yaw=east, groundspeed=10.0), now=0.0)
    for i in range(1, 11):  # 1 s of frames, 20 per second
        t = i * 0.05
        state.update(telemetry_frame(t=t, yaw=east, groundspeed=10.0), now=t)
    # The first frame only sets the clock: 10 steps of 0.05 s at 10 m/s.
    assert state.east_m == pytest.approx(5.0)
    assert state.north_m == pytest.approx(0.0, abs=1e-9)
    assert state.snapshot(0.5).pose.east_m == pytest.approx(5.0)


def test_gaps_and_stale_speeds_move_the_drone_nowhere():
    state = TelemetryState()
    state.update(telemetry_frame(t=0.0, groundspeed=10.0), now=0.0)
    state.update(telemetry_frame(t=2.0, groundspeed=10.0), now=2.0)  # a 2 s gap
    state.update(telemetry_frame(t=2.05, groundspeed=10.0, stale=True), now=2.05)
    state.update(telemetry_frame(t=2.05, groundspeed=10.0), now=2.06)  # no time passed
    assert (state.north_m, state.east_m) == (0.0, 0.0)


def test_other_messages_are_ignored():
    state = TelemetryState()
    for message in ({"type": "hello"}, {"type": "telemetry"}, [], "telemetry"):
        state.update(message, now=0.0)
    assert state.frames == 0
    state.update(telemetry_frame(), now=0.0)
    assert state.frames == 1
