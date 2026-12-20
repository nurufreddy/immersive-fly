"""The simulated camera's picture: the sky and a ground grid, seen from the drone.

SITL has no camera, so fly-video draws what a camera on the simulated drone would see. The
world is flat ground with the same grid as the headset's stand-in (a fine line every 20 m,
a strong one every 100 m), a landing pad with an H at home, and a coloured square 200 m out
in each direction: red north, yellow east, blue south, white west.

How it draws, one ray per pixel (ray casting):
1. Each pixel looks along a ray from the camera. For a camera that points north and level,
   the rays only depend on the picture size and the field of view, so `_pixel_rays` works
   them out once.
2. `rotation` turns those rays to where the camera points (yaw, pitch, roll). Directions
   are north, east, down (NED), as in ArduPilot.
3. A ray that points down meets the ground at distance height / down, and takes the colour
   of the ground there. A ray that points up takes the colour of the sky.
4. Far away a grid line is thinner than a pixel. Each pixel covers a patch of ground, so it
   takes the average colour of that patch (a box filter), and far grids fade evenly instead
   of flickering. Haze then fades distant ground into the sky colour at the horizon.

numpy does each step for all the pixels of a band of rows at once, and `Renderer` draws
several bands in parallel (numpy lets other threads run while it computes).
"""

from __future__ import annotations

import itertools
import math
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache

import numpy as np


def _rgb(value: int) -> np.ndarray:
    """A colour as written in CSS (0xRRGGBB), as 0 to 1 floats shaped to mix with planes."""
    channels = [(value >> 16) & 255, (value >> 8) & 255, value & 255]
    return (np.array(channels, dtype=np.float32) / 255.0).reshape(3, 1, 1)


# The ground and the grid have the headset stand-in's colours
# (vr_app/Assets/Scripts/App/Palette.cs), so the two pictures look alike.
GROUND = _rgb(0x4D5A3A)
GRID_MINOR = _rgb(0x66734F)
GRID_MAJOR = _rgb(0xB5BF9C)
HAZE = _rgb(0xC9DCEE)  # the sky at the horizon, and far away ground
ZENITH = _rgb(0x5E93D3)  # the sky straight up
PAD = _rgb(0x8C9196)
PAD_MARK = _rgb(0xF0F0EA)

MINOR_PERIOD_M = 20.0
MINOR_WIDTH_M = 0.4
MAJOR_PERIOD_M = 100.0
MAJOR_WIDTH_M = 0.8

# The landing pad at home: a 16 m square with an H on it, which reads the right way round
# when you look north. Rectangles are (north from, north to, east from, east to) in metres.
PAD_RECT = (-8.0, 8.0, -8.0, 8.0)
PAD_MARK_RECTS = (
    (-5.0, 5.0, -4.0, -2.6),  # the left bar of the H
    (-5.0, 5.0, 2.6, 4.0),  # the right bar
    (-0.7, 0.7, -2.6, 2.6),  # the cross bar
)
# A 24 m square 200 m out in each direction.
MARKERS = (
    ((188.0, 212.0, -12.0, 12.0), _rgb(0xD94436)),  # north: red
    ((-12.0, 12.0, 188.0, 212.0), _rgb(0xE8B931)),  # east: yellow
    ((-212.0, -188.0, -12.0, 12.0), _rgb(0x3A72D8)),  # south: blue
    ((-12.0, 12.0, -212.0, -188.0), _rgb(0xF2F2F2)),  # west: white
)
# What is drawn on the ground near home: the box of ground each thing covers, and its
# layers in drawing order. A layer is a colour and the rectangles it fills; where they
# overlap, they count once. The H is a layer of the pad, so the pad's pixels are picked
# out once for both.
FEATURES = (
    (PAD_RECT, ((PAD, (PAD_RECT,)), (PAD_MARK, PAD_MARK_RECTS))),
    *((rect, ((marker_color, (rect,)),)) for rect, marker_color in MARKERS),
)

