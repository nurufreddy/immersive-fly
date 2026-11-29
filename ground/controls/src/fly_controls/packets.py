"""Packets for the bridge, sent over UDP: controls packets from fly-controls
(interfaces/controls.schema.json) and head packets from fly-look
(interfaces/head.schema.json)."""

from __future__ import annotations

import json
import secrets

PACKET_VERSION = 1


class PacketWriter:
    """Numbers packets within one run (a session), so the bridge can drop late ones."""

    def __init__(self, session: str | None = None) -> None:
        self.session = session or secrets.token_hex(8)
        self.sequence = 0

    def packet(self, state: str, channels, detail: str | None) -> dict:
        data = {
            "type": "controls",
            "version": PACKET_VERSION,
            "session": self.session,
            "sequence": self.sequence,
            "state": state,
            "channels": list(channels),
            "detail": detail,
        }
        self.sequence += 1
        return data


class HeadWriter:
    """Head packets for one run of fly-look, numbered like PacketWriter."""

    def __init__(self, session: str | None = None) -> None:
        self.session = session or secrets.token_hex(8)
        self.sequence = 0

    def packet(
        self,
        state: str,
        yaw_rad: float | None,
        pitch_rad: float | None,
        detail: str | None,
    ) -> dict:
        data = {
            "type": "head",
            "version": PACKET_VERSION,
            "session": self.session,
            "sequence": self.sequence,
            "state": state,
            "yaw_rad": yaw_rad,
            "pitch_rad": pitch_rad,
            "detail": detail,
        }
        self.sequence += 1
        return data


def encode(packet: dict) -> bytes:
    return json.dumps(packet, separators=(",", ":")).encode()
