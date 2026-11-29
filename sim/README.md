# sim

ArduPilot SITL in Docker: ArduPlane 4.7.3 with the quadplane frame.

SITL (software in the loop) runs the real ArduPilot flight code on a computer, with a physics model in place of the aircraft and its sensors. It speaks MAVLink over TCP, the same protocol a real flight controller speaks over a telemetry radio, so QGroundControl and our code connect to it the way they will connect to the real VTOL later.

## Run it

```bash
docker compose up sim
```

- The first run builds the image, which takes 5 to 10 minutes on an Apple Silicon Mac, mostly downloading and compiling ArduPilot. Later runs start in a second.
- About 45 seconds after start the plane is ready to arm (GPS lock and EKF startup).
- Stop it with Ctrl+C, or run `docker compose down` from another terminal.

The log should show:

```text
Starting ArduPlane SITL, quadplane frame. Home -35.363261,149.165230,584,353, speedup 1.
...
SERIAL0 on TCP port 5760
...
SERIAL1 on TCP port 5762
...
SERIAL2 on TCP port 5763
```

## Ports

| TCP port | ArduPilot port | Used by |
|---|---|---|
| 5760 | SERIAL0 | QGroundControl on your computer |
| 5762 | SERIAL1 | `ground/bridge`: the bridge in compose connects here |
| 5763 | SERIAL2 | Spare: scripts and tools, such as `read-attitude` |

Checked on Plane-4.7.3:

- SITL's source sets SERIAL0 to `tcp:0:wait`, SERIAL1 to `tcp:2` and SERIAL2 to `tcp:3`, counted from base port 5760. We start SERIAL0 without `:wait`, so the simulation runs before anything connects.
- The startup log lists the three ports, the smoke test gets a HEARTBEAT on each, and all three speak MAVLink 2.
- SERIAL5 is not a TCP port: it connects to the simulated camera gimbal inside the simulator ("The camera gimbal" below). The log says `SIM connection avt_cm62_gimbal:(null) on SERIAL5`.
- **Each port serves one client at a time.** A second client on the same port gets nothing until the first one disconnects, so give every tool its own port.
- The ports are published on 127.0.0.1 only, so other computers on the network cannot connect. Other compose services reach the simulator at `sim:5762`.

## Check it without QGroundControl

```bash
uv run sim/smoke_test.py               # TCP 5760
uv run sim/smoke_test.py --port 5763   # TCP 5763
```

Expected output:

```text
HEARTBEAT from system 1, component 1: MAV_TYPE_FIXED_WING
Q_ENABLE = 1: quadplane frame is on
PASS
```

The test only reads. It sends no flight commands. CI runs it on amd64 and arm64 whenever `sim/`, `ground/bridge/`, `compose.yaml` or the CI workflow change. A port that already has a client makes the test wait: QGroundControl usually holds 5760 and the bridge holds 5762, so use 5763 then.

`MAV_TYPE_FIXED_WING` is expected. ArduPlane reports a quadplane as a fixed wing unless the `Q_MAV_TYPE` parameter says otherwise.

## Connect QGroundControl

These steps match QGroundControl 5.1.5.

1. Start the simulator with `docker compose up sim`.
2. In QGroundControl, click the Q logo at the top left, then **Settings**.
3. Open **Comm Links** and click **Add**. In **Add New Link** set:
   - Name: `SITL`
   - Type: `TCP`
   - Server Address: `127.0.0.1`
   - Port: `5760`

   Click **Save**.
4. Select `SITL` in the list and click **Connect**.
5. Click the Q logo, then **Fly**. The plane appears on the map at CMAC, ArduPilot's test field near Canberra, Australia. The flight mode reads `FBWA`.

## Hover in QHOVER

QHOVER is a QuadPlane mode: the lift motors keep the plane level, and the throttle stick sets the climb rate, so a centered stick holds altitude.

QGroundControl shows the mode names that ArduPilot sends, so the flight mode menu lists **QHover**, **QLand** and **FBWA**.

The simulator has no RC transmitter, so use QGroundControl's on-screen joystick. It sends MAVLink `MANUAL_CONTROL` messages, which ArduPilot treats as stick input.

Do not use the **Takeoff** button in the left toolbar for this. Because the quadplane reports as a fixed wing, it puts ArduPlane in TAKEOFF mode: an airplane takeoff that climbs out to 50 m.

1. Click the Q logo, then **Settings** > **Fly View**. Turn **Virtual Joystick** on and **Auto-Center Throttle** off.

   Auto-Center Throttle must be off because ArduPlane only arms with the throttle at the bottom ("Throttle (RC3) is not neutral"), and with auto-center on the throttle always rests in the middle.
2. Go back to **Fly**. Two sticks appear. The left stick is throttle (up and down) and yaw. The right stick is pitch and roll. Put the left stick at the very bottom: drag it straight down past the bottom edge of its circle and let go. QGroundControl stops it at exactly zero throttle.

   Do this before every arm. The stick stays wherever you left it, and QGroundControl moves it to the middle when you change the Auto-Center setting.
