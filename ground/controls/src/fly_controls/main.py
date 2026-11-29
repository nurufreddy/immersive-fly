"""fly-controls: the cockpit joystick, throttle and pedals to the bridge (M6, SITL only).

    uv run fly-controls --list      the connected devices, with their axes and buttons
    uv run fly-controls --monitor   live axis and button values, to fill in the controls file
    uv run fly-controls             send the sticks to the bridge, 50 times per second

The controls file says which device input drives which RC channel. Copy
controls.example.toml to controls.toml and fill it in (see README.md).

Settings:
    --config   FLY_CONTROLS_CONFIG   the controls file (default controls.toml)
    --bridge   FLY_CONTROLS_ADDR     the bridge's controls port (default 127.0.0.1:8766)

The bridge passes the sticks only to a confirmed simulator. When a device is unplugged,
fly-controls sends a failsafe and the bridge gives control back to the radio at once.
"""

from __future__ import annotations

import argparse
import functools
import os
import signal
import socket
import sys
import time
from collections.abc import Callable
from pathlib import Path

from fly_controls.config import ConfigError, load_config
from fly_controls.devices import Backend, Device, PygameBackend
from fly_controls.packets import PacketWriter, encode
from fly_controls.reader import NO_CHANNELS, ControlsReader

RATE_HZ = 50.0
MONITOR_HZ = 10.0
STOP_PACKETS = 3  # UDP can drop one; the bridge also releases after 0.5 s of silence
DEFAULT_ADDRESS = "127.0.0.1:8766"

_print = functools.partial(print, flush=True)


def parse_address(text: str, example: str = DEFAULT_ADDRESS) -> tuple[str, int]:
    host, sep, port = text.rpartition(":")
    if not sep or not host or not port.isdigit() or not 1 <= int(port) <= 65535:
        raise argparse.ArgumentTypeError(f'"{text}" is not host:port, like {example}')
    return host, int(port)


def parse_args(argv: list[str] | None = None, env=os.environ) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fly-controls",
        description="Cockpit joystick, throttle and pedals to the bridge. SITL only.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="list the connected devices")
    mode.add_argument(
        "--monitor", action="store_true", help="show live axis and button values"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(env.get("FLY_CONTROLS_CONFIG", "controls.toml")),
        help="the controls file (env FLY_CONTROLS_CONFIG, default controls.toml)",
    )
    parser.add_argument(
        "--bridge",
        type=parse_address,
        default=env.get("FLY_CONTROLS_ADDR", DEFAULT_ADDRESS),
        help=f"the bridge's controls port (env FLY_CONTROLS_ADDR, default {DEFAULT_ADDRESS})",
    )
    return parser.parse_args(argv)


def describe(device: Device, live: bool = False) -> list[str]:
    head = f"{device.name}: {device.axis_count()} axes, {device.button_count()} buttons"
    if not live:
        return [head]
    axes = "  ".join(f"{i}: {device.axis(i):+.2f}" for i in range(device.axis_count()))
    pressed = [str(i) for i in range(device.button_count()) if device.button(i)]
    return [
        head,
        f"  axes     {axes or '(none)'}",
        f"  pressed  {', '.join(pressed) or '(none)'}",
    ]


NO_DEVICES = (
    "No devices found. Plug in the joystick, throttle or pedals (USB or Bluetooth)."
)


def list_devices(backend: Backend) -> None:
    backend.update()
    devices = backend.devices()
    if not devices:
        _print(NO_DEVICES)
    for device in devices:
        _print(describe(device)[0])


def monitor(
    backend: Backend,
    *,
    should_stop: Callable[[], bool],
    sleep: Callable[[float], None] = time.sleep,
    out=sys.stdout,
) -> None:
    """Redraw the live values of every device until stopped."""
    shown = 0
    while not should_stop():
        backend.update()
        lines = [line for d in backend.devices() for line in describe(d, live=True)]
        lines = lines or [NO_DEVICES]
        if shown:
            out.write(
                f"\033[{shown}F\033[J"
            )  # back to the top of the block, then clear
        out.write("\n".join(lines) + "\n")
        out.flush()
        shown = len(lines)
        sleep(1.0 / MONITOR_HZ)


def run(
    backend: Backend,
    reader: ControlsReader,
    send: Callable[[bytes], None],
    *,
    should_stop: Callable[[], bool],
    rate_hz: float = RATE_HZ,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    report: Callable[[str], None] = _print,
    writer: PacketWriter | None = None,
) -> None:
    """Read the devices and send a packet rate_hz times per second until stopped.
    On the way out, always tells the bridge that fly-controls stopped."""
    writer = writer or PacketWriter()
    last: tuple[str, str | None] | None = None
    next_time = clock()
    try:
        while not should_stop():
            backend.update()
            reading = reader.read(backend.devices())
            send(encode(writer.packet(reading.state, reading.channels, reading.detail)))
            if (reading.state, reading.detail) != last:
                last = (reading.state, reading.detail)
                if reading.state == "active":
                    report("Sticks active: sending to the bridge.")
                else:
                    report(
                        f"Failsafe: {reading.detail}. The bridge gives control back to the radio."
                    )
            next_time += 1.0 / rate_hz
            delay = next_time - clock()
            if delay > 0:
                sleep(delay)
            else:
                next_time = clock()
    finally:
        for _ in range(STOP_PACKETS):
            send(encode(writer.packet("stopped", NO_CHANNELS, "fly-controls stopped.")))


class UdpSender:
    """Sends packets to the bridge. Says once if they cannot be sent."""

    def __init__(self, address: tuple[str, int]) -> None:
        self.address = address
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._warned = False

    def __call__(self, data: bytes) -> None:
        try:
            self._socket.sendto(data, self.address)
        except OSError as exc:
            if not self._warned:
                self._warned = True
                _print(
                    f"Cannot send to the bridge at {self.address[0]}:{self.address[1]}: {exc}"
                )

    def close(self) -> None:
        self._socket.close()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    stop = False

    def on_term(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, on_term)
    inputs = None
    if not (args.list or args.monitor):
        try:
            inputs = load_config(args.config)
        except ConfigError as exc:
            _print(exc)
            return 2
    backend = PygameBackend()
    try:
        if args.list:
            list_devices(backend)
            return 0
        if args.monitor:
            _print(
                "Move each stick, lever and pedal to see its axis number. Ctrl+C stops."
            )
            monitor(backend, should_stop=lambda: stop)
            return 0
        sender = UdpSender(args.bridge)
        _print(
            f"Sending to the bridge at {args.bridge[0]}:{args.bridge[1]}. Ctrl+C stops."
        )
        try:
            run(backend, ControlsReader(inputs), sender, should_stop=lambda: stop)
        finally:
            sender.close()
        _print("Stopped. The bridge gave control back to the radio.")
        return 0
    except KeyboardInterrupt:
        _print(
            "\nStopped."
            + (" The bridge gave control back to the radio." if inputs else "")
        )
        return 0
    finally:
        backend.close()
