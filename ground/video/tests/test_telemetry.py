import asyncio
import contextlib
import json
import logging

from aiohttp import web
from aiohttp.test_utils import TestServer
from helpers import free_port, telemetry_frame

from fly_video.camera import TelemetryState
from fly_video.telemetry import follow

STAY = web.AppKey("stay", asyncio.Event)


def test_follow_reads_frames_and_reconnects_when_the_bridge_goes():
    connections = []

    async def bridge(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        connections.append(ws)
        await ws.send_str("not json")
        await ws.send_str("[" * 100_000)  # json.loads raises RecursionError on this
        await ws.send_bytes(b"\x00\x01")
        await ws.send_str(json.dumps(telemetry_frame(t=1.0)))
        await ws.send_str(json.dumps(telemetry_frame(t=1.05)))
        if len(connections) == 1:
            await ws.close()  # the bridge restarts
        else:
            await request.app[STAY].wait()  # stays open
        return ws

    async def main():
        app = web.Application()
        app[STAY] = asyncio.Event()
        app.router.add_get("/", bridge)
        server = TestServer(app)
        await server.start_server()
        state = TelemetryState()
        task = asyncio.create_task(
            follow(str(server.make_url("/")).replace("http", "ws"), state)
        )
        try:
            for _ in range(300):  # up to 3 s: the first retry comes after 0.5 s
                if len(connections) == 2 and state.frames == 4:
                    break
                await asyncio.sleep(0.01)
            connected = state.connected
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            app[STAY].set()
            await server.close()
        return len(connections), state.frames, connected

    assert asyncio.run(main()) == (2, 4, True)


def test_follow_keeps_trying_and_says_so_once(caplog):
    url = f"ws://127.0.0.1:{free_port()}/"

    async def main():
        state = TelemetryState()
        task = asyncio.create_task(follow(url, state))
        await asyncio.sleep(1.7)  # tries at 0, 0.5 and 1.5 s
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return state

    with caplog.at_level(logging.INFO, logger="fly_video.telemetry"):
        state = asyncio.run(main())
    assert state.frames == 0
    assert not state.connected
    assert caplog.text.count("No telemetry from") == 1
