"""Reading the cockpit devices into RC channel values, with the failsafe.

Each reading is either active, with a PWM value for every configured channel, or a
failsafe: a configured device is missing (never found, or unplugged), so the bridge
must give control back to the radio. A reading never mixes live and missing
devices: half a set of controls is not safe to fly with.
"""

from __future__ import annotations

from dataclasses import dataclass

from fly_controls.config import AxisInput, ButtonInput, Input
from fly_controls.devices import Device, find_device
from fly_controls.shaping import PWM_MAX, PWM_MIN, shape, to_pwm

CHANNELS = 8


@dataclass(frozen=True)
class Reading:
    state: str  # "active" or "failsafe"
    channels: tuple[
        int | None, ...
    ]  # RC channels 1 to 8: PWM, or None for not controlled
    detail: str | None  # why it is a failsafe; None when active


NO_CHANNELS: tuple[int | None, ...] = (None,) * CHANNELS


class ControlsReader:
    def __init__(self, inputs: dict[int, Input]) -> None:
        self.inputs = inputs
        # Device names from the file that were found once, in lower case: the search
        # ignores case, so "Extreme 3D" and "extreme 3d" are the same device.
        self._seen: set[str] = set()

    def read(self, devices: list[Device]) -> Reading:
        channels: list[int | None] = list(NO_CHANNELS)
        missing: dict[str, str] = {}  # lower case name -> the name as first written
        problems: list[str] = []
        for channel, entry in self.inputs.items():
            device = find_device(devices, entry.device)
            if device is None:
                missing.setdefault(entry.device.casefold(), entry.device)
                continue
            value = _value(device, entry)
            if value is None:
                kind = "axis" if isinstance(entry, AxisInput) else "button"
                index = entry.axis if isinstance(entry, AxisInput) else entry.button
                problems.append(
                    f"{device.name} has no {kind} {index} (channel {channel})"
                )
                continue
            channels[channel - 1] = value
        if missing:
            label = "Unplugged" if self._seen.intersection(missing) else "Not found"
            names = ", ".join(missing.values())
            return Reading("failsafe", NO_CHANNELS, f"{label}: {names}")
        if problems:
            return Reading("failsafe", NO_CHANNELS, problems[0])
        self._seen.update(entry.device.casefold() for entry in self.inputs.values())
        return Reading("active", tuple(channels), None)


def _value(device: Device, entry: Input) -> int | None:
    if isinstance(entry, ButtonInput):
        if entry.button >= device.button_count():
            return None
        pressed = device.button(entry.button) != entry.invert
        return PWM_MAX if pressed else PWM_MIN
    if entry.axis >= device.axis_count():
        return None
    value = shape(
        device.axis(entry.axis),
        invert=entry.invert,
        deadband_width=entry.deadband,
        expo_amount=entry.expo,
    )
    return to_pwm(value)
