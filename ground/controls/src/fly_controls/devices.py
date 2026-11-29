"""Cockpit devices through pygame-ce, which uses SDL.

SDL is the library most PC games use for joysticks. It shows every USB joystick,
throttle, set of pedals or gamepad the same way: numbered axes (-1 to 1) and buttons.
It also says when a device is plugged in or unplugged, which the failsafe needs.
fly-controls opens no window: SDL's "dummy" video driver lets it read devices
without one, and SDL is told to read them while another app has the focus.
"""

from __future__ import annotations

import os
from typing import Protocol


class Device(Protocol):
    """One connected device."""

    name: str

    def axis_count(self) -> int: ...
    def button_count(self) -> int: ...
    def axis(self, index: int) -> float: ...
    def button(self, index: int) -> bool: ...


class Backend(Protocol):
    """Where devices come from. Tests use a fake one."""

    def update(self) -> None:
        """Take in plug and unplug events and fresh input."""

    def devices(self) -> list[Device]: ...

    def close(self) -> None: ...


def find_device(devices: list[Device], name: str) -> Device | None:
    """The first device whose name contains `name`, ignoring case."""
    wanted = name.casefold()
    for device in devices:
        if wanted in device.name.casefold():
            return device
    return None


class PygameDevice:
    def __init__(self, joystick) -> None:
        self._joystick = joystick
        self.name: str = joystick.get_name()

    def axis_count(self) -> int:
        return self._joystick.get_numaxes()

    def button_count(self) -> int:
        return self._joystick.get_numbuttons()

    def axis(self, index: int) -> float:
        return float(self._joystick.get_axis(index))

    def button(self, index: int) -> bool:
        return bool(self._joystick.get_button(index))


class PygameBackend:
    """Devices from pygame-ce. Keeps up with plugging and unplugging."""

    def __init__(self) -> None:
        # Set before pygame starts SDL.
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
        import pygame

        self._pygame = pygame
        pygame.display.init()  # the event queue needs it; "dummy" opens no window
        pygame.joystick.init()
        self._joysticks: dict[int, object] = {}
        for index in range(pygame.joystick.get_count()):
            self._add(index)

    def _add(self, index: int) -> None:
        joystick = self._pygame.joystick.Joystick(index)
        self._joysticks[joystick.get_instance_id()] = joystick

    def update(self) -> None:
        pygame = self._pygame
        for event in pygame.event.get():
            if event.type == pygame.JOYDEVICEADDED:
                self._add(event.device_index)
            elif event.type == pygame.JOYDEVICEREMOVED:
                self._joysticks.pop(event.instance_id, None)

    def devices(self) -> list[Device]:
        return [PygameDevice(j) for j in self._joysticks.values()]

    def close(self) -> None:
        self._pygame.quit()
