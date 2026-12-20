"""fly-video: the camera video for the VR app (milestone M9).

Serves the camera picture over HTTP (server.py). SITL has no camera, so the "sim" source
draws what a camera on the simulated drone would see, pointed where the bridge's telemetry
says the gimbal points. See ground/video/README.md.

Settings come from the command line or from environment variables (used in Docker):

    --source         FLY_VIDEO_SOURCE   "sim" (default) or "test" (a test pattern)
    --telemetry-url  FLY_TELEMETRY_URL  the bridge's WebSocket, for sim (default ws://127.0.0.1:8765)
    --host           FLY_VIDEO_HOST     address to listen on (default 127.0.0.1)
    --port           FLY_VIDEO_PORT     port (default 8768)
    --width          FLY_VIDEO_WIDTH    picture width in pixels (default 960)
    --height         FLY_VIDEO_HEIGHT   picture height in pixels (default 540)
    --fps            FLY_VIDEO_FPS      pictures per second, 1 to 60 (default 30)
    --quality        FLY_VIDEO_QUALITY  JPEG quality, 10 to 95 (default 80)
    --fov            FLY_VIDEO_FOV_DEG  horizontal field of view in degrees (default 64, as wide
                                        as the picture looks in the headset)

fly-video never talks to the drone. It reads the bridge's telemetry and sends pictures.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import math
import os
import signal
import time

from aiohttp import web

from fly_video.camera import TelemetryState
from fly_video.frames import FrameHub
from fly_video.producer import Stats, produce
from fly_video.render import View
from fly_video.server import make_app
from fly_video.sources import SimCamera, TestPattern
from fly_video.telemetry import follow

log = logging.getLogger("fly_video")

STATUS_EVERY_S = 10.0
# On stop, the server closes the open streams and long polls at once (server.py). This is
# only a backstop, for a client that stopped reading: well inside the 10 s that
# `docker compose stop` waits before it kills a container.
SHUTDOWN_TIMEOUT_S = 2.0


def parse_args(argv: list[str] | None = None, env=os.environ) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fly-video",
        description="Immersive Fly camera video: pictures for the VR app over HTTP.",
    )
    parser.add_argument(
        "--source",
        default=env.get("FLY_VIDEO_SOURCE", "sim"),
        help='"sim": the simulated camera, or "test": a test pattern (env FLY_VIDEO_SOURCE, default sim)',
    )
    parser.add_argument(
        "--telemetry-url",
        default=env.get("FLY_TELEMETRY_URL", "ws://127.0.0.1:8765"),
        help="the bridge's telemetry WebSocket, for sim (env FLY_TELEMETRY_URL, default ws://127.0.0.1:8765)",
    )
    parser.add_argument(
        "--host",
        default=env.get("FLY_VIDEO_HOST", "127.0.0.1"),
        help="address to listen on (env FLY_VIDEO_HOST, default 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=env.get("FLY_VIDEO_PORT", "8768"),
        help="port to listen on (env FLY_VIDEO_PORT, default 8768)",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=env.get("FLY_VIDEO_WIDTH", "960"),
        help="picture width in pixels, 16 to 4096 (env FLY_VIDEO_WIDTH, default 960)",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=env.get("FLY_VIDEO_HEIGHT", "540"),
        help="picture height in pixels, 16 to 4096 (env FLY_VIDEO_HEIGHT, default 540)",
    )
    parser.add_argument(
        "--fps",
        type=float,
        default=env.get("FLY_VIDEO_FPS", "30"),
        help="pictures per second, 1 to 60 (env FLY_VIDEO_FPS, default 30)",
    )
    parser.add_argument(
        "--quality",
        type=int,
        default=env.get("FLY_VIDEO_QUALITY", "80"),
        help="JPEG quality, 10 to 95 (env FLY_VIDEO_QUALITY, default 80)",
    )
    parser.add_argument(
        "--fov",
        type=float,
        default=env.get("FLY_VIDEO_FOV_DEG", "64"),
        help="horizontal field of view in degrees, 10 to 170 (env FLY_VIDEO_FOV_DEG, default 64)",
    )
    args = parser.parse_args(argv)
    if args.source not in ("sim", "test"):
        parser.error('--source (or FLY_VIDEO_SOURCE) must be "sim" or "test"')
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    if not (16 <= args.width <= 4096 and 16 <= args.height <= 4096):
        parser.error("--width and --height must be between 16 and 4096")
    if not (math.isfinite(args.fps) and 1 <= args.fps <= 60):
        parser.error("--fps must be between 1 and 60")
    if not 10 <= args.quality <= 95:
        parser.error("--quality must be between 10 and 95")
    if not (math.isfinite(args.fov) and 10 <= args.fov <= 170):
        parser.error("--fov must be between 10 and 170 degrees")
    return args


class Service:
    """fly-video's parts, wired together. start() listens; stop() closes everything."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.view = View(args.width, args.height, math.radians(args.fov))
        self.telemetry = TelemetryState() if args.source == "sim" else None
        if self.telemetry is not None:
            self.source = SimCamera(self.telemetry, self.view, args.quality)
        else:
            self.source = TestPattern(self.view, args.quality)
        self.hub = FrameHub()
        self.stats = Stats()
        self.port = args.port  # 0 picks a free port; start() then sets the real one
        self._runner: web.AppRunner | None = None
        self._tasks: list[asyncio.Task] = []

    def status(self) -> dict:
        now = time.monotonic()
        latest = self.hub.latest
        telemetry = None
        if self.telemetry is not None:
            age = self.telemetry.age(now)
            telemetry = {
                "url": self.args.telemetry_url,
                "connected": self.telemetry.connected,
                "frames": self.telemetry.frames,
                "age_s": None if age is None else round(age, 3),
                "problem": self.telemetry.reason(now),
            }
        return {
            "type": "video_status",
            "source": self.source.name,
            "session": self.hub.session,
            "width": self.view.width,
            "height": self.view.height,
            "fov_h_rad": round(self.view.fov_h_rad, 5),
            "fps_target": self.args.fps,
            "fps": round(self.stats.fps(now), 1),
            "making": self.hub.wanted(),
            "frames": self.stats.frames,
            "failures": self.stats.failures,
            "sequence": latest.sequence if latest is not None else 0,
            "last_frame_age_s": None
            if latest is None
            else round(now - latest.made_at, 3),
            "draw_ms": None
            if self.stats.draw_s is None
            else round(self.stats.draw_s * 1000, 1),
            "jpeg_kb": None
            if self.stats.jpeg_bytes is None
            else round(self.stats.jpeg_bytes / 1000, 1),
            "waiting": self.hub.waiting,
            "streams": self.hub.streams,
            "telemetry": telemetry,
        }

    async def start(self) -> None:
        app = make_app(self.hub, self.source.name, self.status)
        self._runner = web.AppRunner(
            app,
            access_log=None,
            handle_signals=False,
            shutdown_timeout=SHUTDOWN_TIMEOUT_S,
        )
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.args.host, self.args.port)
        await site.start()
        self.port = self._runner.addresses[0][1]
        self._tasks.append(
            asyncio.create_task(
                produce(self.hub, self.source, self.args.fps, self.stats)
            )
        )
        if self.telemetry is not None:
            self._tasks.append(
                asyncio.create_task(follow(self.args.telemetry_url, self.telemetry))
            )

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
        self.source.close()


