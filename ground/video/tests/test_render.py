import math

import numpy as np
import pytest

from fly_video.render import (
    MINOR_PERIOD_M,
    MINOR_WIDTH_M,
    Pose,
    Renderer,
    View,
    _lines,
    _span,
    draw_band,
    horizon_row,
    rotation,
)

VIEW = View(960, 540, math.radians(64))


def draw(pose: Pose, view: View = VIEW) -> np.ndarray:
    return draw_band(view, pose, slice(0, view.height))


def pose(**kw) -> Pose:
    values = {
        "north_m": 0.0,
        "east_m": 0.0,
        "height_m": 100.0,
        "yaw_rad": 0.0,
        "pitch_rad": 0.0,
        "roll_rad": 0.0,
    }
    values.update(kw)
    return Pose(**values)


def is_sky(pixel) -> bool:
    r, g, b = (int(c) for c in pixel)
    return b > g > r  # every sky colour is bluer than it is green


def is_ground(pixel) -> bool:
    _, g, b = (int(c) for c in pixel)
    return g > b  # the ground and the grid are greener than they are blue


def near(pixel, rgb, tolerance=6) -> bool:
    return all(abs(int(a) - b) <= tolerance for a, b in zip(pixel, rgb, strict=True))


def test_view_checks_its_numbers():
    with pytest.raises(ValueError):
        View(8, 540, 1.0)
    with pytest.raises(ValueError):
        View(960, 5000, 1.0)
    with pytest.raises(ValueError):
        View(960, 540, 0.0)
    with pytest.raises(ValueError):
        View(960, 540, math.pi)
    assert VIEW.focal_px == pytest.approx(480 / math.tan(math.radians(32)))
    assert math.degrees(VIEW.fov_v_rad) == pytest.approx(38.7, abs=0.1)


def test_rotation_is_a_proper_rotation_with_aircraft_conventions():
    r = rotation(0.3, -0.4, 0.5)
    assert r @ r.T == pytest.approx(np.eye(3), abs=1e-12)
    assert np.linalg.det(r) == pytest.approx(1.0)
    forward, right = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
    # Yaw 90 degrees: the nose points east.
    assert rotation(math.pi / 2, 0, 0) @ forward == pytest.approx([0, 1, 0], abs=1e-12)
    # Pitch up 30 degrees: the nose points up, which is negative "down".
    expected = [math.cos(math.radians(30)), 0, -0.5]
    assert rotation(0, math.radians(30), 0) @ forward == pytest.approx(expected)
    # Roll right 90 degrees: the right wing points down.
    assert rotation(0, 0, math.pi / 2) @ right == pytest.approx([0, 0, 1], abs=1e-12)


def test_a_picture_is_height_by_width_rgb_bytes():
    image = Renderer(View(160, 90, 1.0), threads=1).draw(pose())
    assert image.shape == (90, 160, 3)
    assert image.dtype == np.uint8


def test_level_camera_sees_sky_above_and_ground_below():
    image = draw(pose())
    assert horizon_row(VIEW, 0.0) == pytest.approx(270)
    assert is_sky(image[0, 480])
    assert is_ground(image[539, 480])


@pytest.mark.parametrize("pitch_deg", [-10.0, 8.0])
def test_the_horizon_moves_with_pitch(pitch_deg):
    pitch = math.radians(pitch_deg)
    row = horizon_row(VIEW, pitch)
    # Pitching down raises the horizon in the picture, pitching up lowers it.
    assert row == pytest.approx(270 + VIEW.focal_px * math.tan(pitch))
    image = draw(pose(pitch_rad=pitch))
    # Right at the horizon, far ground and low sky are both haze, so look 45 rows away.
    assert is_sky(image[int(row) - 45, 480])
    assert is_ground(image[int(row) + 45, 480])


def test_rolling_right_raises_the_horizon_on_the_right():
    roll = math.radians(20)
    left = horizon_row(VIEW, 0.0, column=0.5, roll_rad=roll)
    right = horizon_row(VIEW, 0.0, column=959.5, roll_rad=roll)
    assert right < 270 < left
    image = draw(pose(roll_rad=roll))
    assert is_sky(image[270, 0])
    assert is_ground(image[270, 959])


