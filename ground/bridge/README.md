# ground/bridge

Python code on the ground PC that talks MAVLink to the vehicle.

| Command | What it does |
|---|---|
| `fly-bridge` | The telemetry bridge (M3). One process owns the link to the vehicle, keeps the latest telemetry, sends it over WebSocket 20 times per second, and logs every MAVLink message. In the simulator it also takes the cockpit sticks from fly-controls (M6) and points the camera gimbal where the pilot looks (M7). |
| `watch-telemetry` | Prints the bridge's telemetry once per second. |
| `read-attitude` | The M2 reader. Connects straight to the vehicle and prints the mode and attitude. |

You need [uv](https://docs.astral.sh/uv/). The first `uv run` creates `.venv` here with Python 3.12 and the exact package versions in `uv.lock`.

The bridge speaks MAVLink 2 with ArduPilot's message set. MAVLink 2 is needed for messages with IDs above 255, such as the gimbal messages. pymavlink picks the version once, when it is first imported, so `src/fly_bridge/__init__.py` sets it before anything else imports pymavlink.

## Run the bridge

The normal way, with Docker, from the repo root:

```bash
docker compose up
```

That starts the simulator and the bridge. The bridge connects to the simulator at `sim:5762` and serves telemetry on `ws://127.0.0.1:8765`. Its log lines:

```text
16:24:37 INFO Source: sitl. Logging to /data/logs/bridge-20261128T162437Z.jsonl
16:24:37 INFO Cockpit controls on udp://0.0.0.0:8766 (SITL only)
16:24:37 INFO Head tracking on udp://0.0.0.0:8767 (SITL only)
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

A `*` after a value means it is stale. When the simulator stops, the line starts with `LINK LOST` within 2 seconds, and the bridge reconnects by itself when the simulator is back. The battery shows `--` because the simulator has no battery monitor. While fly-replay plays a recorded flight, each line starts with `REPLAY` and the position in the log, for example `REPLAY 6:32/33:57`.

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
| `--controls-host` | `FLY_CONTROLS_HOST` | `127.0.0.1` | UDP address for cockpit controls, SITL only. The Docker image sets `0.0.0.0`. |
| `--controls-port` | `FLY_CONTROLS_PORT` | `8766` | UDP port for cockpit controls |
| `--head-host` | `FLY_HEAD_HOST` | `127.0.0.1` | UDP address for head tracking, SITL only. The Docker image sets `0.0.0.0`. |
| `--head-port` | `FLY_HEAD_PORT` | `8767` | UDP port for head tracking |

## What the bridge does

1. Connects to the vehicle, and reconnects every 2 seconds when the link drops.
2. Follows the first ArduPilot autopilot that sends a HEARTBEAT (system 1, component 1 in SITL). Messages from other senders are logged but not used.
3. Asks for ATTITUDE at 20 Hz, VFR_HUD, GLOBAL_POSITION_INT and GIMBAL_DEVICE_ATTITUDE_STATUS at 10 Hz, and SYS_STATUS and EXTENDED_SYS_STATE at 2 Hz, with `MAV_CMD_SET_MESSAGE_INTERVAL`. A vehicle without a camera gimbal accepts the gimbal request and sends nothing, so the gimbal fields stay `null`. ArduPilot applies this to the bridge's link only. The bridge asks again whenever the link comes up, after a vehicle restart, and when ATTITUDE stops for 3 seconds.
4. Keeps the telemetry state in SI units ([interfaces/README.md](../../interfaces/README.md)).
5. Sends a frame over WebSocket 20 times per second. A new client gets the latest frame right away. A client that falls more than about 2 seconds behind skips frames until it catches up.
6. Writes every message, in and out, to a JSONL log.
7. With `--source sitl`, passes the cockpit sticks from fly-controls to the simulator ("Cockpit controls" below), and points the camera gimbal where the pilot looks ("Head tracking" below). With `--source vehicle` it does not even listen for them.
8. Stops cleanly on Ctrl+C or `docker compose stop` (SIGTERM). In the simulator it gives the sticks back to the radio and centers the camera first.

The frame format is in [interfaces/telemetry.schema.json](../../interfaces/telemetry.schema.json), explained in [interfaces/README.md](../../interfaces/README.md).

## The sim_only guard

Every message the bridge sends goes through `SimOnlyGuard` (`src/fly_bridge/guard.py`). It uses an allowlist: on a real vehicle, only read-only telemetry requests may pass (`MAV_CMD_SET_MESSAGE_INTERVAL`, `MAV_CMD_REQUEST_MESSAGE`, `PARAM_REQUEST_READ`). Everything else is refused: arm, disarm, mode changes, RC override, MANUAL_CONTROL, takeoff, mission upload, parameter changes, and any message added later.

Flight commands are allowed only when the bridge runs with `--source sitl` **and** the vehicle proves it is a simulator by answering a read of `SIM_SPEEDUP`, a parameter that only ArduPilot SITL has. The proof is checked again every time the link comes up. A refused message raises an error and is logged with `"allowed": false`.

Since M6 the bridge also sends RC_CHANNELS_OVERRIDE with the cockpit sticks, and since M7 GIMBAL_MANAGER_SET_PITCHYAW with the head angles. Neither is a telemetry request, so the guard lets them through only to a confirmed simulator.

## Cockpit controls (M6)

fly-controls ([ground/controls](../controls/README.md)) reads the cockpit joystick, throttle and pedals and sends their positions to the bridge on UDP 8766, 50 times per second ([interfaces/README.md](../../interfaces/README.md), "Controls packet"). The bridge turns each packet into an `RC_CHANNELS_OVERRIDE` message. That is how a ground station flies ArduPilot with a joystick: the override takes the place of the radio's stick values while it keeps coming. It goes through `VehicleLink.send()` and so through the sim_only guard.

What the bridge does with the packets (`src/fly_bridge/controls.py`):

- It sends the newest sticks to the simulator 50 times per second. Channels that fly-controls does not drive are sent as "ignore", so the radio keeps them.
- It gives control back to the radio (an override value of 0, "release") at once when fly-controls sends a failsafe (a device was unplugged) or stops, and when no packet came for 0.5 s. ArduPilot would also drop the override by itself, but only after 3 s (`RC_OVERRIDE_TIME`).
- It sends nothing until the simulator is confirmed, and again after every reconnect.
- It ignores packets that do not match `interfaces/controls.schema.json`, and older packets that UDP delivered late.
- It puts the state in every telemetry frame as `controls`: `active`, `lost` (with the reason) or `off`. The cockpit display shows a STICKS pill and, when the sticks are lost, CONTROLS LOST.

Its log lines:

```text
02:25:21 INFO Cockpit controls active: the sticks fly the simulator.
02:25:22 WARNING Cockpit controls lost: Unplugged: Extreme 3D. Control is back with the radio.
02:25:22 INFO Cockpit controls off: fly-controls stopped.
```

ArduPilot takes stick input only from the ground station system IDs set in `MAV_GCS_SYSID` and `MAV_GCS_SYSID_HI`. Our simulator sets them to 254 to 255 ([sim/immersive-fly.parm](../../sim/immersive-fly.parm)), so it takes the bridge's sticks (254) and QGroundControl's (255).

On the real aircraft, cockpit stick input goes through the safety pilot's radio trainer port, not through this code. That needs its own design review first.

## Head tracking (M7)

The head tracker sends where the pilot looks to the bridge on UDP 8767, 50 times per second ([interfaces/README.md](../../interfaces/README.md), "Head packet"). Today that is fly-look, the arrow keys in a terminal ([ground/controls](../controls/README.md)). Later it will be the Quest app. The bridge points the camera gimbal there with `GIMBAL_MANAGER_SET_PITCHYAW`, a MAVLink Gimbal Protocol v2 message: ArduPilot is the gimbal manager and passes the angles on to the gimbal. Head angles only move the gimbal. They never control flight.

What the bridge does with the packets (`src/fly_bridge/head.py`):

- It sends the newest head angles 50 times per second. Yaw is relative to the nose, so the camera turns with the plane like a head in the cockpit. Pitch is relative to the horizon, because the gimbal holds it level.
- It centers the camera (the `NEUTRAL` flag) once when the head tracker reports a lost head or stops, and when no packet came for 0.5 s. The gimbal would otherwise stay where it last pointed: checked on ArduPlane 4.7.3, it holds its angles when messages stop.
- It sends nothing until the simulator is confirmed, and ignores packets that do not match `interfaces/head.schema.json`.
- It puts the state in every telemetry frame as `head`: `active`, `lost` (with the reason) or `off`. Where the camera points comes back from the gimbal as `gimbal_pitch_rad` and `gimbal_yaw_rad`. The cockpit display shows a HEAD pill and the camera direction.

Its log lines:

```text
15:12:23 INFO Head tracking active: the camera follows the head.
15:13:00 WARNING Head tracking lost: No head angles from the head tracker. The camera is centered.
15:13:01 INFO Head tracking off: fly-look stopped.
```

The simulator has a simulated gimbal for this ([sim/README.md](../../sim/README.md)). Gimbal messages to the real aircraft are refused by the guard like every other command. Allowing them there is a guard change that needs its own review.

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

## Replay a recorded flight (M5)

`fly-replay` plays a bridge log into the same WebSocket as the bridge, at the speed it was recorded. The cockpit display shows the recorded flight as if it were live, so you can work on the display, or show it, with no simulator running. Every frame carries a `replay` key, and the display shows a REPLAY capsule with when the flight was recorded and where the replay is.

Replay only reads a file. It opens no MAVLink connection, so it cannot send anything to a vehicle.

With Docker, it plays the logs in the `bridge-logs` volume. From the repo root:

```bash
docker compose down                                 # stop the simulator and the bridge; the logs stay
docker compose up --scale replay=1 replay cockpit   # the newest log, in a loop
```

Open <http://127.0.0.1:8080>. Ctrl+C stops it. A plain `docker compose up` goes back to live flying, and stops a replay that still runs, because the replay uses the bridge's port 8765. That is also why the replay service has `scale: 0` in `compose.yaml`: it only starts when you ask for it with `--scale replay=1`.

To choose the log and where to start, list the logs, then play one with the display already running:

```bash
docker compose run --rm replay --list
docker compose up -d cockpit
docker compose run --rm --service-ports replay /data/logs/bridge-20261128T205555Z.jsonl --start 6:31 --loop
```

`--list` shows each log with how long the vehicle sent telemetry and when the plane armed, which is where the flying starts:

```text
Logs in /data/logs, newest first:
  bridge-20261128T205555Z.jsonl  2026-11-28 20:55 UTC    40 MB  33:57 from the simulator, armed at 2:43, 6:31, 14:06
  bridge-20261128T163054Z.jsonl  2026-11-28 16:30 UTC   0.1 MB  0:06 from the simulator
```

Without Docker, copy the logs out first (the bridge container must exist, so before `docker compose down`), then:

```bash
cd ground/bridge
docker compose cp bridge:/data/logs ./logs
uv run fly-replay --list
uv run fly-replay logs/bridge-20261128T205555Z.jsonl --start 6:31
```

| Setting | What it does |
|---|---|
| `LOG` | A log file, or a folder: then its newest log with telemetry. Default `./logs` (env `FLY_LOG_DIR`, which is `/data/logs` in Docker). |
| `--list` | List the logs: start time, size, length, and when the plane armed. |
| `--loop` | Play the log again at the end. Without it, fly-replay stops at the end. |
| `--start 6:31` | Start this far into the log: seconds, m:ss or h:mm:ss, as `--list` shows them. |
| `--speed 2` | Play twice as fast. 0.5 plays at half speed. |
| `--ws-host`, `--ws-port` | Like fly-bridge. |

How it plays:

- It feeds the records to the same `TelemetryState` the bridge uses and serves the frames with the same server, so the display gets the frames the bridge sent during the flight, including LINK LOST where the link dropped.
- A pass starts when all the telemetry has arrived, about a second after the bridge connected, so a loop never starts with a grey HUD. It ends at the last message from the vehicle: the reconnect attempts that a bridge logs after the simulator stopped are skipped, even if they went on for hours.
- `source` is `sitl` when the vehicle answered the bridge's read of `SIM_SPEEDUP` (the test the sim_only guard uses), otherwise `vehicle`.
- A line that is not a complete record is skipped. The last line of a log is cut off when the bridge was killed while writing it.

## MAVLink identity and ports

Our programs use MAVLink system ID 254: component 25 for the bridge, 190 for `read-attitude` and the live tests. QGroundControl uses 255. ArduPilot takes stick input only from the IDs in `MAV_GCS_SYSID` to `MAV_GCS_SYSID_HI`, which our simulator sets to 254 to 255.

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

CI runs it against the bridge and the simulator in Docker, on amd64 and arm64. Then CI stops the simulator and the bridge, starts fly-replay on the log the bridge just wrote, and runs it again with `FLY_EXPECT_REPLAY=1`, which also checks the `replay` key.

`tests/test_controls.py` checks the cockpit controls without a simulator: reading packets like the schema does, the override values, the release on a failsafe, on a stop and on silence, and that a real vehicle never gets stick input (with the real guard and `VehicleLink`).

`tests/test_live_controls.py` checks them on a running stack and is skipped otherwise. It sends packets like fly-controls, and reads RC_CHANNELS on SITL's spare port 5763 to see what the simulator flies with:

```bash
docker compose up -d
FLY_LIVE_CONTROLS=1 uv run pytest tests/test_live_controls.py -v
```

CI runs it after the live bridge test.

`tests/test_head.py` checks head tracking without a simulator: reading packets like the schema does, the gimbal messages, centering on a lost head, a stop and silence, and that a real vehicle never gets gimbal messages. `tests/test_telemetry.py` checks reading where the gimbal points, with yaw relative to the nose or to north, and `tests/fixtures/sitl_gimbal_head.jsonl`: 3.2 seconds the bridge recorded from SITL while the live head test turned the camera.

`tests/test_live_head.py` checks head tracking on a running stack and is skipped otherwise. It sends head packets, and reads GIMBAL_DEVICE_ATTITUDE_STATUS on SITL's spare port 5763 to see where the camera points:

```bash
FLY_LIVE_HEAD=1 uv run pytest tests/test_live_head.py -v
```

CI runs it after the live controls test.

`tests/test_replay.py` checks fly-replay on logs that the tests write: finding the start and the end, the timing, `--start`, `--speed`, `--loop`, the frames against the schema, the server, and the command line.

## Layout

| Path | Contents |
|---|---|
| `src/fly_bridge/bridge.py` | `fly-bridge`: settings, startup, shutdown, status lines |
| `src/fly_bridge/vehicle_link.py` | The MAVLink link: reading, rate requests, reconnecting |
| `src/fly_bridge/guard.py` | The sim_only guard |
| `src/fly_bridge/telemetry.py` | Telemetry state and frames |
| `src/fly_bridge/controls.py` | Cockpit controls: packets from fly-controls to RC overrides, SITL only |
| `src/fly_bridge/head.py` | Head tracking: head packets to gimbal angles, SITL only |
| `src/fly_bridge/udp_input.py` | What controls and head tracking share: the UDP port, packet order, the send loop |
| `src/fly_bridge/server.py` | WebSocket server |
| `src/fly_bridge/jsonl_log.py` | JSONL log writer |
| `src/fly_bridge/records.py` | MAVLink messages as JSON records |
| `src/fly_bridge/link.py` | Opening a MAVLink connection, MAVLink IDs |
| `src/fly_bridge/flight_mode.py` | Flight mode and armed state from a HEARTBEAT |
| `src/fly_bridge/attitude.py` | Degrees for display, yaw wrapped to 0 to 360 |
| `src/fly_bridge/replay.py` | `fly-replay`: plays a recorded log into the WebSocket |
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
- **fly-replay says `Port 8765 is in use. The bridge is probably running`**: the replay and the bridge share port 8765. Stop the bridge first with `docker compose down`.
- **`port is already allocated` for 8765 when the bridge starts**: a replay still runs. A plain `docker compose up` stops a replay started with `--scale replay=1`. One started with `docker compose run` stops with Ctrl+C in its terminal.
- **fly-replay says `No log in /data/logs has telemetry`**: fly in the simulator with the bridge running first, so there is a flight to play.
- **Nothing on port 5762**: the bridge in Docker already uses it. Use port 5763 for other tools.
- **`Cannot open the cockpit controls port udp://127.0.0.1:8766`** (or `the head tracking port`, 8767): another bridge is running, maybe the one in Docker. Stop one of them.
- **`Cockpit controls lost: Waiting for a confirmed simulator`**: the link to the simulator is new or down. The sticks start working once the bridge has confirmed the simulator, a second or so after it connects.
