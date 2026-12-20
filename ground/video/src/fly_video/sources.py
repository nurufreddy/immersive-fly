"""Where the pictures come from.

    sim   the simulated camera: render.py draws the world from where the bridge's telemetry
          says the drone and its camera are (camera.py)
    test  a test pattern with a moving bar and a counter, to check the video link to the
          headset without SITL or the bridge

The real camera comes later, as another source, once the drone team has chosen it
(docs/video.md).

A source makes a picture in two steps, so the slow part can run in another thread:
`scene()` reads what it needs (quick, in the event loop) and `draw()` turns that into a
JPEG and its header (slow: drawing and encoding).
"""

from __future__ import annotations

import io
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from fly_video.camera import Snapshot, TelemetryState
from fly_video.render import Renderer, View

SIM_LABEL = "SIMULATED CAMERA"
TEST_LABEL = "TEST PATTERN"
# Frame headers follow interfaces/video.schema.json.
HEADER_TYPE = "video_frame"
HEADER_VERSION = 1

MESSAGE_BACKGROUND = (27, 33, 41)
TEXT = (235, 242, 255)
OUTLINE = (5, 7, 11)


@lru_cache(maxsize=16)
def font(size: int) -> ImageFont.FreeTypeFont:
    """Pillow's built-in font at `size` pixels."""
    return ImageFont.load_default(size=size)


def clock_text(time_unix_s: float) -> str:
    """The time of day in UTC, to the millisecond: 14:03:27.415Z."""
    moment = datetime.fromtimestamp(time_unix_s, UTC)
    return moment.strftime("%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def caption(image: Image.Image, text: str) -> None:
    """Writes `text` in the top left corner, outlined so it reads on any background."""
    size = max(12, image.height // 30)
    margin = size // 2
    ImageDraw.Draw(image).text(
        (margin, margin),
        text,
        font=font(size),
        fill=TEXT,
        stroke_width=max(1, size // 9),
        stroke_fill=OUTLINE,
    )


def message(view: View, title: str, detail: str) -> Image.Image:
    """A plain picture that says why there is nothing to show."""
    image = Image.new("RGB", (view.width, view.height), MESSAGE_BACKGROUND)
    draw = ImageDraw.Draw(image)
    middle = view.width / 2
    draw.text(
        (middle, view.height * 0.45),
        title,
        font=font(max(14, view.height // 12)),
        fill=TEXT,
        anchor="mm",
    )
    draw.text(
        (middle, view.height * 0.58),
        detail,
        font=font(max(12, view.height // 26)),
        fill=TEXT,
        anchor="mm",
    )
    return image


def encode_jpeg(image: Image.Image, quality: int) -> bytes:
    """A baseline JPEG (not progressive), which every decoder reads, Unity's included."""
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality)
    return out.getvalue()


def make_header(
    *,
    source: str,
    session: str,
    sequence: int,
    time_unix_s: float,
    view: View,
    camera: dict | None,
    telemetry_time_unix_s: float | None,
) -> dict:
    """The header that goes with each picture (interfaces/video.schema.json)."""
    return {
        "type": HEADER_TYPE,
        "version": HEADER_VERSION,
        "session": session,
        "sequence": sequence,
        "time_unix_s": round(time_unix_s, 3),
        "source": source,
        "width": view.width,
        "height": view.height,
        "fov_h_rad": round(view.fov_h_rad, 5),
        "camera": camera,
        "telemetry_time_unix_s": None
        if telemetry_time_unix_s is None
        else round(telemetry_time_unix_s, 3),
    }


@dataclass(frozen=True)
class SimScene:
    time_unix_s: float  # when the picture is taken
    snapshot: Snapshot | None  # where the camera is, or None without fresh telemetry
    reason: str | None  # why there is no snapshot


class SimCamera:
    """The simulated camera: the world drawn from the bridge's telemetry."""

    name = "sim"

    def __init__(
        self,
        state: TelemetryState,
        view: View,
        quality: int,
        threads: int | None = None,
    ) -> None:
        self.view = view
        self.quality = quality
        self._state = state
        self._renderer = Renderer(view, threads)

    def scene(self, now: float) -> SimScene:
        snapshot = self._state.snapshot(now)
        reason = None if snapshot is not None else self._state.reason(now)
        return SimScene(time_unix_s=time.time(), snapshot=snapshot, reason=reason)

    def draw(self, scene: SimScene, sequence: int, session: str) -> tuple[bytes, dict]:
        snapshot = scene.snapshot
        if snapshot is None:
            image = message(self.view, SIM_LABEL, scene.reason or "No telemetry")
            camera = None
            telemetry_time = None
            text = f"{SIM_LABEL}   #{sequence}   {clock_text(scene.time_unix_s)}"
        else:
            image = Image.fromarray(self._renderer.draw(snapshot.pose), "RGB")
            aim = snapshot.aim
            camera = {
                "yaw_rad": round(aim.yaw_rad, 5),
                "pitch_rad": round(aim.pitch_rad, 5),
                "roll_rad": round(aim.roll_rad, 5),
            }
            telemetry_time = snapshot.telemetry_time_unix_s
            text = (
                f"{SIM_LABEL}   #{sequence}   {clock_text(scene.time_unix_s)}   "
                f"facing {math.degrees(aim.yaw_rad):05.1f}  pitch {math.degrees(aim.pitch_rad):+05.1f}"
            )
        caption(image, text)
        header = make_header(
            source=self.name,
            session=session,
            sequence=sequence,
            time_unix_s=scene.time_unix_s,
            view=self.view,
            camera=camera,
            telemetry_time_unix_s=telemetry_time,
        )
        return encode_jpeg(image, self.quality), header

    def close(self) -> None:
        self._renderer.close()


# Seven colour bars, as on a television test card.
BARS = (
    (235, 235, 235),
    (235, 235, 16),
    (16, 235, 235),
    (16, 235, 16),
    (235, 16, 235),
    (235, 16, 16),
    (16, 16, 235),
)


class TestPattern:
    """Colour bars, a bar that crosses the picture once a second, and a counter. Shows that
    pictures arrive, how smoothly, and whether colours survive the trip."""

    __test__ = False  # not a pytest test class, despite the name
    name = "test"

    def __init__(self, view: View, quality: int) -> None:
        self.view = view
        self.quality = quality
        width, height = view.width, view.height
        base = np.zeros((height, width, 3), dtype=np.uint8)
        base[:] = MESSAGE_BACKGROUND
        bars_height = height * 2 // 3
        edges = np.linspace(0, width, len(BARS) + 1).round().astype(int)
        for color, left, right in zip(BARS, edges[:-1], edges[1:], strict=True):
            base[:bars_height, left:right] = color
        self._base = base
        self._bars_height = bars_height

    def scene(self, now: float) -> float:
        return time.time()

    def draw(self, scene: float, sequence: int, session: str) -> tuple[bytes, dict]:
        time_unix_s = scene
        pixels = self._base.copy()
        width = self.view.width
        bar_width = max(4, width // 40)
        left = int((time_unix_s % 1.0) * (width - bar_width))
        pixels[self._bars_height :, left : left + bar_width] = TEXT
        image = Image.fromarray(pixels, "RGB")
        caption(image, f"{TEST_LABEL}   #{sequence}   {clock_text(time_unix_s)}")
        header = make_header(
            source=self.name,
            session=session,
            sequence=sequence,
            time_unix_s=time_unix_s,
            view=self.view,
            camera=None,
            telemetry_time_unix_s=None,
        )
        return encode_jpeg(image, self.quality), header

    def close(self) -> None:
        pass
