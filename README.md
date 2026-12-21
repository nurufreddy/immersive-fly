# Immersive Fly

Immersive Fly is a Kent State student team project. A student sits in a cockpit on the ground and flies a real small VTOL plane. A Meta Quest headset shows the drone's camera, the camera turns when the student's head turns, and a motion chair moves with the drone.

The plane runs ArduPilot QuadPlane. This repo holds the software for the ground PC: telemetry, cockpit controls, the VR app, and head tracker motion compensation. Work starts in simulation with ArduPilot SITL. The real vehicle comes later.

## How it fits together

```text
ArduPilot (SITL now, real VTOL later)
        │  MAVLink
        ▼
ground/bridge  (one process owns the drone link)
   ├── WebSocket → cockpit display (browser HUD) and the VR app on the Quest 3
   ├── WebSocket → ground/video, which serves the camera picture to the VR app over HTTP
   ├── UDP       → motion chair (later, chair team)
   ├── UDP       ← cockpit joystick, throttle and pedals (ground/controls, SITL only)
   ├── UDP       ← head angles for the camera gimbal (the Quest app or fly-look; SITL only)
   └── file      → JSONL log of every message
```

QGroundControl connects to the drone on its own link, so flight safety never depends on our code.

## Repo layout

| Path | Contents | Arrives in |
|---|---|---|
| `sim/` | ArduPilot SITL (QuadPlane) in Docker | M1 |
| `ground/bridge/` | Python service that owns the MAVLink link and sends telemetry to the other modules. `fly-replay` plays its logs back. | M2, M3, M5 |
| `ground/cockpit_display/` | Browser HUD (TypeScript, Vite, canvas) | M4 |
| `ground/controls/` | `fly-controls`: reads the cockpit joystick, throttle and pedals and sends them to the bridge, for the simulator. `fly-look`: the arrow keys as a stand-in head tracker. | M6, M7 |
| `ground/video/` | `fly-video`: the camera picture for the VR app, over HTTP. SITL has no camera, so it draws a simulated one from the bridge's telemetry. | M9 |
| `interfaces/` | JSON Schema for every message passed between modules | M3 |
| `tools/` | Other dev tools | Later |
| `vr_app/` | The Quest 3 app (Unity 6.3 LTS): fly-video's camera picture, placed where the camera pointed, with the instruments, passthrough to the real cockpit, head tracking for the camera, and the pilot's hands and body shown | M8, M9 |
| `chair/` | Motion chair interface (chair team) | Later |
| `docs/` | Design notes and research | Any time |

## Roadmap

Each milestone has a GitHub issue and merges through a pull request with CI passing. Progress lives in the GitHub milestones and issues.

| Milestone | Goal | Done when |
|---|---|---|
| M0: Repo and dev environment | Starter files, CI, protected `main`, labels, milestones and issues | CI runs on a small test PR |
| M1: SITL in Docker | ArduPlane SITL with the quadplane frame, built from a pinned release | `docker compose up sim` starts it and QGroundControl shows the plane |
| M2: First MAVLink reader | A script that prints the flight mode and live attitude | Live attitude prints while the sim plane flies |
| M3: Telemetry bridge | asyncio bridge: normalized state, staleness flags, link watchdog, JSONL log, schema, tests | It runs in compose, writes logs, and its tests pass in CI |
| M4: Cockpit display | Canvas HUD fed over WebSocket | Flying in sim moves the HUD smoothly, and LINK LOST appears when the sim stops |
| M5: Log replay | Play a JSONL log into the same WebSocket at real speed | The display works with SITL turned off |
| M6: Controls in SITL | Joystick, throttle and pedals drive SITL through the `sim_only` guard | A USB joystick flies the sim plane through the bridge, and unplugging a device gives control back to the radio within half a second, shown on the HUD |
| M7: Gimbal in SITL | Head angles move a simulated camera gimbal (MAVLink Gimbal Protocol v2) through the bridge | The simulated gimbal follows head angles sent to the bridge and centers when they stop, and the HUD shows where the camera points |
| M8: VR app (Quest 3) | The first Unity app: a remote view (camera video with the HUD), a local view (the real cockpit through passthrough), and head tracking that turns the camera. Part 1: its core logic and LAN mode. Part 2: the Unity app, with a stand-in camera picture until the drone has a camera, and the hands and body shown. | In the Quest 3, the HUD shows live telemetry, turning the head turns the camera in the simulator, and the two views switch |
| M9: Live video | The camera picture in the headset, placed where the camera pointed when it was taken (display anchoring, [docs/video.md](docs/video.md)). Part 1: `fly-video` on the ground PC, with a simulated camera drawn from the telemetry. Part 2: the VR app shows its pictures. | In the Quest 3, the panel shows fly-video's pictures and follows the head through the simulated gimbal, and the stand-in comes back when the pictures stop |

