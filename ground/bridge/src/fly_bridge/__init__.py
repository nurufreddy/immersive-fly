"""Immersive Fly ground bridge: talks MAVLink to the vehicle.

MAVLink comes in two versions. MAVLink 2 has message IDs above 255, which MAVLink 1
cannot carry, and the gimbal messages (MAVLink Gimbal Protocol v2) are among them.
ArduPilot speaks both, and answers each link in the version it hears on it. pymavlink
chooses the version, and the message set (dialect), once, when it is first imported,
from two environment variables. They are set here, before any module of this package
imports pymavlink, so the whole bridge speaks MAVLink 2 with ArduPilot's messages.
"""

import os

os.environ["MAVLINK20"] = "1"
os.environ["MAVLINK_DIALECT"] = "ardupilotmega"

# This import must come after the settings above.
from pymavlink import mavutil

# If pymavlink was imported before this package, for example by a test helper, switch it.
if (
    mavutil.mavlink.WIRE_PROTOCOL_VERSION != "2.0"
    or mavutil.current_dialect != "ardupilotmega"
):
    mavutil.set_dialect("ardupilotmega")
