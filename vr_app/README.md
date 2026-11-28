# vr_app

Placeholder for the Meta Quest app, built in Unity. Work has not started.

Planned:

- Show the drone camera video in the headset.
- Turn the camera when the head turns, with MAVLink Gimbal Protocol v2 through `ground/bridge`.
- Draw a HUD: airspeed, altitude, horizon, battery.
- Subtract the motion chair's movement from the head pose, so chair motion does not move the camera (head tracker motion compensation).

The app gets telemetry from `ground/bridge` over UDP. Each message format gets a JSON Schema in `interfaces/` before code uses it.

Safety: head tracking only moves the gimbal. It never controls flight.

When the Unity project is created, add the Unity template from https://github.com/github/gitignore as `vr_app/.gitignore`, so generated files stay out of git.
