"""fly-look: the arrow keys as a stand-in head tracker, with no keyboard and no bridge."""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from fly_controls import look
from fly_controls.look import Head, decode_keys, decode_windows_keys, describe, run
from fly_controls.packets import HeadWriter

SCHEMA = Path(__file__).parents[3] / "interfaces" / "head.schema.json"
STEP = math.radians(5)


def validator() -> Draft202012Validator:
    with open(SCHEMA, encoding="utf-8") as f:
        return Draft202012Validator(json.load(f))


def test_terminal_keys():
    assert decode_keys("\x1b[A\x1b[B\x1b[C\x1b[D") == ["up", "down", "right", "left"]
    assert decode_keys("\x1bOA\x1bOD") == ["up", "left"]  # another terminal mode
    assert decode_keys(" cCqQ") == ["center"] * 3 + ["quit"] * 2
    assert decode_keys("x\x1b[Z7\x1b") == []  # other keys, and a cut-off escape


def test_windows_keys():
    chars = ["\xe0", "H", "\x00", "K", "\xe0", "M", "\x00", "P", " ", "q", "\xe0", "S"]
    assert decode_windows_keys(chars) == [
        "up",
        "left",
        "right",
        "down",
        "center",
        "quit",
    ]


def test_the_head_turns_in_steps_and_stops_at_the_limits():
    head = Head()
    for _ in range(7):
        head.press("right", STEP)
    head.press("down", STEP)
    assert (math.degrees(head.yaw), math.degrees(head.pitch)) == pytest.approx((35, -5))
    for _ in range(100):
        head.press("left", STEP)
        head.press("up", STEP)
    assert (head.yaw, head.pitch) == (-math.pi, math.pi / 2)
    head.press("center", STEP)
    assert (head.yaw, head.pitch) == (0.0, 0.0)


def test_where_the_head_looks_in_words():
    assert describe(Head()) == "straight ahead"
    assert describe(Head(math.radians(35), math.radians(-20))) == "35° right, 20° down"
    assert describe(Head(math.radians(-10), 0.0)) == "10° left"
    assert describe(Head(0.0, math.radians(15))) == "15° up"


def run_with(key_presses, ticks=None):
    """Run the loop with a fake clock. key_presses[i] are the keys read at tick i."""
    sent, shown = [], []
    state = {"tick": 0, "now": 0.0}

    def keys():
        i = state["tick"]
        state["tick"] += 1
        return key_presses[i] if i < len(key_presses) else []

    def sleep(seconds):
        state["now"] += seconds

    head = run(
        keys,
        lambda data: sent.append(json.loads(data)),
        should_stop=lambda: ticks is not None and state["tick"] >= ticks,
        clock=lambda: state["now"],
        sleep=sleep,
        show=shown.append,
        writer=HeadWriter("test"),
    )
    return head, sent, shown, state["now"]


def test_the_loop_sends_where_the_head_looks_50_times_per_second():
    presses = [["right"], ["right", "down"]] + [[]] * 48
    _, sent, shown, elapsed = run_with(presses, ticks=50)
    assert [p["state"] for p in sent] == ["active"] * 50 + ["stopped"] * 3
    assert elapsed == pytest.approx(1.0)
    assert sent[0]["yaw_rad"] == pytest.approx(STEP)
    assert (sent[-4]["yaw_rad"], sent[-4]["pitch_rad"]) == pytest.approx(
        (2 * STEP, -STEP)
    )
    assert shown == ["5° right", "10° right, 5° down"]
    assert [p["sequence"] for p in sent] == list(range(53))
    v = validator()
    for packet in sent:
        assert list(v.iter_errors(packet)) == []
    assert sent[-1]["detail"] == "fly-look stopped."


def test_q_quits_and_says_goodbye():
    head, sent, _, _ = run_with([["left"], ["quit"], ["right"]])
    assert [p["state"] for p in sent] == ["active", "stopped", "stopped", "stopped"]
    assert head.yaw == pytest.approx(-STEP)


def test_the_goodbye_is_sent_even_after_ctrl_c():
    sent = []

    def keys():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(keys, lambda data: sent.append(json.loads(data)), should_stop=lambda: False)
    assert [p["state"] for p in sent] == ["stopped"] * 3


@pytest.mark.skipif(os.name == "nt", reason="termios is for macOS and Linux")
def test_keys_from_a_real_terminal_one_at_a_time():
    import pty
    import termios

    controller, terminal = pty.openpty()
    try:
        # Line editing, echo and Ctrl+C. (macOS also keeps a PENDIN status bit in
        # these flags, which its kernel sets by itself, so it is left out.)
        modes = termios.ICANON | termios.ECHO | termios.ISIG
        before = termios.tcgetattr(terminal)[3] & modes
        keys = look.PosixKeys(terminal)
        during = termios.tcgetattr(terminal)[3]
        assert not during & termios.ICANON  # keys arrive without Enter
        assert during & termios.ISIG  # Ctrl+C still stops
        os.write(controller, b"\x1b[C\x1b[A q")
        assert keys() == ["right", "up", "center", "quit"]
        assert keys() == []
        keys.close()
        assert termios.tcgetattr(terminal)[3] & modes == before  # put back
    finally:
        os.close(controller)
        os.close(terminal)


def test_settings():
    args = look.parse_args([], env={})
    assert (args.bridge, args.step) == (("127.0.0.1", 8767), 5.0)
    args = look.parse_args(["--step", "2"], env={"FLY_HEAD_ADDR": "10.0.0.2:9002"})
    assert (args.bridge, args.step) == (("10.0.0.2", 9002), 2.0)


@pytest.mark.parametrize(
    "argv", [["--step", "0"], ["--step", "90"], ["--bridge", "8767"]]
)
def test_bad_settings_are_refused(argv):
    with pytest.raises(SystemExit):
        look.parse_args(argv, env={})


def test_without_a_terminal_it_says_so(monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert look.main([]) == 2
    assert "run it in a terminal" in capsys.readouterr().out
