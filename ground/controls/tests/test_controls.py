"""fly-controls with fake devices: shaping, the controls file, reading, failsafe, packets."""

from __future__ import annotations

import io
import json
import socket
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from fly_controls.config import (
    AxisInput,
    ButtonInput,
    ConfigError,
    load_config,
    parse_config,
)
from fly_controls.devices import PygameBackend
from fly_controls.main import (
    UdpSender,
    describe,
    list_devices,
    monitor,
    parse_args,
    run,
)
from fly_controls.packets import PacketWriter, encode
from fly_controls.reader import NO_CHANNELS, ControlsReader
from fly_controls.shaping import deadband, expo, shape, to_pwm

HERE = Path(__file__).parent
PROJECT = HERE.parent
SCHEMA = PROJECT.parents[1] / "interfaces" / "controls.schema.json"


class FakeDevice:
    def __init__(
        self, name: str, axes=(0.0, 0.0, 0.0, 0.0), buttons=(False, False)
    ) -> None:
        self.name = name
        self.axes = list(axes)
        self.buttons = list(buttons)

    def axis_count(self) -> int:
        return len(self.axes)

    def button_count(self) -> int:
        return len(self.buttons)

    def axis(self, index: int) -> float:
        return self.axes[index]

    def button(self, index: int) -> bool:
        return self.buttons[index]


class FakeBackend:
    def __init__(self, *devices) -> None:
        self.connected = list(devices)
        self.updates = 0
        self.closed = False

    def update(self) -> None:
        self.updates += 1

    def devices(self):
        return list(self.connected)

    def close(self) -> None:
        self.closed = True


def validator() -> Draft202012Validator:
    with open(SCHEMA, encoding="utf-8") as f:
        return Draft202012Validator(json.load(f))


STICK = "Logitech Extreme 3D Pro"
PEDALS = "Thrustmaster T.Flight Rudder Pedals"
INPUTS = {
    1: AxisInput("extreme 3d", 0),
    2: AxisInput("Extreme 3D", 1),
    3: AxisInput("Extreme 3D", 3, invert=True),
    4: AxisInput("Rudder Pedals", 2),
    7: ButtonInput("Extreme 3D", 0),
}


# Shaping


def test_deadband_reads_zero_inside_and_has_no_jump_at_the_edge():
    assert deadband(0.04, 0.05) == 0.0
    assert deadband(-0.05, 0.05) == 0.0
    assert deadband(0.0501, 0.05) == pytest.approx(0.0001 / 0.95)
    assert deadband(1.0, 0.05) == 1.0
    assert deadband(-1.0, 0.05) == -1.0
    assert deadband(0.3, 0.0) == 0.3


def test_expo_keeps_the_ends_and_softens_the_middle():
    for value in (-1.0, 0.0, 1.0):
        assert expo(value, 0.5) == value
    assert abs(expo(0.2, 0.5)) < 0.2
    assert expo(0.2, 0.0) == 0.2


def test_shape_limits_inverts_and_ignores_bad_numbers():
    assert shape(1.5) == 1.0
    assert shape(-2.0) == -1.0
    assert shape(0.5, invert=True) == -0.5
    assert shape(float("nan")) == 0.0


def test_pwm():
    assert to_pwm(-1.0) == 1000
    assert to_pwm(0.0) == 1500
    assert to_pwm(1.0) == 2000
    assert to_pwm(0.5) == 1750
    assert to_pwm(3.0) == 2000


# The controls file


def test_the_example_file_is_valid():
    inputs = load_config(PROJECT / "controls.example.toml")
    assert sorted(inputs) == [1, 2, 3, 4]
    assert inputs[2] == AxisInput("Joystick", 1, False, 0.05, 0.3)
    assert inputs[3].invert is True


