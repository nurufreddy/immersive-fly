"""The sim_only guard: flight commands only ever go to a confirmed simulator.

Every message the bridge sends goes through SimOnlyGuard.check(). It uses an
allowlist: on a real vehicle only read-only telemetry requests may pass, so any
message that is not on the list (arm, disarm, mode change, RC override,
MANUAL_CONTROL, takeoff, mission upload, and anything new) is refused.

Flight commands are allowed only when both are true:
  1. the bridge was started with source "sitl", and
  2. the vehicle proved it is a simulator by answering a read of the SIM_SPEEDUP
     parameter, which exists only in ArduPilot SITL builds.
A bridge started with the wrong source therefore still refuses flight commands
on a real vehicle.
"""

from __future__ import annotations

import logging

from pymavlink import mavutil

_MAV = mavutil.mavlink
log = logging.getLogger(__name__)

SIM_ONLY_PARAMETER = "SIM_SPEEDUP"

# Commands that only change what telemetry the vehicle sends.
TELEMETRY_COMMANDS = frozenset(
    {
        _MAV.MAV_CMD_SET_MESSAGE_INTERVAL,
        _MAV.MAV_CMD_REQUEST_MESSAGE,
    }
)
# Messages that only read from the vehicle.
TELEMETRY_MESSAGES = frozenset({"PARAM_REQUEST_READ"})
COMMAND_MESSAGES = frozenset({"COMMAND_LONG", "COMMAND_INT"})


class FlightCommandRefused(RuntimeError):
    """The sim_only guard refused to send a message."""


def is_telemetry_request(msg) -> bool:
    """True for messages that are safe on any vehicle: they only request telemetry."""
    kind = msg.get_type()
    if kind in COMMAND_MESSAGES:
        return msg.command in TELEMETRY_COMMANDS
    return kind in TELEMETRY_MESSAGES


class SimOnlyGuard:
    """Checks every outgoing MAVLink message. See the module docstring."""

    def __init__(self, source: str) -> None:
        if source not in ("sitl", "vehicle"):
            raise ValueError(f"source must be 'sitl' or 'vehicle', not {source!r}")
        self.source = source
        self.simulator_confirmed = False

    @property
    def flight_commands_allowed(self) -> bool:
        return self.source == "sitl" and self.simulator_confirmed

    def forget_simulator(self) -> None:
        """Forget the simulator check. Called whenever the link comes up, because
        whatever answers after a reconnect must prove again that it is a simulator.
        Flight commands are refused until it does."""
        self.simulator_confirmed = False

    def confirm_simulator(self, param_id: str) -> None:
        """Called with the name of each parameter the vehicle reports."""
        if param_id == SIM_ONLY_PARAMETER and not self.simulator_confirmed:
            self.simulator_confirmed = True
            if self.source == "sitl":
                log.info("Vehicle confirmed as a simulator (%s exists).", param_id)

    def check(self, msg) -> None:
        """Raise FlightCommandRefused unless the message may be sent."""
        if is_telemetry_request(msg) or self.flight_commands_allowed:
            return
        if self.source != "sitl":
            reason = "the bridge is connected to a real vehicle"
        else:
            reason = "the vehicle has not been confirmed as a simulator"
        name = msg.get_type()
        if name in COMMAND_MESSAGES:
            name += f" {_command_name(msg.command)}"
        raise FlightCommandRefused(f"Refused {name}: {reason}.")


def _command_name(command: int) -> str:
    entry = _MAV.enums["MAV_CMD"].get(command)
    return entry.name if entry is not None else f"MAV_CMD({command})"
