# vr_app

The VR app for the Meta Quest 3 headset (M8). It will show the drone's camera video with a HUD, turn the camera when the pilot's head turns, and track the pilot's hands and body. It is built with Unity 6.3 LTS.

M8 comes in two parts. Part 1, here now, is the app's core logic, tested without Unity or a headset. Part 2 is the Unity project for the Quest 3.

## What is here (M8 part 1)

| Path | What it does |
|---|---|
| `Assets/Scripts/Core/Telemetry.cs` | Reads telemetry frames from the bridge ([interfaces/telemetry.schema.json](../interfaces/telemetry.schema.json)) for the HUD, with the same rules as the cockpit display. |
| `Assets/Scripts/Core/HeadAngles.cs` | Turns the headset's orientation into yaw and pitch relative to straight ahead in the cockpit. Recentering makes the way the pilot faces straight ahead. |
| `Assets/Scripts/Core/HeadPackets.cs` | Writes head packets ([interfaces/head.schema.json](../interfaces/head.schema.json)), the same packets fly-look sends. |
| `Core.Tests/` | Tests for them, against the schemas and the cockpit display's recorded flight. |

The core files have no Unity dependency, so plain .NET compiles and tests them, and Unity compiles the same files in part 2. They keep to C# 9, the version Unity 6 supports, and use Newtonsoft.Json 13.0.2, the version Unity's package ships.

## Why Unity and Quest 3

- **Quest 3** is the team's first target. The team also has a Quest 2 and an HTC Vive.
- **Unity**, as the repo planned from the start. The team wants head, hand and body tracking. On Quest 3, body tracking is supported in Unity through Meta's Movement SDK, but in the Quest browser (WebXR) it is still an experimental setting. Unity also gives passthrough, so the pilot can see the real cockpit through the headset's cameras.

## How the headset talks to the ground PC

The headset never talks to the drone. The bridge (`ground/bridge`) is the one program that owns the drone link, and the headset talks to the bridge:

| What | How | Format |
|---|---|---|
| Telemetry for the HUD | WebSocket `ws://<ground PC>:8765`, 20 frames per second | [telemetry.schema.json](../interfaces/telemetry.schema.json) |
| Where the pilot looks | UDP `<ground PC>:8767`, 50 packets per second | [head.schema.json](../interfaces/head.schema.json) |

The bridge points the camera gimbal where the pilot looks, in the simulator only for now. Head angles only move the gimbal. They never control flight.

The headset is a separate device on the Wi-Fi, but the stack normally only listens on the ground PC itself. LAN mode opens the two ports above to the network:

```bash
docker compose -f compose.yaml -f compose.lan.yaml up
```

The cockpit sticks port (8766) stays private to the ground PC. Anyone on the same network can read the telemetry and send head angles, so use LAN mode on a network you trust. On a Mac, `ipconfig getifaddr en0` shows the ground PC's address, for example `192.168.1.189`. University Wi-Fi often blocks devices from reaching each other. A phone hotspot or a small router of your own avoids that.

## Run the tests

With the .NET 10 SDK (`brew install --cask dotnet-sdk`, or from [dot.net](https://dotnet.microsoft.com/download)):

```bash
cd vr_app/Core.Tests
dotnet test
dotnet format --verify-no-changes   # formatting; dotnet format fixes it
```

Or with no install, in Docker, from the repo root:

```bash
docker run --rm -v "$PWD":/repo -w /repo/vr_app/Core.Tests mcr.microsoft.com/dotnet/sdk:10.0 dotnet test
```

CI runs both checks in the `VR app core (C#)` job. `packages.lock.json` pins every package, so the tests use the same versions everywhere.

## Next: the Unity app (M8 part 2)

The first version for the Quest 3:

- **Remote view:** the camera video on a panel, with the HUD (airspeed, altitude, horizon, battery) from the bridge's telemetry. Until the drone has a camera, a stand-in video plays.
- **Local view:** the real cockpit through the Quest 3's cameras (passthrough), and a way to switch between the two views.
- **Head tracking:** turning the head turns the simulator's camera gimbal, in place of fly-look.
- **Hands and body:** tracked and shown, controlling nothing for now.

It needs Unity Hub with Unity 6.3 LTS and Android Build Support (the Quest runs Android), and a Quest 3 in developer mode. Meta's XR Simulator runs the app on a Mac with Apple Silicon, without the headset.

## Safety

- Head tracking only moves the gimbal. It never controls flight.
- Hands and body control nothing for now. Anything that ever flies the drone follows the same rules as the cockpit sticks: in the simulator through the bridge's `sim_only` guard, and on the real aircraft through the safety pilot's radio trainer port after a design review.

## Files

`.gitignore` is GitHub's Unity template, plus our test project's file and build folders.
