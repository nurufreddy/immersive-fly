# Camera video for the headset (M9)

How the drone's camera picture gets to the Quest 3, why each picture carries the direction the camera pointed, what we chose for now, and what we still need from the drone team. Written for M9 (December 2026): part 1 added `fly-video` on the ground PC ([ground/video/README.md](../ground/video/README.md)), part 2 the pictures in the VR app ([vr_app/README.md](../vr_app/README.md)).

## What the pilot needs

The pilot sees the drone's camera in the headset, and the camera turns when the pilot's head turns (M7: head packets turn the gimbal). The picture should arrive with as little delay as possible, and the delay must not make the pilot sick.

SITL has no camera. Until the drone has one, `fly-video` draws the picture a camera on the simulated drone would see, from the bridge's telemetry, and serves it like a real camera would be served. The headset does not need to know the difference.

## Delay, and why each picture says where the camera pointed

Meta's rendering guide puts the threshold for compelling VR "at or below 20ms" of motion-to-photon latency: the time from a head movement to the updated image. Above 60 ms, it says, head motion and the virtual world "start to feel out of sync, causing discomfort and disorientation". It also says that latency "will be more uncomfortable the more variable it is", and that the goal is "the lowest and least variable latency possible".

A camera on a drone cannot meet 20 ms. Each picture has to be taken, compressed, sent over the radio and decoded, and the gimbal itself needs time to turn. In SITL the whole loop (head packet, bridge, simulated gimbal, telemetry, fly-video, picture) took about 0.3 s for a 35 degree head turn.

If the picture were fixed to the face, like a screen strapped to the head, every head turn would drag the world along until the camera caught up: exactly the mismatch Meta warns about. So we use **display anchoring**, the term in the team's concept:

1. Each picture carries where the camera pointed when it was taken (`camera` in the frame header, [interfaces/video.schema.json](../interfaces/video.schema.json)).
2. The headset draws the picture on a panel in that direction in the virtual world.
3. The headset tracks the head itself, at its full frame rate. Meta's Asynchronous TimeWarp adjusts each frame to the newest head pose just before it is shown, "so even if the state of the world is out of date, your view of it should feel affixed to the real world".

The result: turning the head never smears the picture across the view. The panel stays where it is in the world, and the camera's delay shows only as the panel catching up when the camera turns. The VR app places fly-video's pictures this way, and its own stand-in picture when there are none (part 2, below).

## Getting pictures to the headset

| Option | Good | Hard |
|---|---|---|
| **JPEG pictures over HTTP** (chosen for now) | Unity's `DownloadHandlerTexture` decodes a downloaded image "on a worker thread instead of the main thread", so decoding does not hold up the headset's frames. Works in the Unity editor and on any device, so it can be tested without a headset and in CI. Each picture's header rides along in the HTTP response. | More data than a video codec: about 16 to 37 kB per picture, 4 to 9 Mbit/s at 30 pictures per second. The headset decodes JPEG in software (to be measured on the Quest 3). |
| **WebRTC** with Unity's package (`com.unity.webrtc` 3.0.0) | Video codecs (H.264) at low delay. The package lists Unity 6000.3 and Android ARM64, which is what the Quest 3 runs. | Unity does not mention the Quest. It needs a WebRTC sender and a signalling step on the ground PC, and the camera direction has to travel separately and be matched to each video frame. Needs a headset to test. |
| **A native H.264 decoder** (Android MediaCodec, through a Unity plugin) | The least delay and data. Android 11 added a low-latency decoding mode, in which the decoder returns frames "as soon as possible", where the chip's decoder supports it. | Native Android code that only runs on the headset, so it cannot be tested in the editor or in CI. |

Why JPEG over HTTP now: it works today with SITL, every part can be tested without a headset, it uses Unity's own APIs, and the camera direction travels with each picture. When the real camera arrives, or the Quest shows that JPEG costs too much, the next step is WebRTC or a native decoder. The frame header's idea (each picture says where the camera pointed) carries over to either.

Why one picture per request rather than a stream: the headset asks for "the next picture after number N" (`GET /frame.jpg`, long polling). Each answer is one JPEG, which `DownloadHandlerTexture` decodes on its worker thread. `fly-video` keeps only the newest picture, so a slow client never builds up a queue of old ones: it skips pictures instead of falling behind. The MJPEG stream (`/stream.mjpg`) is for a browser or a video player on the ground PC.

