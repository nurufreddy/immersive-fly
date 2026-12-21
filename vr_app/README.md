# vr_app

The VR app for the Meta Quest 3 (M8, with the camera video from M9). The pilot sees the drone's camera picture with the instruments, turns the camera by turning their head, can switch to the real cockpit through the headset's cameras, and sees their own hands and body tracked. It is a Unity 6.3 LTS project with Meta's XR Core SDK.

## What the pilot sees

- **Remote view** (the start view): the camera picture from fly-video (`ground/video`) on a large panel. Each picture says where the camera pointed when it was taken, and the panel goes there (display anchoring, [docs/video.md](../docs/video.md)): when the gimbal turns right the picture moves right with it, and what you see is in the direction it really is. Turning your head never drags the picture along; the video's delay shows only as the panel catching up when the camera turns. The panel is as wide as the camera sees (64 degrees is 2 m wide at 1.6 m), so things look their real size. A line just above it says what the picture is and where the camera points. The line stays off the picture, because the picture can carry text of its own: fly-video writes its caption at the picture's top left. In SITL, turning your head turns the picture through the whole loop: head packets to the bridge, the bridge to ArduPilot's simulated gimbal, the gimbal's angles in the telemetry, and fly-video drawing what a camera there would see.
- **Stand-in view**: when fly-video does not answer, or sends no picture for 1.5 s, the panel shows a **stand-in** picture drawn in the headset from the telemetry: a ground grid and the sky, seen from the drone's height and pointed where the gimbal points. Its line says STAND-IN VIEW (and VIDEO LOST, in red, when pictures were coming before). After 0.5 s without a new picture the line turns grey first. The video comes back by itself when the pictures do.
- **Local view**: the real cockpit through the headset's cameras (passthrough), to find the sticks or talk to the safety pilot.
- **Instruments**, in both views, like a dashboard below straight ahead: flight mode, armed, speeds, altitude, attitude, heading, battery, throttle, the link, the head tracker, the sticks, and where the camera points. They follow the same rules, colors and alerts as the cockpit display (the logic is the display's, ported to C# and tested on the same cases).
- **Hands** (Meta's hand models) and **body** (a small mirror figure in front and to the right). They are tracked and shown only; they control nothing.

| To | Do |
|---|---|
| Switch views | Touch the VIEW button on the instruments with a fingertip, press A or X on a Touch controller, or V on the keyboard |
| Recenter (make the way you face straight ahead) | Hold the Meta button on the right controller, or use the Quest's recenter; head tracking recenters with it |

## How the headset talks to the ground PC

The headset never talks to the drone. The bridge (`ground/bridge`) is the one program that owns the drone link, and the headset talks to the bridge:

| What | How | Format |
|---|---|---|
| Telemetry for the instruments | WebSocket `ws://<ground PC>:8765`, 20 frames per second | [telemetry.schema.json](../interfaces/telemetry.schema.json) |
| Where the pilot looks | UDP `<ground PC>:8767`, 50 packets per second | [head.schema.json](../interfaces/head.schema.json) |
| Camera pictures, from fly-video | HTTP `http://<ground PC>:8768/frame.jpg`, up to 30 per second | A JPEG, with its header in `X-Fly-Frame`: [video.schema.json](../interfaces/video.schema.json) |

The bridge points the camera gimbal where the pilot looks, in the simulator only for now. Head angles only move the gimbal. They never control flight. fly-video only reads the bridge's telemetry and sends pictures.

The app asks fly-video for one picture at a time: "the next one after number N". fly-video answers as soon as it has it, or after 2 s with "none" (204), and the app asks again at once. After a failure (fly-video not running) it asks again a second later. The pictures are plain `http://`, which the project allows (`ProjectSetup`).

The app finds the ground PC in `settings.json` (below). Without the file it uses `127.0.0.1`, the computer it runs on: right for the Unity editor on the ground PC.

The headset is a separate device on the Wi-Fi, and the stack normally listens only on the ground PC itself. LAN mode opens the three ports above to the network:

```bash
docker compose -f compose.yaml -f compose.lan.yaml up
```

The cockpit sticks port (8766) stays private to the ground PC. Anyone on the same network can read the telemetry, watch the video and send head angles, so use LAN mode on a network you trust. On a Mac, `ipconfig getifaddr en0` shows the ground PC's address, for example `192.168.1.189`. University Wi-Fi often blocks devices from reaching each other. A phone hotspot or a small router of your own avoids that.

## What you need

- **Unity Hub** with **Unity 6000.3.31f1** (6.3 LTS) and Android Build Support. Hub 4 comes with a command-line tool that installs exactly that:

  ```bash
  brew install --cask unity-hub
  ~/.unity/bin/unity install 6000.3.31f1 --changeset 52445af23368 --module android --child-modules
  ```

  Sign in to Unity Hub first (a free Unity account, Personal license). The download is about 9 GB with the Android modules (OpenJDK, Android SDK and NDK). Without the command line (on Windows, for example): in Unity Hub, **Installs > Install Editor**, choose **6000.3.31f1**, and tick **Android Build Support** with OpenJDK and the Android SDK and NDK. Every computer must use exactly this version: opening the project in another one rewrites its files, and CI checks the version.
- For the headset: a **Quest 3 in developer mode** and a USB-C cable. Developer mode is turned on in the Meta Horizon phone app, after joining a developer team and verifying your account; Meta's [Device Setup](https://developers.meta.com/horizon/documentation/native/android/mobile-device-setup/) page has the steps.
- Optional: the [Meta XR Simulator](https://developers.meta.com/horizon/downloads/package/meta-xr-simulator-mac-arm) (a Mac app) to try the app in a simulated headset without a Quest.

## Open the project

In Unity Hub: **Projects > Add > Add project from disk**, choose `vr_app`, and open it with 6000.3.31f1. The first time, Unity downloads Meta's SDK (about 180 MB) and imports everything, which takes several minutes. Then open `Assets/Scenes/Cockpit.unity`.

## Try it on the ground PC, without a headset

1. Start the simulator, the bridge and fly-video: `docker compose up` (from the repo root).
2. In Unity, press **Play**.
3. Look around with the arrow keys or WASD, or hold the right mouse button and move the mouse. **C** centers, **V** switches views.

The instruments show the simulator, and the simulated camera's picture follows the gimbal as you look around: you are the head tracker, like fly-look. Do not run fly-look at the same time: the bridge takes head packets from both, and the gimbal flips between them. To see the stand-in view, stop fly-video (`docker compose stop video`); it comes back with `docker compose start video`. Unity logs a few OpenXR errors at Play, because there is no headset; they are harmless.

## Build and install on the Quest 3

1. Build the APK: in Unity, **Immersive Fly > Build APK**, or from the repo root:

   ```bash
   /Applications/Unity/Hub/Editor/6000.3.31f1/Unity.app/Contents/MacOS/Unity -batchmode -projectPath vr_app -buildTarget Android -executeMethod ImmersiveFly.Vr.Editor.BuildApk.Build -quit -logFile -
   ```

   It writes `vr_app/Builds/ImmersiveFly.apk` (not in git), about 59 MB. The first build compiles every shader and all the C++ that IL2CPP makes from the C#: 23 minutes on an M3 Mac with 8 GB. Later builds reuse that work: about 2 minutes.
2. Connect the Quest with USB-C and allow USB debugging in the headset when it asks. `adb` comes with Unity's Android tools:

   ```bash
   ADB=/Applications/Unity/Hub/Editor/6000.3.31f1/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb
   $ADB devices                                  # the Quest should be listed as "device"
   $ADB install -r vr_app/Builds/ImmersiveFly.apk
   ```

3. Tell the app where the ground PC is. Write a `settings.json` with the ground PC's address and put it in the app's folder on the Quest:

   ```bash
   echo '{ "bridge_host": "192.168.1.189" }' > settings.json
   $ADB push settings.json /sdcard/Android/data/com.immersivefly.vr/files/settings.json
   ```

   `telemetry_port` (8765), `head_port` (8767) and `video_port` (fly-video, 8768) can be set the same way if they ever change. A mistake in the file shows on the instruments, and the app then uses 127.0.0.1.
4. Start the stack in LAN mode on the ground PC (above), with the Quest on the same Wi-Fi.
5. Start the app on the Quest: it is in the app library under **Unknown sources**, or from the ground PC: `$ADB shell am start -n com.immersivefly.vr/com.unity3d.player.UnityPlayerGameActivity`.
6. The app's log: `$ADB logcat -s Unity`. Its lines start with `[Immersive Fly]`.

The first time, the Quest asks for permission to track the body. Without it, the body mirror says "no data" and everything else works.

## The project

| Path | What it is |
|---|---|
| `Assets/Scripts/Core/` | The app's logic in plain C#, with no Unity dependency: telemetry, the instruments' rules (`HudModel`, `Format`, `Smoothing`, ported from the cockpit display), the telemetry connection, head angles and packets, settings, the camera pictures (`VideoFrames` reads a picture's header, `VideoPoll` what to ask fly-video next and whether the video is live, `VideoPanelModel` where the panel goes and how big), and the stand-in camera's math. `Core.Tests/` tests it with plain .NET. |
| `Assets/Scripts/App/` | The Unity side: reads the headset and draws. `CockpitApp` (the root), `HeadTracking`, `VideoFeed` (gets fly-video's pictures), `InstrumentPanel`, `VideoPanel`, `StandInWorld`, `ViewSwitch`, `BodyMirror`, `DesktopLook` (no headset). |
| `Assets/Editor/` | `ProjectSetup` (every project setting, as a checklist), `CockpitSceneBuilder` (makes the scene), `BuildApk`, `MetaSetupReport`. All under the **Immersive Fly** menu. |
| `Assets/Scenes/Cockpit.unity` | The app's one scene. `CockpitSceneBuilder` made it: change the builder and run it again (**Immersive Fly > Build Cockpit Scene**) instead of editing the scene by hand, so the two never disagree. |
| `Assets/Tests/` | Unity tests: EditMode (the settings and the scene's wiring) and PlayMode (the scene running against a fake bridge and a fake fly-video). |
| `Assets/Settings/`, `Assets/XR/`, `Assets/Oculus/`, `Assets/Resources/` | URP, OpenXR and Meta settings, written by `ProjectSetup`. |
| `Assets/TextMesh Pro/` | The fonts and shaders for text, copied from Unity unchanged. |
| `Packages/` | The packages, every version pinned (`packages-lock.json` pins their dependencies too). |

Each computer gets its own `Assets/Resources/DevAgentSettings.asset` from Meta's SDK, with that computer's address and a generated token, so git ignores it.

## Checks

The app's logic, with plain .NET (or Docker, no install):

```bash
cd vr_app/Core.Tests && dotnet test && dotnet format --verify-no-changes
docker run --rm -v "$PWD":/repo -w /repo/vr_app/Core.Tests mcr.microsoft.com/dotnet/sdk:10.0 dotnet test   # from the repo root
```

The Unity tests, with Unity closed, from the repo root:

```bash
UNITY=/Applications/Unity/Hub/Editor/6000.3.31f1/Unity.app/Contents/MacOS/Unity
$UNITY -batchmode -projectPath vr_app -runTests -testPlatform EditMode -testResults /tmp/editmode.xml -logFile -
$UNITY -batchmode -projectPath vr_app -runTests -testPlatform PlayMode -testResults /tmp/playmode.xml -logFile -
```

Unity exits with 0 when every test passes and 2 when one fails; the XML file lists each test. Run them without `-nographics`: the PlayMode tests draw the scene, and without a graphics device URP reports errors that a real GPU does not have.

With the Meta XR Simulator installed, the PlayMode tests start it in the background, and it keeps running after Unity quits, using about a quarter of a CPU core. Quit it when you are done: `pkill -f MetaXRSimulator.app`.

Two live tests drive the whole loop with the real simulator, bridge and fly-video. Both turn the head and wait for the picture to follow: the first with the stand-in (it points the app away from fly-video) and SITL's simulated gimbal in the telemetry, the second with fly-video's pictures. Stop fly-look first if it runs: the bridge takes head packets from it too. Start the stack, from the repo root:

```bash
docker compose up -d sim bridge video
IMMERSIVE_FLY_LIVE=1 $UNITY -batchmode -projectPath vr_app -runTests -testPlatform PlayMode -testFilter LiveSitlTests -testResults /tmp/live.xml -logFile -
docker compose down
```

The results list how long each turn took, in the editor on the ground PC (an M3 Mac). With the stand-in, from the head turning to the instruments showing the gimbal there: 0.25 to 0.35 s, most of it the instruments smoothing the gimbal angles (a spring with a 0.1 s smoothing time). With fly-video's pictures, from the head turning to the picture there: 0.11 to 0.20 s, because the pictures' directions are not smoothed. The video test also counts the pictures: 28.5 to 29 per second of fly-video's 30. Without `IMMERSIVE_FLY_LIVE=1` the tests are skipped.

Meta's own check of the project for the Quest (its Project Setup Tool), as a JSON report:

```bash
$UNITY -batchmode -projectPath vr_app -buildTarget Android -executeMethod ImmersiveFly.Vr.Editor.MetaSetupReport.Write -reportFile /tmp/meta-report.json -quit -logFile -
```

Every Required and Recommended check passes, except "Newest Meta XR Simulator not installed" on a computer without the simulator. Two Optional ones stay off on purpose: Application SpaceWarp (it needs motion vectors the app does not draw) and GPU skinning.

In the editor, Meta's tool is a page in **Edit > Project Settings > Meta XR**. Read it, but do not press **Fix All**: its optional fixes change how the app renders and builds, untested. Settings change in `ProjectSetup.cs`. If someone pressed it, run **Immersive Fly > Configure Project** to put the tested settings back; an EditMode test fails until then.

CI runs the .NET tests and checks the Unity version and the package versions (`VR app core (C#)`). It does not run Unity, which needs a license on the CI machine.

## Settings and versions

| | |
|---|---|
| Unity | 6000.3.31f1 (6.3 LTS), URP 17.3.0 |
| Meta XR Core SDK | 210.0.0, from Meta's package registry (`npm.developer.oculus.com`) |
| XR | OpenXR 1.19.0 with Meta XR Feature, XR Management 4.7.0, XR Hands 1.10.0, Input System 1.20.2 |
| Android | app ID `com.immersivefly.vr`, API 32 to 34, ARM64, IL2CPP, Vulkan, GameActivity |

Meta deprecated its Oculus XR plugin on Unity 6 and recommends OpenXR, so the app uses OpenXR. `ProjectSetup` sets everything else, with a comment for each choice. Meta's SDK is under Meta's own license; Unity downloads it and it is not in git.

## Not done yet

- **The real camera.** fly-video draws a simulated camera from the telemetry. How the real camera's video gets from the drone to the ground PC is still to settle with the drone team ([docs/video.md](../docs/video.md)).
- **On the headset.** The app is built and tested on the ground PC (the tests above, and the APK build). The first run on a Quest 3 is the next check: the instruments, head tracking, and the pictures over the Wi-Fi, with how long the headset takes to decode each one.

## Safety

- Head tracking only moves the gimbal. It never controls flight.
- Hands and body control nothing for now. Anything that ever flies the drone follows the same rules as the cockpit sticks: in the simulator through the bridge's `sim_only` guard, and on the real aircraft through the safety pilot's radio trainer port after a design review.
