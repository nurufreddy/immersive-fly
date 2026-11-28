# ground/bridge

Python code on the ground PC that talks MAVLink to the vehicle.

| Command | What it does |
|---|---|
| `fly-bridge` | The telemetry bridge (M3). One process owns the link to the vehicle, keeps the latest telemetry, sends it over WebSocket 20 times per second, and logs every MAVLink message. |
| `watch-telemetry` | Prints the bridge's telemetry once per second. |
| `read-attitude` | The M2 reader. Connects straight to the vehicle and prints the mode and attitude. |

You need [uv](https://docs.astral.sh/uv/). The first `uv run` creates `.venv` here with Python 3.12 and the exact package versions in `uv.lock`.

## Run the bridge

The normal way, with Docker, from the repo root:

```bash
docker compose up
```

That starts the simulator and the bridge. The bridge connects to the simulator at `sim:5762` and serves telemetry on `ws://127.0.0.1:8765`. Its log lines:

```text
16:24:37 INFO Source: sitl. Logging to /data/logs/bridge-20261128T162437Z.jsonl
16:24:37 INFO WebSocket telemetry on ws://0.0.0.0:8765
16:24:37 INFO Connected to tcp:sim:5762
16:24:37 INFO Vehicle: system 1, component 1
16:24:37 INFO Vehicle confirmed as a simulator (SIM_SPEEDUP exists).
16:25:47 INFO Link ok | mode QLAND, armed | 1 WebSocket client(s) | log 1.4 MB
```

Check the telemetry in a second terminal:

```bash
cd ground/bridge
uv run watch-telemetry
```

```text
Connected to ws://127.0.0.1:8765
link ok | QHOVER armed | vtol multicopter | roll +0.0° pitch +0.0° | heading 356° | alt 8.6 m | airspeed 0.7 m/s | climb +0.2 m/s | battery -- V --%
```

A `*` after a value means it is stale. When the simulator stops, the line starts with `LINK LOST` within 2 seconds, and the bridge reconnects by itself when the simulator is back. The battery shows `--` because the simulator has no battery monitor.

Stop everything with Ctrl+C, or `docker compose down`.

Without Docker, for development:

```bash
docker compose up sim
cd ground/bridge
uv run fly-bridge --source sitl
```

Its logs then go to `ground/bridge/logs/`, which git ignores.

## Settings

| Option | Environment variable | Default | Meaning |
|---|---|---|---|
| `--source` | `FLY_SOURCE` | none, required | `sitl` or `vehicle`. Goes into every frame, and the sim_only guard uses it. |
| `--url` | `FLY_MAVLINK_URL` | `tcp:127.0.0.1:5762` | MAVLink connection. Compose sets `tcp:sim:5762`. |
| `--ws-host` | `FLY_WS_HOST` | `127.0.0.1` | WebSocket address. The Docker image sets `0.0.0.0`. |
| `--ws-port` | `FLY_WS_PORT` | `8765` | WebSocket port |
| `--log-dir` | `FLY_LOG_DIR` | `./logs` | Log folder. The Docker image sets `/data/logs`. |

## What the bridge does

1. Connects to the vehicle, and reconnects every 2 seconds when the link drops.
2. Follows the first ArduPilot autopilot that sends a HEARTBEAT (system 1, component 1 in SITL). Messages from other senders are logged but not used.
3. Asks for ATTITUDE at 20 Hz, VFR_HUD and GLOBAL_POSITION_INT at 10 Hz, and SYS_STATUS and EXTENDED_SYS_STATE at 2 Hz, with `MAV_CMD_SET_MESSAGE_INTERVAL`. ArduPilot applies this to the bridge's link only. The bridge asks again whenever the link comes up, after a vehicle restart, and when ATTITUDE stops for 3 seconds.
4. Keeps the telemetry state in SI units ([interfaces/README.md](../../interfaces/README.md)).
5. Sends a frame over WebSocket 20 times per second. A new client gets the latest frame right away. A client that falls more than about 2 seconds behind skips frames until it catches up.
6. Writes every message, in and out, to a JSONL log.
7. Stops cleanly on Ctrl+C or `docker compose stop` (SIGTERM).

The frame format is in [interfaces/telemetry.schema.json](../../interfaces/telemetry.schema.json), explained in [interfaces/README.md](../../interfaces/README.md).

## The sim_only guard

Every message the bridge sends goes through `SimOnlyGuard` (`src/fly_bridge/guard.py`). It uses an allowlist: on a real vehicle, only read-only telemetry requests may pass (`MAV_CMD_SET_MESSAGE_INTERVAL`, `MAV_CMD_REQUEST_MESSAGE`, `PARAM_REQUEST_READ`). Everything else is refused: arm, disarm, mode changes, RC override, MANUAL_CONTROL, takeoff, mission upload, parameter changes, and any message added later.

Flight commands are allowed only when the bridge runs with `--source sitl` **and** the vehicle proves it is a simulator by answering a read of `SIM_SPEEDUP`, a parameter that only ArduPilot SITL has. The proof is checked again every time the link comes up. A refused message raises an error and is logged with `"allowed": false`.

In M3 the bridge sends only telemetry requests. The guard is ready for the controls in M6.

## Logs

The bridge starts a new file every time it starts: `bridge-<UTC start time>.jsonl`, one MAVLink message per line:

```json
{"t_mono":451902.011325,"t_unix":1795882649.357009,"dir":"in","src":[1,1],"type":"HEARTBEAT","fields":{"type":1,"autopilot":3,"base_mode":209,"custom_mode":18,"system_status":3,"mavlink_version":3}}
```

`dir` is `in` (from the vehicle), `out` (sent by the bridge, with `allowed` from the guard) or `event` (connected, disconnected). With SITL that is about 75 messages per second, about 70 MB per hour.

In Docker the logs live in the `bridge-logs` volume:

```bash
docker compose exec bridge ls -l /data/logs      # list them
docker compose cp bridge:/data/logs ./logs       # copy them to ./logs (git ignores it)
```

`docker compose down` keeps the volume. `docker compose down --volumes` deletes the logs.

## MAVLink identity and ports

Our programs use MAVLink system ID 254: component 25 for the bridge, 190 for `read-attitude`. QGroundControl uses 255, and ArduPilot only takes stick input from 255.

Each SITL port serves one client at a time. The bridge uses 5762, QGroundControl 5760, and `read-attitude` now defaults to the spare port 5763, so all three can run together.

## Read the attitude (M2)

```bash
cd ground/bridge
uv run read-attitude
```

It connects to SITL port 5763, asks for ATTITUDE 5 times per second, and prints the flight mode and the attitude in degrees, with yaw from 0 to 360. Options: `--url`, `--rate` (at most 50), `--count`. It sends no flight commands, and reconnects when the simulator restarts.

## Tests and checks

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

The tests need no simulator. `tests/fixtures/sitl_qhover_takeoff.jsonl` is 10 seconds of a real SITL flight (QHOVER, arm, climb to 8.6 m) recorded by the bridge itself: lines from a bridge log, kept to the six message types the bridge uses. The tests replay it and check every frame against the schema.

`tests/test_live.py` checks a running bridge and is skipped otherwise:

```bash
docker compose up -d
FLY_BRIDGE_WS_URL=ws://127.0.0.1:8765 uv run pytest tests/test_live.py -v
```

CI runs it against the bridge and the simulator in Docker, on amd64 and arm64.

## Layout

| Path | Contents |
|---|---|
| `src/fly_bridge/bridge.py` | `fly-bridge`: settings, startup, shutdown, status lines |
| `src/fly_bridge/vehicle_link.py` | The MAVLink link: reading, rate requests, reconnecting |
| `src/fly_bridge/guard.py` | The sim_only guard |
| `src/fly_bridge/telemetry.py` | Telemetry state and frames |
| `src/fly_bridge/server.py` | WebSocket server |
| `src/fly_bridge/jsonl_log.py` | JSONL log writer |
| `src/fly_bridge/records.py` | MAVLink messages as JSON records |
| `src/fly_bridge/link.py` | Opening a MAVLink connection, MAVLink IDs |
| `src/fly_bridge/flight_mode.py` | Flight mode and armed state from a HEARTBEAT |
| `src/fly_bridge/attitude.py` | Degrees for display, yaw wrapped to 0 to 360 |
| `src/fly_bridge/watch.py` | `watch-telemetry` |
| `src/fly_bridge/read_attitude.py` | `read-attitude` |
| `tests/` | Unit tests, the live test, the recorded fixture |
| `Dockerfile` | The bridge image |

## Troubleshooting

- **`--source (or FLY_SOURCE) must be "sitl" or "vehicle"`**: say what the bridge connects to, for example `--source sitl`.
- **watch-telemetry says "Cannot reach the bridge"**: the bridge is not running. Check `docker compose ps` and `docker compose logs bridge`.
- **`LINK LOST`**: the simulator stopped or is restarting. The bridge reconnects by itself.
- **Battery shows `--`**: the simulator has no battery monitor, so ArduPilot reports the battery as unknown.
- **`address already in use` for port 8765**: another bridge is running, maybe the one in Docker. Stop one of them.
- **Nothing on port 5762**: the bridge in Docker already uses it. Use port 5763 for other tools.
