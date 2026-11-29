"""UDP input from programs on the ground PC: the cockpit controls and the head tracker.

UDP sends single packets, with no connection and no resending. That suits live input:
the sender sends its newest values many times per second, so a lost packet is replaced
20 ms later, and a late one is dropped because a newer one already arrived. The bridge
acts on the newest packet and treats silence as a failsafe.

Each sender run has a random session ID and counts its packets up from 0, so the
bridge can tell newer from older (PacketOrder).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

MAX_PACKET_BYTES = 2048


def as_int(value: object) -> int | None:
    """A whole number as an int, like JSON Schema: 1500 and 1500.0 yes; True, 1500.5 no."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def sentence(text: str | None) -> str:
    """A reason as a sentence: "Unplugged: Extreme 3D" becomes "Unplugged: Extreme 3D."."""
    text = (text or "").strip()
    if not text:
        return "No reason given."
    return text if text.endswith((".", "!", "?")) else f"{text}."


class PacketOrder:
    """Keeps the newest packet of the newest session, and when it arrived.

    Packets need .session and .sequence. A packet from the same session that is not
    newer than the one kept is late or repeated, and is counted in `ignored`. A packet
    from another session is a new run of the sender, and is taken.
    """

    def __init__(self) -> None:
        self.latest: Any = None
        self.received_at = 0.0
        self.ignored = 0

    def take(self, packet: Any, now: float) -> bool:
        latest = self.latest
        if (
            latest is not None
            and latest.session == packet.session
            and packet.sequence <= latest.sequence
        ):
            self.ignored += 1
            return False
        self.latest = packet
        self.received_at = now
        return True


async def repeat(tick: Callable[[], None], rate_hz: float) -> None:
    """Call tick() rate_hz times per second, on a steady beat, until cancelled."""
    loop = asyncio.get_running_loop()
    interval = 1.0 / rate_hz
    next_time = loop.time()
    while True:
        tick()
        next_time += interval
        delay = next_time - loop.time()
        if delay < 0:
            next_time = loop.time()
            delay = 0.0
        await asyncio.sleep(delay)


class _Protocol(asyncio.DatagramProtocol):
    def __init__(
        self,
        parse: Callable[[bytes], Any],
        receive: Callable[[Any, float], None],
        clock: Callable[[], float],
        name: str,
    ) -> None:
        self._parse = parse
        self._receive = receive
        self._clock = clock
        self._name = name
        self.invalid = 0

    def datagram_received(self, data: bytes, addr) -> None:
        packet = self._parse(data)
        if packet is None:
            self.invalid += 1
            if self.invalid == 1:
                log.warning(
                    "Ignoring a packet on the %s port that is not valid.", self._name
                )
            return
        self._receive(packet, self._clock())


async def listen(
    host: str,
    port: int,
    parse: Callable[[bytes], Any],
    receive: Callable[[Any, float], None],
    *,
    name: str,
    label: str,
    clock: Callable[[], float] = time.monotonic,
) -> asyncio.DatagramTransport:
    """Listen on UDP. parse() turns bytes into a packet or None; receive() takes it.

    Returns the transport; close it to stop. Raises OSError when the port is in use.
    """
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: _Protocol(parse, receive, clock, name), local_addr=(host, port)
    )
    real_port = transport.get_extra_info("sockname")[1]
    log.info("%s on udp://%s:%d (SITL only)", label, host, real_port)
    return transport
