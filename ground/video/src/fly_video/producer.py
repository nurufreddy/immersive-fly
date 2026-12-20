"""Makes pictures at a steady rate while someone watches, and keeps a few numbers about it."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import deque

from fly_video.frames import Frame, FrameHub

log = logging.getLogger(__name__)

# How quickly the averages follow new values (exponential smoothing).
SMOOTHING = 0.1
# A fault that comes back on every picture is logged at most this often, not 30 times a
# second. /status and the status line count every failure.
FAILURE_LOG_EVERY_S = 10.0


class Stats:
    """Pictures per second, drawing time and JPEG size, for /status and the log."""

    def __init__(self) -> None:
        self.frames = 0
        self.failures = 0
        self.draw_s: float | None = None
        self.jpeg_bytes: float | None = None
        # When the last pictures were ready: 61 times give the rate over 60 pictures.
        self._recent: deque[float] = deque(maxlen=61)

    def resume(self) -> None:
        """Pictures start again after a pause: older ones no longer say how fast they come."""
        self._recent.clear()

    def record(self, draw_s: float, jpeg_bytes: int, ready_at: float) -> None:
        self.frames += 1
        self.draw_s = (
            draw_s
            if self.draw_s is None
            else self.draw_s + SMOOTHING * (draw_s - self.draw_s)
        )
        if self.jpeg_bytes is None:
            self.jpeg_bytes = float(jpeg_bytes)
        else:
            self.jpeg_bytes += SMOOTHING * (jpeg_bytes - self.jpeg_bytes)
        self._recent.append(ready_at)

    def fps(self, now: float) -> float:
        """Pictures per second over the last two seconds."""
        recent = [t for t in self._recent if now - t <= 2.0]
        if len(recent) < 2:
            return 0.0
        return (len(recent) - 1) / max(recent[-1] - recent[0], 1e-6)


async def produce(hub: FrameHub, source, fps: float, stats: Stats) -> None:
    """Runs until cancelled: one picture every 1/fps seconds while hub.wanted()."""
    interval = 1.0 / fps
    loop = asyncio.get_running_loop()
    next_at = loop.time()
    last_logged = -math.inf
    while True:
        if not hub.wanted():
            await hub.wait_until_wanted()
            stats.resume()
            next_at = loop.time()
        sequence = hub.next_sequence()
        # Every step of making a picture is inside the try: one bad picture (a bug, odd
        # telemetry) is counted and skipped, and the next one is tried as usual.
        try:
            scene = source.scene(time.monotonic())
            started = time.monotonic()
            jpeg, header = await asyncio.to_thread(
                source.draw, scene, sequence, hub.session
            )
            frame = Frame(sequence, jpeg, header, made_at=time.monotonic())
        except Exception:
            stats.failures += 1
            now = time.monotonic()
            if now - last_logged >= FAILURE_LOG_EVERY_S:
                last_logged = now
                log.exception(
                    "Could not make picture %d (%d failed so far)",
                    sequence,
                    stats.failures,
                )
        else:
            hub.publish(frame)
            stats.record(frame.made_at - started, len(frame.jpeg), frame.made_at)
        next_at += interval
        delay = next_at - loop.time()
        if delay < 0:
            # Running late (a slow computer): start the next picture now and keep the pace
            # from here, rather than rushing to catch up.
            next_at = loop.time()
            delay = 0.0
        await asyncio.sleep(delay)
