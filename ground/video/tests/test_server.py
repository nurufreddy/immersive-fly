import asyncio
import json
import math
import time

import aiohttp
from aiohttp.test_utils import TestClient, TestServer
from helpers import decode_jpeg, header_errors, read_part

from fly_video.frames import Frame, FrameHub
from fly_video.render import View
from fly_video.server import make_app
from fly_video.sources import TestPattern

PATTERN = TestPattern(View(64, 36, math.radians(64)), quality=80)


def publish(hub: FrameHub, made_at: float | None = None) -> Frame:
    sequence = hub.next_sequence()
    jpeg, header = PATTERN.draw(time.time(), sequence, hub.session)
    made_at = time.monotonic() if made_at is None else made_at
    frame = Frame(sequence, jpeg, header, made_at=made_at)
    hub.publish(frame)
    return frame


def run_with_client(scenario, hub: FrameHub | None = None):
    """Serve fly-video's app on a free port and run `scenario(client, hub)`."""
    hub = hub or FrameHub()

    async def main():
        app = make_app(hub, "test", lambda: {"type": "video_status", "frames": 7})
        async with TestClient(TestServer(app)) as client:
            return await scenario(client, hub)

    return asyncio.run(main())


def test_frame_jpg_gives_the_newest_picture_and_its_header():
    async def scenario(client, hub):
        publish(hub)
        response = await client.get("/frame.jpg")
        return response.status, response.headers, await response.read(), hub

    status, headers, body, hub = run_with_client(scenario)
    assert status == 200
    assert headers["Content-Type"] == "image/jpeg"
    assert headers["Cache-Control"] == "no-store"
    header = json.loads(headers["X-Fly-Frame"])
    assert header_errors(header) == []
    assert header["sequence"] == 1
    assert header["session"] == hub.session
    assert decode_jpeg(body).size == (64, 36)
    assert hub.wanted()  # asking for a picture keeps them coming


def test_frame_jpg_waits_for_the_next_picture():
    async def scenario(client, hub):
        publish(hub)

        async def publish_soon():
            await asyncio.sleep(0.15)
            publish(hub)

        started = time.monotonic()
        response, _ = await asyncio.gather(
            client.get(f"/frame.jpg?after=1&session={hub.session}&wait=2"),
            publish_soon(),
        )
        took = time.monotonic() - started
        return response.status, json.loads(response.headers["X-Fly-Frame"]), took

    status, header, took = run_with_client(scenario)
    assert status == 200
    assert header["sequence"] == 2
    assert 0.13 <= took < 1.0


def test_no_new_picture_in_time_is_204_with_the_session():
    async def scenario(client, hub):
        publish(hub)
        started = time.monotonic()
        response = await client.get(
            f"/frame.jpg?after=1&session={hub.session}&wait=0.2"
        )
        return response.status, response.headers, time.monotonic() - started, hub

    status, headers, took, hub = run_with_client(scenario)
    assert status == 204
    assert headers["X-Fly-Session"] == hub.session
    assert 0.18 <= took < 1.0


def test_numbers_from_another_session_are_ignored():
    async def scenario(client, hub):
        publish(hub)
        response = await client.get("/frame.jpg?after=99&session=old&wait=0")
        return response.status, json.loads(response.headers["X-Fly-Frame"])

    status, header = run_with_client(scenario)
    assert status == 200
    assert header["sequence"] == 1


def test_an_old_picture_is_not_served():
    async def scenario(client, hub):
        publish(hub, made_at=time.monotonic() - 5.0)
        response = await client.get("/frame.jpg?wait=0")
        return response.status

    assert run_with_client(scenario) == 204


def test_bad_queries_are_400():
    queries = [
        "after=x",
        "after=-1",
        "wait=11",
        "wait=-1",
        "wait=nan",
        "wait=soon",
        "session=" + "s" * 65,
    ]

    async def scenario(client, hub):
        return [(await client.get("/frame.jpg?" + q)).status for q in queries]

    assert run_with_client(scenario) == [400] * len(queries)


def test_status_and_index():
    async def scenario(client, hub):
        status = await client.get("/status")
        index = await client.get("/")
        return await status.json(), status.headers, await index.text()

    status, headers, page = run_with_client(scenario)
    assert status == {"type": "video_status", "frames": 7}
    assert headers["Cache-Control"] == "no-store"
    assert '<img src="stream.mjpg"' in page
    assert "source <b>test</b>" in page


def test_the_stream_sends_each_new_picture_once():
    async def scenario(client, hub):
        publish(hub)
        response = await client.get("/stream.mjpg")
        content_type = response.headers["Content-Type"]
        first = await asyncio.wait_for(read_part(response.content), 2)
        streams = hub.streams
        publish(hub)
        second = await asyncio.wait_for(read_part(response.content), 2)
        response.close()
        return content_type, first, second, streams

    content_type, first, second, streams = run_with_client(scenario)
    assert content_type == "multipart/x-mixed-replace; boundary=frame"
    assert streams == 1
    for number, (headers, body) in enumerate((first, second), start=1):
        assert headers["Content-Type"] == "image/jpeg"
        assert json.loads(headers["X-Fly-Frame"])["sequence"] == number
        assert body[:2] == b"\xff\xd8"


def test_the_server_stops_at_once_with_a_stream_and_a_long_poll_open():
    async def main():
        hub = FrameHub()
        server = TestServer(make_app(hub, "test", dict))
        await server.start_server()
        async with aiohttp.ClientSession() as session:
            publish(hub)
            stream = await session.get(server.make_url("/stream.mjpg"))
            await asyncio.wait_for(read_part(stream.content), 2)
            poll = asyncio.create_task(
                session.get(
                    server.make_url(f"/frame.jpg?after=1&session={hub.session}&wait=10")
                )
            )
            await asyncio.sleep(0.1)
            started = time.monotonic()
            # TestServer waits up to 60 s for open requests unless they end themselves.
            await asyncio.wait_for(server.close(), 5)
            took = time.monotonic() - started
            stream.close()
            response = await asyncio.wait_for(poll, 2)
            return took, hub.streams, response.status

    took, streams, poll_status = asyncio.run(main())
    assert took < 1.0
    assert streams == 0
    assert poll_status == 204
