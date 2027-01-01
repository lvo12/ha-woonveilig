"""Constants for the Woonveilig / Egardia integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "woonveilig"
MANUFACTURER: Final = "Woonveilig / Egardia"
GATEWAY_NAME: Final = "Woonveilig"

CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 3600

# How to get the gateway's local web interface switched on.
LOCAL_ACCESS_URL: Final = "https://github.com/lvo12/ha-woonveilig#local-access"
COMPATIBILITY_URL: Final = "https://github.com/lvo12/ha-woonveilig#compatibility"
ISSUES_URL: Final = "https://github.com/lvo12/ha-woonveilig/issues"

# Gateway models whose mode numbers were checked on a real alarm, as the first word of the
# version in welcomeGet. Gateway types number the modes differently, and a wrong number arms or
# disarms the alarm the wrong way, so only these models may arm and disarm.
COMMAND_MODELS: Final = frozenset({"HSGW-MAX"})
# After a command, read the mode back up to this many times, a second apart, until the gateway
# reports the mode asked for. It normally does so within a second.
CONFIRM_ATTEMPTS: Final = 10
CONFIRM_INTERVAL: Final = 1.0
# While running, report a switched-off web interface as a repair issue only after this
# many failed updates in a row, so a restarting gateway doesn't raise one.
LOCAL_ACCESS_ISSUE_AFTER: Final = 3

# The event log changes rarely; read it every few minutes, or right away when the
# alarm mode or alarm flag changes.
LOGS_INTERVAL: Final = timedelta(minutes=5)

# Sensor types in the gateway's device list (field "type").
TYPE_REMOTE_CONTROLLER: Final = 2
TYPE_DOOR_CONTACT: Final = 4
TYPE_MOTION: Final = 9
TYPE_SMOKE: Final = 11
TYPE_CO: Final = 13
TYPE_KEYPAD: Final = 15
