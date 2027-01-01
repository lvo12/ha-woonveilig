"""The Woonveilig / Egardia integration."""

from __future__ import annotations

import logging

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import WoonveiligClient
from .const import CONF_SCAN_INTERVAL, DOMAIN
from .coordinator import WoonveiligConfigEntry, WoonveiligCoordinator, issue_ids
from .entity import gateway_device_fields

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: WoonveiligConfigEntry) -> bool:
    """Set up a gateway."""
    client = WoonveiligClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    coordinator = WoonveiligCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    # Version 1.0 identified a gateway by its address; the MAC address survives a new address.
    mac = coordinator.mac
    if mac and entry.unique_id != mac:
        taken = any(
            other.unique_id == mac
            for other in hass.config_entries.async_entries(DOMAIN)
            if other.entry_id != entry.entry_id
        )
        if not taken:
            hass.config_entries.async_update_entry(entry, unique_id=mac)

    # The gateway device comes first, so the wireless devices can name it as their hub.
    gateway = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **gateway_device_fields(coordinator)
    )
    coordinator.gateway_device_id = gateway.id

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WoonveiligConfigEntry) -> bool:
    """Unload a gateway; reloading also switches commands on again after a mismatch."""
    for issue_id in issue_ids(entry.entry_id):
        ir.async_delete_issue(hass, DOMAIN, issue_id)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: WoonveiligConfigEntry) -> None:
    """Forget the repair issues of a removed gateway, also one that never loaded."""
    for issue_id in issue_ids(entry.entry_id):
        ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_migrate_entry(hass: HomeAssistant, entry: WoonveiligConfigEntry) -> bool:
    """Migrate an entry from an older version."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        # 1.2: the update interval moved from the entry data to the options.
        data = dict(entry.data)
        options = dict(entry.options)
        if CONF_SCAN_INTERVAL in data:
            options.setdefault(CONF_SCAN_INTERVAL, data.pop(CONF_SCAN_INTERVAL))
        hass.config_entries.async_update_entry(entry, data=data, options=options, minor_version=2)
        _LOGGER.debug("Migrated entry %s to version 1.2", entry.entry_id)
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: WoonveiligConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow removing a device that the gateway no longer lists."""
    current = set(entry.runtime_data.data.devices) | {entry.entry_id}
    return not any(
        domain == DOMAIN and identifier in current
        for domain, identifier in device_entry.identifiers
    )
