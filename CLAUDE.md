# CLAUDE.md

Project memory for Claude Code sessions in this repo. Keep it short and current.

## Project

Immersive Fly is a Kent State student team project. A student sits in a ground cockpit and flies a real small VTOL plane running ArduPilot QuadPlane. A Meta Quest headset shows the drone camera, the camera follows the head, and a motion chair moves with the drone. This repo is the ground PC software: telemetry, cockpit controls, the VR app, and head tracker motion compensation. Work starts in ArduPilot SITL. README.md has the layout and the roadmap (M0 to M6). Background research goes in `docs/`.

Architecture: ArduPilot (SITL now, real VTOL later) talks MAVLink to `ground/bridge`, the one process that owns the drone link. The bridge feeds the cockpit display over WebSocket, the VR app and the motion chair over UDP (later), and writes a JSONL log of every message. `ground/video` (`fly-video`) serves the camera picture to the VR app over HTTP; until the drone has a camera it draws a simulated one from the bridge's telemetry. QGroundControl connects to the drone separately, so flight safety never depends on our code.

## Safety rules (always apply)

- The bridge never sends flight commands (arm, disarm, mode change, RC override, MANUAL_CONTROL, takeoff, mission upload) unless it is connected to SITL. The `sim_only` guard refuses them on any non-simulator connection and has a test. Never bypass or weaken it.
- Head tracking never controls flight. It only moves the gimbal.
- On real hardware, cockpit stick input goes through the safety pilot's radio trainer port, not through this code. It needs its own design review before any code is written.
- Never put secrets in the repo.

## How to work here

- Write complete, working code with tests.
- Readers may be new to drones, MAVLink, ArduPilot and VR. When code uses a concept that may be new (MAVLink, SITL, asyncio, Docker networking), explain it in 3 to 6 plain lines: what it is and why we need it. Then keep moving. No exercises, and don't wait for practice.
- People do all git and GitHub writes. Do not run `git commit`, `git push`, or any `gh` command that changes GitHub. Read only commands such as `git status`, `git log`, `git diff` and `gh auth status` are fine. Give the exact commands or clicks instead.
- Work one milestone at a time. After each one, give these, in this order, then wait for a go before the next milestone:
  1. How to check it works: the exact command to run and what you should see.
  2. Copy-ready git commands: branch, add, commit, push.
  3. How to open the PR, with a title and description to paste: what changed, how to test it, which issue it closes.
  4. What to do after CI passes: merge, then `git checkout main && git pull`.
- When something breaks, fix it and say in one or two lines what caused it.
- Verify ArduPilot and MAVLink details (messages, fields, units, ports, parameters) against current docs before relying on them. Pin versions.
- No personal notes or learning logs in the repo. Everything in it is for the team.

## Writing style

Docs, code comments, and commit messages are plain and direct. No em dashes or en dashes (CI fails on them). No hype.

## Tech conventions

