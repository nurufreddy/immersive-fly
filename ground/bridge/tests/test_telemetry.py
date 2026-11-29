import math

import pytest
from helpers import (
    GIMBAL_FIXTURE,
    M,
    attitude_fields,
    heartbeat_fields,
    load_records,
    record,
    schema_validator,
)

from fly_bridge.records import to_json
from fly_bridge.telemetry import FIELD_NAMES, TelemetryState


def values(frame):
    return {name: field["value"] for name, field in frame["fields"].items()}


def stale(frame):
    return {name for name, field in frame["fields"].items() if field["stale"]}


def state_with_vehicle(t=0.0):
    state = TelemetryState("sitl")
    state.update(record("HEARTBEAT", heartbeat_fields(18), t))
    return state


# Empty state


def test_empty_state_is_unknown_stale_and_lost():
    frame = TelemetryState("vehicle").frame(5.0, 1_800_000_005.0)
    assert frame["type"] == "telemetry"
    assert frame["version"] == 1
    assert frame["source"] == "vehicle"
    assert frame["link"] == {"connected": False, "lost": True, "heartbeat_age_s": None}
    assert set(frame["fields"]) == set(FIELD_NAMES)
    assert all(value is None for value in values(frame).values())
    assert stale(frame) == set(FIELD_NAMES)


# Conversions, one message at a time


def test_heartbeat_gives_mode_and_armed():
    state = TelemetryState("sitl")
    state.update(record("HEARTBEAT", heartbeat_fields(18, armed=True), 1.0))
    v = values(state.frame(1.1, 0.0))
    assert v["flight_mode"] == "QHOVER"
    assert v["armed"] is True


def test_attitude_in_radians_rounded():
    state = state_with_vehicle()
    fields = attitude_fields(roll=0.123456789, pitch=-0.5, yaw=-math.pi)
    fields["rollspeed"] = 0.0123456
    state.update(record("ATTITUDE", fields))
    v = values(state.frame(0.1, 0.0))
    assert v["roll_rad"] == 0.12346
    assert v["pitch_rad"] == -0.5
    assert v["yaw_rad"] == -3.14159
    assert v["roll_rate_rad_s"] == 0.0123


def test_nan_becomes_null():
    state = state_with_vehicle()
    state.update(record("ATTITUDE", attitude_fields(roll=math.nan)))
    frame = state.frame(0.1, 0.0)
    assert frame["fields"]["roll_rad"] == {"value": None, "stale": False}
    to_json(frame)  # strict JSON, no NaN


def test_vfr_hud():
    state = state_with_vehicle()
    fields = {
        "airspeed": 21.5,
        "groundspeed": 19.25,
        "heading": 90,
        "throttle": 55,
        "alt": 600.0,
        "climb": -1.5,
    }
    state.update(record("VFR_HUD", fields))
    v = values(state.frame(0.1, 0.0))
    assert v["airspeed_m_s"] == 21.5
    assert v["groundspeed_m_s"] == 19.25
    assert v["climb_rate_m_s"] == -1.5
    assert v["heading_rad"] == round(math.pi / 2, 5)
    assert v["throttle_percent"] == 55


@pytest.mark.parametrize(("degrees", "radians"), [(0, 0.0), (359, 6.26573), (360, 0.0)])
def test_heading_wraps_to_below_two_pi(degrees, radians):
    state = state_with_vehicle()
    fields = {
        "airspeed": 0,
        "groundspeed": 0,
        "heading": degrees,
        "throttle": 0,
        "climb": 0,
    }
    state.update(record("VFR_HUD", fields))
    assert values(state.frame(0.1, 0.0))["heading_rad"] == radians


def test_altitude_above_home_in_metres():
    state = state_with_vehicle()
    state.update(record("GLOBAL_POSITION_INT", {"relative_alt": 8563, "alt": 592563}))
    assert values(state.frame(0.1, 0.0))["altitude_rel_m"] == 8.563


def test_battery_known_values():
    state = state_with_vehicle()
    battery = {
        "voltage_battery": 12600,
        "current_battery": 1550,
        "battery_remaining": 87,
    }
    state.update(record("SYS_STATUS", battery))
    v = values(state.frame(0.1, 0.0))
    assert v["battery_voltage_v"] == 12.6
    assert v["battery_current_a"] == 15.5
    assert v["battery_remaining_percent"] == 87


