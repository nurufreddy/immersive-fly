"""fly-bridge: the telemetry bridge (milestone M3).

One process owns the link to the vehicle. It reads every MAVLink message, keeps
the normalized telemetry state, writes every message to a JSONL log, and sends a
telemetry frame over WebSocket 20 times per second. See ground/bridge/README.md.

Settings come from the command line or from environment variables (used in Docker):

    --url       FLY_MAVLINK_URL  MAVLink connection (default tcp:127.0.0.1:5762)
    --source    FLY_SOURCE       "sitl" or "vehicle" (required)
    --ws-host   FLY_WS_HOST      WebSocket address (default 127.0.0.1)
    --ws-port   FLY_WS_PORT      WebSocket port (default 8765)
    --log-dir   FLY_LOG_DIR      log folder (default ./logs)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import time
from pathlib import Path

from fly_bridge.guard import SimOnlyGuard
from fly_bridge.jsonl_log import JsonlLog
from fly_bridge.server import TelemetryServer
from fly_bridge.telemetry import TelemetryState
from fly_bridge.vehicle_link import VehicleLink

log = logging.getLogger("fly_bridge")

STATUS_EVERY_S = 10.0


def parse_args(argv: list[str] | None = None, env=os.environ) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fly-bridge",
        description="Immersive Fly telemetry bridge: MAVLink in, WebSocket and JSONL out.",
    )
    parser.add_argument(
        "--url",
        default=env.get("FLY_MAVLINK_URL", "tcp:127.0.0.1:5762"),
        help="MAVLink connection (env FLY_MAVLINK_URL, default tcp:127.0.0.1:5762)",
    )
    parser.add_argument(
        "--source",
        default=env.get("FLY_SOURCE"),
        help='what the bridge connects to: "sitl" or "vehicle" (env FLY_SOURCE, required)',
    )
    parser.add_argument(
        "--ws-host",
        default=env.get("FLY_WS_HOST", "127.0.0.1"),
        help="WebSocket address to listen on (env FLY_WS_HOST, default 127.0.0.1)",
    )
    parser.add_argument(
        "--ws-port",
        type=int,
        default=env.get("FLY_WS_PORT", "8765"),
        help="WebSocket port (env FLY_WS_PORT, default 8765)",
    )
    parser.add_argument(
        "--log-dir",
        default=env.get("FLY_LOG_DIR", "logs"),
        help="folder for the JSONL logs (env FLY_LOG_DIR, default ./logs)",
    )
    args = parser.parse_args(argv)
    if args.source not in ("sitl", "vehicle"):
        parser.error('--source (or FLY_SOURCE) must be "sitl" or "vehicle"')
    if not 0 <= args.ws_port <= 65535:
        parser.error("--ws-port must be between 0 and 65535")
    return args


async def run_bridge(args: argparse.Namespace) -> int:
    """Run until SIGINT or SIGTERM. Returns the exit code."""
    state = TelemetryState(args.source)
    log_file = JsonlLog(Path(args.log_dir))
    guard = SimOnlyGuard(args.source)

    def on_record(record: dict) -> None:
        log_file.write(record)
        if record["dir"] == "in":
            state.update(record)
        elif record["dir"] == "event":
            state.connected = record["event"] == "connected"

    link = VehicleLink(args.url, guard, on_record)
    server = TelemetryServer(
        args.ws_host, args.ws_port, lambda: state.frame(time.monotonic(), time.time())
    )
    log.info("Source: %s. Logging to %s", args.source, log_file.path)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    tasks = {
        asyncio.create_task(link.run(), name="MAVLink link"),
        asyncio.create_task(server.run(), name="WebSocket server"),
        asyncio.create_task(_report_status(state, server, log_file), name="status"),
        asyncio.create_task(stop.wait(), name="stop"),
    }
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    exit_code = 0
    for task in done:
        if task.get_name() != "stop" and task.exception() is not None:
            exc = task.exception()
            log.error("%s stopped: %s", task.get_name(), exc, exc_info=exc)
            exit_code = 1
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    log_file.close()
    log.info("Stopped. %d records in %s", log_file.records, log_file.path)
    return exit_code


async def _report_status(
    state: TelemetryState, server: TelemetryServer, log_file: JsonlLog
):
    while True:
        await asyncio.sleep(STATUS_EVERY_S)
        frame = state.frame(time.monotonic(), time.time())
        fields = frame["fields"]
        armed = fields["armed"]["value"]
        log.info(
            "Link %s | mode %s, %s | %d WebSocket client(s) | log %.1f MB",
            "LOST" if frame["link"]["lost"] else "ok",
            fields["flight_mode"]["value"],
            "armed" if armed else "disarmed" if armed is not None else "unknown",
            server.client_count,
            log_file.size_bytes / 1e6,
        )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    # The bridge logs its own client and server lines; keep the library quiet.
    logging.getLogger("websockets").setLevel(logging.WARNING)
    return asyncio.run(run_bridge(args))
