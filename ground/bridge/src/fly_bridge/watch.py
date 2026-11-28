"""watch-telemetry: a one-line summary of the bridge's telemetry, once per second.

    uv run watch-telemetry

Connects to the bridge WebSocket, so it shows exactly what the cockpit display
will get. A * after a value means it is stale (older than the limit).
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import json
import math
import time

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidURI

DEFAULT_URL = "ws://127.0.0.1:8765"
RETRY_DELAY_S = 2.0

_print = functools.partial(print, flush=True)


def _show(field: dict, text: str | None) -> str:
    """The text for a field value: "--" when unknown, "*" added when stale."""
    shown = "--" if text is None else text
    return shown + ("*" if field["stale"] else "")


def _number(field: dict, spec: str, scale: float = 1.0) -> str:
    """Format a number field. A spec ending in "d" rounds to a whole number."""
    value = field["value"]
    if value is None:
        return _show(field, None)
    scaled = value * scale
    if spec.endswith("d"):
        return _show(field, format(round(scaled), spec))
    text = format(scaled, spec)
    if float(text) == 0.0:
        text = format(0.0, spec)  # show 0.0, never -0.0
    return _show(field, text)


def _clock(seconds: float) -> str:
    whole = max(math.floor(seconds), 0)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_frame(frame: dict) -> str:
    """One line for a telemetry frame. Frames from fly-replay start with REPLAY."""
    f = frame["fields"]
    link = "LINK LOST" if frame["link"]["lost"] else "link ok"
    replay = frame.get("replay")
    if replay is not None:
        position = _clock(replay["position_s"])
        link = f"REPLAY {position}/{_clock(replay['duration_s'])} | {link}"
    armed = {True: "armed", False: "disarmed", None: None}[f["armed"]["value"]]
    heading = f["heading_rad"]["value"]
    heading_text = (
        None if heading is None else f"{round(math.degrees(heading)) % 360:d}°"
    )
    return " | ".join(
        [
            link,
            f"{_show(f['flight_mode'], f['flight_mode']['value'])} {_show(f['armed'], armed)}",
            f"vtol {_show(f['vtol_state'], f['vtol_state']['value'])}",
            (
                f"roll {_number(f['roll_rad'], '+.1f', 180 / math.pi)}°"
                f" pitch {_number(f['pitch_rad'], '+.1f', 180 / math.pi)}°"
            ),
            f"heading {_show(f['heading_rad'], heading_text)}",
            f"alt {_number(f['altitude_rel_m'], '.1f')} m",
            f"airspeed {_number(f['airspeed_m_s'], '.1f')} m/s",
            f"climb {_number(f['climb_rate_m_s'], '+.1f')} m/s",
            (
                f"battery {_number(f['battery_voltage_v'], '.2f')} V"
                f" {_number(f['battery_remaining_percent'], 'd')}%"
            ),
        ]
    )


async def watch(url: str, count: int | None = None) -> None:
    """Print one line per second. Returns after `count` lines; reconnects when needed."""
    printed = 0
    while True:
        try:
            async with connect(url, open_timeout=5) as ws:
                _print(f"Connected to {url}")
                last = 0.0
                async for text in ws:
                    now = time.monotonic()
                    if now - last < 1.0:
                        continue
                    last = now
                    _print(format_frame(json.loads(text)))
                    printed += 1
                    if count is not None and printed >= count:
                        return
        except InvalidURI as exc:
            raise SystemExit(f"Cannot use {url}: {exc}") from exc
        except (OSError, TimeoutError, InvalidHandshake, ConnectionClosed) as exc:
            _print(
                f"Cannot reach the bridge at {url}: {exc}. Trying again in {RETRY_DELAY_S:g} s."
            )
            await asyncio.sleep(RETRY_DELAY_S)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="watch-telemetry",
        description="Print the bridge's telemetry once per second.",
    )
    parser.add_argument(
        "--url", default=DEFAULT_URL, help=f"bridge WebSocket (default {DEFAULT_URL})"
    )
    parser.add_argument(
        "--count", type=int, default=None, help="stop after this many lines"
    )
    args = parser.parse_args(argv)
    if args.count is not None and args.count < 1:
        parser.error("--count must be 1 or more")
    try:
        asyncio.run(watch(args.url, args.count))
    except KeyboardInterrupt:
        _print("\nStopped.")
    return 0