@pytest.mark.parametrize("voltage_mv", [0, 65535])
def test_battery_unknown_values_are_null_but_fresh(voltage_mv):
    # SITL without a battery monitor sends 0 mV, -1 cA, -1 %.
    state = state_with_vehicle()
    battery = {
        "voltage_battery": voltage_mv,
        "current_battery": -1,
        "battery_remaining": -1,
    }
    state.update(record("SYS_STATUS", battery))
    frame = state.frame(0.1, 0.0)
    for name in ("battery_voltage_v", "battery_current_a", "battery_remaining_percent"):
        assert frame["fields"][name] == {"value": None, "stale": False}


def test_vtol_and_landed_state():
    state = state_with_vehicle()
    mc = M.MAV_VTOL_STATE_MC
    state.update(record("EXTENDED_SYS_STATE", {"vtol_state": mc, "landed_state": 2}))
    v = values(state.frame(0.1, 0.0))
    assert v["vtol_state"] == "multicopter"
    assert v["landed_state"] == "in_air"
    state.update(record("EXTENDED_SYS_STATE", {"vtol_state": 99, "landed_state": 99}))
    v = values(state.frame(0.1, 0.0))
    assert v["vtol_state"] is None
    assert v["landed_state"] is None


# Which messages count


def test_messages_before_the_first_heartbeat_are_ignored():
    state = TelemetryState("sitl")
    state.update(record("ATTITUDE", attitude_fields(roll=0.5)))
    assert values(state.frame(0.1, 0.0))["roll_rad"] is None


def test_ground_station_heartbeat_is_ignored():
    state = TelemetryState("sitl")
    qgc = heartbeat_fields(
        0, vehicle_type=M.MAV_TYPE_GCS, autopilot=M.MAV_AUTOPILOT_INVALID
    )
    state.update(record("HEARTBEAT", qgc, source=(255, 190)))
    assert state.vehicle is None
    assert state.frame(0.1, 0.0)["link"]["lost"] is True


def test_other_systems_are_ignored_after_the_first_vehicle():
    state = state_with_vehicle()
    state.update(record("HEARTBEAT", heartbeat_fields(20), source=(2, 1)))
    state.update(record("ATTITUDE", attitude_fields(roll=1.0), source=(2, 1)))
    v = values(state.frame(0.1, 0.0))
    assert v["flight_mode"] == "QHOVER"
    assert v["roll_rad"] is None


def test_outgoing_and_event_records_are_ignored():
    state = state_with_vehicle()
    state.update({"dir": "out", "type": "COMMAND_LONG", "fields": {}, "t_mono": 0.0})
    state.update({"dir": "event", "event": "connected", "detail": "", "t_mono": 0.0})
    assert values(state.frame(0.1, 0.0))["flight_mode"] == "QHOVER"


# Staleness and the link


def test_stream_fields_go_stale_after_one_second():
    state = state_with_vehicle(t=10.0)
    state.update(record("ATTITUDE", attitude_fields(roll=0.2), 10.0))
    assert "roll_rad" not in stale(state.frame(11.0, 0.0))  # exactly 1 s: still fresh
    frame = state.frame(11.01, 0.0)
    assert "roll_rad" in stale(frame)
    assert frame["fields"]["roll_rad"]["value"] == 0.2  # stale keeps the last value


def test_heartbeat_fields_use_the_two_second_link_limit():
    state = state_with_vehicle(t=10.0)
    assert not {"flight_mode", "armed"} & stale(state.frame(11.5, 0.0))
    assert {"flight_mode", "armed"} <= stale(state.frame(12.01, 0.0))


def test_link_lost_after_two_seconds_without_heartbeat():
    state = state_with_vehicle(t=10.0)
    assert state.frame(12.0, 0.0)["link"] == {
        "connected": False,
        "lost": False,
        "heartbeat_age_s": 2.0,
    }
    assert state.frame(12.01, 0.0)["link"]["lost"] is True
    state.connected = True
    assert state.frame(12.01, 0.0)["link"]["connected"] is True


# Replay of a recorded SITL flight