3. Click the flight mode at the top (`FBWA` after a start), then press and hold **QHover** until the mode changes. QGroundControl asks you to hold every mode change.
4. Wait until the status at the top reads **Ready**. Click it, click **Arm**, then press and hold the **Arm** button until it confirms.
5. Drag the left stick up past the middle. The plane climbs.
6. Bring the stick back to about the middle. The plane holds its altitude: that is the hover.
7. To land, press and hold **QLand** in the flight mode menu. The plane descends, lands, and disarms by itself.

To bring the plane home and land there, press and hold **QRTL** in the flight mode menu instead. Tested in this simulator: from 117 m away it climbed to 15 m, flew back as a quadplane, landed 0.0 m from home and disarmed by itself. Do not use the **Return** button: that is plain RTL, which circles home as an airplane and never lands.

To fly again after a landing, switch back to **QHover** first. ArduPlane does not arm in QLand.

Measured in this simulator with QGroundControl's joystick messages:

| Left stick | Climb rate |
|---|---|
| 80% | +1.6 m/s |
| 60% | +0.4 m/s |
| 54% | +0.05 m/s |
| 48% to 52% | 0 (hover) |
| 46% | -0.05 m/s |
| 40% | -0.3 m/s |

## The camera gimbal (M7)

The simulator has a simulated camera gimbal: SITL's model of an AVT CM62, started with `--serial5 sim:avt_cm62_gimbal` in `entrypoint.sh`. It speaks MAVLink Gimbal Protocol v2, the protocol we plan for the real plane. ArduPilot is its gimbal manager: ground stations send it angles, and it reports where the camera points.

Checked on Plane-4.7.3 with this gimbal:

- `GIMBAL_MANAGER_SET_PITCHYAW` turns it within a fraction of a second. Without the `YAW_LOCK` flag, yaw is relative to the nose. Pitch is relative to the horizon.
- It turns -45 to 45 degrees up and down, and all the way round. ArduPilot keeps commands inside that: -100 degrees of pitch becomes -45.
- When messages stop, it stays where it last pointed. The `NEUTRAL` flag brings it back to center.
- ArduPilot reports it as `GIMBAL_DEVICE_ATTITUDE_STATUS` (from system 1, component 1) when asked for it, with the flag `YAW_IN_VEHICLE_FRAME`. The gimbal also sends its own HEARTBEAT as component 154.

There is no camera picture in the simulator, only the direction. The cockpit display shows it under the status chips.

## Look around with fly-look (M7)

1. Start everything: `docker compose up`.
2. In a second terminal: `cd ground/controls`, then `uv run fly-look`.
3. The arrow keys turn the camera, Space centers it, Q quits ([ground/controls/README.md](../ground/controls/README.md)). The cockpit display shows where the camera points, and a green HEAD pill.

When fly-look quits or goes silent for half a second, the bridge centers the camera.

## Fly with the cockpit controls (M6)

A USB joystick, throttle and pedals can fly the simulator instead of QGroundControl's on-screen joystick. fly-controls reads them on your computer and the bridge passes them to the simulator. [ground/controls/README.md](../ground/controls/README.md) has the setup.

1. Start everything: `docker compose up`.
2. In QGroundControl, **Settings** > **Fly View**: turn **Virtual Joystick** off, so only one program sends stick input.
3. In a second terminal: `cd ground/controls`, then `uv run fly-controls`. It prints `Sticks active: sending to the bridge.` and the cockpit display shows a green STICKS pill.
4. Pull the throttle lever all the way back. In QGroundControl, switch to **QHover** and arm, as in steps 3 and 4 of "Hover in QHOVER".
5. Push the throttle lever past the middle to climb, and bring it back to the middle to hover. The stick rolls and pitches the plane, the pedals turn it.
6. To land, switch to **QLand** in QGroundControl.

If a device is unplugged, or fly-controls stops, the bridge gives control back to the simulator's own sticks within half a second, and the display shows CONTROLS LOST. The simulator's own throttle sits at the bottom, so in QHover the plane sinks and lands.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `SITL_HOME` | `-35.363261,149.165230,584,353` (CMAC) | Start location: latitude, longitude, altitude in m, heading in degrees |
| `SITL_SPEEDUP` | `1` | Simulation speed. 1 is real time. |

Set them in the shell, for example `SITL_SPEEDUP=2 docker compose up sim`, or in a `.env` file next to `compose.yaml` (git ignores `.env`).

Every start uses `--wipe`, so parameters reset to the defaults: ArduPilot's `quadplane.parm`, then ours in `immersive-fly.parm`. Changes made in QGroundControl last until the simulator restarts.

## Our parameters