The other way to decode, `Texture2D.LoadImage`, is a plain call from a script that returns once the image is decoded, so the decoding would happen inside one of the headset's frames.

Plain `http://` on the headset: Unity only lets `UnityWebRequest` use plain HTTP when `PlayerSettings.insecureHttpOption` allows it (`NotAllowed`, `DevelopmentOnly` or `AlwaysAllowed` in Unity 6000.3). The headset reaches the ground PC over the local network, where there is no certificate for the ground PC's address, so `ProjectSetup` sets `AlwaysAllowed` (an EditMode test checks it).

Android has a rule about plain HTTP too, and Meta's SDK writes one into the APK: a network security config, `network_sec_config.xml`, with `cleartextTrafficPermitted="false"` (seen in the built APK with `aapt2`). Android's documentation says its "HTTP and FTP stacks, `DownloadManager`, and `MediaPlayer`" then refuse plain HTTP, and that the rule "is honored on a best-effort basis": "there's no expectation that the `Socket` API honors this flag". Unity's Android player makes its web requests with its own copy of libcurl, in native code (its library carries libcurl 8.23.0 and prints the same "Curl error" messages as the editor), and the telemetry WebSocket and the head packets use .NET's sockets. So the rule does not cover the app's traffic. It would cover Android's Java network code, which the app does not use, and Unity's `VideoPlayer` playing an `http://` address. The first run on a Quest 3 confirms this.

## How the headset shows the pictures (part 2)

`VideoFeed` (in `vr_app/Assets/Scripts/App`) gets the pictures. `VideoFrames`, `VideoPoll` and `VideoPanelModel` (in `Assets/Scripts/Core`, tested with plain .NET) read each picture's header, decide what to ask for next, and where the panel goes.

