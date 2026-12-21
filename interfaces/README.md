# interfaces

JSON Schemas for every message passed between modules. Code and tests check their output against them.

| File | Message | From | To |
|---|---|---|---|
| `telemetry.schema.json` | Telemetry frame | `ground/bridge` (fly-bridge live, or fly-replay from a log), over WebSocket, 20 per second | the cockpit display (`ground/cockpit_display`), later the VR app and the chair |
| `controls.schema.json` | Controls packet | `ground/controls` (fly-controls, the cockpit joystick, throttle and pedals), over UDP, 50 per second | `ground/bridge`, which passes the sticks to SITL only |
| `head.schema.json` | Head packet | the head tracker: `ground/controls` (fly-look, the arrow keys) now, the Quest app later, over UDP, 50 per second | `ground/bridge`, which points the camera gimbal there, in SITL only |
| `video.schema.json` | Video frame header | `ground/video` (fly-video), with each camera picture over HTTP, up to 30 per second | the VR app, which places the picture where the camera pointed |

## Telemetry frame (version 1)

A real frame, from the simulator during a QHOVER climb:

```json
{
  "type": "telemetry",
  "version": 1,
  "time_monotonic_s": 451909.963,
  "time_unix_s": 1795882657.309,
  "source": "sitl",
  "link": {"connected": true, "lost": false, "heartbeat_age_s": 0.954},
  "fields": {
    "roll_rad": {"value": 6e-05, "stale": false},
    "pitch_rad": {"value": -0.00081, "stale": false},
    "yaw_rad": {"value": -0.06865, "stale": false},
    "roll_rate_rad_s": {"value": -0.0001, "stale": false},
    "pitch_rate_rad_s": {"value": -0.0002, "stale": false},
    "yaw_rate_rad_s": {"value": -0.005, "stale": false},
    "airspeed_m_s": {"value": 0.707, "stale": false},
    "groundspeed_m_s": {"value": 0.59, "stale": false},
    "climb_rate_m_s": {"value": 0.219, "stale": false},
    "heading_rad": {"value": 6.21337, "stale": false},
    "throttle_percent": {"value": 47, "stale": false},
    "altitude_rel_m": {"value": 8.563, "stale": false},
    "battery_voltage_v": {"value": null, "stale": false},
    "battery_current_a": {"value": null, "stale": false},
    "battery_remaining_percent": {"value": null, "stale": false},
    "flight_mode": {"value": "QHOVER", "stale": false},
    "armed": {"value": true, "stale": false},
    "vtol_state": {"value": "multicopter", "stale": false},
    "landed_state": {"value": "in_air", "stale": false},
    "gimbal_pitch_rad": {"value": null, "stale": true},
    "gimbal_yaw_rad": {"value": null, "stale": true}
  }
}
```

(The gimbal fields are `null` here because this flight was recorded before the simulator had a gimbal. That is what every vehicle without a gimbal sends.)

Rules for readers:

- **Units are SI**: radians, rad/s, metres, m/s, volts, amperes. Percentages are whole numbers from 0 to 100. Convert to degrees only for display.
- **Every field is `{"value", "stale"}`.** `value` is `null` when it is unknown: never received, or the vehicle does not know it. The simulator has no battery monitor, so its battery values are `null` but not stale.
- **`stale` is true** when the MAVLink message behind the field is older than 1 s, or never arrived. `flight_mode` and `armed` come from HEARTBEAT, which arrives once per second, so they use 2 s. A stale field keeps its last value, so a display can grey it out.
- **`link.lost` is true** when no HEARTBEAT came for more than 2 s, or none yet. Show LINK LOST.
- **Times:** `time_monotonic_s` is for the time between frames (it never jumps). `time_unix_s` is the wall clock.
- **`source`** is `sitl` (simulator) or `vehicle` (the real aircraft).
- **`replay`** is only in frames from fly-replay, which plays a recorded bridge log (see `ground/bridge/README.md`). Live frames do not have it. A display should then say that it shows a recording:

  ```json
  "replay": {"log": "bridge-20261128T205555Z.jsonl", "position_s": 391.2, "duration_s": 2037.6}
  ```

  `log` is the file name, which starts with the UTC time the recording started. `position_s` is the moment shown and `duration_s` the length, both in seconds from the start of the log. Readers that ignore keys they do not know keep working, so adding `replay` did not change `version`.
