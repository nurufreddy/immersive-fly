"""Loaded by pytest before the test modules.

Importing the package first sets pymavlink to MAVLink 2 with ArduPilot's messages
(see src/fly_bridge/__init__.py), so the tests build the same messages the bridge sends.
"""

import fly_bridge  # noqa: F401
