"""The bridge log: one JSON record per line, a new file every time the bridge starts."""

from __future__ import annotations

import itertools
import logging
from datetime import UTC, datetime
from pathlib import Path

from fly_bridge.records import to_json

log = logging.getLogger(__name__)


class JsonlLog:
    """Writes records to `directory`/bridge-<UTC start time>.jsonl.

    The file is line buffered, so each record reaches the disk as it is written.
    If writing fails, for example on a full disk, it logs an error once and stops
    writing: telemetry keeps flowing without the log.
    """

    def __init__(self, directory: Path, started: datetime | None = None) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        stamp = (started or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
        for n in itertools.count():
            name = f"bridge-{stamp}.jsonl" if n == 0 else f"bridge-{stamp}-{n}.jsonl"
            try:
                self._file = open(directory / name, "x", encoding="utf-8", buffering=1)  # noqa: SIM115
            except FileExistsError:
                continue
            break
        self.path = directory / name
        self.records = 0
        self.failed = False

    def write(self, record: dict) -> None:
        if self.failed:
            return
        try:
            self._file.write(to_json(record) + "\n")
        except OSError as exc:
            self.failed = True
            log.error("Cannot write the log %s: %s. Logging stopped.", self.path, exc)
            return
        self.records += 1

    @property
    def size_bytes(self) -> int:
        return self._file.tell()

    def close(self) -> None:
        self._file.close()
