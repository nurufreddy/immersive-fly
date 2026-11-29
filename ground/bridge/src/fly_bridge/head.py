"""Head tracking in SITL (milestone M7): where the pilot looks moves the camera gimbal.

The head tracker (the Quest app later, fly-look in ground/controls until then) sends
head angles over UDP, 50 times per second (interfaces/head.schema.json). The bridge
points the gimbal there with GIMBAL_MANAGER_SET_PITCHYAW, a MAVLink Gimbal Protocol v2
message: ArduPilot is the gimbal manager and passes the angles on to the gimbal. Head
angles only move the gimbal. They never control flight.

The message goes through VehicleLink.send(), so through the sim_only guard, and the
bridge does not even listen for head angles when its source is not sitl. Allowing
gimbal messages on the real aircraft is a guard change that needs its own review.

Checked on ArduPlane 4.7.3 with SITL's simulated AVT CM62 gimbal: yaw without the
YAW_LOCK flag is relative to the nose, pitch is relative to the horizon, and the gimbal
holds its last angles when messages stop. So when the head angles stop (the tracker
lost the head, stopped, or sent nothing for STALE_AFTER_S), the bridge centers the
camera with the NEUTRAL flag.
"""

from __future__ import annotations

import json
import logging
import math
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
SEND_RATE_HZ = 50.0
STALE_AFTER_S = 0.5
YAW_LIMIT = 3.1416  # radians, a little above pi, like the schema
PITCH_LIMIT = 1.5708  # radians, a little above pi / 2
STATES = ("active", "lost", "stopped")
KEYS = frozenset(
    {
        "type",
        "version",
        "session",
        "sequence",
        "state",
        "yaw_rad",
        "pitch_rad",
        "detail",
    }
)
# 0 addresses the primary gimbal (ArduPilot 4.7.3, AP_Mount.cpp).
ALL_GIMBALS = 0
# No flags: yaw is relative to the nose, so the camera turns with the plane.
FOLLOW_THE_NOSE = 0

WAITING = "Waiting for a confirmed simulator. Head tracking goes only to SITL for now."
SILENT = "No head angles from the head tracker."


@dataclass(frozen=True)
class HeadPacket:
    session: str
    sequence: int
    state: str  # "active", "lost" or "stopped"
    yaw_rad: float | None
    pitch_rad: float | None
    detail: str | None


def _angle(value: object, limit: float) -> float | None:
    """A finite number from -limit to limit, or None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    value = float(value)
    if not math.isfinite(value) or not -limit <= value <= limit:
        return None
    return value


def parse_head(data: bytes) -> HeadPacket | None:
    """A packet from the head tracker, or None if it is not a valid one (see the schema)."""
    if len(data) > MAX_PACKET_BYTES:
        return None
    try:
        raw = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(raw, dict) or set(raw) != KEYS:
        return None
    if raw["type"] != "head" or as_int(raw["version"]) != PACKET_VERSION:
        return None
    session, sequence, state = raw["session"], as_int(raw["sequence"]), raw["state"]
    if not isinstance(session, str) or not 1 <= len(session) <= 64:
        return None
    if sequence is None or sequence < 0 or state not in STATES:
        return None
    yaw, pitch = raw["yaw_rad"], raw["pitch_rad"]
    if state == "active":
        yaw, pitch = _angle(yaw, YAW_LIMIT), _angle(pitch, PITCH_LIMIT)
        if yaw is None or pitch is None:
            return None
    elif yaw is not None or pitch is not None:
        return None
    detail = raw["detail"]
    if detail is not None and (not isinstance(detail, str) or len(detail) > 200):
        return None
    return HeadPacket(session, sequence, state, yaw, pitch, detail)


class HeadForwarder:
    """Points the gimbal where the pilot looks, or centers it when the head angles stop.

    receive() takes packets as they arrive. tick() runs SEND_RATE_HZ times per second:
    it sends the newest head angles while they are fresh, and centers the gimbal once
    when they stop. status() goes into telemetry frames.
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
        self._pointing = False  # the gimbal follows our angles, so it needs centering
        self.state = "off"
        self.detail: str | None = None

    @property
    def latest(self) -> HeadPacket | None:
        """The newest packet taken, or None before the first one."""
        return self._order.latest

    @property
    def ignored(self) -> int:
        """Packets dropped because they were late or repeated."""
        return self._order.ignored

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail}

    def receive(self, packet: HeadPacket, now: float | None = None) -> None:
        self._order.take(packet, self._clock() if now is None else now)

    def tick(self, now: float | None = None) -> None:
        now = self._clock() if now is None else now
        packet = self._order.latest
        if packet is None:
            return
        if packet.state == "stopped":
            self._center()
            self._set("off", packet.detail or "The head tracker stopped.")
            return
        if packet.state == "lost":
            self._center()
            self._set("lost", packet.detail or "The head tracker lost the head.")
            return
        if now - self._order.received_at > self._stale_after_s:
            self._center()
            self._set("lost", SILENT)
            return
        target = self._link.target
        if target is None or not self._guard.flight_commands_allowed:
            # A new or missing link: the gimbal there is not following us.
            self._pointing = False
            self._set("lost", WAITING)
            return
        if self._send(target, FOLLOW_THE_NOSE, packet.pitch_rad, packet.yaw_rad):
            self._pointing = True
            self._set("active", None)
        else:
            self._pointing = False
            self._set("lost", WAITING)

    def release(self) -> None:
        """Center the camera now, for example on shutdown."""
        self._center()

    async def run(self, rate_hz: float = SEND_RATE_HZ) -> None:
        await udp_input.repeat(self.tick, rate_hz)

    def _center(self) -> None:
        if not self._pointing:
            return
        target = self._link.target
        if target is not None:
            self._send(target, _MAV.GIMBAL_MANAGER_FLAGS_NEUTRAL, math.nan, math.nan)
        self._pointing = False

    def _send(
        self, target: tuple[int, int], flags: int, pitch: float, yaw: float
    ) -> bool:
        msg = _MAV.MAVLink_gimbal_manager_set_pitchyaw_message(
            *target, flags, ALL_GIMBALS, pitch, yaw, math.nan, math.nan
        )
        try:
            self._link.send(msg)
        except (FlightCommandRefused, ConnectionError, OSError):
            return False
        return True

    def _set(self, state: str, detail: str | None) -> None:
        if (state, detail) == (self.state, self.detail):
            return
        if state == "active":
            log.info("Head tracking active: the camera follows the head.")
        elif state == "lost":
            log.warning(
                "Head tracking lost: %s The camera is centered.", sentence(detail)
            )
        else:
            log.info("Head tracking off: %s", detail)
        self.state, self.detail = state, detail


async def listen(
    host: str,
    port: int,
    forwarder: HeadForwarder,
    clock: Callable[[], float] = time.monotonic,
):
    """Listen for head packets on UDP. Returns the transport; close it to stop."""
    return await udp_input.listen(
        host,
        port,
        parse_head,
        forwarder.receive,
        name="head tracking",
        label="Head tracking",
        clock=clock,
    )
