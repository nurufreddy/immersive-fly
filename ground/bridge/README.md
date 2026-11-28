# ground/bridge

Python code on the ground PC that talks MAVLink to the vehicle. Today it has one command, `read-attitude` (milestone M2). In M3 it grows into the telemetry bridge.

## Setup

You need [uv](https://docs.astral.sh/uv/). The first `uv run` creates `.venv` here with Python 3.12 and the exact package versions in `uv.lock`.

## Read the attitude

1. Start the simulator from the repo root: `docker compose up sim`.
2. In another terminal:

   ```bash
   cd ground/bridge
   uv run read-attitude
   ```

3. Fly the plane in QGroundControl ([sim/README.md](../../sim/README.md)). Roll and pitch follow the right stick, yaw follows the left stick sideways, and every mode change prints a line.

Stop it with Ctrl+C.

Output from a simulator flight (shortened):

```text
Connecting to tcp:127.0.0.1:5762
Vehicle: system 1, component 1, MAV_TYPE_FIXED_WING
Mode FBWA, disarmed
roll   -0.1°  pitch   -0.1°  yaw 354.9°
ATTITUDE at 5 Hz: MAV_RESULT_ACCEPTED
roll   -0.1°  pitch   -0.1°  yaw 354.9°
Mode QHOVER, disarmed
Mode QHOVER, armed
...
roll  +11.8°  pitch   +0.0°  yaw 356.1°
roll  +12.7°  pitch   +0.0°  yaw 356.2°
```

`MAV_TYPE_FIXED_WING` is expected: ArduPlane reports the quadplane as a fixed wing.

| Option | Default | Meaning |
|---|---|---|
| `--url` | `tcp:127.0.0.1:5762` | MAVLink connection. 5762 is the SITL port for the bridge. |
| `--rate` | `5` | ATTITUDE messages per second to ask for, at most 50 |
| `--count` | none | Stop after this many attitude lines |

If the simulator stops, the reader prints one line, tries again every 2 seconds, and carries on when the simulator is back.

## What it sends

One command: `MAV_CMD_SET_MESSAGE_INTERVAL`, asking for ATTITUDE at `--rate`. ArduPilot applies it to the link it came in on, so QGroundControl's link is not affected. Without it, SITL sends ATTITUDE on port 5762 only about once per second.

ArduPilot forgets the request when it restarts. The reader asks again on every new connection, when ATTITUDE stops for 3 seconds, and when the vehicle clock jumps back (a restart on a link that stayed up).

It sends no flight commands. It uses MAVLink system ID 254. QGroundControl uses 255, and ArduPilot only takes stick input from 255 (`MAV_GCS_SYSID`).

## Angles

MAVLink sends angles in radians. The code keeps radians and converts to degrees only for display.

| Angle | Range shown | Positive means |
|---|---|---|
| roll | -180 to 180 | right wing down |
| pitch | -90 to 90 | nose up |
| yaw | 0 to 360 | clockwise from north |

MAVLink sends yaw from -180 to 180 degrees (as radians). The reader wraps it to 0 to 360 like a compass, so -10 becomes 350.

## Tests and checks

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

CI runs the same three commands. The tests need no simulator.

## Layout

| Path | Contents |
|---|---|
| `src/fly_bridge/attitude.py` | Radians to degrees, yaw wrapped to 0 to 360 |
| `src/fly_bridge/flight_mode.py` | Flight mode and armed state from a HEARTBEAT |
| `src/fly_bridge/read_attitude.py` | The `read-attitude` command |
| `tests/` | Unit tests |

## Troubleshooting

- **Nothing after "Connecting to tcp:127.0.0.1:5762"**: the simulator is not running, or another program already uses port 5762. Each SITL port serves one client at a time. Try `--url tcp:127.0.0.1:5763`.
- **"Connection problem ... Trying again in 2 s."**: the simulator stopped or is restarting. The reader reconnects when it is back.
- **Ctrl+C does nothing**: you started it in the background with `&`. Run it in the foreground, or stop it with `kill`.
