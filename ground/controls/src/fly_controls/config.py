"""The controls file: which device input drives which RC channel.

A TOML file with one table per RC channel (1 to 8). ArduPilot's default order is
1 roll, 2 pitch, 3 throttle, 4 yaw. An axis drives a stick channel, a button drives
a switch channel (pressed 2000, released 1000):

    [channels.1]            # roll
    device = "Extreme 3D"   # part of the device name, as fly-controls --list shows it
    axis = 0
    deadband = 0.05
    expo = 0.3

    [channels.7]            # a switch
    device = "Extreme 3D"
    button = 0

controls.example.toml has the full layout.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

CHANNELS = range(1, 9)


@dataclass(frozen=True)
class AxisInput:
    device: str
    axis: int
    invert: bool = False
    deadband: float = 0.0
    expo: float = 0.0


@dataclass(frozen=True)
class ButtonInput:
    device: str
    button: int
    invert: bool = False  # pressed gives 1000 instead of 2000


Input = AxisInput | ButtonInput


class ConfigError(ValueError):
    """The controls file is missing or wrong. The message says what to fix."""


def load_config(path: Path) -> dict[int, Input]:
    """Read a controls file. Raises ConfigError with a message for people."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(
            f"No controls file at {path}. Copy controls.example.toml to controls.toml "
            "and fill in your devices: fly-controls --list shows their names."
        ) from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from None
    return parse_config(data, str(path))


def parse_config(data: dict, source: str = "the controls file") -> dict[int, Input]:
    unknown = set(data) - {"channels"}
    if unknown:
        raise ConfigError(f"{source}: unknown section {min(unknown)!r}")
    channels = data.get("channels")
    if not isinstance(channels, dict) or not channels:
        raise ConfigError(f"{source}: no [channels.N] tables, so nothing to control")
    inputs: dict[int, Input] = {}
    for key, table in channels.items():
        name = f"{source}, channels.{key}"
        if not key.isdigit() or int(key) not in CHANNELS:
            raise ConfigError(f"{name}: the channel must be a number from 1 to 8")
        if not isinstance(table, dict):
            raise ConfigError(f"{name}: must be a table")
        inputs[int(key)] = _parse_input(table, name)
    return dict(sorted(inputs.items()))


def _parse_input(table: dict, name: str) -> Input:
    has_axis, has_button = "axis" in table, "button" in table
    if has_axis == has_button:
        raise ConfigError(f"{name}: give either axis or button, not both or neither")
    allowed = {"device", "invert"} | (
        {"axis", "deadband", "expo"} if has_axis else {"button"}
    )
    unknown = set(table) - allowed
    if unknown:
        raise ConfigError(f"{name}: unknown key {min(unknown)!r}")
    device = table.get("device")
    if not isinstance(device, str) or not device.strip():
        raise ConfigError(
            f'{name}: device must be part of a device name, like "Extreme 3D"'
        )
    invert = table.get("invert", False)
    if not isinstance(invert, bool):
        raise ConfigError(f"{name}: invert must be true or false")
    index_key = "axis" if has_axis else "button"
    index = table[index_key]
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ConfigError(f"{name}: {index_key} must be a whole number, 0 or more")
    if has_button:
        return ButtonInput(device.strip(), index, invert)
    deadband = _number(table, "deadband", name, 0.0, 0.5)
    expo = _number(table, "expo", name, 0.0, 1.0)
    return AxisInput(device.strip(), index, invert, deadband, expo)


def _number(table: dict, key: str, name: str, low: float, high: float) -> float:
    value = table.get(key, 0.0)
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not low <= value <= high
    ):
        raise ConfigError(f"{name}: {key} must be a number from {low:g} to {high:g}")
    return float(value)
