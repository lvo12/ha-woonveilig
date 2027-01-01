"""Diagnostics for the Woonveilig / Egardia integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import WoonveiligConfigEntry

# Login, addresses, and the names people give their devices and panel users.
TO_REDACT = {
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    "configuration_url",
    "ip",
    "mac",
    "msg",
    "name",
    "publicip",
    "reason",
    "source",
    "title",
    "unique_id",
    "user",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: WoonveiligConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "gateway": async_redact_data(coordinator.info, TO_REDACT),
        "devices": async_redact_data(list(data.devices.values()), TO_REDACT),
        "condition": data.condition,
        "status": data.status,
        "logs": async_redact_data(data.logs, TO_REDACT),
        # A fault's reason can name a device, so only its id and state are kept.
        "faults": None if data.faults is None else async_redact_data(data.faults, TO_REDACT),
        "last_update_success": coordinator.last_update_success,
    }
