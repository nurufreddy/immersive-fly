import asyncio
import contextlib
import itertools
import json
import time

from websockets.asyncio.client import connect

from fly_bridge.server import (
    MAX_CLIENT_BUFFER_BYTES,
    TelemetryServer,
    clients_ready_for_more,
)


def counting_frames():
    n = itertools.count()
    return lambda: {"type": "telemetry", "n": next(n)}


def run_with_server(scenario):
    """Start a server on a free port, run `scenario(server)`, then stop the server."""

    async def main():
        server = TelemetryServer("127.0.0.1", 0, counting_frames())
        task = asyncio.create_task(server.run())
        await asyncio.wait_for(server.ready.wait(), 5)
        try:
            return await scenario(server)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    return asyncio.run(main())


def test_a_new_client_gets_a_frame_right_away_then_about_20_per_second():
    async def scenario(server):
        await asyncio.sleep(0.2)  # the server has published a few frames already
        async with connect(f"ws://127.0.0.1:{server.port}") as ws:
            started = time.monotonic()
            first = json.loads(await asyncio.wait_for(ws.recv(), 1))
            first_after = time.monotonic() - started
            count, end = 0, time.monotonic() + 1.0
            while time.monotonic() < end:
                json.loads(await asyncio.wait_for(ws.recv(), 1))
                count += 1
        return first, first_after, count

    first, first_after, count = run_with_server(scenario)
    assert first["type"] == "telemetry"
    assert first_after < 0.04  # sooner than the next 50 ms tick: sent on connect
    assert 12 <= count <= 28


def test_frames_keep_coming_when_a_client_sends_something():
    async def scenario(server):
        async with connect(f"ws://127.0.0.1:{server.port}") as ws:
            await ws.send("hello")
            numbers = [
                json.loads(await asyncio.wait_for(ws.recv(), 1))["n"] for _ in range(5)
            ]
        return numbers

    numbers = run_with_server(scenario)
    assert numbers == sorted(numbers)


def test_client_count():
    async def scenario(server):
        async with connect(f"ws://127.0.0.1:{server.port}"):
            await asyncio.sleep(0.1)
            during = server.client_count
        await asyncio.sleep(0.1)
        return during, server.client_count

    assert run_with_server(scenario) == (1, 0)


class FakeTransport:
    def __init__(self, buffered):
        self.buffered = buffered

    def get_write_buffer_size(self):
        return self.buffered


class FakeConnection:
    def __init__(self, transport):
        self.transport = transport


def test_clients_that_fall_behind_skip_frames():
    keeping_up = FakeConnection(FakeTransport(0))
    at_limit = FakeConnection(FakeTransport(MAX_CLIENT_BUFFER_BYTES))
    behind = FakeConnection(FakeTransport(MAX_CLIENT_BUFFER_BYTES + 1))
    closing = FakeConnection(None)
    ready = clients_ready_for_more([keeping_up, at_limit, behind, closing])
    assert ready == [keeping_up, at_limit]