def test_looking_straight_down_at_home_shows_the_pad_and_its_h():
    image = draw(pose(height_m=50.0, pitch_rad=-math.pi / 2))
    # Straight down, the middle of the picture is home: the H's cross bar.
    assert near(image[270, 480], (240, 240, 234))
    # 6 m east is on the pad but off the H. East is to the right, as on a map.
    column = 480 + round(6 / 50 * VIEW.focal_px)
    assert near(image[270, column], (140, 145, 150))
    # 10 m north and 10 m east is off the pad and between the grid lines: plain ground.
    # North is up in the picture.
    offset = round(10 / 50 * VIEW.focal_px)
    assert near(image[270 - offset, 480 + offset], (77, 90, 58), tolerance=10)
    # The strong grid line through home runs east and west: 20 m east is on it.
    column = 480 + round(20 / 50 * VIEW.focal_px)
    assert near(image[270, column], (181, 191, 156), tolerance=10)


@pytest.mark.parametrize(
    ("yaw_deg", "check"),
    [
        (0, lambda r, g, b: r > g + 80 and r > b + 80),  # north: red
        (90, lambda r, g, b: r > b + 100 and g > b + 80),  # east: yellow
        (180, lambda r, g, b: b > r + 100 and b > g + 60),  # south: blue
        (270, lambda r, g, b: min(r, g, b) > 220),  # west: white
    ],
)
def test_a_coloured_marker_200_m_out_shows_which_way_the_camera_faces(yaw_deg, check):
    # From 100 m up, a marker 200 m away is atan(100 / 200) below the horizon.
    down = -math.atan2(100, 200)
    image = draw(pose(yaw_rad=math.radians(yaw_deg), pitch_rad=down))
    r, g, b = (int(c) for c in image[270, 480])
    assert check(r, g, b), (r, g, b)


@pytest.mark.parametrize(
    "p",
    [
        # On the pad, level: the top bands are only sky, the bottom ones the pad and the H.
        pose(height_m=0.3, yaw_rad=0.2),
        # Looking down at the pad and the grid from 30 m, rolled: no sky at all.
        pose(north_m=-20.0, height_m=30.0, yaw_rad=0.7, pitch_rad=-0.5, roll_rad=0.2),
        # Looking at the north marker from far out, nearly level: huge patches near the
        # horizon.
        pose(north_m=-600.0, height_m=60.0, pitch_rad=-0.08),
    ],
)
def test_pictures_in_bands_match_one_band(p):
    view = View(320, 181, 1.2)  # an odd height, so the bands differ in size
    whole = draw_band(view, p, slice(0, view.height))
    one = Renderer(view, threads=1)
    three = Renderer(view, threads=3)
    try:
        assert np.array_equal(one.draw(p), whole)
        assert np.array_equal(three.draw(p), whole)
    finally:
        one.close()
        three.close()


def test_the_grid_is_the_same_one_tile_further_on():
    # The grid repeats every 100 m. Away from home (no pad, no markers) the picture from
    # one tile further north is the same.
    a = draw(pose(north_m=1000.0, east_m=1000.0, height_m=40.0, pitch_rad=-0.6))
    b = draw(pose(north_m=1100.0, east_m=1000.0, height_m=40.0, pitch_rad=-0.6))
    assert np.abs(a.astype(int) - b.astype(int)).max() <= 1


def test_lines_up_close_are_all_or_nothing():
    tiny = np.full(4, 1e-4)
    half = MINOR_WIDTH_M / 2
    x = np.array([0.0, half - 0.01, half + 0.01, 10.0])
    coverage = _lines(x, tiny, MINOR_PERIOD_M, MINOR_WIDTH_M)
    assert coverage == pytest.approx([1, 1, 0, 0], abs=1e-6)


def test_lines_far_away_average_to_their_share_of_the_ground():
    x = np.array([0.0, 3.3, 7.9])
    huge = np.full(3, 5000.0)
    coverage = _lines(x, huge, MINOR_PERIOD_M, MINOR_WIDTH_M)
    assert coverage == pytest.approx(MINOR_WIDTH_M / MINOR_PERIOD_M, abs=1e-4)


def test_lines_count_the_exact_share_of_a_pixel():
    # A pixel covering 0 to 0.4 m: half of it lies on the line from -0.2 to 0.2.
    coverage = _lines(np.array([0.2]), np.array([0.4]), MINOR_PERIOD_M, MINOR_WIDTH_M)
    assert coverage == pytest.approx([0.5])
    rng = np.random.default_rng(1)
    x = rng.uniform(-500, 500, 1000)
    footprint = rng.uniform(0, 50, 1000)
    coverage = _lines(x, footprint, MINOR_PERIOD_M, MINOR_WIDTH_M)
    assert coverage.min() >= -1e-9
    assert coverage.max() <= 1 + 1e-9


def test_span_is_the_share_between_two_edges():
    assert _span(np.array([0.0]), np.array([2.0]), -0.5, 0.5) == pytest.approx([0.5])
    assert _span(np.array([5.0]), np.array([1.0]), -0.5, 0.5) == pytest.approx([0.0])