- **`controls`** is only in frames from a bridge connected to SITL, which takes stick input from fly-controls (M6). Frames from a bridge on the real vehicle, and replayed frames, do not have it:

  ```json
  "controls": {"state": "lost", "detail": "Unplugged: Extreme 3D"}
  ```

  `state` is `active` (the cockpit sticks fly the simulator), `lost` (they stopped, for example a device was unplugged, and control went back to the radio: show it) or `off` (no stick input, for example fly-controls is not running). `detail` says why it is lost or off, and is `null` when active. Adding `controls` did not change `version` either.
- **`head`** is like `controls`, for head tracking (M7): only in frames from a bridge connected to SITL. `active` means the camera follows the pilot's head, `lost` that the head angles stopped and the camera was centered, and `off` that no head tracker runs. Where the camera points is in the fields `gimbal_pitch_rad` and `gimbal_yaw_rad`.

## Fields

| Field | Unit | From (MAVLink) | Notes |
|---|---|---|---|
| `roll_rad` | rad | ATTITUDE.roll | Positive is right wing down |
| `pitch_rad` | rad | ATTITUDE.pitch | Positive is nose up |
| `yaw_rad` | rad | ATTITUDE.yaw | -pi to pi, clockwise from north |
| `roll_rate_rad_s`, `pitch_rate_rad_s`, `yaw_rate_rad_s` | rad/s | ATTITUDE.rollspeed, pitchspeed, yawspeed | |
| `airspeed_m_s` | m/s | VFR_HUD.airspeed | |
| `groundspeed_m_s` | m/s | VFR_HUD.groundspeed | |
| `climb_rate_m_s` | m/s | VFR_HUD.climb | Positive is up |
| `heading_rad` | rad | VFR_HUD.heading | 0 up to 2 pi. VFR_HUD sends whole degrees. |
| `throttle_percent` | % | VFR_HUD.throttle | 0 to 100 |
| `altitude_rel_m` | m | GLOBAL_POSITION_INT.relative_alt (mm) | Above home |
| `battery_voltage_v` | V | SYS_STATUS.voltage_battery (mV) | null for UINT16_MAX, or 0 (no battery monitor) |
| `battery_current_a` | A | SYS_STATUS.current_battery (cA) | null for -1 |
| `battery_remaining_percent` | % | SYS_STATUS.battery_remaining | null for -1 |
| `flight_mode` | | HEARTBEAT.custom_mode | Name from pymavlink's ArduPlane table, for example `QHOVER` |
| `armed` | | HEARTBEAT.base_mode | |
| `vtol_state` | | EXTENDED_SYS_STATE.vtol_state | `multicopter` (hovering on the lift motors), `fixed_wing`, `transition_to_fixed_wing`, `transition_to_multicopter`, `undefined` |
| `landed_state` | | EXTENDED_SYS_STATE.landed_state | `on_ground`, `in_air`, `takeoff`, `landing`, `undefined` |
| `gimbal_pitch_rad` | rad | GIMBAL_DEVICE_ATTITUDE_STATUS.q | Where the camera points, up or down from the horizon: positive is up. `null` on a vehicle without a gimbal. |
| `gimbal_yaw_rad` | rad | GIMBAL_DEVICE_ATTITUDE_STATUS.q and flags | Left or right of the nose: positive is right, -pi to pi. When the gimbal reports yaw relative to north, the bridge subtracts the vehicle's yaw. |

## Controls packet (version 1)

fly-controls (`ground/controls`) reads the cockpit devices and sends one packet 50 times per second to the bridge, on UDP 127.0.0.1:8766. A real packet, with the stick pulled back and right:

```json
{
  "type": "controls",
  "version": 1,
  "session": "9f2c41d07ab36e15",
  "sequence": 1834,
  "state": "active",
  "channels": [1732, 1850, 1500, 1500, null, null, null, null],
  "detail": null
}
```

Rules:

- **`channels`** are RC channels 1 to 8, as ArduPilot reads a radio: PWM in microseconds, 1000 to 2000, 1500 centered. ArduPilot's default order is 1 roll, 2 pitch, 3 throttle, 4 yaw. `null` means fly-controls does not drive that channel, so the radio keeps it.
- **`state`** is `active` (fly these values), `failsafe` (a device is missing: give control back to the radio now, and `detail` says why) or `stopped` (fly-controls is exiting: give control back). `channels` are all `null` unless the state is `active`.
- **`session`** is new each time fly-controls starts, and **`sequence`** counts up from 0. The bridge drops a packet that is older than one it already has from the same session, because UDP can deliver packets out of order.
- **Silence is a failsafe too.** With no packet for 0.5 s the bridge gives control back to the radio, well before ArduPilot's own 3 s override timeout (`RC_OVERRIDE_TIME`).
- The bridge only passes the sticks to a confirmed simulator, through the `sim_only` guard. On the real vehicle it does not listen on this port at all.

