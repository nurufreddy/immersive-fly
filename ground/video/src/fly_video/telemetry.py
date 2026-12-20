"""Follows the bridge's telemetry for the simulated camera.

The bridge sends a telemetry frame 20 times per second over WebSocket
(ws://127.0.0.1:8765, interfaces/telemetry.schema.json). fly-video only reads it; it never
talks to the drone. When the bridge goes away, fly-video keeps trying to connect, the way
the cockpit display does.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

import aiohttp

from fly_video.camera import TelemetryState

log = logging.getLogger(__name__)

# Waits between connection attempts: quick at first, then every 2 s.
RETRY_S = (0.5, 1.0, 2.0)
# Pings find a dead connection within about 10 s, like the bridge's own.
HEARTBEAT_S = 5.0
# A frame is about 1.5 kB. Anything far bigger is not a telemetry frame.
MAX_MESSAGE_BYTES = 1 << 20


async def follow(url: str, state: TelemetryState) -> None:
    """Runs until cancelled, passing every frame from `url` to `state`."""
    attempt = 0
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                async with session.ws_connect(
                    url, heartbeat=HEARTBEAT_S, max_msg_size=MAX_MESSAGE_BYTES
                ) as ws:
                    state.connected = True
                    attempt = 0
                    log.info("Connected to the bridge's telemetry at %s", url)
                    async for message in ws:
                        if message.type != aiohttp.WSMsgType.TEXT:
                            continue
                        try:
                            frame = json.loads(message.data)
                        except (ValueError, RecursionError):
                            continue  # not JSON, or nested too deeply to read
                        state.update(frame, time.monotonic())
            except (aiohttp.ClientError, OSError, TimeoutError) as error:
                if attempt == 0:
                    log.info(
                        "No telemetry from %s (%s). Trying again every few seconds.",
                        url,
                        error,
                    )
            if state.connected:
                state.connected = False
                log.info("The bridge's telemetry stopped. Reconnecting.")
            await asyncio.sleep(RETRY_S[min(attempt, len(RETRY_S) - 1)])
            attempt += 1