`sim/immersive-fly.parm` is loaded after ArduPilot's `quadplane.parm` (`--defaults quadplane.parm,immersive-fly.parm` in `entrypoint.sh`), so its values win:

| Parameter | Value | Why |
|---|---|---|
| `MAV_GCS_SYSID` | 254 | ArduPilot takes stick input (RC override, MANUAL_CONTROL) only from ground station system IDs. With `MAV_GCS_SYSID_HI` above it, they are a range. |
| `MAV_GCS_SYSID_HI` | 255 | So the range is 254 to 255: the bridge (254) for the cockpit sticks, and QGroundControl (255) for its virtual joystick. |
| `MNT1_TYPE` | 6 | The first camera mount is a MAVLink gimbal (MAVLink Gimbal Protocol v2). |
| `SERIAL5_PROTOCOL` | 2 | SERIAL5, where the simulated gimbal is, speaks MAVLink 2. |

Checked on Plane-4.7.3: with these values the simulator takes RC override from system IDs 254 and 255 and ignores 253.

## Build details

- Two stages on Ubuntu 24.04. The build stage compiles `arduplane`, which includes SITL's simulated gimbals. The runtime image (about 150 MB) keeps only the binary, `quadplane.parm`, `immersive-fly.parm`, and `tini`, which forwards stop signals so `docker compose down` takes under a second.
- The release is pinned with the build args `ARDUPILOT_TAG` (`Plane-4.7.3`) and `ARDUPILOT_COMMIT`. The build stops if the tag points at a different commit.
- The build fetches all of ArduPilot's git submodules, like the `git clone --recursive` in ArduPilot's BUILD.md.
- `JOBS` (default 4) sets the number of parallel compile jobs. If the build gets killed for lack of memory, run `docker compose build --build-arg JOBS=2 sim`.
- The simulator runs as the non-root user `sitl`.

## Upgrade ArduPilot

1. List the stable tag and the release tags:

   ```bash
   git ls-remote --tags https://github.com/ArduPilot/ardupilot ArduPlane-stable 'Plane-*'
   ```

   The current stable release is the `Plane-x.y.z` tag with the same commit hash as `ArduPlane-stable`.
2. Set `ARDUPILOT_TAG` and `ARDUPILOT_COMMIT` in `sim/Dockerfile`.
3. Rebuild with `docker compose build sim`, run the smoke test, and fly the QHOVER steps above.
4. Check that the facts in this README still hold: the SITL ports, the quadplane defaults, the gimbal, and the QGroundControl steps. CI's live head tracking test checks the gimbal.

## Troubleshooting

- **`port is already allocated`**: another program uses the port. Find it with `lsof -nP -iTCP:5760 -sTCP:LISTEN`.
- **QGroundControl does not connect**: check that `docker compose ps` shows `sim` running, and that the link is TCP to `127.0.0.1` port `5760` with nothing else connected to that port.
- **Tapping a mode does not change the mode**: **Edit Displayed Flight Modes** is on. While it is on, tapping a mode only shows or hides it. Turn it off in the expanded flight mode menu (the small round **>** button at its top right corner).
- **QHover is not in the flight mode menu**: open the expanded flight mode menu, turn on **Edit Displayed Flight Modes**, switch **QHover** on, then turn **Edit Displayed Flight Modes** off again.
- **"PreArm: QLand mode not armable"**: ArduPlane does not arm in QLand. Switch to QHover, then arm. After a landing, ArduPilot repeats this message about every 30 seconds while the plane sits disarmed in QLand. It is a reminder, not a fault.
- **Arming fails with "Throttle (RC3) is not neutral"**: the left stick is not all the way down, or Auto-Center Throttle is on. Drag the stick down past the bottom of its circle (that is exactly zero), then arm again. Or, with no dragging: in **Settings** > **Fly View**, turn **Virtual Joystick** off and on again. QGroundControl then builds a new stick, which starts at the bottom.
- **The virtual joystick has no effect**: ArduPilot only takes stick input from the ground station system IDs in `MAV_GCS_SYSID` to `MAV_GCS_SYSID_HI`, 254 to 255 in our simulator. In QGroundControl, **Settings** > **Telemetry** > **MAVLink System ID** must stay at 255.
- **The plane took off like an airplane and keeps circling**: the **Takeoff** button uses ArduPlane's TAKEOFF mode, and **Return** switches to RTL, which circles home at 20 m and does not land (`Q_RTL_MODE` is 0). To land, press and hold **QLand** in the flight mode menu. To start over, stop the simulator with Ctrl+C or `docker compose down`.
- **The plane sinks and lands by itself in QHover**: stick input stopped, for example because the virtual joystick was turned off or QGroundControl disconnected. After 3 seconds without input, ArduPilot falls back to the simulator's own throttle, which sits at the bottom. With the cockpit controls this happens within half a second when a device is unplugged or fly-controls stops: the bridge gives control back on purpose.
