import pytest
from pymavlink import mavutil

from fly_bridge.flight_mode import VehicleState, is_autopilot_heartbeat, vehicle_state

M = mavutil.mavlink


def heartbeat(
    custom_mode,
    *,
    armed=False,
    vehicle_type=M.MAV_TYPE_FIXED_WING,
    autopilot=M.MAV_AUTOPILOT_ARDUPILOTMEGA,
):
    base_mode = M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
    if armed:
        base_mode |= M.MAV_MODE_FLAG_SAFETY_ARMED
    return M.MAVLink_heartbeat_message(
        vehicle_type, autopilot, base_mode, custom_mode, M.MAV_STATE_STANDBY, 3
    )


@pytest.mark.parametrize(
    ("custom_mode", "name"),
    [
        (5, "FBWA"),
        (11, "RTL"),
        (18, "QHOVER"),
        (19, "QLOITER"),
        (20, "QLAND"),
        (21, "QRTL"),
    ],
)
def test_arduplane_mode_names(custom_mode, name):
    # The SITL quadplane reports MAV_TYPE_FIXED_WING, so these use the ArduPlane table.
    assert vehicle_state(heartbeat(custom_mode)).mode == name


def test_armed_flag():
    assert vehicle_state(heartbeat(18, armed=True)) == VehicleState("QHOVER", True)
    assert vehicle_state(heartbeat(18, armed=False)) == VehicleState("QHOVER", False)


def test_vtol_vehicle_type_uses_arduplane_modes():
    # What a real quadplane reports if Q_MAV_TYPE is set to VTOL_QUADROTOR.
    assert (
        vehicle_state(heartbeat(18, vehicle_type=M.MAV_TYPE_VTOL_QUADROTOR)).mode
        == "QHOVER"
    )


def test_unknown_mode_number_is_readable():
    assert vehicle_state(heartbeat(99)).mode == "Mode(99)"


def test_autopilot_heartbeat_is_recognized():
    assert is_autopilot_heartbeat(heartbeat(18))


def test_ground_station_heartbeat_is_skipped():
    qgc = M.MAVLink_heartbeat_message(
        M.MAV_TYPE_GCS, M.MAV_AUTOPILOT_INVALID, 0, 0, M.MAV_STATE_ACTIVE, 3
    )
    assert not is_autopilot_heartbeat(qgc)


def test_other_autopilot_is_skipped():
    assert not is_autopilot_heartbeat(heartbeat(0, autopilot=M.MAV_AUTOPILOT_PX4))


def test_other_message_types_are_skipped():
    attitude = M.MAVLink_attitude_message(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert not is_autopilot_heartbeat(attitude)
