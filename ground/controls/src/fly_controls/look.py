"""fly-look: the arrow keys as a stand-in head tracker (M7, SITL only).

Until the Quest app tracks the pilot's head, fly-look sends head angles from the
keyboard. The bridge points the simulator's camera gimbal there.

    uv run fly-look     arrows turn the head, Space looks straight ahead, Q quits

It sends a head packet 50 times per second (interfaces/head.schema.json) to the
bridge on UDP 127.0.0.1:8767, like the Quest app will. Head angles only move the
gimbal. They never control flight.

Settings:
    --bridge   FLY_HEAD_ADDR   the bridge's head tracking port (default 127.0.0.1:8767)
    --step     degrees per arrow key press (default 5)

The keys are read straight from the terminal, one at a time, without Enter: on macOS
and Linux with termios ("cbreak" mode, so Ctrl+C still works), on Windows with msvcrt.
Holding an arrow key repeats it, so the head keeps turning.
"""

from __future__ import annotations

import argparse
import functools
import math
import os
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass

from fly_controls.main import UdpSender, parse_address
from fly_controls.packets import HeadWriter, encode

RATE_HZ = 50.0
STOP_PACKETS = 3  # UDP can drop one; the bridge also centers after 0.5 s of silence
DEFAULT_ADDRESS = "127.0.0.1:8767"
DEFAULT_STEP_DEG = 5.0
YAW_LIMIT = math.pi  # radians: all the way round to either side
PITCH_LIMIT = math.pi / 2  # radians: straight up or down
HELP = "Arrows turn your head, Space looks straight ahead, Q quits."

_print = functools.partial(print, flush=True)

# POSIX terminals send arrow keys as escape sequences: ESC [ A, or ESC O A in some modes.
_ESCAPES = {"A": "up", "B": "down", "C": "right", "D": "left"}
# Windows sends a prefix character, then a letter (msvcrt.getwch).
_WINDOWS = {"H": "up", "P": "down", "M": "right", "K": "left"}
_PLAIN = {" ": "center", "c": "center", "C": "center", "q": "quit", "Q": "quit"}


def decode_keys(text: str) -> list[str]:
    """Key names from what a macOS or Linux terminal sent: up, down, left, right,
    center (Space or C) and quit (Q). Other keys are left out."""
    keys = []
    i = 0
    while i < len(text):
        if text[i] == "\x1b" and text[i + 1 : i + 2] in ("[", "O"):
            name = _ESCAPES.get(text[i + 2 : i + 3])
            if name:
                keys.append(name)
            i += 3
            continue
        name = _PLAIN.get(text[i])
        if name:
            keys.append(name)
        i += 1
    return keys


def decode_windows_keys(chars: list[str]) -> list[str]:
    """Key names from msvcrt.getwch() characters: arrows come as a prefix, then a letter."""
    keys = []
    i = 0
    while i < len(chars):
        if chars[i] in ("\x00", "\xe0") and i + 1 < len(chars):
            name = _WINDOWS.get(chars[i + 1])
            if name:
                keys.append(name)
            i += 2
            continue
        name = _PLAIN.get(chars[i])
        if name:
            keys.append(name)
        i += 1
    return keys


@dataclass
class Head:
    """Where the stand-in head looks, in radians. Yaw positive right, pitch positive up."""

    yaw: float = 0.0
    pitch: float = 0.0

    def press(self, key: str, step: float) -> None:
        if key == "center":
            self.yaw = self.pitch = 0.0
        elif key in ("left", "right"):
            change = step if key == "right" else -step
            self.yaw = max(-YAW_LIMIT, min(YAW_LIMIT, self.yaw + change))
        elif key in ("up", "down"):
            change = step if key == "up" else -step
            self.pitch = max(-PITCH_LIMIT, min(PITCH_LIMIT, self.pitch + change))


def describe(head: Head) -> str:
    """Where the head looks, in words: "35° right, 20° down", or "straight ahead"."""
    yaw, pitch = round(math.degrees(head.yaw)), round(math.degrees(head.pitch))
    parts = []
    if yaw:
        parts.append(f"{abs(yaw)}° {'right' if yaw > 0 else 'left'}")
    if pitch:
        parts.append(f"{abs(pitch)}° {'up' if pitch > 0 else 'down'}")
    return ", ".join(parts) or "straight ahead"


