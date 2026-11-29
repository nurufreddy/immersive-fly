# cockpit_display

The cockpit display: a HUD (head-up display) in the browser, drawn from the bridge's live telemetry. TypeScript and Vite, drawn on an HTML canvas, served by nginx in Docker.

The display only listens. It sends nothing to the bridge, and the bridge ignores anything a browser sends, so nothing here can command the plane.

## Run it

With Docker, from the repo root:

```bash
docker compose up
```

Open <http://127.0.0.1:8080>. Fly in QGroundControl with the steps in [sim/README.md](../../sim/README.md), and the HUD follows. Press **F** or double-click for full screen.

For development, with the simulator and the bridge running (`docker compose up sim bridge`):

```bash
cd ground/cockpit_display
nvm use        # Node.js 24, from .nvmrc
npm ci         # the exact packages from package-lock.json
npm run dev
```

Open <http://127.0.0.1:5173>. Vite is a development server: when you save a file, the page updates at once. `npm run build` makes the files that nginx serves in Docker.

The page connects to the bridge at `ws://127.0.0.1:8765`. To use another bridge, add `?bridge=` to the address, for example <http://127.0.0.1:5173/?bridge=ws://127.0.0.1:8775>.

Without the simulator, play a recorded flight instead. fly-replay serves it on the same port, so the display needs no change (see "Replay a recorded flight" in [ground/bridge/README.md](../bridge/README.md)):

```bash
docker compose down
docker compose up --scale replay=1 replay cockpit
```

## What the HUD shows

![The cockpit display during a simulated flight: a 15 degree right bank, nose 10 degrees down, heading 003, airspeed 4.0 m/s, altitude 9.1 m](hud.jpg)

| Part | Where | What it shows |
|---|---|---|
| Artificial horizon | Middle | Sky and ground. The plane symbol stays fixed. When the plane rolls right, the horizon tilts the other way, and when the nose goes up, the horizon moves down. Pitch marks every 5 degrees, numbered every 10, dashed below the horizon. |
| Roll scale | Above the plane symbol | Marks at 10, 20, 30, 45 and 60 degrees of bank. The small triangle under the scale turns with the horizon, always points at the sky, and shows the bank angle. |
| Airspeed | Left tape | m/s. The thin bar beside it is the throttle. Below: ground speed and throttle in percent. |
| Altitude | Right tape | m above home. The thin bar beside it is the climb rate: up from the middle when climbing, down when descending, full at 5 m/s. Below: the climb rate. |
| Heading | Top | Compass heading in degrees. N, E, S and W mark 0, 90, 180 and 270. |
| Flight mode | Top left | The mode from ArduPilot, and what it does in plain words. |
| Camera | Under the chips | Only when the vehicle has a camera gimbal: a small dial with the nose at the top and a cyan wedge toward where the camera points, then the angles in words, for example `35° right · 20° down`. |
| Chips | Top right | SIMULATOR when the bridge is connected to SITL. LINK is green when telemetry is live and red when it is not. The battery shows percent and volts, or "No data" when the vehicle does not measure it (the simulator does not). |
| Flight state | Bottom | ARMED (the motors can spin) or DISARMED, then STICKS while fly-controls runs (green dot: the cockpit sticks fly the simulator, red: they stopped) and HEAD while a head tracker runs (green: the camera follows the head, red: it stopped and the camera was centered), then the VTOL state (multicopter, fixed wing, or a transition) and whether the plane is on the ground or in the air. |
| REPLAY | Above the flight state | Only while a recorded flight plays: when it was recorded (in your time zone), the position and the length, and a progress line. |
| CONTROLS LOST | Above the flight state | Only when the cockpit sticks stopped flying the simulator, with the reason, for example `Unplugged: Extreme 3D`. Control went back to the radio. |

Each color has one meaning:

| Color | Meaning |
|---|---|
| White | Live values |
| Grey | A value that stopped updating, or no data at all |
| Green | On: motors armed, link ok, cockpit sticks or head tracking in use |
| Amber | Caution: battery below 30% |
| Red | Warning: link lost, no bridge, battery below 15%, cockpit sticks or head tracking lost |
| Cyan | Information: connected to the simulator, playing a recording, or where the camera points |

## Warnings

A banner in the middle says what is wrong. While it shows, the instruments turn grey, because none of their values are live.

| Banner | When |
|---|---|
| CONNECTING | The first 2 seconds, while the page looks for the bridge |
| BRIDGE OFFLINE | The browser cannot reach the bridge's WebSocket. Check that `docker compose up` runs. The page retries every second. |
| NO DATA | Connected to the bridge, but no frame came for 1.5 s |
| LINK LOST | The bridge has no MAVLink connection to the vehicle, or no HEARTBEAT came for more than 2 s. It says how long ago the last one came. |
| UPDATE NEEDED | The bridge sends a telemetry version that this display does not read |

A single value that stops updating (stale in the telemetry frame) turns grey on its own.