# Ground this far away is about two thirds haze.
HAZE_DISTANCE_M = 2500.0
# The camera's height above the ground when the drone sits on it, as in the headset's
# stand-in (StandInCamera.MinHeightM).
MIN_HEIGHT_M = 0.3
# Rays closer to the horizon than this count as sky. They meet the ground so far away that
# the haze hides it anyway, and the numbers would grow without bound.
MIN_DOWN = 1e-4
# The smallest patch of ground a pixel can cover, so nothing divides by zero.
MIN_FOOTPRINT_M = 1e-3


@dataclass(frozen=True)
class View:
    """The camera: the picture size in pixels and how wide an angle it sees."""

    width: int
    height: int
    fov_h_rad: float

    def __post_init__(self) -> None:
        if not (16 <= self.width <= 4096 and 16 <= self.height <= 4096):
            raise ValueError("The picture is 16 to 4096 pixels wide and high.")
        if not 0 < self.fov_h_rad < math.pi:
            raise ValueError(
                "The field of view is more than 0 and less than 180 degrees."
            )

    @property
    def focal_px(self) -> float:
        """How many pixels one unit of sideways offset is, one unit in front of the camera."""
        return (self.width / 2) / math.tan(self.fov_h_rad / 2)

    @property
    def fov_v_rad(self) -> float:
        return 2 * math.atan((self.height / 2) / self.focal_px)


@dataclass(frozen=True)
class Pose:
    """Where the camera is and where it points. Angles in radians."""

    north_m: float  # from home
    east_m: float  # from home
    height_m: float  # above the ground
    yaw_rad: float  # clockwise from north
    pitch_rad: float  # up from the horizon
    roll_rad: float  # right side down


