import asyncio
import json
import time

import pytest

from fly_video.frames import Frame, FrameHub


def frame(sequence: int, made_at: float | None = None) -> Frame:
    made_at = time.monotonic() if made_at is None else made_at
    return Frame(sequence, b"jpeg", {"sequence": sequence}, made_at=made_at)


def test_the_header_travels_as_compact_ascii_json():
    f = Frame(1, b"x", {"a": 1, "text": "Grüße"}, made_at=0.0)
    assert f.header_text == '{"a":1,"text":"Gr\\u00fc\\u00dfe"}'
    assert json.loads(f.header_text) == {"a": 1, "text": "Grüße"}
    with pytest.raises(ValueError):
        Frame(1, b"x", {"a": float("nan")}, made_at=0.0)


def test_sequence_numbers_count_up_from_one():
    hub = FrameHub()
    assert [hub.next_sequence() for _ in range(3)] == [1, 2, 3]
    assert len(hub.session) == 16
    assert FrameHub().session != hub.session


def test_a_newer_picture_comes_back_at_once():
    async def main():
        hub = FrameHub()
        hub.publish(frame(3))
        started = time.monotonic()
        got = await hub.next_after(2, wait_s=1.0)
        newest = await hub.next_after(None, wait_s=1.0)
        return got, newest, time.monotonic() - started

    got, newest, took = asyncio.run(main())
    assert got.sequence == 3
    assert newest.sequence == 3
    assert took < 0.05


def test_waiting_clients_all_get_the_next_picture():
    async def main():
        hub = FrameHub()
        hub.publish(frame(1))
        waiting = [asyncio.create_task(hub.next_after(1, wait_s=2.0)) for _ in range(3)]
        await asyncio.sleep(0.05)
        assert not any(task.done() for task in waiting)
        hub.publish(frame(2))
        return [f.sequence for f in await asyncio.gather(*waiting)]

    assert asyncio.run(main()) == [2, 2, 2]


def test_no_new_picture_in_time_gives_none():
    async def main():
        hub = FrameHub()
        hub.publish(frame(1))
        started = time.monotonic()
        got = await hub.next_after(1, wait_s=0.2)
        return got, time.monotonic() - started

    got, took = asyncio.run(main())
    assert got is None
    assert 0.18 <= took < 0.5


def test_an_old_picture_is_not_handed_out():
    async def main():
        hub = FrameHub(max_age_s=0.5)
        hub.publish(frame(1, made_at=time.monotonic() - 1.0))
        stale = await hub.next_after(None, wait_s=0.0)
        hub.publish(frame(2))
        fresh = await hub.next_after(None, wait_s=0.0)
        return stale, fresh

    stale, fresh = asyncio.run(main())
    assert stale is None
    assert fresh.sequence == 2


def test_closing_wakes_everyone_and_answers_at_once_from_then_on():
    async def main():
        hub = FrameHub()
        waiting = [
            asyncio.create_task(hub.next_after(None, wait_s=5.0)) for _ in range(2)
        ]
        await asyncio.sleep(0.05)
        started = time.monotonic()
        hub.close()
        results = await asyncio.gather(*waiting)
        hub.publish(frame(1))
        after = await hub.next_after(None, wait_s=5.0)
        return results, after, time.monotonic() - started

    results, after, took = asyncio.run(main())
    assert results == [None, None]
    assert after is None
    assert took < 0.1


def test_pictures_are_wanted_while_someone_asks_or_watches():
    async def main():
        hub = FrameHub(idle_after_s=0.2)
        states = [hub.wanted()]
        hub.want()
        states.append(hub.wanted())
        await asyncio.sleep(0.3)
        states.append(hub.wanted())
        hub.streams = 1
        states.append(hub.wanted())
        hub.streams, hub.waiting = 0, 1
        states.append(hub.wanted())
        return states

    assert asyncio.run(main()) == [False, True, False, True, True]


def test_wait_until_wanted_returns_as_soon_as_someone_asks():
    async def main():
        hub = FrameHub(idle_after_s=0.2)
        task = asyncio.create_task(hub.wait_until_wanted(check_every_s=5.0))
        await asyncio.sleep(0.05)
        assert not task.done()
        started = time.monotonic()
        hub.want()
        await asyncio.wait_for(task, 1.0)
        return time.monotonic() - started

    assert asyncio.run(main()) < 0.05