CONTROLS LOST is not in the middle: the instruments stay live, and the pilot needs them most right then. It shows as a red capsule above the flight state instead, while the bridge reports the cockpit sticks as lost (the `controls` key in [interfaces/README.md](../../interfaces/README.md)). A banner in the middle takes its place, because then nothing on screen is live.

## Change the look

Everything about the look is in [src/theme.ts](src/theme.ts): colors, fonts, sizes, scale ranges and how fast values glide. Sizes are in `u`, 1% of the window's shorter side, so the HUD keeps its proportions on any screen. It is made for a landscape monitor and works in any window size.

The behavior is in [src/config.ts](src/config.ts): the bridge address, when values count as old, and the battery thresholds. Those thresholds only color the display. The aircraft's battery failsafe is set in ArduPilot parameters.

The font is [Inter](https://rsms.me/inter/) (SIL Open Font License), bundled with the page, so the display also works without internet, for example at the flying field.

## How it works

- `main.ts` starts everything. It connects to the bridge (`socket.ts`), passes each message to the model (`model.ts`), and redraws the HUD on every screen refresh with `requestAnimationFrame`, which the browser calls just before it paints, usually 60 times per second.
- `telemetry.ts` reads a frame and checks it. [interfaces/telemetry.schema.json](../../interfaces/telemetry.schema.json) is the contract with the bridge.
- `model.ts` keeps the newest frame, smooths the values, and decides what to warn about. It gives the drawing code a `HudView`, so the drawing makes no decisions of its own.
- `smoothing.ts` makes the motion smooth. The bridge sends 20 frames per second, the screen draws 60 or more, so each value glides to the newest one like a critically damped spring. Angles take the short way around, so the heading turns through north instead of spinning back.
- `layout.ts` decides where everything goes for the window size. `draw/` draws each part on the canvas.
- A canvas is an HTML element that you paint with code: lines, fills and text. The whole HUD is repainted on every frame, which a canvas handles well.

## Checks

```bash
npm run lint       # Biome: lint and formatting. npm run format fixes the formatting.
npm run typecheck  # TypeScript
npm test           # Vitest
npm run build      # the files for nginx, in dist/
```

CI runs all four in the `Cockpit display (web)` job. The integration job also builds the Docker image on amd64 and arm64, starts it next to the simulator and the bridge, and checks that nginx serves the page, its script, its stylesheet and the font.

## Tests

The tests need no simulator and no browser.

- `schema.test.ts` checks the reader against the telemetry schema with Ajv, and against frames the bridge really sent.
- `model.test.ts` checks the warnings, stale values, the battery levels and the smoothing, and plays back a recorded flight.
- `draw.test.ts` draws the HUD on a fake canvas in every state and at many window sizes. The fake canvas fails the test on any number that is not finite, which would draw nothing in a browser.
- `layout.test.ts` checks that nothing overlaps or leaves the screen, from a phone to a 4K monitor.
- `replay.test.ts` checks the `replay` key in frames from fly-replay, from reading it to drawing the REPLAY capsule.
- `controls.test.ts` checks the `controls` key from a bridge in the simulator, from reading it to drawing the STICKS pill and the CONTROLS LOST capsule.
- `head.test.ts` checks the `head` key and the gimbal fields, from reading them to drawing the HEAD pill and the camera line.

`tests/fixtures/sitl_hover_flight.frames.jsonl` holds 128 frames the bridge sent during a SITL flight: a QHOVER takeoff to 9 m, banks of 16 degrees each way, a turn through north, a climb, then the simulator was stopped (LINK LOST). It keeps every fourth frame, so 5 per second. It was recorded before the simulator had a gimbal, so its gimbal fields are `null` and stale, as the bridge sends them for any vehicle without one.

## Versions

Node.js 24 (`.nvmrc`). Each package in `package.json` has an exact version, and `package-lock.json` locks everything they need. To update one, run `npm install <package>@<version> --save-exact`, then the checks above. The Docker image builds with `node:24-slim` and serves with `nginxinc/nginx-unprivileged:1.30-alpine`, which runs nginx as a non-root user on port 8080.

## Files

| File | What it does |
|---|---|
| `index.html`, `src/style.css` | The page: one full-window canvas, and the Inter font |
| `src/main.ts` | Starts the display |
| `src/config.ts` | Bridge address, time limits, battery thresholds |
| `src/theme.ts` | The look: colors, type, sizes, scales, motion |
| `src/telemetry.ts` | Reads telemetry frames |
| `src/socket.ts` | WebSocket connection to the bridge, reconnects by itself |
| `src/model.ts` | State, smoothing and warnings, turned into a `HudView` |
| `src/smoothing.ts` | Smooth motion and angle math |
| `src/format.ts` | Display text, and what each flight mode does |
| `src/scales.ts` | Tick marks for the tapes, the heading and the pitch ladder |
| `src/layout.ts` | Where each part goes for a window size |
| `src/draw/` | Draws the horizon, tapes, heading, status and warnings |
| `Dockerfile`, `nginx.conf` | The Docker image: builds the page, then nginx serves it |