## Head packet (version 1)

The head tracker sends where the pilot looks 50 times per second to the bridge, on UDP 127.0.0.1:8767. Today that is fly-look (`ground/controls`, the arrow keys), later the Quest app. An example, looking 35 degrees right and 20 degrees down:

```json
{
  "type": "head",
  "version": 1,
  "session": "5be0a1c93f2d7e64",
  "sequence": 412,
  "state": "active",
  "yaw_rad": 0.61087,
  "pitch_rad": -0.34907,
  "detail": null
}
```

Rules:

- **`yaw_rad`** is left or right of straight ahead in the cockpit, positive right, -pi to pi. The camera turns with the plane, like a head in the cockpit.
- **`pitch_rad`** is up or down from level, positive up, -pi/2 to pi/2. The gimbal holds it relative to the horizon, so looking level shows the horizon even while the plane pitches.
- **`state`** is `active` (point the camera there), `lost` (the tracker lost the head, for example the headset was taken off: center the camera now, and `detail` says why) or `stopped` (the tracker is exiting). The angles are `null` unless the state is `active`.
- **`session`** and **`sequence`** work as in the controls packet.
- **Silence centers the camera too.** With no packet for 0.5 s the bridge centers the camera. The gimbal itself would stay where it last pointed.
- Head angles only move the gimbal. They never control flight. The bridge passes them only to a confirmed simulator, and on the real vehicle it does not listen on this port at all.
- The real gimbal has limits. The simulated one turns -45 to 45 degrees up and down, and all the way round, and ArduPilot keeps the angles inside them.

## Video frame header (version 1)

fly-video (`ground/video`) serves the camera pictures on HTTP port 8768. `GET /frame.jpg` answers with one JPEG, and this header as compact JSON in the HTTP header `X-Fly-Frame`. A real header from the simulated camera, with the plane on the pad facing 355.7 degrees and the camera centered:

```json
{
  "type": "video_frame",
  "version": 1,
  "session": "3f784d863134daf0",
  "sequence": 183,
  "time_unix_s": 1797727592.714,
  "source": "sim",
  "width": 960,
  "height": 540,
  "fov_h_rad": 1.11701,
  "camera": {"yaw_rad": 6.20856, "pitch_rad": 0.0, "roll_rad": 0.0},
  "telemetry_time_unix_s": 1797727592.661
}
```

Rules:

- **`camera`** is where the camera pointed when the picture was taken, so the headset can place the picture there ([docs/video.md](../docs/video.md), display anchoring). `yaw_rad` is the compass direction, clockwise from north, 0 up to 2 pi: the plane's yaw plus the gimbal's. `pitch_rad` is up or down from the horizon, positive up. `roll_rad` tilts the picture, positive right side down: 0 with a gimbal, which holds the camera level; without a gimbal the camera looks out of the nose and rolls with the plane. `camera` is `null` when the direction is not known: the test pattern, or the simulated camera without fresh telemetry (the picture then says why).
- **`fov_h_rad`** is how wide the picture is, in radians (64 degrees for the simulated camera). The headset makes its panel as wide as this angle, so things in the picture look their real size. The height follows from `width` and `height`.
- **`session`** is new each time fly-video starts, and **`sequence`** counts up from 1 within it. A client asks for the next picture after the last one it has: `GET /frame.jpg?after=183&session=3f784d863134daf0&wait=2`. fly-video answers as soon as there is a newer picture, or with `204 No Content` (and the session in `X-Fly-Session`) when none comes within `wait` seconds. When the session does not match, fly-video restarted, and it answers with its newest picture.
- **`source`** is `sim` (the simulated camera, drawn from the bridge's telemetry, because SITL has no camera) or `test` (a test pattern). The real camera will be another source.
- **Times** are wall clock seconds since 1970 UTC. `telemetry_time_unix_s` is the time of the telemetry frame the direction comes from, so the gap to `time_unix_s` shows how old the direction was. It is `null` when `camera` is.

## Changing a schema

1. Change the schema file and the code that writes the message. For the telemetry frame that is `FIELDS` in `ground/bridge/src/fly_bridge/telemetry.py`. A test checks that both list the same fields in the same order.
2. Update this README.
3. If old readers would break, raise `version`.
