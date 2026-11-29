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

from fly_bridge.guard import FlightCommandRefused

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
MAX_PACKET_BYTES = 2048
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


def _as_int(value: object) -> int | None:
    """A whole number as an int, like JSON Schema: 1500 and 1500.0 yes; True, 1500.5 no."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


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
    if raw["type"] != "controls" or _as_int(raw["version"]) != 1:
        return None
    session, sequence, state = raw["session"], _as_int(raw["sequence"]), raw["state"]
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
        number = _as_int(value)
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
        self._latest: ControlsPacket | None = None
        self._received_at = 0.0
        self._overriding: frozenset[int] = frozenset()  # channel indexes 0 to 7
        self.state = "off"
        self.detail: str | None = None
        self.ignored = 0

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail}

    def receive(self, packet: ControlsPacket, now: float | None = None) -> None:
        latest = self._latest
        if (
            latest is not None
            and latest.session == packet.session
            and packet.sequence <= latest.sequence
        ):
            self.ignored += 1  # late or repeated
            return
        self._latest = packet
        self._received_at = self._clock() if now is None else now

    def tick(self, now: float | None = None) -> None:
        now = self._clock() if now is None else now
        packet = self._latest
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
        if now - self._received_at > self._stale_after_s:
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
        loop = asyncio.get_running_loop()
        interval = 1.0 / rate_hz
        next_time = loop.time()
        while True:
            self.tick()
            next_time += interval
            delay = next_time - loop.time()
            if delay < 0:
                next_time = loop.time()
                delay = 0.0
            await asyncio.sleep(delay)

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
                _sentence(detail),
            )
        else:
            log.info("Cockpit controls off: %s", detail)
        self.state, self.detail = state, detail


def _sentence(text: str | None) -> str:
    """A reason as a sentence: "Unplugged: Extreme 3D" becomes "Unplugged: Extreme 3D."."""
    text = (text or "").strip()
    if not text:
        return "No reason given."
    return text if text.endswith((".", "!", "?")) else f"{text}."


class _ControlsProtocol(asyncio.DatagramProtocol):
    def __init__(
        self, forwarder: ControlsForwarder, clock: Callable[[], float]
    ) -> None:
        self._forwarder = forwarder
        self._clock = clock
        self.invalid = 0

    def datagram_received(self, data: bytes, addr) -> None:
        packet = parse_controls(data)
        if packet is None:
            self.invalid += 1
            if self.invalid == 1:
                log.warning("Ignoring a packet on the controls port that is not valid.")
            return
        self._forwarder.receive(packet, self._clock())


async def listen(
    host: str,
    port: int,
    forwarder: ControlsForwarder,
    clock: Callable[[], float] = time.monotonic,
) -> asyncio.DatagramTransport:
    """Listen for controls packets on UDP. Returns the transport; close it to stop."""
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: _ControlsProtocol(forwarder, clock), local_addr=(host, port)
    )
    real_port = transport.get_extra_info("sockname")[1]
    log.info("Cockpit controls on udp://%s:%d (SITL only)", host, real_port)
    return transport