- **Asking.** One request at a time: `GET /frame.jpg?wait=2` for the first picture, then `?after=N&session=S&wait=2` with the newest picture's number and session. fly-video answers as soon as it has a newer picture, or after 2 s with `204 No Content`, and the app asks again at once. A request with no answer after 5 s is given up. After a failure (fly-video not running, the Wi-Fi gone) the app asks again a second later. When fly-video restarts, its new session makes it answer with its newest picture.
- **Decoding.** `UnityWebRequestTexture` with `DownloadHandlerTexture` decodes each JPEG on a worker thread into a new texture, with no copy of the pixels for scripts (`readable` off) and no smaller copies (no mipmaps: the panel is larger than the picture). The texture before the newest is destroyed when the next one comes, so textures never pile up, and the one on the panel is never destroyed while it is drawn.
- **Where.** The cockpit turns with the plane, so the panel's direction from the nose is the camera's compass yaw from the header minus the plane's heading now (ATTITUDE's yaw, as fly-video uses, smoothed like the HUD's heading). Pitch and roll are the camera's. A picture taken looking east, with the plane now flying north, goes 90 degrees to the right. A picture without a direction (the test pattern) goes straight ahead.
- **How big.** At 1.6 m from the eyes, the panel is 2 × 1.6 m × tan(fov / 2) wide, so it takes up as much of the pilot's view as the picture took of the camera's: 2.0 m by 1.125 m for 64 degrees, 3.2 m by 1.8 m for 90 degrees. The height follows the picture's shape.
- **The label.** A line just above the panel, starting at its left edge, says what the picture is and where the camera points, for example "SIMULATED CAMERA · 30° right · 10° down". It stays outside the picture because the picture can carry text of its own: fly-video writes its caption (the picture's number, the time and where the camera faced) at the picture's top left, and a real camera may show text on its picture too. The label goes above the panel because the instruments start just below it.
- **When the pictures stop.** After 0.5 s without a new picture, the label turns grey and the last picture stays. After 1.5 s the video counts as lost: the stand-in picture comes back, placed the same way from the telemetry, and the label says VIDEO LOST in red. The stand-in camera only draws while its picture is shown, to save the headset's GPU.

## What part 2 measured

In the Unity editor on the M3 MacBook, with the SITL stack in Docker, in two runs of the live tests (`vr_app/Assets/Tests/PlayMode/LiveSitlTests.cs`):

- The app got 28.5 and 29 pictures per second of fly-video's 30. The newest picture was 58 and 62 ms old at the median, counted from fly-video taking it (before drawing it) to the moment the app looked, so this includes drawing, the JPEG, the request and the wait for the next picture. The worst moments were 165 and 450 ms.
- From the head turning 40 degrees to the picture there (within 3 degrees): 0.11 to 0.16 s, and 0.11 to 0.20 s back to straight ahead. This includes the simulated gimbal turning.
- The same loop with the stand-in picture took 0.25 to 0.35 s. The stand-in follows the instruments' reading of the gimbal, which is smoothed (a spring with a 0.1 s smoothing time); the pictures' directions are not.

The headset will differ: it fetches the pictures over Wi-Fi and decodes them on its own processor. The first run on a Quest 3 measures that.

## What part 1 measured

The simulated camera on an M3 MacBook (960 by 540 pixels, two threads, JPEG quality 80), per picture:

| View | Processor time | Time to draw | JPEG |
|---|---|---|---|
| In the air, level, 100 m up | 11 ms | 7 ms | 28 kB |
| Looking down 20 degrees, 50 m up | 15 ms | 8 ms | 37 kB |
| Sitting on the pad, level | 27 ms | 14 ms | 16 kB |
| Straight down at the pad, 50 m up | 20 ms | 10 ms | 16 kB |

Encoding the JPEG takes about 1 ms. At 30 pictures per second that is 0.3 to 0.8 of one processor core, and none at all while nobody watches: `fly-video` only draws while a client asks for pictures. In Docker on the same Mac, with the whole SITL stack running and one stream open on the pad, `docker stats` showed the `video` container at about 51% of one core and 80 MB of memory, and 1% once the stream closed.

The SITL loop, from the live test (`ground/video/tests/test_live_video.py`): the picture showed a 35 degree head turn 0.16 to 0.29 s after the head packets started, which includes the simulated gimbal turning. The camera was back on the nose 0.68 to 0.80 s after the head packets stopped, of which 0.5 s is the bridge waiting before it centers the camera. Right after SITL starts, its simulated gimbal took about 8 s to answer at all, so the test allows 30 s for the first turn, like the bridge's head test.

## Questions for the drone team

1. Which camera and gimbal? If it is the SIYI A8 mini: ArduPilot's docs give its video as an RTSP stream at `rtsp://192.168.144.25:8554/main.264`, and ArduPilot drives SIYI gimbals with SIYI's own protocol (`MNT1_TYPE` 8).
2. How does the video reach the ground PC? Which video radio, and what comes out on the ground side: Ethernet with RTSP, HDMI, or USB?
3. Which codec, resolution and frame rate, and how long from the lens to the ground PC?
4. The camera's horizontal field of view, so the headset's panel can match it.
5. Does the real aircraft report where the gimbal points (the bridge reads `GIMBAL_DEVICE_ATTITUDE_STATUS`), and how does that line up in time with the pictures? Display anchoring needs both to describe the same moment.

## Sources

Checked on 2026-12-19 and 2026-12-20.

- Meta, Rendering best practices (latency): <https://developers.meta.com/vr/resources/bp-rendering/>
- Meta, Understanding Gameplay Latency for Oculus Quest, Oculus Go and Gear VR (Asynchronous TimeWarp): <https://developers.meta.com/horizon/blog/understanding-gameplay-latency-for-oculus-quest-oculus-go-and-gear-vr/>
- Unity 6000.3, DownloadHandlerTexture: <https://docs.unity.com/en-us/engine/6000.3/script-reference/unityengine/networking/downloadhandlertexture>
- Unity 6000.3, ImageConversion.LoadImage: <https://docs.unity.com/en-us/engine/6000.3/script-reference/unityengine/imageconversion/loadimage>
- Unity 6000.3, InsecureHttpOption: <https://docs.unity.com/en-us/engine/6000.3/script-reference/unityeditor/insecurehttpoption>
- Android, the `<application>` element, `android:usesCleartextTraffic`: <https://developer.android.com/guide/topics/manifest/application-element>
- Unity WebRTC 3.0.0, Requirements: <https://docs.unity3d.com/Packages/com.unity.webrtc@3.0/manual/requirements.html>
- Android, Low latency media: <https://source.android.com/docs/core/media/low-latency-media>
- ArduPilot, SIYI gimbals: <https://ardupilot.org/plane/docs/common-siyi-zr10-gimbal.html>