Later, not scheduled yet: the real camera's video in fly-video (once the drone team has chosen the camera and the video radio), hands or body controlling anything, one protocol document for the VR app, drone and chair, head tracker motion compensation, gimbal messages on the real aircraft (a guard change with its own review), and the chair interface.

## Safety rules

- The bridge never sends flight commands (arm, disarm, mode change, RC override, MANUAL_CONTROL, takeoff, mission upload) unless it is connected to SITL. A `sim_only` guard in the code enforces this, and a test covers it.
- Head tracking never controls flight. It only moves the gimbal.
- On real hardware, cockpit stick input goes through the safety pilot's radio trainer port, not through this code. That gets its own design review first.
- No secrets in the repo.

## Getting started

Tools: git, Docker Desktop (it includes Docker Compose), the GitHub CLI (`gh`), uv (it runs the Python scripts), and QGroundControl. To work on the cockpit display you also need Node.js 24. When you open the folder in VS Code, it offers to install the recommended extensions.

```bash
git clone https://github.com/nurufreddy/immersive-fly.git
cd immersive-fly
docker compose up
```

That starts the simulator, the telemetry bridge, the cockpit display and fly-video. The first run builds the images, which takes 5 to 10 minutes. Open <http://127.0.0.1:8080> for the cockpit display ([ground/cockpit_display/README.md](ground/cockpit_display/README.md)), and <http://127.0.0.1:8768> for the simulated camera's picture ([ground/video/README.md](ground/video/README.md)). [sim/README.md](sim/README.md) shows how to connect QGroundControl and hover in QHOVER: the display follows the flight.

To fly the simulator with a USB joystick, throttle and pedals instead of QGroundControl's on-screen joystick, run fly-controls on your computer. To turn the simulated camera, run fly-look and use the arrow keys ([ground/controls/README.md](ground/controls/README.md)).

No simulator needed to see the display: `docker compose up --scale replay=1 replay cockpit` plays the newest recorded flight instead ("Replay a recorded flight" in [ground/bridge/README.md](ground/bridge/README.md)).

To see the telemetry the bridge sends, run this in a second terminal ([ground/bridge/README.md](ground/bridge/README.md)):

```bash
cd ground/bridge
uv run watch-telemetry
```

| Port on your computer | What |
|---|---|
| TCP 5760 | Simulator, for QGroundControl |
| TCP 5762 | Simulator, used by the bridge |
| TCP 5763 | Simulator, spare for tools such as `read-attitude` |
| 8765 | Bridge WebSocket telemetry (`ws://127.0.0.1:8765`) |
| UDP 8766 | Bridge, cockpit controls from fly-controls (simulator only) |
| UDP 8767 | Bridge, head angles from fly-look or the Quest app (simulator only) |
| 8080 | Cockpit display (<http://127.0.0.1:8080>) |
| 8768 | Camera video from fly-video (<http://127.0.0.1:8768>) |

Every port listens on this computer only. The Quest headset is another device on the Wi-Fi, so it needs LAN mode, which opens the telemetry (8765), head angle (8767) and camera video (8768) ports to the network: `docker compose -f compose.yaml -f compose.lan.yaml up` ([vr_app/README.md](vr_app/README.md)).

Each folder's README has its own run and test steps.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) covers branches, commits, pull requests and CI.

## Team

- Manima Hamal (lead)
- Lucky Sah
- Freddy (ground software)