def test_takeoff_fixture_end_state():
    records = load_records()
    state = TelemetryState("sitl")
    for r in records:
        state.update(r)
    end = records[-1]["t_mono"]
    frame = state.frame(end, records[-1]["t_unix"])
    v = values(frame)
    assert frame["link"]["lost"] is False
    # Recorded before the simulator had a gimbal: those fields never arrived.
    assert stale(frame) == {"gimbal_pitch_rad", "gimbal_yaw_rad"}
    assert v["gimbal_pitch_rad"] is None
    assert v["gimbal_yaw_rad"] is None
    assert v["flight_mode"] == "QHOVER"
    assert v["armed"] is True
    assert v["vtol_state"] == "multicopter"
    assert v["landed_state"] == "in_air"
    assert v["altitude_rel_m"] == 8.563
    # This SITL has no battery monitor: the battery is unknown, but fresh.
    assert v["battery_voltage_v"] is None
    assert v["battery_remaining_percent"] is None


def test_takeoff_fixture_every_frame_matches_the_schema_and_the_raw_data():
    validator = schema_validator()
    state = TelemetryState("sitl")
    last_alt_mm = None
    for r in load_records():
        state.update(r)
        if r["type"] == "GLOBAL_POSITION_INT":
            last_alt_mm = r["fields"]["relative_alt"]
        frame = state.frame(r["t_mono"], r["t_unix"])
        errors = [e.message for e in validator.iter_errors(frame)]
        assert errors == [], f"at t_mono {r['t_mono']}: {errors}"
        if last_alt_mm is not None:
            assert values(frame)["altitude_rel_m"] == round(last_alt_mm / 1000, 3)
        to_json(frame)


# The camera gimbal (M7): GIMBAL_DEVICE_ATTITUDE_STATUS


def gimbal_fields(pitch=0.0, yaw=0.0, flags=None, device_id=1, q=None) -> dict:
    """GIMBAL_DEVICE_ATTITUDE_STATUS as ArduPilot 4.7.3 sends it for its first mount.

    The quaternion (w, x, y, z) is for no roll, `pitch` up and `yaw` right, in radians.
    The default flags are what SITL's simulated gimbal reported: roll and pitch held
    to the horizon, yaw relative to the nose.
    """
    if flags is None:
        flags = (
            M.GIMBAL_DEVICE_FLAGS_ROLL_LOCK
            | M.GIMBAL_DEVICE_FLAGS_PITCH_LOCK
            | M.GIMBAL_DEVICE_FLAGS_YAW_IN_VEHICLE_FRAME
        )
    if q is None:
        cp, sp = math.cos(pitch / 2), math.sin(pitch / 2)
        cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
        q = [cp * cy, -sp * sy, sp * cy, cp * sy]
    return {
        "target_system": 0,
        "target_component": 0,
        "time_boot_ms": 1000,
        "flags": flags,
        "q": q,
        "angular_velocity_x": None,
        "angular_velocity_y": None,
        "angular_velocity_z": None,
        "failure_flags": 0,
        "delta_yaw": None,
        "delta_yaw_velocity": None,
        "gimbal_device_id": device_id,
    }


def gimbal(s: TelemetryState) -> tuple:
    v = values(s.frame(1.1, 1_800_000_001.1))
    return v["gimbal_pitch_rad"], v["gimbal_yaw_rad"]


def test_gimbal_pitch_and_yaw_relative_to_the_nose():
    s = state_with_vehicle()
    s.update(
        record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(-0.5236, 0.6981), 1.0)
    )
    assert gimbal(s) == (
        pytest.approx(-0.5236, abs=1e-4),
        pytest.approx(0.6981, abs=1e-4),
    )
    frame = s.frame(1.1, 1_800_000_001.1)
    assert not frame["fields"]["gimbal_yaw_rad"]["stale"]
    assert list(schema_validator().iter_errors(frame)) == []


@pytest.mark.parametrize(
    ("vehicle_yaw", "camera_north", "relative"),
    [
        (1.0, 1.5, 0.5),  # nose at 57 degrees, camera at 86: 29 degrees right
        (3.0, -3.0, 2 * math.pi - 6.0),  # across south: a little right, not far left
        (-0.5, -1.0, -0.5),
    ],
)
def test_gimbal_yaw_relative_to_north_becomes_relative_to_the_nose(
    vehicle_yaw, camera_north, relative
):
    s = state_with_vehicle()
    s.update(record("ATTITUDE", attitude_fields(yaw=vehicle_yaw), 1.0))
    flags = M.GIMBAL_DEVICE_FLAGS_PITCH_LOCK | M.GIMBAL_DEVICE_FLAGS_YAW_IN_EARTH_FRAME
    s.update(
        record(
            "GIMBAL_DEVICE_ATTITUDE_STATUS",
            gimbal_fields(0.1, camera_north, flags),
            1.0,
        )
    )
    assert gimbal(s) == (
        pytest.approx(0.1, abs=1e-4),
        pytest.approx(relative, abs=1e-4),
    )