def rotation(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """Turns a direction from the camera's own axes (forward, right, down) to north, east,
    down: roll first, then pitch, then yaw, the usual order for aircraft angles."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    return np.array(
        [
            [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr],
        ]
    )


@lru_cache(maxsize=8)
def _pixel_rays(view: View) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For a camera that points north and level, pixel (row, col) looks along (1, y, z):
    y metres right and z metres down for each metre forward. y only depends on the column
    and z only on the row. Also returns the length of (1, y, z) for every pixel."""
    f = view.focal_px
    y = ((np.arange(view.width) + 0.5 - view.width / 2) / f).astype(np.float32)
    z = ((np.arange(view.height) + 0.5 - view.height / 2) / f).astype(np.float32)
    length = np.sqrt(1.0 + y[None, :] ** 2 + z[:, None] ** 2).astype(np.float32)
    for array in (y, z, length):
        array.setflags(write=False)
    return y, z, length


def _lines(
    x: np.ndarray, footprint: np.ndarray, period: float, width: float
) -> np.ndarray:
    """How much of each pixel is covered by lines `width` metres wide every `period` metres
    (centred on 0, period, 2 period, ...), for a pixel that covers `footprint` metres around
    position x. Exact for a box filter: the share of [x - footprint/2, x + footprint/2] that
    lies on a line. Up close that is 0 or 1; far away it tends to width / period."""
    f = np.maximum(footprint, MIN_FOOTPRINT_M)
    share = width / period

    def covered_up_to(v: np.ndarray) -> np.ndarray:
        # Line length from 0 up to v, counted in periods.
        whole = np.floor(v)
        return whole * share + np.minimum(v - whole, share)

    start = (x + (width - f) / 2) / period
    end = start + f / period
    return (covered_up_to(end) - covered_up_to(start)) * (period / f)


def _span(x: np.ndarray, footprint: np.ndarray, low: float, high: float) -> np.ndarray:
    """How much of each pixel lies between low and high, like `_lines` for one stripe."""
    f = np.maximum(footprint, MIN_FOOTPRINT_M)
    half = f / 2
    return (np.clip(x + half, low, high) - np.clip(x - half, low, high)) / f


def _rect(n, fn, e, fe, rect) -> np.ndarray:
    north_from, north_to, east_from, east_to = rect
    return _span(n, fn, north_from, north_to) * _span(e, fe, east_from, east_to)


def _either(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Coverage by a or b: what is left after neither covers it."""
    return a + b - a * b


def _draw_features(color, ground, wn, we, fn, fe) -> None:
    """Draws the pad and the markers into `color`, which is (3, rows, width). Each covers a
    small box of ground, so only the pixels whose patch of ground reaches into a box are
    worked out, and a box this band does not see at all is skipped."""
    # Half of each pixel's patch, the same size `_span` uses.
    hn = np.maximum(fn, MIN_FOOTPRINT_M) / 2
    he = np.maximum(fe, MIN_FOOTPRINT_M) / 2
    n_lo, n_hi, e_lo, e_hi = wn - hn, wn + hn, we - he, we + he
    # The ground this band sees, north and east.
    seen_n = (
        np.min(n_lo, where=ground, initial=np.inf),
        np.max(n_hi, where=ground, initial=-np.inf),
    )
    seen_e = (
        np.min(e_lo, where=ground, initial=np.inf),
        np.max(e_hi, where=ground, initial=-np.inf),
    )
    for (north_from, north_to, east_from, east_to), layers in FEATURES:
        if not (
            seen_n[0] < north_to
            and seen_n[1] > north_from
            and seen_e[0] < east_to
            and seen_e[1] > east_from
        ):
            continue
        hit = (
            ground
            & (n_hi > north_from)
            & (n_lo < north_to)
            & (e_hi > east_from)
            & (e_lo < east_to)
        )
        rows, cols = np.nonzero(hit)
        if rows.size == 0:
            continue
        n, e = wn[rows, cols], we[rows, cols]
        cn, ce = fn[rows, cols], fe[rows, cols]
        part = color[:, rows, cols]
        for layer_color, rects in layers:
            cover = _rect(n, cn, e, ce, rects[0])
            for rect in rects[1:]:
                cover = np.maximum(cover, _rect(n, cn, e, ce, rect))
            part += (layer_color[:, :, 0] - part) * cover
        color[:, rows, cols] = part


def _to_rgb(color: np.ndarray) -> np.ndarray:
    """Colour planes, (3, rows, width) floats from 0 to 1, as (rows, width, 3) bytes."""
    rgb = np.clip(color * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(np.moveaxis(rgb, 0, -1))


def draw_band(view: View, pose: Pose, rows: slice) -> np.ndarray:
    """Draws rows `rows` of the picture as an (rows, width, 3) uint8 RGB array."""
    y, z, length = _pixel_rays(view)
    z = z[rows]
    length = length[rows]
    r = rotation(pose.yaw_rad, pose.pitch_rad, pose.roll_rad).astype(np.float32)

    # The ray of every pixel, R @ (1, y, z), in north, east, down. Each component is a
    # column (it depends on z) plus a row (it depends on y).
    ray_n = (r[0, 0] + r[0, 2] * z)[:, None] + (r[0, 1] * y)[None, :]
    ray_e = (r[1, 0] + r[1, 2] * z)[:, None] + (r[1, 1] * y)[None, :]
    ray_d = (r[2, 0] + r[2, 2] * z)[:, None] + (r[2, 1] * y)[None, :]
    ground = ray_d > MIN_DOWN * length
    # How far up each ray points, 0 to 1 (the sine of its angle above the horizon).
    up = np.minimum(np.maximum(-ray_d, 0.0) / length, 1.0)
    # The sky: haze at the horizon, deeper blue higher up.
    sky = HAZE + (ZENITH - HAZE) * np.sqrt(up)
    if not ground.any():
        return _to_rgb(sky)  # only sky in this band: no ground to work out
    # Sky pixels get a small positive "down" too, so the numbers stay finite. Their ground
    # colour is thrown away at the end.
    ray_d = np.maximum(ray_d, MIN_DOWN)

    height = max(float(pose.height_m), MIN_HEIGHT_M)
    k = height / ray_d  # how many (1, y, z) steps the ray takes to reach the ground
    dn = ray_n * k  # where it meets the ground, metres north of the drone
    de = ray_e * k  # and metres east
    distance = length * k

    # How far that ground point moves for one pixel to the right plus one pixel down, like a
    # shader's fwidth(). It is the derivative of height * ray / ray_down, worked out by hand.
    s = k / (view.focal_px * ray_d)
    fn = (
        np.abs(r[0, 1] * ray_d - ray_n * r[2, 1])
        + np.abs(r[0, 2] * ray_d - ray_n * r[2, 2])
    ) * s
    fe = (
        np.abs(r[1, 1] * ray_d - ray_e * r[2, 1])
        + np.abs(r[1, 2] * ray_d - ray_e * r[2, 2])
    ) * s

    # The grid repeats every 100 m, so it only needs the drone's place within one tile. That
    # keeps the numbers small, and float32 exact enough, however far the drone flies.
    gn = np.float32(pose.north_m % MAJOR_PERIOD_M) + dn
    ge = np.float32(pose.east_m % MAJOR_PERIOD_M) + de
    minor = _either(
        _lines(gn, fn, MINOR_PERIOD_M, MINOR_WIDTH_M),
        _lines(ge, fe, MINOR_PERIOD_M, MINOR_WIDTH_M),
    )
    major = _either(
        _lines(gn, fn, MAJOR_PERIOD_M, MAJOR_WIDTH_M),
        _lines(ge, fe, MAJOR_PERIOD_M, MAJOR_WIDTH_M),
    )
    color = GROUND + (GRID_MINOR - GROUND) * minor
    color += (GRID_MAJOR - color) * major

    # The pad and the markers, in metres from home.
    wn = np.float32(pose.north_m) + dn
    we = np.float32(pose.east_m) + de
    _draw_features(color, ground, wn, we, fn, fe)

    haze = 1.0 - np.exp(-distance / HAZE_DISTANCE_M)
    color += (HAZE - color) * haze
    return _to_rgb(np.where(ground, color, sky))


def horizon_row(
    view: View, pitch_rad: float, column: float | None = None, roll_rad: float = 0.0
) -> float:
    """Where the horizon crosses a column of the picture, in pixels from the top (the centre
    column by default). For tests and checks: rows below it show the ground."""
    col = view.width / 2 if column is None else column
    y = (col - view.width / 2) / view.focal_px
    r = rotation(0.0, pitch_rad, roll_rad)
    # The ray (1, y, z) is level when its down component is 0: r20 + r21 y + r22 z = 0.
    z = -(r[2, 0] + r[2, 1] * y) / r[2, 2]
    return view.height / 2 + z * view.focal_px


# Two threads draw a picture in well under 1/30 s, and use less processor time in all
# than more threads would (docs/video.md has the measurements).
DEFAULT_THREADS = 2
# Each thread gets two bands. A band of sky alone is quick (it has no ground to work out),
# so the slow ground bands spread over the threads.
BANDS_PER_THREAD = 2


class Renderer:
    """Draws whole pictures, splitting them into bands that threads draw at the same time."""

    def __init__(self, view: View, threads: int | None = None) -> None:
        self.view = view
        count = (
            threads
            if threads is not None
            else min(DEFAULT_THREADS, os.cpu_count() or 1)
        )
        self._threads = max(1, count)
        bands = self._threads * BANDS_PER_THREAD
        bounds = np.linspace(0, view.height, bands + 1).round().astype(int)
        self._bands = [slice(a, b) for a, b in itertools.pairwise(bounds) if b > a]
        self._pool = (
            ThreadPoolExecutor(self._threads, thread_name_prefix="render")
            if self._threads > 1
            else None
        )

    def draw(self, pose: Pose) -> np.ndarray:
        """The picture as an (height, width, 3) uint8 RGB array."""
        if self._pool is None:
            parts = [draw_band(self.view, pose, rows) for rows in self._bands]
        else:
            parts = list(
                self._pool.map(
                    lambda rows: draw_band(self.view, pose, rows), self._bands
                )
            )
        return np.concatenate(parts, axis=0)

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
