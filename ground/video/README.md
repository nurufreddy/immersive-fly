# ground/video

`fly-video` (M9): the camera picture for the VR app.

The headset shows the drone's camera on a panel, placed where the camera pointed when the picture was taken (display anchoring, see [docs/video.md](../../docs/video.md)). fly-video serves those pictures over HTTP on port 8768. Each picture is a JPEG, and its header says which picture it is and where the camera pointed ([interfaces/video.schema.json](../../interfaces/video.schema.json)).

SITL has no camera, so for now fly-video draws the picture a camera on the simulated drone would see. It follows the bridge's telemetry: where the drone is, how high, and where the gimbal points. The real camera becomes another source once the drone team has chosen it.

```text
SITL ──MAVLink──▶ ground/bridge ──WebSocket 8765──▶ fly-video ──HTTP 8768──▶ VR app (M9 part 2)
                                                        └─────────────────▶ a browser on this computer
```

fly-video never talks to the drone. It only reads the bridge's telemetry, and only sends pictures.

## Run it

`docker compose up` (repo root) starts fly-video with everything else. Open <http://127.0.0.1:8768> in a browser to watch the simulated camera.

What you see:

- The sky, and flat ground with a grid: a fine line every 20 m and a strong one every 100 m, the same as the headset's stand-in.
- At home, a grey landing pad with a white H.
- 200 m from home, a coloured square in each direction: red north, yellow east, blue south, white west. They show which way the camera faces.
- At the top, `SIMULATED CAMERA`, the picture's number, the time (UTC) and where the camera faces and how far it looks up or down.

The plane sits on the pad, so at first the pad fills the bottom of the picture. To turn the camera, run fly-look in a second terminal and use the arrow keys ([ground/controls/README.md](../controls/README.md), "Look around with fly-look"):

```bash
cd ground/controls
uv run fly-look
```

The picture follows the gimbal. Fly with QGroundControl ([sim/README.md](../../sim/README.md)) and the picture climbs and moves with the plane. When the bridge has no telemetry, the picture says why instead, for example "Waiting for telemetry from the bridge".

To run fly-video on your computer instead of in Docker, for example while changing the code:

```bash
cd ground/video
uv run fly-video --port 8769                 # the simulated camera: needs the bridge on ws://127.0.0.1:8765
uv run fly-video --port 8769 --source test   # a test pattern: no bridge needed
```

Port 8769, because fly-video in Docker already uses 8768 (or stop that one: `docker compose stop video`). Ctrl+C stops it.

## What it serves

| Address | What |
|---|---|
| `/` | A page that shows the picture, for a browser |
| `/frame.jpg` | The next picture, one per request: what the VR app asks for, again and again |
| `/stream.mjpg` | Every picture as an MJPEG stream, the format IP cameras use. A browser shows it in an `<img>`, and `ffplay http://127.0.0.1:8768/stream.mjpg` plays it. |
| `/status` | What fly-video is doing, as JSON: pictures per second, time to draw, picture size, and whether it follows the bridge. For people and tests; the fields may change. |

`/frame.jpg` takes three optional query parameters:

| Parameter | Meaning |
|---|---|
| `after=N` | The number of the last picture you have. fly-video answers with the first newer one as soon as it exists. Without it: the newest picture. |
| `session=S` | The session that number belongs to. When fly-video restarted since, its numbers began again at 1, so it ignores `after`. |
| `wait=SECONDS` | How long to wait for a new picture, 0 to 10 (default 2). With none in that time the answer is `204 No Content`, with the session in `X-Fly-Session`, and the client asks again. |

The answer is the JPEG, with its header as compact JSON in the HTTP header `X-Fly-Frame`. To see one:

```bash
curl -s -D - -o frame.jpg http://127.0.0.1:8768/frame.jpg | grep X-Fly-Frame
```

fly-video keeps only the newest picture, so a slow client skips pictures instead of falling behind. It only draws while someone asks for pictures, and stops 2 s after the last request, so it uses no processor time while nobody watches.

## The simulated camera

- **Where it points.** With a gimbal (the simulator has one, M7): the plane's yaw plus the gimbal's yaw, and the gimbal's pitch from the horizon, held level (no roll), like the real gimbal. Without a gimbal: straight out of the nose, with the plane's pitch and roll. The headset's stand-in uses the same rule. The header's `camera` says the direction each picture was taken in.
- **Where it is.** The telemetry has no position, so fly-video works it out from the ground speed and the heading, 20 times per second (dead reckoning). Wind pushes a plane sideways from its heading, so this drifts, but it moves the picture the right way. The height is `altitude_rel_m`, at least 0.3 m (the camera on the ground).
- **How wide.** 64 degrees across (`--fov`), the width of the headset's panel.
- **How it draws.** One ray per pixel, from the camera through the pixel to the ground or the sky (ray casting), with numpy, in bands of rows on two threads. Far away a grid line is thinner than a pixel, so each pixel takes the average colour of the ground it covers, and the grid fades evenly instead of flickering. Haze fades the distance into the sky. On an M3 MacBook a 960 by 540 picture takes 7 to 14 ms ([docs/video.md](../../docs/video.md) has the measurements). `src/fly_video/render.py` explains each step.
- **When it cannot draw the world**, because there is no telemetry, it is older than 1 s, the bridge lost the simulator, or the telemetry has no heading, the picture says so in words, and the header's `camera` is `null`.