- `docker compose up` starts everything. Images must work on arm64 and amd64.
- `ground/bridge/`: Python 3.12, uv, pymavlink, asyncio, websockets, pytest, ruff.
- `ground/cockpit_display/`: TypeScript and Vite on Node 24, exact npm versions, Vitest, Biome (lint and format). A canvas HUD that only listens to the bridge. `src/theme.ts` holds the look, `src/config.ts` the behavior. Vite dev server on 127.0.0.1:5173, nginx (non-root) on 127.0.0.1:8080 in compose.
- `sim/`: ArduPlane SITL with the quadplane frame, pinned release (see `sim/README.md`). TCP 5760 (SERIAL0) is for QGroundControl, 5762 (SERIAL1) for the bridge, 5763 (SERIAL2) spare. Each port takes one client at a time. Ports are published on 127.0.0.1 only; compose services use `sim:5762`.
- The SITL quadplane reports `MAV_TYPE_FIXED_WING` (ArduPlane default, `Q_MAV_TYPE 0`). ArduPilot accepts RC override and MANUAL_CONTROL only from the system IDs in `MAV_GCS_SYSID` to `MAV_GCS_SYSID_HI`. `sim/immersive-fly.parm` sets 254 to 255 (bridge and QGroundControl).
- Our MAVLink tools use system ID 254 (component 25 for the bridge, 190 for `read-attitude` and the live tests). 255 is QGroundControl.
- The bridge speaks MAVLink 2 with the ardupilotmega dialect: `src/fly_bridge/__init__.py` sets `MAVLINK20` and `MAVLINK_DIALECT` before pymavlink is imported. pymavlink alone defaults to MAVLink 1, which cannot carry message IDs above 255 (the gimbal messages).
- The bridge serves telemetry frames on `ws://127.0.0.1:8765`, described by `interfaces/telemetry.schema.json`. Every outgoing MAVLink message goes through `VehicleLink.send()`, which applies the `sim_only` guard: an allowlist, with flight commands only on a confirmed simulator.
- `fly-replay` (in `ground/bridge`) plays a bridge log into the same WebSocket. It only reads a file and has no MAVLink link. Its frames carry a `replay` key. In compose the `replay` service has `scale: 0`: `docker compose up --scale replay=1 replay cockpit`.
- `ground/controls/` (`fly-controls`) runs on the host, not in Docker, because it reads USB devices (pygame-ce, which bundles SDL). It sends `interfaces/controls.schema.json` packets at 50 Hz to the bridge on UDP 127.0.0.1:8766. The bridge forwards them as RC_CHANNELS_OVERRIDE only with `--source sitl` and a confirmed simulator, and releases (0) on failsafe, stop, or 0.5 s of silence. Frames then carry a `controls` key.
- M7 head tracking: the head tracker (`fly-look` in `ground/controls` now, the Quest app later) sends `interfaces/head.schema.json` packets at 50 Hz to the bridge on UDP 127.0.0.1:8767. With `--source sitl` and a confirmed simulator the bridge sends `GIMBAL_MANAGER_SET_PITCHYAW` (yaw relative to the nose, pitch relative to the horizon), and centers with the NEUTRAL flag on lost, stop, or 0.5 s of silence. Frames carry a `head` key and the fields `gimbal_pitch_rad` and `gimbal_yaw_rad`. SITL's simulated gimbal is `--serial5 sim:avt_cm62_gimbal` with `MNT1_TYPE 6`.
- M9 video: `ground/video/` (`fly-video`: Python 3.12, uv, aiohttp, numpy, Pillow) serves JPEG pictures on HTTP 8768: `GET /frame.jpg?after=N&session=S&wait=2` (long poll, 204 when none came), `/stream.mjpg`, `/status`, `/`. Each picture's header (`X-Fly-Frame`, `interfaces/video.schema.json`) carries where the camera pointed when it was taken, so the headset places the picture there (display anchoring, `docs/video.md`). Source `sim` draws the world from the bridge's telemetry (gimbal aim, dead reckoning, the stand-in's grid); `test` is a test pattern. It only reads the bridge's WebSocket and only draws while someone asks for pictures. Compose service `video`. In the VR app, `VideoFeed` asks for one picture at a time and `VideoPanelModel` (Core) puts each one where its camera pointed (yaw from the nose = camera yaw minus the heading now), as wide as `fov_h_rad`; after 1.5 s without a picture the stand-in comes back. `PlayerSettings.insecureHttpOption` is `AlwaysAllowed` for the plain HTTP.
- `vr_app/` is the Quest 3 app: Unity 6000.3.31f1 (6.3 LTS, pinned, CI checks it), URP 17.3, OpenXR 1.19.0 with Meta XR Core SDK 210.0.0 from Meta's registry (Meta deprecated the Oculus XR plugin on Unity 6). Its logic is in `Assets/Scripts/Core` with no UnityEngine dependency, C# 9 and Newtonsoft.Json 13.0.2 (what Unity ships), tested in `vr_app/Core.Tests` with .NET 10 and NUnit (CI job `VR app core (C#)`); the HUD's rules (`HudModel`, `Format`, `Smoothing`) are the cockpit display's, ported and tested on the same cases, so keep the two in step. `Assets/Scripts/App` is the thin Unity side. `Assets/Editor/ProjectSetup.cs` sets every project setting and `CockpitSceneBuilder.cs` makes `Assets/Scenes/Cockpit.unity`: change those and rerun them (Immersive Fly menu, or batch mode), never the settings or the scene by hand. Unity EditMode and PlayMode tests run locally without `-nographics`, not in CI. `MetaSetupReport` prints Meta's Project Setup Tool report; every Required and Recommended check passes. `Assets/Resources/DevAgentSettings.asset` holds a machine address and token, so git ignores it.
- The headset talks only to the ground PC: the bridge (telemetry over WebSocket 8765, head packets over UDP 8767) and fly-video (pictures over HTTP 8768), at the address in `settings.json` in the app's files folder (`bridge_host`, default 127.0.0.1; `telemetry_port`, `head_port`, `video_port`). `compose.lan.yaml` opens just those three ports to the network for the headset; the sticks port 8766 stays on 127.0.0.1.
- Request telemetry rates with `MAV_CMD_SET_MESSAGE_INTERVAL`. ArduPilot applies it only to the link it came in on and forgets it on reboot, so ask again on every new connection and after a reboot.
- SI units in code. Angles stay in radians and become degrees only for display.
- Every message passed between modules has a JSON Schema in `interfaces/`, and tests validate output against it.
- Unit tests run without SITL, on recorded fixture messages (`ground/bridge/tests/fixtures/`). The CI integration job runs the real stack in compose.
- CI is one workflow, `.github/workflows/ci.yml`. `CI OK` is the only required check on `main`, so add every new job to its `needs` list.