def test_gimbal_yaw_frame_from_older_flags():
    # Neither frame flag: YAW_LOCK means north, no YAW_LOCK means the nose (common.xml).
    s = state_with_vehicle()
    s.update(record("ATTITUDE", attitude_fields(yaw=1.0), 1.0))
    lock = M.GIMBAL_DEVICE_FLAGS_YAW_LOCK
    s.update(
        record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(0.0, 1.2, lock), 1.0)
    )
    assert gimbal(s)[1] == pytest.approx(0.2, abs=1e-4)
    s.update(record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(0.0, 1.2, 0), 1.0))
    assert gimbal(s)[1] == pytest.approx(1.2, abs=1e-4)


def test_gimbal_yaw_relative_to_north_needs_the_vehicle_yaw():
    s = state_with_vehicle()
    flags = M.GIMBAL_DEVICE_FLAGS_YAW_IN_EARTH_FRAME
    s.update(
        record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(0.2, 1.0, flags), 1.0)
    )
    assert gimbal(s) == (pytest.approx(0.2, abs=1e-4), None)


def test_an_unknown_gimbal_attitude_is_null():
    # The log stores NaN as null (records.json_safe).
    s = state_with_vehicle()
    s.update(record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(q=[None] * 4), 1.0))
    assert gimbal(s) == (None, None)


def test_only_the_primary_gimbal_of_our_vehicle_counts():
    s = state_with_vehicle()
    s.update(record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(0.3, 0.3), 1.0))
    s.update(
        record(
            "GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(0.9, 0.9, device_id=2), 1.0
        )
    )
    s.update(
        record("GIMBAL_DEVICE_ATTITUDE_STATUS", gimbal_fields(0.9, 0.9), 1.0, (2, 1))
    )
    assert gimbal(s) == (pytest.approx(0.3, abs=1e-4), pytest.approx(0.3, abs=1e-4))


def test_a_vehicle_without_a_gimbal_has_null_stale_gimbal_fields():
    s = state_with_vehicle()
    s.update(record("ATTITUDE", attitude_fields(), 1.0))
    frame = s.frame(1.1, 1_800_000_001.1)
    for name in ("gimbal_pitch_rad", "gimbal_yaw_rad"):
        assert frame["fields"][name] == {"value": None, "stale": True}


def test_recorded_gimbal_follows_what_the_bridge_sent():
    # Each frame matches the schema. The gimbal fields reach every direction the bridge
    # sent, and end centered after the last NEUTRAL.
    validator = schema_validator()
    state = TelemetryState("sitl")
    sent, reached = [], set()
    for r in load_records(GIMBAL_FIXTURE):
        if r["dir"] == "out":
            f = r["fields"]
            neutral = f["flags"] == M.GIMBAL_MANAGER_FLAGS_NEUTRAL
            target = (0.0, 0.0) if neutral else (f["pitch"], f["yaw"])
            if not sent or sent[-1] != target:
                sent.append(target)
            continue
        state.update(r)
        frame = state.frame(r["t_mono"], r["t_unix"])
        assert list(validator.iter_errors(frame)) == []
        v = values(frame)
        if v["gimbal_pitch_rad"] is None:
            continue
        for target in sent:
            if (
                abs(v["gimbal_pitch_rad"] - target[0]) < 0.02
                and abs(v["gimbal_yaw_rad"] - target[1]) < 0.02
            ):
                reached.add(target)
    assert len(sent) == 4  # right and down, center, left and up, center
    assert set(sent) == reached
    assert sent[0] == (pytest.approx(-0.349, abs=1e-3), pytest.approx(0.611, abs=1e-3))
    assert gimbal(state) == (pytest.approx(0.0, abs=0.02), pytest.approx(0.0, abs=0.02))
