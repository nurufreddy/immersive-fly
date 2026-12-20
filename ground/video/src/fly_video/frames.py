"""The newest camera picture, and the clients waiting for the next one.

fly-video keeps only the newest picture. A client asks for "the next picture after number
N" and gets it as soon as it exists: at once when the newest is already newer, otherwise as
soon as the next one is made (long polling). A slow client never builds up a queue of old
pictures; it gets the newest one each time it asks, so the delay stays low.

Pictures are only made while someone watches (`wanted()`), so fly-video uses no CPU when
the headset and the browser page are closed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import secrets
import time
from dataclasses import dataclass, field

# A picture older than this is not handed out. After a quiet spell (nobody watched, so no
# pictures were made) a client waits a moment for a fresh one instead of getting an old one.
MAX_AGE_S = 0.5
# With nobody asking for pictures for this long, fly-video stops making them.
IDLE_AFTER_S = 2.0


@dataclass(frozen=True)
class Frame:
    """One camera picture: a JPEG and its header (interfaces/video.schema.json)."""

    sequence: int
    jpeg: bytes
    header: dict
    made_at: float  # this computer's monotonic clock, when the picture was ready
    header_text: str = field(init=False)  # the header as compact JSON, for HTTP

    def __post_init__(self) -> None:
        text = json.dumps(
            self.header, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        )
        object.__setattr__(self, "header_text", text)


class FrameHub:
    """Holds the newest picture and wakes the clients waiting for it."""

    def __init__(
        self, idle_after_s: float = IDLE_AFTER_S, max_age_s: float = MAX_AGE_S
    ) -> None:
        # New each time fly-video starts. Picture numbers start again at 1 with it.
        self.session = secrets.token_hex(8)
        self.latest: Frame | None = None
        self.frames_published = 0
        self.waiting = 0  # requests waiting for a picture right now
        self.streams = 0  # MJPEG streams open right now
        self.closed = False  # fly-video is stopping
        self._idle_after_s = idle_after_s
        self._max_age_s = max_age_s
        self._sequence = 0
        self._new_frame = asyncio.Event()
        self._demand = asyncio.Event()
        self._last_demand = -math.inf

    def next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    def publish(self, frame: Frame) -> None:
        """Make `frame` the newest picture and wake everyone waiting for one."""
        self.latest = frame
        self.frames_published += 1
        self._wake()

    def close(self) -> None:
        """fly-video is stopping: wake everyone waiting, and make them all give up, so the
        server can stop at once instead of waiting for open streams."""
        self.closed = True
        self._wake()

    def _wake(self) -> None:
        # Each waiter waits on the event that was current when it started. Swapping in a
        # new event before setting the old one wakes them all exactly once.
        event, self._new_frame = self._new_frame, asyncio.Event()
        event.set()

    def _usable(self, frame: Frame | None, after: int | None) -> bool:
        return (
            frame is not None
            and (after is None or frame.sequence > after)
            and time.monotonic() - frame.made_at <= self._max_age_s
        )

    async def next_after(self, after: int | None, wait_s: float) -> Frame | None:
        """The newest fresh picture numbered above `after` (any number when None), waiting up
        to `wait_s` seconds for one. None when none came in time, or fly-video is stopping."""
        deadline = time.monotonic() + wait_s
        while not self.closed:
            frame = self.latest
            if self._usable(frame, after):
                return frame
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            event = self._new_frame
            try:
                await asyncio.wait_for(event.wait(), remaining)
            except TimeoutError:
                return None
        return None

    def want(self) -> None:
        """A client asked for pictures: keep making them for a while."""
        self._last_demand = time.monotonic()
        self._demand.set()

    def wanted(self) -> bool:
        """Is anyone watching, or did anyone ask lately?"""
        return (
            self.waiting > 0
            or self.streams > 0
            or time.monotonic() - self._last_demand < self._idle_after_s
        )

    async def wait_until_wanted(self, check_every_s: float = 1.0) -> None:
        while not self.wanted():
            # Nothing can run between the check above and clear(): no await in between.
            self._demand.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._demand.wait(), check_every_s)
