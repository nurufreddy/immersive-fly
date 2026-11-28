"""WebSocket server: sends the telemetry frame to every client 20 times per second."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from websockets.asyncio.server import broadcast, serve
from websockets.exceptions import ConnectionClosed

from fly_bridge.records import to_json

log = logging.getLogger(__name__)

PUBLISH_RATE_HZ = 20.0
# websockets' broadcast() has no backpressure: frames pile up for a client that
# reads too slowly. Skip a client while it has more than this waiting
# (about 2 s of frames), so it gets fresh frames again once it catches up.
MAX_CLIENT_BUFFER_BYTES = 64 * 1024
# Find dead clients within about 10 s.
PING_INTERVAL_S = 5.0
PING_TIMEOUT_S = 5.0


def clients_ready_for_more(connections) -> list:
    """The connections that are not too far behind to take another frame."""
    return [
        c
        for c in connections
        if c.transport is not None
        and c.transport.get_write_buffer_size() <= MAX_CLIENT_BUFFER_BYTES
    ]


class TelemetryServer:
    """Serves frames from `make_frame()` to every WebSocket client. Call run() in a task."""

    def __init__(
        self,
        host: str,
        port: int,
        make_frame: Callable[[], dict],
        rate_hz: float = PUBLISH_RATE_HZ,
    ) -> None:
        self.host = host
        self.port = port  # 0 picks a free port; run() then sets the real one
        self._make_frame = make_frame
        self._interval_s = 1.0 / rate_hz
        self._latest: str | None = None
        self._server = None
        self.ready = asyncio.Event()  # set once the server listens
        self.frames_sent = 0

    @property
    def client_count(self) -> int:
        return 0 if self._server is None else len(self._server.connections)

    async def run(self) -> None:
        async with serve(
            self._handle_client,
            self.host,
            self.port,
            ping_interval=PING_INTERVAL_S,
            ping_timeout=PING_TIMEOUT_S,
        ) as server:
            self._server = server
            self.port = server.sockets[0].getsockname()[1]
            log.info("WebSocket telemetry on ws://%s:%d", self.host, self.port)
            self.ready.set()
            await self._publish_forever()

    async def _handle_client(self, connection) -> None:
        log.info("WebSocket client connected: %s", connection.remote_address)
        try:
            if self._latest is not None:
                await connection.send(self._latest)  # no wait for the next tick
            async for _ in connection:
                pass  # clients have nothing to say; ignore anything they send
        except ConnectionClosed:
            pass
        log.info("WebSocket client left: %s", connection.remote_address)

    async def _publish_forever(self) -> None:
        loop = asyncio.get_running_loop()
        next_time = loop.time()
        while True:
            self._latest = to_json(self._make_frame())
            broadcast(clients_ready_for_more(self._server.connections), self._latest)
            self.frames_sent += 1
            next_time += self._interval_s
            delay = next_time - loop.time()
            if delay < 0:
                # Fell behind, for example after the computer slept. Do not try to catch up.
                next_time = loop.time()
                delay = 0.0
            await asyncio.sleep(delay)