def test_a_full_file(tmp_path):
    path = tmp_path / "controls.toml"
    path.write_text(
        '[channels.1]\ndevice = " Stick "\naxis = 0\nexpo = 0.25\n'
        '[channels.8]\ndevice = "Stick"\nbutton = 3\ninvert = true\n'
    )
    assert load_config(path) == {
        1: AxisInput("Stick", 0, False, 0.0, 0.25),
        8: ButtonInput("Stick", 3, True),
    }


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, "no \\[channels.N\\]"),
        ({"channels": {}}, "no \\[channels.N\\]"),
        ({"chanels": {}}, "unknown section"),
        ({"channels": {"9": {"device": "S", "axis": 0}}}, "from 1 to 8"),
        ({"channels": {"x": {"device": "S", "axis": 0}}}, "from 1 to 8"),
        ({"channels": {"1": {"device": "S"}}}, "either axis or button"),
        (
            {"channels": {"1": {"device": "S", "axis": 0, "button": 0}}},
            "either axis or button",
        ),
        ({"channels": {"1": {"device": "", "axis": 0}}}, "device must be"),
        ({"channels": {"1": {"device": "S", "axis": -1}}}, "whole number"),
        ({"channels": {"1": {"device": "S", "axis": True}}}, "whole number"),
        ({"channels": {"1": {"device": "S", "axis": 0, "deadband": 0.6}}}, "deadband"),
        ({"channels": {"1": {"device": "S", "axis": 0, "expo": 2}}}, "expo"),
        ({"channels": {"1": {"device": "S", "axis": 0, "invert": "yes"}}}, "invert"),
        ({"channels": {"1": {"device": "S", "button": 0, "expo": 0.2}}}, "unknown key"),
        ({"channels": {"1": {"device": "S", "axis": 0, "speed": 1}}}, "unknown key"),
    ],
)
def test_mistakes_in_the_file_are_explained(data, message):
    with pytest.raises(ConfigError, match=message):
        parse_config(data)


def test_a_missing_file_says_what_to_do(tmp_path):
    with pytest.raises(ConfigError, match="Copy controls.example.toml"):
        load_config(tmp_path / "controls.toml")


def test_a_broken_file_is_explained(tmp_path):
    path = tmp_path / "controls.toml"
    path.write_text("[channels.1\n")
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(path)


# Reading


def test_devices_become_channel_values():
    stick = FakeDevice(STICK, axes=[0.5, 1.0, 0.0, -1.0], buttons=[True, False])
    pedals = FakeDevice(PEDALS, axes=[0.0, 0.0, -0.5])
    reading = ControlsReader(INPUTS).read([stick, pedals])
    assert reading.state == "active"
    # roll right 0.5, pitch pulled fully back (nose up), throttle forward (inverted -1),
    # yaw left 0.5, button pressed on channel 7.
    assert reading.channels == (1750, 2000, 2000, 1250, None, None, 2000, None)
    assert reading.detail is None


def test_a_device_that_was_never_there_is_not_found():
    reading = ControlsReader(INPUTS).read([FakeDevice(STICK)])
    assert reading.state == "failsafe"
    assert reading.channels == NO_CHANNELS
    assert reading.detail == "Not found: Rudder Pedals"


def test_a_device_that_goes_away_is_unplugged_and_comes_back():
    reader = ControlsReader(INPUTS)
    stick, pedals = FakeDevice(STICK), FakeDevice(PEDALS)
    assert reader.read([stick, pedals]).state == "active"
    assert reader.read([pedals]).detail == "Unplugged: extreme 3d"
    assert reader.read([stick, pedals]).state == "active"


def test_a_missing_axis_is_a_failsafe_with_the_reason():
    reading = ControlsReader({1: AxisInput("Stick", 6)}).read([FakeDevice("Stick")])
    assert reading.state == "failsafe"
    assert reading.detail == "Stick has no axis 6 (channel 1)"


def test_the_first_matching_device_is_used():
    first, second = (
        FakeDevice("Gamepad A", axes=[1.0]),
        FakeDevice("Gamepad B", axes=[-1.0]),
    )
    reading = ControlsReader({1: AxisInput("gamepad", 0)}).read([first, second])
    assert reading.channels[0] == 2000


# Packets and the run loop


def test_packets_match_the_schema_and_count_up():
    writer = PacketWriter("abc")
    first = writer.packet(
        "active", (1500, 1500, 1000, 1500, None, None, None, None), None
    )
    second = writer.packet("failsafe", NO_CHANNELS, "Unplugged: Stick")
    third = writer.packet("stopped", NO_CHANNELS, "fly-controls stopped.")
    for packet in (first, second, third):
        assert list(validator().iter_errors(json.loads(encode(packet)))) == []
    assert [p["sequence"] for p in (first, second, third)] == [0, 1, 2]
    assert PacketWriter().session != PacketWriter().session


