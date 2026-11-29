"""The bridge's MAVLink link to the vehicle.

VehicleLink connects, hands every message to a callback as a record, and asks
the vehicle for the telemetry the bridge needs. It reconnects when the link
drops. Every message it sends goes through the sim_only guard (send()).

pymavlink reads block, so they run in a worker thread with asyncio.to_thread.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from pymavlink import mavutil

from fly_bridge.flight_mode import is_autopilot_heartbeat
from fly_bridge.guard import SIM_ONLY_PARAMETER, FlightCommandRefused, SimOnlyGuard
from fly_bridge.link import BRIDGE_COMPONENT, connect
from fly_bridge.records import event_record, message_record, outgoing_record
from fly_bridge.telemetry import LINK_LOST_AFTER_S

_MAV = mavutil.mavlink
log = logging.getLogger(__name__)

# Messages the bridge asks for, per second. Every rate is at least 2 Hz, so a
# working stream never looks stale under the 1 s limit in telemetry.py. A vehicle
# without a camera gimbal accepts the gimbal request and sends nothing.
MESSAGE_RATES_HZ = {
    "ATTITUDE": 20.0,
    "VFR_HUD": 10.0,
    "GLOBAL_POSITION_INT": 10.0,
    "SYS_STATUS": 2.0,
    "EXTENDED_SYS_STATE": 2.0,
    "GIMBAL_DEVICE_ATTITUDE_STATUS": 10.0,
}
RETRY_DELAY_S = 2.0
READ_TIMEOUT_S = 0.25
ATTITUDE_MISSING_S = 3.0
MAX_BATCH = 500


def read_batch(conn, timeout: float, clock, wall) -> list[tuple[float, float, object]]:
    """Wait up to `timeout` for a message, then take every message already waiting.

    Returns (t_mono, t_unix, message) tuples. Runs in a worker thread.
    """
    batch = []
    msg = conn.recv_match(blocking=True, timeout=timeout)
    while msg is not None:
        batch.append((clock(), wall(), msg))
        if len(batch) >= MAX_BATCH:
            break
        try:
            msg = conn.recv_match(blocking=False)
        except OSError:
            # The link closed after these messages arrived. Keep them; the next
            # read raises again and ends the session.
            break
    return batch


class VehicleLink:
    """Reads the vehicle and keeps its telemetry coming. Call run() in a task."""

    def __init__(
        self,
        url: str,
        guard: SimOnlyGuard,
        on_record: Callable[[dict], None],
        *,
        connect_fn=connect,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        retry_delay_s: float = RETRY_DELAY_S,
    ) -> None:
        self.url = url
        self.guard = guard
        self._on_record = on_record
        self._connect_fn = connect_fn
        self._clock = clock
        self._wall = wall
        self._retry_delay_s = retry_delay_s
        self._conn = None
        self._failed_tries = 0
        # The vehicle's (system, component) while a session follows it, else None.
        self.target: tuple[int, int] | None = None

    async def run(self) -> None:
        """Connect, read, and reconnect when the link drops. Runs until cancelled."""
        while True:
            try:
                self._conn = await asyncio.to_thread(
                    self._connect_fn, self.url, BRIDGE_COMPONENT
                )
            except OSError as exc:
                self._connect_failed(exc)
                await asyncio.sleep(self._retry_delay_s)
                continue
            self._failed_tries = 0
            log.info("Connected to %s", self.url)
            self._event("connected", self.url)
            try:
                await self._session()
            except OSError as exc:
                log.warning("Lost the connection to %s: %s", self.url, exc)
                self._event("disconnected", str(exc))
            finally:
                conn, self._conn = self._conn, None
                self.target = None
                conn.close()
            await asyncio.sleep(self._retry_delay_s)

    def send(self, msg) -> None:
        """Send one message through the sim_only guard. All outgoing messages go here.

        Raises FlightCommandRefused when the guard refuses it, after logging it.
        """
        t_mono, t_unix = self._clock(), self._wall()
        try:
            self.guard.check(msg)
        except FlightCommandRefused as exc:
            self._on_record(outgoing_record(msg, t_mono, t_unix, allowed=False))
            log.error("%s", exc)
            raise
        if self._conn is None:
            raise ConnectionError("not connected to the vehicle")
        self._on_record(outgoing_record(msg, t_mono, t_unix, allowed=True))
        self._conn.mav.send(msg)

    def _connect_failed(self, exc: OSError) -> None:
        self._failed_tries += 1
        self._event("connect_failed", str(exc))
        # Say it once, then keep quiet until the link comes back.
        if self._failed_tries == 1:
            log.warning(
                "Cannot connect to %s: %s. Trying every %g s.",
                self.url,
                exc,
                self._retry_delay_s,
            )

    def _event(self, event: str, detail: str) -> None:
        self._on_record(event_record(event, detail, self._clock(), self._wall()))

    def _request_telemetry(self, target: tuple[int, int]) -> None:
        """Ask for every stream the bridge needs. ArduPilot applies this to this link only."""
        mav = self._conn.mav
        for name, rate_hz in MESSAGE_RATES_HZ.items():
            message_id = getattr(_MAV, f"MAVLINK_MSG_ID_{name}")
            self.send(
                mav.command_long_encode(
                    *target,
                    _MAV.MAV_CMD_SET_MESSAGE_INTERVAL,
                    0,
                    message_id,
                    round(1_000_000 / rate_hz),  # interval in microseconds
                    0,
                    0,
                    0,
                    0,
                    0,
                )
            )
        if self.guard.source == "sitl" and not self.guard.simulator_confirmed:
            # A real vehicle has no SIM_SPEEDUP parameter, so it cannot answer this.
            self.send(
                mav.param_request_read_encode(*target, SIM_ONLY_PARAMETER.encode(), -1)
            )

    async def _session(self) -> None:
        target: tuple[int, int] | None = None
        link_up = False
        last_heartbeat: float | None = None
        last_attitude = last_request = self._clock()
        last_boot_ms: int | None = None
        while True:
            batch = await asyncio.to_thread(
                read_batch, self._conn, READ_TIMEOUT_S, self._clock, self._wall
            )
            for t_mono, t_unix, msg in batch:
                kind = msg.get_type()
                if kind == "BAD_DATA":
                    continue
                self._on_record(message_record(msg, t_mono, t_unix))
                source = (msg.get_srcSystem(), msg.get_srcComponent())
                if kind == "HEARTBEAT" and is_autopilot_heartbeat(msg):
                    if target is None:
                        target = source
                        self.target = target
                        log.info("Vehicle: system %d, component %d", *target)
                    if source == target:
                        last_heartbeat = t_mono
                        if not link_up:
                            # New connection, or the link came back: the vehicle
                            # may have restarted and forgotten our requests, and
                            # it must prove again that it is a simulator.
                            link_up = True
                            self.guard.forget_simulator()
                            self._request_telemetry(target)
                            last_request = t_mono
                elif source != target:
                    continue
                elif kind == "ATTITUDE":
                    if (
                        last_boot_ms is not None
                        and msg.time_boot_ms + 1000 < last_boot_ms
                    ):
                        log.info("The vehicle restarted. Asking for telemetry again.")
                        self._request_telemetry(target)
                        last_request = t_mono
                    last_boot_ms = msg.time_boot_ms
                    last_attitude = t_mono
                elif kind == "PARAM_VALUE":
                    self.guard.confirm_simulator(msg.param_id)
                elif (
                    kind == "COMMAND_ACK"
                    and msg.command == _MAV.MAV_CMD_SET_MESSAGE_INTERVAL
                    and msg.result != _MAV.MAV_RESULT_ACCEPTED
                ):
                    log.warning(
                        "The vehicle refused a telemetry rate request (result %d).",
                        msg.result,
                    )
            now = self._clock()
            if link_up and now - last_heartbeat > LINK_LOST_AFTER_S:
                link_up = False
                log.warning("No HEARTBEAT for %g s: link lost.", LINK_LOST_AFTER_S)
            if (
                link_up
                and now - last_attitude > ATTITUDE_MISSING_S
                and now - last_request > ATTITUDE_MISSING_S
            ):
                log.info(
                    "No ATTITUDE for %g s. Asking for telemetry again.",
                    ATTITUDE_MISSING_S,
                )
                self._request_telemetry(target)
                last_request = now
