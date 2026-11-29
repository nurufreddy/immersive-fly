"""fly-replay: play a recorded bridge log into the bridge's WebSocket (milestone M5).

The bridge writes every MAVLink message it receives to a JSONL log (see
records.py). fly-replay reads such a log, feeds the records to the same
TelemetryState at the speed they were recorded, and serves the frames on the same
WebSocket, 20 times per second. The cockpit display shows the recorded flight as
if it were live. Every frame carries a "replay" key, so a display can say that it
shows a recording.

fly-replay only reads a file. It opens no MAVLink connection, so it cannot send
anything to a vehicle.

    fly-replay                        the newest log with telemetry in ./logs
    fly-replay logs/bridge-...jsonl   one log
    fly-replay --list                 the logs: how long each is, when the plane armed
    fly-replay --loop --start 5:20 --speed 2

Settings, like fly-bridge (the environment variables are for Docker):

    LOG         FLY_LOG_DIR      a log file, or a folder of logs (default ./logs)
    --ws-host   FLY_WS_HOST      WebSocket address (default 127.0.0.1)
    --ws-port   FLY_WS_PORT      WebSocket port (default 8765)
"""

from __future__ import annotations

import argparse
import asyncio
import errno
import json
import logging
import math
import os
import re
import signal
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pymavlink import mavutil

from fly_bridge.flight_mode import is_autopilot_heartbeat_fields
from fly_bridge.server import TelemetryServer
from fly_bridge.telemetry import CORE_MESSAGES, TelemetryState

log = logging.getLogger("fly_bridge.replay")

_MAV = mavutil.mavlink
STATUS_EVERY_S = 10.0
# Log names carry the UTC start time: bridge-20261128T205555Z.jsonl, then -1, -2 if taken.
LOG_NAME = re.compile(r"bridge-(\d{8}T\d{6}Z)(?:-(\d+))?\.jsonl")
# The simulator answers the bridge's SIM_SPEEDUP read right after connecting.
SOURCE_SCAN_S = 10.0
_BLOCK = 64 * 1024
MAX_ARMED_TIMES = 6

Record = dict


# Reading logs


def _parse(line: str | bytes) -> Record | None:
    """One log line as a record, or None if it is not a complete record."""
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    for key in ("t_mono", "t_unix"):
        value = record.get(key)
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        if not math.isfinite(value):
            return None
    kind = record.get("dir")
    if kind == "in":
        src = record.get("src")
        valid = (
            isinstance(record.get("type"), str)
            and isinstance(record.get("fields"), dict)
            and isinstance(src, list)
            and len(src) == 2
        )
        return record if valid else None
    if kind == "event":
        return record if isinstance(record.get("event"), str) else None
    return record if kind == "out" else None


def read_records(path: Path) -> Generator[Record]:
    """The records of a bridge log, in order.

    Lines that are not complete records are skipped. The last line of a log is cut
    off when the bridge was killed while writing it.
    """
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            record = _parse(line)
            if record is not None:
                yield record


def _vehicle_time(line: bytes) -> float | None:
    if b'"dir":"in"' not in line:
        return None
    record = _parse(line)
    return None if record is None or record["dir"] != "in" else float(record["t_mono"])


def last_vehicle_time(path: Path) -> float | None:
    """t_mono of the last message from the vehicle, found by reading from the end.

    After the vehicle went quiet, the bridge keeps logging reconnect attempts, which
    can go on for hours. Reading backwards skips them quickly.
    """
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        position = f.tell()
        rest = b""
        while position > 0:
            size = min(_BLOCK, position)
            position -= size
            f.seek(position)
            lines = (f.read(size) + rest).split(b"\n")
            rest = lines[0]  # may be the end of a line that starts in the next block
            for line in reversed(lines[1:]):
                t = _vehicle_time(line)
                if t is not None:
                    return t
        return _vehicle_time(rest)