def run_for(backend, ticks, changes=None, rate_hz=50.0):
    """Run the loop for `ticks` packets with a fake clock. changes[i] runs before tick i."""
    sent, reports = [], []
    state = {"tick": 0, "now": 0.0}

    def send(data: bytes) -> None:
        sent.append(json.loads(data))

    def should_stop() -> bool:
        if state["tick"] >= ticks:
            return True
        if changes and state["tick"] in changes:
            changes[state["tick"]]()
        state["tick"] += 1
        return False

    def sleep(seconds: float) -> None:
        state["now"] += seconds

    run(
        backend,
        ControlsReader({1: AxisInput("Stick", 0), 3: AxisInput("Stick", 1)}),
        send,
        should_stop=should_stop,
        rate_hz=rate_hz,
        clock=lambda: state["now"],
        sleep=sleep,
        report=reports.append,
        writer=PacketWriter("test"),
    )
    return sent, reports, state["now"]


def test_the_loop_sends_every_tick_and_says_goodbye():
    sent, reports, elapsed = run_for(FakeBackend(FakeDevice("Stick")), ticks=50)
    assert [p["state"] for p in sent] == ["active"] * 50 + ["stopped"] * 3
    assert elapsed == pytest.approx(1.0)  # 50 packets per second
    assert reports == ["Sticks active: sending to the bridge."]
    for packet in sent:
        assert list(validator().iter_errors(packet)) == []


def test_unplugging_sends_a_failsafe_at_once():
    stick = FakeDevice("Stick")
    backend = FakeBackend(stick)
    sent, reports, _ = run_for(
        backend, ticks=4, changes={2: lambda: backend.connected.remove(stick)}
    )
    assert [p["state"] for p in sent[:4]] == [
        "active",
        "active",
        "failsafe",
        "failsafe",
    ]
    assert sent[2]["detail"] == "Unplugged: Stick"
    assert (
        reports[-1]
        == "Failsafe: Unplugged: Stick. The bridge gives control back to the radio."
    )


def test_the_goodbye_is_sent_even_after_ctrl_c():
    sent = []

    def stop_with_ctrl_c() -> bool:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(
            FakeBackend(FakeDevice("Stick")),
            ControlsReader({1: AxisInput("Stick", 0)}),
            lambda data: sent.append(json.loads(data)),
            should_stop=stop_with_ctrl_c,
            report=lambda text: None,
        )
    assert [p["state"] for p in sent] == ["stopped"] * 3


def test_packets_reach_a_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(2)
        sender = UdpSender(receiver.getsockname())
        sender(encode(PacketWriter("s").packet("active", NO_CHANNELS, None)))
        sender.close()
        data, _ = receiver.recvfrom(4096)
    assert json.loads(data)["session"] == "s"


# The command line and the helpers for configuring


def test_settings():
    args = parse_args([], env={})
    assert (args.config, args.bridge, args.list, args.monitor) == (
        Path("controls.toml"),
        ("127.0.0.1", 8766),
        False,
        False,
    )
    env = {"FLY_CONTROLS_CONFIG": "cockpit.toml", "FLY_CONTROLS_ADDR": "10.0.0.2:9000"}
    args = parse_args([], env=env)
    assert (args.config, args.bridge) == (Path("cockpit.toml"), ("10.0.0.2", 9000))


@pytest.mark.parametrize(
    "argv", [["--bridge", "8766"], ["--bridge", "host:0"], ["--list", "--monitor"]]
)
def test_bad_settings_are_refused(argv):
    with pytest.raises(SystemExit):
        parse_args(argv, env={})


def test_list_and_monitor_show_axes_and_buttons(capsys):
    stick = FakeDevice("Stick", axes=[0.25, -1.0], buttons=[False, True])
    assert describe(stick) == ["Stick: 2 axes, 2 buttons"]
    assert describe(stick, live=True)[1:] == [
        "  axes     0: +0.25  1: -1.00",
        "  pressed  1",
    ]
    list_devices(FakeBackend(stick))
    assert capsys.readouterr().out == "Stick: 2 axes, 2 buttons\n"
    list_devices(FakeBackend())
    assert "No devices found" in capsys.readouterr().out

    out = io.StringIO()
    ticks = iter([False, False, True])
    monitor(
        FakeBackend(stick),
        should_stop=lambda: next(ticks),
        sleep=lambda s: None,
        out=out,
    )
    text = out.getvalue()
    assert text.count("Stick: 2 axes, 2 buttons") == 2
    assert "\033[3F\033[J" in text  # the second drawing replaces the first


def test_the_real_backend_starts_with_no_devices_and_no_window():
    backend = PygameBackend()
    try:
        backend.update()
        assert all(isinstance(d.name, str) for d in backend.devices())
    finally:
        backend.close()
