"""Cockpit controls in SITL (milestone M6): stick input from fly-controls to the vehicle.

fly-controls (ground/controls) reads the cockpit joystick, throttle and pedals and
sends RC channel values to the bridge over UDP, 50 times per second
(interfaces/controls.schema.json). The bridge passes them to the vehicle as
RC_CHANNELS_OVERRIDE through VehicleLink.send(), so through the sim_only guard: only
a confirmed simulator gets them. The bridge does not even listen for controls when
its source is not sitl. On the real aircraft, stick input goes through the safety
pilot's radio trainer port instead, which gets its own design review.

When the input stops (a device unplugged, fly-controls stopped, or nothing for
STALE_AFTER_S), the bridge sends a release: control goes back to the radio at once.
If even that is lost, ArduPilot drops the overrides by itself after RC_OVERRIDE_TIME
(3 s). In SITL the radio rests with the throttle at the bottom, so in QHOVER the
plane then descends and lands.

ArduPilot takes RC overrides only from the system IDs MAV_GCS_SYSID to
MAV_GCS_SYSID_HI. The simulator sets them to 254 to 255 (sim/immersive-fly.parm):
254 is the bridge, 255 is QGroundControl.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from pymavlink import mavutil

from fly_bridge import udp_input
from fly_bridge.guard import FlightCommandRefused
from fly_bridge.udp_input import MAX_PACKET_BYTES, PacketOrder, as_int, sentence

_MAV = mavutil.mavlink
log = logging.getLogger(__name__)

PACKET_VERSION = 1
CHANNELS = 8
PWM_MIN, PWM_MAX = 1000, 2000
# RC_CHANNELS_OVERRIDE, channels 1 to 8: UINT16_MAX leaves a channel alone, 0 gives
# it back to the radio (ArduPilot 4.7.3, GCS_Common.cpp handle_rc_channels_override).
IGNORE = 65535
RELEASE = 0
SEND_RATE_HZ = 50.0
STALE_AFTER_S = 0.5
STATES = ("active", "failsafe", "stopped")
KEYS = frozenset(
    {"type", "version", "session", "sequence", "state", "channels", "detail"}
)

WAITING = "Waiting for a confirmed simulator. Stick input goes only to SITL."
SILENT = "No input from fly-controls."


@dataclass(frozen=True)
class ControlsPacket:
    session: str
    sequence: int
    state: str  # "active", "failsafe" or "stopped"
    channels: tuple[int | None, ...]  # 8 values, PWM or None
    detail: str | None


def parse_controls(data: bytes) -> ControlsPacket | None:
    """A packet from fly-controls, or None if it is not a valid one (see the schema)."""
    if len(data) > MAX_PACKET_BYTES:
        return None
    try:
        raw = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(raw, dict) or set(raw) != KEYS:
        return None
    if raw["type"] != "controls" or as_int(raw["version"]) != PACKET_VERSION:
        return None
    session, sequence, state = raw["session"], as_int(raw["sequence"]), raw["state"]
    if not isinstance(session, str) or not 1 <= len(session) <= 64:
        return None
    if sequence is None or sequence < 0 or state not in STATES:
        return None
    if not isinstance(raw["channels"], list) or len(raw["channels"]) != CHANNELS:
        return None
    channels = []
    for value in raw["channels"]:
        if value is None:
            channels.append(None)
            continue
        number = as_int(value)
        if number is None or not PWM_MIN <= number <= PWM_MAX:
            return None
        channels.append(number)
    detail = raw["detail"]
    if detail is not None and (not isinstance(detail, str) or len(detail) > 200):
        return None
    return ControlsPacket(session, sequence, state, tuple(channels), detail)


class ControlsForwarder:
    """Sends the newest stick input to the vehicle, or gives control back to the radio.

    receive() takes packets as they arrive. tick() runs SEND_RATE_HZ times per second:
    it sends the newest active input as RC_CHANNELS_OVERRIDE while it is fresh, and
    releases the channels when the input stops. status() goes into telemetry frames.
    """

    def __init__(
        self,
        link,
        guard,
        *,
        clock: Callable[[], float] = time.monotonic,
        stale_after_s: float = STALE_AFTER_S,
    ) -> None:
        self._link = link
        self._guard = guard
        self._clock = clock
        self._stale_after_s = stale_after_s
        self._order = PacketOrder()
        self._overriding: frozenset[int] = frozenset()  # channel indexes 0 to 7
        self.state = "off"
        self.detail: str | None = None

    @property
    def latest(self) -> ControlsPacket | None:
        """The newest packet taken, or None before the first one."""
        return self._order.latest

    @property
    def ignored(self) -> int:
        """Packets dropped because they were late or repeated."""
        return self._order.ignored

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail}

    def receive(self, packet: ControlsPacket, now: float | None = None) -> None:
        self._order.take(packet, self._clock() if now is None else now)

    def tick(self, now: float | None = None) -> None:
        now = self._clock() if now is None else now
        packet = self._order.latest
        if packet is None:
            return
        if packet.state == "stopped":
            self._release()
            self._set("off", packet.detail or "fly-controls stopped.")
            return
        if packet.state == "failsafe":
            self._release()
            self._set("lost", packet.detail or "A control device is missing.")
            return
        if now - self._order.received_at > self._stale_after_s:
            self._release()
            self._set("lost", SILENT)
            return
        target = self._link.target
        if target is None or not self._guard.flight_commands_allowed:
            # A new or missing link: nothing of ours is active on it.
            self._overriding = frozenset()
            self._set("lost", WAITING)
            return
        values = [IGNORE if v is None else v for v in packet.channels]
        if self._send(target, values):
            self._overriding = frozenset(
                i for i, v in enumerate(packet.channels) if v is not None
            )
            self._set("active", None)
        else:
            self._overriding = frozenset()
            self._set("lost", WAITING)

    def release(self) -> None:
        """Give every overridden channel back to the radio now, for example on shutdown."""
        self._release()

    async def run(self, rate_hz: float = SEND_RATE_HZ) -> None:
        await udp_input.repeat(self.tick, rate_hz)

    def _release(self) -> None:
        if not self._overriding:
            return
        target = self._link.target
        if target is not None:
            values = [
                RELEASE if i in self._overriding else IGNORE for i in range(CHANNELS)
            ]
            self._send(target, values)
        self._overriding = frozenset()

    def _send(self, target: tuple[int, int], values: list[int]) -> bool:
        msg = _MAV.MAVLink_rc_channels_override_message(*target, *values)
        try:
            self._link.send(msg)
        except (FlightCommandRefused, ConnectionError, OSError):
            return False
        return True

    def _set(self, state: str, detail: str | None) -> None:
        if (state, detail) == (self.state, self.detail):
            return
        if state == "active":
            log.info("Cockpit controls active: the sticks fly the simulator.")
        elif state == "lost":
            log.warning(
                "Cockpit controls lost: %s Control is back with the radio.",
                sentence(detail),
            )
        else:
            log.info("Cockpit controls off: %s", detail)
        self.state, self.detail = state, detail


async def listen(
    host: str,
    port: int,
    forwarder: ControlsForwarder,
    clock: Callable[[], float] = time.monotonic,
) -> asyncio.DatagramTransport:
    """Listen for controls packets on UDP. Returns the transport; close it to stop."""
    return await udp_input.listen(
        host,
        port,
        parse_controls,
        forwarder.receive,
        name="controls",
        label="Cockpit controls",
        clock=clock,
    )
