import asyncio
import contextlib
import logging
import math
import time

import pytest

from fly_video.frames import FrameHub
from fly_video.producer import Stats, produce


class FakeSource:
    """Picture N is b"jpeg" N times. With fail_on, that picture fails: in scene(), in
    draw(), or with a header that is not valid JSON (`fails_in`)."""

    name = "fake"

    def __init__(self, fail_on: int | None = None, fails_in: str = "draw") -> None:
        self.fail_on = fail_on
        self.fails_in = fails_in
        self.scenes = 0

    def scene(self, now: float) -> float:
        self.scenes += 1
        if self.fails_in == "scene" and self.scenes == self.fail_on:
            raise RuntimeError("could not read the scene")
        return now

    def draw(self, scene: float, sequence: int, session: str) -> tuple[bytes, dict]:
        failing = sequence == self.fail_on
        if failing and self.fails_in == "draw":
            raise RuntimeError("could not draw")
        header = {"sequence": sequence, "session": session}
        if failing and self.fails_in == "header":
            # JSON has no NaN, so the Frame cannot be made from this header.
            header["time_unix_s"] = math.nan
        return b"jpeg" * sequence, header


def run_producer(hub: FrameHub, source, fps: float, scenario):
    async def main():
        stats = Stats()
        task = asyncio.create_task(produce(hub, source, fps, stats))
        try:
            return await scenario(stats)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    return asyncio.run(main())


def test_stats_average_and_count():
    stats = Stats()
    assert stats.fps(0.0) == 0.0
    for i in range(21):
        stats.record(0.010, 1000, ready_at=i * 0.05)
    assert stats.frames == 21
    assert stats.draw_s == pytest.approx(0.010)
    assert stats.jpeg_bytes == pytest.approx(1000)
    assert stats.fps(1.0) == pytest.approx(20.0)
    stats.record(0.110, 2000, ready_at=1.05)
    # Smoothing: one slow picture moves the average a tenth of the way.
    assert stats.draw_s == pytest.approx(0.020)
    assert stats.jpeg_bytes == pytest.approx(1100)
    # Pictures older than 2 s no longer count.
    assert stats.fps(10.0) == 0.0
    # After a pause, only the new pictures count.
    stats.resume()
    stats.record(0.010, 1000, ready_at=1.10)
    stats.record(0.010, 1000, ready_at=1.15)
    assert stats.fps(1.2) == pytest.approx(20.0)


def test_pictures_come_at_the_set_rate_while_wanted():
    hub = FrameHub(idle_after_s=10.0)
    hub.want()

    async def scenario(stats):
        await asyncio.sleep(0.5)
        return stats.frames, hub.latest

    frames, latest = run_producer(hub, FakeSource(), 40.0, scenario)
    assert 14 <= frames <= 22  # 20 in 0.5 s at 40 per second
    assert latest.sequence == frames
    assert latest.header == {"sequence": frames, "session": hub.session}


def test_no_pictures_while_nobody_watches():
    hub = FrameHub(idle_after_s=0.15)
    source = FakeSource()

    async def scenario(stats):
        await asyncio.sleep(0.2)
        idle = stats.frames
        hub.want()
        await asyncio.sleep(0.1)
        while_wanted = stats.frames
        await asyncio.sleep(0.4)  # the demand ran out after 0.15 s
        stopped = stats.frames
        await asyncio.sleep(0.2)
        return idle, while_wanted, stopped, stats.frames

    idle, while_wanted, stopped, later = run_producer(hub, source, 50.0, scenario)
    assert idle == 0
    assert while_wanted >= 3  # it started at once, without waiting for its 1 s check
    assert later == stopped


@pytest.mark.parametrize("fails_in", ["scene", "draw", "header"])
def test_a_picture_that_fails_is_logged_and_skipped(caplog, fails_in):
    hub = FrameHub(idle_after_s=10.0)
    hub.want()
    source = FakeSource(fail_on=2, fails_in=fails_in)

    async def scenario(stats):
        for _ in range(200):  # 2 s at most
            if hub.latest is not None and hub.latest.sequence >= 4:
                break
            await asyncio.sleep(0.01)
        return stats.failures, stats.frames

    with caplog.at_level(logging.ERROR):
        failures, frames = run_producer(hub, source, 50.0, scenario)
    assert hub.latest is not None and hub.latest.sequence >= 4  # the pictures went on
    assert failures == 1
    assert frames >= 3  # 1, 3 and 4
    assert "Could not make picture 2 (1 failed so far)" in caplog.text


def test_a_fault_that_repeats_is_logged_once_in_a_while(caplog):
    class Broken(FakeSource):
        def draw(self, scene, sequence, session):
            raise RuntimeError("always broken")

    hub = FrameHub(idle_after_s=10.0)
    hub.want()

    async def scenario(stats):
        await asyncio.sleep(0.3)
        return stats.failures

    with caplog.at_level(logging.ERROR):
        failures = run_producer(hub, Broken(), 50.0, scenario)
    assert failures >= 5  # every picture failed, and every failure counts
    logged = [r for r in caplog.records if "Could not make picture" in r.getMessage()]
    assert len(logged) == 1  # but only the first is logged within FAILURE_LOG_EVERY_S
    assert hub.latest is None


def test_a_slow_source_does_not_try_to_catch_up():
    class Slow(FakeSource):
        def draw(self, scene, sequence, session):
            time.sleep(0.05)  # slower than 1/fps
            return super().draw(scene, sequence, session)

    hub = FrameHub(idle_after_s=10.0)
    hub.want()

    async def scenario(stats):
        await asyncio.sleep(0.5)
        return stats.frames

    frames = run_producer(hub, Slow(), 60.0, scenario)
    assert 6 <= frames <= 11  # about one every 0.05 s, not a burst after
