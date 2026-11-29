# ground/controls

`fly-controls` reads the cockpit joystick, throttle and pedals, and sends their positions to the bridge 50 times per second. The bridge passes them to the simulator as RC overrides (M6). **SITL only**: the bridge sends stick input only to a confirmed simulator, and on the real aircraft it does not even listen for it. On the real aircraft, cockpit stick input will go through the safety pilot's radio trainer port, which needs its own design review first.

```text
USB joystick, throttle, pedals
        │
        ▼
fly-controls (on your computer)  ──UDP 8766──▶  ground/bridge  ──RC override──▶  SITL
```

It runs on your computer, not in Docker, because Docker Desktop on a Mac cannot pass USB devices into a container.

## How it reads the devices

fly-controls uses [pygame-ce](https://pyga.me/) 2.5.8, which bundles SDL 2.32. SDL is the library most PC games use for joysticks. It shows every USB joystick, throttle, set of pedals or gamepad the same way: numbered axes from -1 to 1, and buttons. It also says when a device is plugged in or unplugged, which the failsafe needs. pygame-ce ships ready-made packages for macOS (Intel and Apple Silicon), Windows and Linux, so `uv` installs it with nothing to compile. fly-controls opens no window.

The other choice was hidapi, which reads raw USB HID reports. Every device model sends its own report layout, so we would decode each one ourselves. SDL already does that.

## Set it up

You need [uv](https://docs.astral.sh/uv/). The first `uv run` creates `.venv` here with Python 3.12 and the exact package versions in `uv.lock`.

1. Plug in the devices and list them:

   ```bash
   cd ground/controls
   uv run fly-controls --list
   ```

   ```text
   Logitech Extreme 3D Pro: 4 axes, 12 buttons
   Thrustmaster T.Flight Rudder Pedals: 3 axes, 0 buttons
   ```

2. Copy the example controls file. Git ignores `controls.toml`, because each cockpit has its own devices.

   ```bash
   cp controls.example.toml controls.toml
   ```

3. Find each axis. Run the monitor, move one stick, lever or pedal at a time, and watch which axis number changes:

   ```bash
   uv run fly-controls --monitor
   ```

   ```text
   Move each stick, lever and pedal to see its axis number. Ctrl+C stops.
   Logitech Extreme 3D Pro: 4 axes, 12 buttons
     axes     0: +0.62  1: -0.01  2: +0.00  3: +1.00
     pressed  (none)
   ```

4. Fill in `controls.toml`: one `[channels.N]` table per RC channel. ArduPilot's channels are 1 roll, 2 pitch, 3 throttle, 4 yaw.

   | Key | Meaning |
   |---|---|
   | `device` | Any part of the name that `--list` shows, for example `"Extreme 3D"`. Upper and lower case do not matter. |
   | `axis` | The axis number from `--monitor`. A stick channel. |
   | `button` | A button number instead of an axis: pressed is 2000, released 1000. A switch channel, for example for `RC7_OPTION` in ArduPilot. |
   | `invert` | `true` turns the axis around (or the button: pressed 1000). |
   | `deadband` | 0 to 0.5. A zone around the center that reads exactly 0, so a stick at rest does not make the plane drift. |
   | `expo` | 0 to 1. Less movement near the center for fine control, full movement at the ends. |

   Check the directions with `--monitor`. Stick right, stick back and right pedal should read positive. The throttle should read +1 at the back, then `invert = true` makes the back the bottom (1000). If one reads the other way, set `invert = true` for it, or take it out.

## Fly

1. Start the simulator, the bridge and the display: `docker compose up` (repo root).
2. In QGroundControl, **Settings** > **Fly View**: turn **Virtual Joystick** off, so only one program sends stick input.
3. Start fly-controls:

   ```bash
   cd ground/controls
   uv run fly-controls
   ```

   ```text
   Sending to the bridge at 127.0.0.1:8766. Ctrl+C stops.
   Sticks active: sending to the bridge.
   ```

   The cockpit display shows a green STICKS pill next to ARMED.
4. Throttle lever all the way back. In QGroundControl, switch to **QHover** and arm ([sim/README.md](../../sim/README.md), "Fly with the cockpit controls").
5. Throttle past the middle climbs, the middle holds altitude. The stick rolls and pitches, the pedals turn.

Ctrl+C stops fly-controls. It tells the bridge, which gives control back to the radio at once:

```text
Stopped. The bridge gave control back to the radio.
```

## Failsafe

fly-controls sends a packet 50 times per second, always with every configured device:

- **A device is unplugged**: the next packet is a failsafe (`Unplugged: Extreme 3D`), never half a set of controls. The bridge gives control back to the radio at once, and the display shows CONTROLS LOST with the reason. Plug it back in and the sticks work again.
- **fly-controls stops** (Ctrl+C, or the terminal closes): it sends "stopped" three times, in case UDP drops one.
- **fly-controls hangs or crashes**: the bridge hears nothing for 0.5 s and gives control back by itself.

In the simulator, "the radio" is the simulator's own sticks: throttle at the bottom, the rest centered. In QHover the plane levels its wings, then sinks and lands.

## Settings

| Option | Environment variable | Default | Meaning |
|---|---|---|---|
| `--config` | `FLY_CONTROLS_CONFIG` | `controls.toml` | The controls file |
| `--bridge` | `FLY_CONTROLS_ADDR` | `127.0.0.1:8766` | The bridge's controls port, as host:port |
| `--list` | | | List the connected devices, then exit |
| `--monitor` | | | Show live axis and button values until Ctrl+C |

The packet format is in [interfaces/controls.schema.json](../../interfaces/controls.schema.json), explained in [interfaces/README.md](../../interfaces/README.md).

## Checks

```bash
uv run ruff check
uv run ruff format --check
uv run pytest
```

The tests need no joystick and no simulator. Pretend devices check the shaping (deadband, expo, PWM), the controls file and its error messages, reading devices, the failsafe when a device is unplugged and comes back, the packets against the schema, the 50 per second loop, and the "stopped" packets on Ctrl+C. One test starts the real pygame-ce backend with no devices. CI runs them in the `Controls (Python)` job.

`ground/bridge/tests/test_live_controls.py` checks the whole path on a running stack: packets like fly-controls sends go to the bridge, and the simulator's own RC channels show the sticks, then the release.

## Files

| File | What it does |
|---|---|
| `src/fly_controls/main.py` | `fly-controls`: settings, `--list`, `--monitor`, the send loop |
| `src/fly_controls/devices.py` | Devices through pygame-ce, with plug and unplug |
| `src/fly_controls/config.py` | Reads and checks the controls file |
| `src/fly_controls/reader.py` | Devices to RC channel values, and the failsafe |
| `src/fly_controls/shaping.py` | Invert, deadband, expo, and PWM |
| `src/fly_controls/packets.py` | The packets for the bridge |
| `controls.example.toml` | The layout to copy to `controls.toml` |
| `tests/` | The tests |

## Troubleshooting

- **`No controls file at controls.toml`**: copy `controls.example.toml` to `controls.toml` and fill it in.
- **`No devices found`**: plug the devices in, then run `--list` again.
- **`Failsafe: Not found: Joystick`**: no connected device has that text in its name. Use part of a name that `--list` shows.
- **`Failsafe: Extreme 3D has no axis 6 (channel 1)`**: that device has fewer axes. `--monitor` shows its axis numbers.
- **The stick moves the plane the wrong way**: set `invert = true` for that channel (or take it out).
- **Arming fails with "Throttle (RC3) is not neutral"**: pull the throttle lever all the way back. If it is back already, the throttle channel needs `invert` changed: `--monitor` should show +1 at the back.
- **fly-controls says "Sticks active" but the display shows no STICKS**: the bridge does not get the packets. Check that it runs (`docker compose ps`) with `FLY_SOURCE: sitl`, and that `docker compose ps` lists `127.0.0.1:8766->8766/udp` for it.
- **The display shows `CONTROLS LOST` with `Waiting for a confirmed simulator`**: the bridge just connected to the simulator, or lost it. The sticks start working a second or so after the link is back.