def run(
    keys: Callable[[], list[str]],
    send: Callable[[bytes], None],
    *,
    should_stop: Callable[[], bool],
    step: float = math.radians(DEFAULT_STEP_DEG),
    rate_hz: float = RATE_HZ,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    show: Callable[[str], None] = lambda text: None,
    writer: HeadWriter | None = None,
) -> Head:
    """Send where the head looks rate_hz times per second until stopped or Q.
    On the way out, always tells the bridge that fly-look stopped."""
    writer = writer or HeadWriter()
    head = Head()
    shown = None
    next_time = clock()
    try:
        while not should_stop():
            pressed = keys()
            if "quit" in pressed:
                break
            for key in pressed:
                head.press(key, step)
            send(encode(writer.packet("active", head.yaw, head.pitch, None)))
            text = describe(head)
            if text != shown:
                shown = text
                show(text)
            next_time += 1.0 / rate_hz
            delay = next_time - clock()
            if delay > 0:
                sleep(delay)
            else:
                next_time = clock()
    finally:
        for _ in range(STOP_PACKETS):
            send(encode(writer.packet("stopped", None, None, "fly-look stopped.")))
    return head


class PosixKeys:
    """Keys from a macOS or Linux terminal, without waiting for Enter."""

    def __init__(self, fd: int | None = None) -> None:
        import termios
        import tty

        self._fd = sys.stdin.fileno() if fd is None else fd
        self._saved = termios.tcgetattr(self._fd)
        tty.setcbreak(self._fd)  # keys arrive one by one; Ctrl+C still stops

    def __call__(self) -> list[str]:
        import select

        text = ""
        while select.select([self._fd], [], [], 0)[0]:
            data = os.read(self._fd, 64)
            if not data:
                break
            text += data.decode(errors="ignore")
        return decode_keys(text)

    def close(self) -> None:
        import termios

        termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)


class WindowsKeys:
    """Keys from a Windows console."""

    def __init__(self) -> None:
        import msvcrt

        self._msvcrt = msvcrt

    def __call__(self) -> list[str]:
        chars = []
        while self._msvcrt.kbhit():
            chars.append(self._msvcrt.getwch())
        return decode_windows_keys(chars)

    def close(self) -> None:
        pass


def parse_args(argv: list[str] | None = None, env=os.environ) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fly-look",
        description="The arrow keys as a stand-in head tracker. SITL only.",
    )
    parser.add_argument(
        "--bridge",
        type=functools.partial(parse_address, example=DEFAULT_ADDRESS),
        default=env.get("FLY_HEAD_ADDR", DEFAULT_ADDRESS),
        help=f"the bridge's head tracking port (env FLY_HEAD_ADDR, default {DEFAULT_ADDRESS})",
    )
    parser.add_argument(
        "--step",
        type=float,
        default=DEFAULT_STEP_DEG,
        help=f"degrees per arrow key press (default {DEFAULT_STEP_DEG:g})",
    )
    args = parser.parse_args(argv)
    if not 0.5 <= args.step <= 45:
        parser.error("--step must be from 0.5 to 45 degrees")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not sys.stdin.isatty():
        _print("fly-look reads the arrow keys, so run it in a terminal.")
        return 2
    stop = False

    def on_term(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, on_term)
    keys = WindowsKeys() if os.name == "nt" else PosixKeys()
    sender = UdpSender(args.bridge)

    def show(text: str) -> None:
        # One line, redrawn in place: \r goes back to its start, \033[K clears the rest.
        sys.stdout.write(f"\rLooking {text}. {HELP}\033[K")
        sys.stdout.flush()

    _print(f"Sending head angles to the bridge at {args.bridge[0]}:{args.bridge[1]}.")
    try:
        run(
            keys,
            sender,
            should_stop=lambda: stop,
            step=math.radians(args.step),
            show=show,
        )
    except KeyboardInterrupt:
        pass
    finally:
        keys.close()
        sender.close()
    _print("\nStopped. The bridge centers the camera.")
    return 0
