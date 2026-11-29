# interfaces

JSON Schemas for every message passed between modules. Code and tests check their output against them.

| File | Message | From | To |
|---|---|---|---|
| `telemetry.schema.json` | Telemetry frame | `ground/bridge` (fly-bridge live, or fly-replay from a log), over WebSocket, 20 per second | the cockpit display (`ground/cockpit_display`), later the VR app and the chair |
| `controls.schema.json` | Controls packet | `ground/controls` (fly-controls, the cockpit joystick, throttle and pedals), over UDP, 50 per second | `ground/bridge`, which passes the sticks to SITL only |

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
    "landed_state": {"value": "in_air", "stale": false}
  }
}
```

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

## Changing a schema

1. Change the schema file and the code that writes the message. For the telemetry frame that is `FIELDS` in `ground/bridge/src/fly_bridge/telemetry.py`. A test checks that both list the same fields in the same order.
2. Update this README.
3. If old readers would break, raise `version`.