@dataclass(frozen=True)
class LogInfo:
    """What fly-replay needs to know about a log before it plays it."""

    path: Path
    first_t: float  # t_mono of the first record: position 0
    first_unix: float  # t_unix of the first record
    start_t: float | None  # the first HEARTBEAT from an ArduPilot autopilot
    # The first moment every telemetry message the bridge uses has arrived. The bridge
    # asks for them when it connects, so they start about a second after the HEARTBEAT.
    ready_t: float | None
    end_t: float | None  # the last message from the vehicle
    source: str  # "sitl" if the vehicle answered the SIM_SPEEDUP read, else "vehicle"
    size_bytes: int

    @property
    def has_telemetry(self) -> bool:
        return self.start_t is not None and self.end_t is not None

    @property
    def duration_s(self) -> float:
        """Seconds from the first record to the last message from the vehicle."""
        return 0.0 if self.end_t is None else self.end_t - self.first_t

    def unix_at(self, t_mono: float) -> float:
        """Wall clock time of a moment in the log."""
        return self.first_unix + (t_mono - self.first_t)


def scan_log(path: Path) -> LogInfo:
    """Read the start and the end of a log. Raises ValueError for a file without records."""
    first: Record | None = None
    start_t: float | None = None
    ready_t: float | None = None
    vehicle: tuple | None = None
    arrived: set[str] = set()
    source = "vehicle"
    for record in read_records(path):
        if first is None:
            first = record
        t = float(record["t_mono"])
        if start_t is not None and t > start_t + SOURCE_SCAN_S:
            break
        if record["dir"] != "in":
            continue
        fields = record["fields"]
        # The same test as the sim_only guard: only a simulator has SIM_SPEEDUP.
        if record["type"] == "PARAM_VALUE" and fields.get("param_id") == "SIM_SPEEDUP":
            source = "sitl"
        if (
            start_t is None
            and record["type"] == "HEARTBEAT"
            and is_autopilot_heartbeat_fields(fields)
        ):
            start_t = t
            vehicle = tuple(record["src"])
        if (
            ready_t is None
            and record["type"] in CORE_MESSAGES
            and tuple(record["src"]) == vehicle
        ):
            arrived.add(record["type"])
            if arrived == CORE_MESSAGES:
                ready_t = t
    if first is None:
        raise ValueError(f"{path.name} has no log records")
    end_t = last_vehicle_time(path) if start_t is not None else None
    if end_t is not None and start_t is not None and end_t < start_t:
        end_t = start_t
    return LogInfo(
        path=path,
        first_t=float(first["t_mono"]),
        first_unix=float(first["t_unix"]),
        start_t=start_t,
        ready_t=ready_t,
        end_t=end_t,
        source=source,
        size_bytes=path.stat().st_size,
    )


def log_files(folder: Path) -> list[Path]:
    """The bridge logs in a folder, newest first."""
    found = []
    for path in folder.iterdir():
        match = LOG_NAME.fullmatch(path.name)
        if match is not None and path.is_file():
            found.append((match.group(1), int(match.group(2) or 0), path))
    return [path for _, _, path in sorted(found, reverse=True)]


def choose_log(target: Path) -> LogInfo:
    """A log to play: `target` itself, or the newest log with telemetry in a folder."""
    if not target.exists():
        raise LookupError(f"No such file or folder: {target}")
    if not target.is_dir():
        info = scan_log(target)
        if not info.has_telemetry:
            raise LookupError(f"{target.name} has no telemetry from a vehicle")
        return info
    files = log_files(target)
    if not files:
        raise LookupError(f"No bridge logs (bridge-*.jsonl) in {target}")
    for path in files:
        info = scan_log(path)
        if info.has_telemetry:
            return info
        log.info("Skipping %s: no telemetry in it", path.name)
    raise LookupError(
        f"No log in {target} has telemetry. Fly with the bridge running first."
    )


def armed_times(path: Path, first_t: float) -> list[float]:
    """Positions in the log, in seconds, where the vehicle armed."""
    times: list[float] = []
    armed = False
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"HEARTBEAT"' not in line or '"dir":"in"' not in line:
                continue
            record = _parse(line)
            if record is None or record["type"] != "HEARTBEAT":
                continue
            fields = record["fields"]
            if not is_autopilot_heartbeat_fields(fields):
                continue
            now_armed = bool(
                fields.get("base_mode", 0) & _MAV.MAV_MODE_FLAG_SAFETY_ARMED
            )
            if now_armed and not armed:
                times.append(float(record["t_mono"]) - first_t)
            armed = now_armed
    return times