## Settings

| Option | Environment variable | Default | What |
|---|---|---|---|
| `--source` | `FLY_VIDEO_SOURCE` | `sim` | `sim`: the simulated camera. `test`: a test pattern (colour bars and a moving bar), to check the video link without SITL or the bridge. |
| `--telemetry-url` | `FLY_TELEMETRY_URL` | `ws://127.0.0.1:8765` | The bridge's telemetry, for `sim`. In compose: `ws://bridge:8765`. |
| `--host` | `FLY_VIDEO_HOST` | `127.0.0.1` | Address to listen on. The Docker image sets `0.0.0.0`; compose publishes the port on 127.0.0.1 only, or to the network in LAN mode. |
| `--port` | `FLY_VIDEO_PORT` | `8768` | Port to listen on |
| `--width`, `--height` | `FLY_VIDEO_WIDTH`, `FLY_VIDEO_HEIGHT` | `960`, `540` | Picture size in pixels, 16 to 4096 |
| `--fps` | `FLY_VIDEO_FPS` | `30` | Pictures per second, 1 to 60 |
| `--quality` | `FLY_VIDEO_QUALITY` | `80` | JPEG quality, 10 to 95 |
| `--fov` | `FLY_VIDEO_FOV_DEG` | `64` | Horizontal field of view in degrees, 10 to 170 |

LAN mode (`docker compose -f compose.yaml -f compose.lan.yaml up`) opens port 8768 to the network, so the headset can reach it. Anyone on the same network can then watch the video.

## Tests and checks

```bash
cd ground/video
uv run ruff check
uv run ruff format --check
uv run pytest
```

The tests need no simulator: they check the drawing (horizon, roll, the pad, the markers), the camera direction rules, the server (long polling, the stream, bad requests, a quick stop), following the bridge (with a pretend bridge), and every header against the schema.

The live test runs against the stack, as CI does:

```bash
docker compose up -d
cd ground/video
FLY_LIVE_VIDEO=1 uv run pytest tests/test_live_video.py -v -s
```

It plays the head tracker, like the bridge's head test. It checks that the pictures come from the simulated camera, that their headers follow a head turn to 35 degrees right and 20 down, and come back to the nose when the head packets stop, and that the stream and the page work. It prints how long the picture took to follow. Settings: `FLY_VIDEO_URL` (default `http://127.0.0.1:8768`), `FLY_HEAD_ADDR` (default `127.0.0.1:8767`), `FLY_BRIDGE_WS_URL` (default `ws://127.0.0.1:8765`).

## Files

| Path | What |
|---|---|
| `src/fly_video/main.py` | Settings, starting and stopping, the status log line every 10 s |
| `src/fly_video/server.py` | The HTTP server |
| `src/fly_video/frames.py` | The newest picture, and the clients waiting for the next one |
| `src/fly_video/producer.py` | Makes pictures at a steady rate while someone watches |
| `src/fly_video/sources.py` | The simulated camera and the test pattern, and the frame header |
| `src/fly_video/camera.py` | Where the camera is and points, from the telemetry |
| `src/fly_video/render.py` | Draws the simulated camera's picture |
| `src/fly_video/telemetry.py` | Follows the bridge's telemetry, and reconnects |
| `tests/` | The tests; `test_live_video.py` is the live one |
| `Dockerfile` | The image for compose, on arm64 and amd64 |

Python 3.12, with aiohttp (the HTTP server and the WebSocket client), numpy (the drawing) and Pillow (the text and the JPEG), pinned in `uv.lock`.

## Troubleshooting

- **The picture says "Waiting for telemetry from the bridge"** or "No telemetry from the bridge": the bridge is not running, or fly-video cannot reach it. `docker compose ps` should show the bridge running. On your computer, fly-video needs `--telemetry-url` to point at the bridge.
- **"The bridge lost the link to the simulator"**: the simulator stopped or is starting. `docker compose up` starts it.
- **"Cannot listen on http://127.0.0.1:8768/ ... Is fly-video already running?"**: another fly-video, probably the one in Docker, has the port. Use `--port 8769`, or `docker compose stop video`.
- **The page loads but the picture stays dark**: fly-video draws its first picture when someone asks, which takes a moment. If it stays dark, `curl http://127.0.0.1:8768/status` shows what fly-video is doing.
- **The headset cannot reach fly-video**: start the stack in LAN mode, and check that the headset and the ground PC are on the same network ([vr_app/README.md](../../vr_app/README.md)).