def describe(status: dict) -> str:
    """One line for the log, from status()."""
    if not status["making"]:
        line = "idle, nobody is watching"
    elif status["draw_ms"] is None:
        line = "starting"
    else:
        line = (
            f"{status['fps']:.1f} pictures per second, {status['waiting']} waiting, "
            f"{status['streams']} streams, {status['draw_ms']:.1f} ms to draw, {status['jpeg_kb']:.1f} kB each"
        )
    if status["failures"]:
        line += f"; {status['failures']} pictures failed since the start"
    telemetry = status["telemetry"]
    if telemetry is not None:
        line += "; telemetry " + (telemetry["problem"] or "ok")
    return line


async def run(args: argparse.Namespace) -> int:
    """Run until SIGINT or SIGTERM. Returns the exit code."""
    service = Service(args)
    try:
        await service.start()
    except OSError as exc:
        log.error(
            "Cannot listen on http://%s:%d/: %s. Is fly-video already running?",
            args.host,
            args.port,
            exc,
        )
        await service.stop()
        return 1
    log.info(
        "Camera video on http://%s:%d/ (source %s, %dx%d, %g per second)",
        args.host,
        service.port,
        args.source,
        args.width,
        args.height,
        args.fps,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        # asyncio on Windows has no add_signal_handler.
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    try:
        while not stop.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), STATUS_EVERY_S)
            if not stop.is_set():
                log.info("Video: %s", describe(service.status()))
    finally:
        await service.stop()
        log.info("Stopped.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    return asyncio.run(run(args))
