# chair

Placeholder for the motion chair interface. The chair team owns this folder. Work has not started.

Planned:

- The chair gets vehicle motion from `ground/bridge` over UDP.
- The chair controller publishes a `chair_state` message at 100 Hz. The VR app uses it to subtract chair motion from the head pose.
- Each message gets a JSON Schema in `interfaces/` before code uses it.
