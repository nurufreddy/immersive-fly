import pytest
from helpers import M

from fly_bridge.guard import FlightCommandRefused, SimOnlyGuard, is_telemetry_request

MAV = M.MAVLink(None, srcSystem=254, srcComponent=25)


def command_long(command, *params):
    params = list(params) + [0] * (7 - len(params))
    return MAV.command_long_encode(1, 1, command, 0, *params)


def command_int(command, *params):
    params = list(params) + [0] * (4 - len(params))
    return MAV.command_int_encode(1, 1, 0, command, 0, 0, *params, 0, 0, 0)


# Read-only telemetry requests: safe on any vehicle.
TELEMETRY_REQUESTS = {
    "set message interval": command_long(
        M.MAV_CMD_SET_MESSAGE_INTERVAL, M.MAVLINK_MSG_ID_ATTITUDE, 50_000
    ),
    "set message interval (COMMAND_INT)": command_int(
        M.MAV_CMD_SET_MESSAGE_INTERVAL, M.MAVLINK_MSG_ID_ATTITUDE, 50_000
    ),
    "request message": command_long(
        M.MAV_CMD_REQUEST_MESSAGE, M.MAVLINK_MSG_ID_HOME_POSITION
    ),
    "read a parameter": MAV.param_request_read_encode(1, 1, b"SIM_SPEEDUP", -1),
}

# Everything the safety rules name, and more. All must be refused on a real vehicle.
FLIGHT_COMMANDS = {
    "arm": command_long(M.MAV_CMD_COMPONENT_ARM_DISARM, 1),
    "disarm": command_long(M.MAV_CMD_COMPONENT_ARM_DISARM, 0),
    "mode change (command)": command_long(M.MAV_CMD_DO_SET_MODE, 1, 18),
    "mode change (SET_MODE)": MAV.set_mode_encode(
        1, M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, 18
    ),
    "RC override": MAV.rc_channels_override_encode(1, 1, *([1500] * 8)),
    "MANUAL_CONTROL": MAV.manual_control_encode(1, 0, 0, 500, 0, 0),
    "takeoff": command_long(M.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, 20),
    "VTOL takeoff": command_long(M.MAV_CMD_NAV_VTOL_TAKEOFF, 0, 0, 0, 0, 0, 0, 20),
    "takeoff (COMMAND_INT)": command_int(M.MAV_CMD_NAV_TAKEOFF),
    "mission upload (count)": MAV.mission_count_encode(1, 1, 3),
    "mission upload (item)": MAV.mission_item_int_encode(
        1, 1, 0, 0, M.MAV_CMD_NAV_WAYPOINT, 0, 1, 0, 0, 0, 0, 0, 0, 100
    ),
    "reposition": command_int(M.MAV_CMD_DO_REPOSITION),
    "flight termination": command_long(M.MAV_CMD_DO_FLIGHTTERMINATION, 1),
    "parameter change": MAV.param_set_encode(
        1, 1, b"Q_ENABLE", 0.0, M.MAV_PARAM_TYPE_INT8
    ),
}


def confirmed_sitl_guard():
    guard = SimOnlyGuard("sitl")
    guard.confirm_simulator("SIM_SPEEDUP")
    return guard


@pytest.mark.parametrize(
    "msg", TELEMETRY_REQUESTS.values(), ids=TELEMETRY_REQUESTS.keys()
)
def test_telemetry_requests_pass_on_a_real_vehicle(msg):
    assert is_telemetry_request(msg)
    SimOnlyGuard("vehicle").check(msg)  # no exception


@pytest.mark.parametrize("msg", FLIGHT_COMMANDS.values(), ids=FLIGHT_COMMANDS.keys())
def test_flight_commands_are_refused_on_a_real_vehicle(msg):
    guard = SimOnlyGuard("vehicle")
    with pytest.raises(FlightCommandRefused, match="connected to a real vehicle"):
        guard.check(msg)


@pytest.mark.parametrize("msg", FLIGHT_COMMANDS.values(), ids=FLIGHT_COMMANDS.keys())
def test_flight_commands_are_refused_before_the_simulator_is_confirmed(msg):
    with pytest.raises(FlightCommandRefused, match="not been confirmed as a simulator"):
        SimOnlyGuard("sitl").check(msg)


@pytest.mark.parametrize("msg", FLIGHT_COMMANDS.values(), ids=FLIGHT_COMMANDS.keys())
def test_flight_commands_pass_on_a_confirmed_simulator(msg):
    confirmed_sitl_guard().check(msg)  # no exception


def test_a_real_vehicle_stays_refused_even_if_it_reports_sim_speedup():
    # A bridge started with source "vehicle" never sends flight commands.
    guard = SimOnlyGuard("vehicle")
    guard.confirm_simulator("SIM_SPEEDUP")
    assert not guard.flight_commands_allowed
    with pytest.raises(FlightCommandRefused):
        guard.check(FLIGHT_COMMANDS["arm"])


def test_only_sim_speedup_confirms_the_simulator():
    guard = SimOnlyGuard("sitl")
    guard.confirm_simulator("Q_ENABLE")
    assert not guard.flight_commands_allowed
    guard.confirm_simulator("SIM_SPEEDUP")
    assert guard.flight_commands_allowed


def test_forgetting_the_simulator_refuses_flight_commands_again():
    guard = confirmed_sitl_guard()
    guard.forget_simulator()
    with pytest.raises(FlightCommandRefused, match="not been confirmed"):
        guard.check(FLIGHT_COMMANDS["arm"])


def test_refusal_names_the_command():
    with pytest.raises(
        FlightCommandRefused, match="COMMAND_LONG MAV_CMD_COMPONENT_ARM_DISARM"
    ):
        SimOnlyGuard("vehicle").check(FLIGHT_COMMANDS["arm"])
    with pytest.raises(FlightCommandRefused, match="RC_CHANNELS_OVERRIDE"):
        SimOnlyGuard("vehicle").check(FLIGHT_COMMANDS["RC override"])


def test_source_must_be_sitl_or_vehicle():
    with pytest.raises(ValueError):
        SimOnlyGuard("simulator")