# Times


def parse_time(text: str) -> float:
    """Seconds from "83", "83.5", "1:23" or "1:02:03"."""
    parts = text.strip().split(":")
    message = f'"{text}" is not a time: use seconds, m:ss or h:mm:ss'
    if not 1 <= len(parts) <= 3 or "" in parts:
        raise ValueError(message)
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        raise ValueError(message) from None
    if any(not math.isfinite(n) or n < 0 for n in numbers):
        raise ValueError(message)
    if any(n >= 60 for n in numbers[1:]) or any(
        not n.is_integer() for n in numbers[:-1]
    ):
        raise ValueError(message)
    total = 0.0
    for n in numbers:
        total = total * 60 + n
    return total


def clock(seconds: float) -> str:
    """Seconds as m:ss, or h:mm:ss from one hour up. Rounds down, like a media player."""
    whole = max(math.floor(seconds), 0)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


# Playing


class Replay:
    """Plays one log into a TelemetryState at the speed it was recorded.

    The WebSocket server calls frame() 20 times per second. run() applies each record
    when the replay clock reaches its time. The replay clock runs in log time: from
    the start position, at `speed` times the real clock. By default a pass starts when
    all telemetry has arrived (the bridge's start up is skipped, so a loop does not
    begin with a grey HUD) and ends at the last message from the vehicle (the
    reconnect attempts after it are skipped).
    """

    def __init__(
        self,
        info: LogInfo,
        *,
        speed: float = 1.0,
        start_s: float | None = None,
        loop: bool = False,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        if info.start_t is None or info.end_t is None:
            raise ValueError(f"{info.path.name} has no telemetry from a vehicle")
        if not speed > 0:
            raise ValueError("the speed must be above 0")
        # A log from a vehicle that never sent some message starts at its HEARTBEAT.
        earliest = info.ready_t if info.ready_t is not None else info.start_t
        begin = earliest if start_s is None else max(info.first_t + start_s, earliest)
        if begin > info.end_t:
            raise ValueError(
                f"the start is past the end: {info.path.name} has "
                f"{clock(info.duration_s)} of telemetry"
            )
        self.info = info
        self.speed = speed
        self.loop = loop
        self.begin_t = begin
        self.end_t = info.end_t
        self._now = now
        self.state = TelemetryState(info.source)
        self.passes = 0  # finished passes through the log
        self.skipped = 0  # records that could not be applied
        self._records: Generator[Record] | None = None
        self._next: Record | None = None
        self._log0 = begin
        self._wall0 = now()

    def log_now(self) -> float:
        """The replay clock: the moment of the log shown now."""
        return min(self._log0 + (self._now() - self._wall0) * self.speed, self.end_t)

    def frame(self) -> dict:
        """The telemetry frame for now, with the "replay" key."""
        now = self.log_now()
        frame = self.state.frame(now, self.info.unix_at(now))
        frame["replay"] = {
            "log": self.info.path.name,
            "position_s": round(now - self.info.first_t, 3),
            "duration_s": round(self.info.duration_s, 3),
        }
        return frame

    def prepare(self) -> tuple[TelemetryState, Generator[Record], Record | None]:
        """Read the log up to the start position into a new state. Blocking: run it in
        a thread, so frames keep flowing meanwhile."""
        state = TelemetryState(self.info.source)
        records = read_records(self.info.path)
        upcoming = None
        for record in records:
            if record["t_mono"] >= self.begin_t:
                upcoming = record
                break
            self._apply(state, record)
        return state, records, upcoming

    def start_pass(
        self, prepared: tuple[TelemetryState, Generator[Record], Record | None]
    ) -> None:
        """Switch to a prepared pass and start the replay clock at the start position."""
        self._close()
        self.state, self._records, self._next = prepared
        self._log0 = self.begin_t
        self._wall0 = self._now()

    def feed_until(self, log_t: float) -> float | None:
        """Apply the records up to log time `log_t`. Returns the time of the next
        record, or None when the pass has no more records."""
        while self._next is not None and self._next["t_mono"] <= log_t:
            self._apply(self.state, self._next)
            self._next = (
                next(self._records, None) if self._records is not None else None
            )
        if self._next is None or self._next["t_mono"] > self.end_t:
            return None
        return float(self._next["t_mono"])

    async def run(self) -> None:
        """Play to the end of the log, or forever with loop."""
        while True:
            if self._records is None:
                self.start_pass(await asyncio.to_thread(self.prepare))
            while (next_t := self.feed_until(self.log_now())) is not None:
                await asyncio.sleep(max(next_t - self.log_now(), 0.0) / self.speed)
            # Hold the last moment until the replay clock reaches the end.
            await asyncio.sleep(max(self.end_t - self.log_now(), 0.0) / self.speed)
            self.passes += 1
            self._close()
            if not self.loop:
                return
            log.info("End of the log. Playing it again.")

    def _apply(self, state: TelemetryState, record: Record) -> None:
        # The same as the bridge does with a record (see bridge.run_bridge).
        try:
            if record["dir"] == "in":
                state.update(record)
            elif record["dir"] == "event":
                state.connected = record["event"] == "connected"
        except (KeyError, TypeError, ValueError, AttributeError):
            self.skipped += 1

    def _close(self) -> None:
        if self._records is not None:
            self._records.close()
        self._records = None
        self._next = None


# Command line


def _time_argument(text: str) -> float:
    try:
        return parse_time(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _speed_argument(text: str) -> float:
    try:
        speed = float(text)
    except ValueError:
        speed = math.nan
    if not (math.isfinite(speed) and speed > 0):
        raise argparse.ArgumentTypeError(
            f'"{text}" is not a speed above 0, such as 1 or 2.5'
        )
    return speed


def parse_args(argv: list[str] | None = None, env=os.environ) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fly-replay",
        description="Play a recorded bridge log into the bridge's WebSocket, as if it were live.",
    )
    parser.add_argument(
        "log",
        nargs="?",
        default=env.get("FLY_LOG_DIR", "logs"),
        help="a bridge log (.jsonl), or a folder: then its newest log with telemetry "
        "(env FLY_LOG_DIR, default ./logs)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="list the logs, how long they are, and when the plane armed",
    )
    parser.add_argument(
        "--loop", action="store_true", help="play the log again at the end"
    )
    parser.add_argument(
        "--speed",
        type=_speed_argument,
        default=1.0,
        help="1 is the recorded speed (default), 2 twice as fast",
    )
    parser.add_argument(
        "--start",
        type=_time_argument,
        default=None,
        help="start this far into the log: seconds, m:ss or h:mm:ss (see --list)",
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
    args = parser.parse_args(argv)
    if not 0 <= args.ws_port <= 65535:
        parser.error("--ws-port must be between 0 and 65535")
    return args


def _megabytes(size: int) -> str:
    mb = size / 1e6
    return f"{mb:.1f} MB" if mb < 10 else f"{mb:.0f} MB"


def describe(info: LogInfo) -> str:
    """One line about a log, for --list."""
    started = datetime.fromtimestamp(info.first_unix, UTC).strftime(
        "%Y-%m-%d %H:%M UTC"
    )
    head = f"{info.path.name}  {started}  {_megabytes(info.size_bytes):>7}"
    if not info.has_telemetry:
        return f"{head}  no telemetry"
    origin = "simulator" if info.source == "sitl" else "aircraft"
    text = f"{head}  {clock(info.duration_s)} from the {origin}"
    times = armed_times(info.path, info.first_t)
    if times:
        shown = ", ".join(clock(t) for t in times[:MAX_ARMED_TIMES])
        more = (
            f" and {len(times) - MAX_ARMED_TIMES} more"
            if len(times) > MAX_ARMED_TIMES
            else ""
        )
        text += f", armed at {shown}{more}"
    return text


def list_logs(target: Path) -> int:
    """Print one line per log. Returns the exit code."""
    if not target.exists():
        print(f"No such file or folder: {target}")
        return 1
    paths = log_files(target) if target.is_dir() else [target]
    if not paths:
        print(f"No bridge logs (bridge-*.jsonl) in {target}")
        return 1
    if target.is_dir():
        print(f"Logs in {target}, newest first:")
    for path in paths:
        try:
            print("  " + describe(scan_log(path)))
        except (OSError, ValueError) as exc:
            print(f"  {path.name}  cannot read it: {exc}")
    print("Play one: fly-replay <log> --start <time>. --start takes the times above.")
    return 0


async def run_replay(
    args: argparse.Namespace, stop: asyncio.Event | None = None
) -> int:
    """Play until the end of the log (or forever with --loop), SIGINT or SIGTERM.

    Tests pass their own `stop` event instead of sending signals.
    """
    if stop is None:
        # Listen for a stop first, so a stop also works while a long log is being read.
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
    stopping = asyncio.create_task(stop.wait(), name="stop")
    starting = asyncio.create_task(_start(args), name="start")
    await asyncio.wait({starting, stopping}, return_when=asyncio.FIRST_COMPLETED)
    if not starting.done():  # stopped while reading the log
        starting.cancel()
        await asyncio.gather(starting, return_exceptions=True)
        return 0
    try:
        replay = starting.result()
    except (OSError, LookupError, ValueError) as exc:
        stopping.cancel()
        log.error("%s", exc)
        return 1

    server = TelemetryServer(args.ws_host, args.ws_port, replay.frame)
    tasks = {
        asyncio.create_task(replay.run(), name="replay"),
        asyncio.create_task(server.run(), name="WebSocket server"),
        asyncio.create_task(_report_status(replay, server), name="status"),
        stopping,
    }
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    exit_code = 0
    for task in done:
        exc = None if task.cancelled() else task.exception()
        if exc is None:
            if task.get_name() == "replay":
                log.info("Reached the end of the log.")
            continue
        exit_code = 1
        if isinstance(exc, OSError) and exc.errno == errno.EADDRINUSE:
            log.error(
                "Port %d is in use. The bridge is probably running: stop it first "
                "(docker compose stop bridge).",
                args.ws_port,
            )
        else:
            log.error("%s stopped: %s", task.get_name(), exc, exc_info=exc)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    if replay.skipped:
        log.info("Skipped %d records that did not fit the log format.", replay.skipped)
    return exit_code


async def _start(args: argparse.Namespace) -> Replay:
    """Choose and read the log, ready to play. Reading runs in threads."""
    info = await asyncio.to_thread(choose_log, Path(args.log))
    replay = Replay(info, speed=args.speed, start_s=args.start, loop=args.loop)
    origin = "simulator" if info.source == "sitl" else "aircraft"
    started = datetime.fromtimestamp(info.first_unix, UTC).strftime(
        "%Y-%m-%d %H:%M UTC"
    )
    log.info(
        "Replaying %s: %s of telemetry from the %s, recorded %s. Starting at %s%s%s.",
        info.path.name,
        clock(info.duration_s),
        origin,
        started,
        clock(replay.begin_t - info.first_t),
        "" if args.speed == 1 else f", {args.speed:g} times as fast",
        ", in a loop" if args.loop else "",
    )
    replay.start_pass(await asyncio.to_thread(replay.prepare))
    return replay


async def _report_status(replay: Replay, server: TelemetryServer) -> None:
    while True:
        await asyncio.sleep(STATUS_EVERY_S)
        frame = replay.frame()
        fields = frame["fields"]
        armed = fields["armed"]["value"]
        log.info(
            "Replay %s / %s | link %s | mode %s, %s | %d WebSocket client(s)",
            clock(frame["replay"]["position_s"]),
            clock(frame["replay"]["duration_s"]),
            "LOST" if frame["link"]["lost"] else "ok",
            fields["flight_mode"]["value"],
            "armed" if armed else "disarmed" if armed is not None else "unknown",
            server.client_count,
        )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("websockets").setLevel(logging.WARNING)
    if args.list:
        return list_logs(Path(args.log))
    try:
        return asyncio.run(run_replay(args))
    except KeyboardInterrupt:  # Ctrl+C before the stop handler was in place
        return 130
