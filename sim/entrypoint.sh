#!/bin/sh
# Start ArduPlane SITL with the quadplane frame.
# Extra arguments (for example from `command:` in compose.yaml) are passed to arduplane.
set -eu

# Home location as lat,lon,alt_m,heading_deg. Default: CMAC, ArduPilot's standard test field.
SITL_HOME="${SITL_HOME:--35.363261,149.165230,584,353}"
# Simulation speed. 1 is real time.
SITL_SPEEDUP="${SITL_SPEEDUP:-1}"

echo "Starting ArduPlane SITL, quadplane frame. Home ${SITL_HOME}, speedup ${SITL_SPEEDUP}."
echo "TCP ports: 5760 SERIAL0 (QGroundControl), 5762 SERIAL1 (bridge), 5763 SERIAL2 (spare)."

# --defaults: ArduPilot's quadplane parameters, then ours (immersive-fly.parm).
# --wipe: start from default parameters every time, so every run is the same.
# --serial0 tcp:0: listen on 5760 without the default ":wait", so the simulation
# runs before any client connects. tcp:2 and tcp:3 are 5762 and 5763.
# --serial5 sim:avt_cm62_gimbal: SITL's simulated camera gimbal (an AVT CM62), which speaks
# MAVLink Gimbal Protocol v2 on SERIAL5. immersive-fly.parm sets it up (MNT1_TYPE 6).
# stdbuf: print log lines right away instead of buffering them.
exec stdbuf -oL -eL arduplane \
    --model quadplane \
    --home "${SITL_HOME}" \
    --speedup "${SITL_SPEEDUP}" \
    --defaults /opt/sitl/quadplane.parm,/opt/sitl/immersive-fly.parm \
    --wipe \
    --serial0 tcp:0 \
    --serial1 tcp:2 \
    --serial2 tcp:3 \
    --serial5 sim:avt_cm62_gimbal \
    "$@"
