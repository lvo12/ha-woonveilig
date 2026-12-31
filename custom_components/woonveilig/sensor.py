"""Sensors for the Woonveilig / Egardia integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import WoonveiligConfigEntry, WoonveiligCoordinator
from .entity import WoonveiligDeviceEntity, WoonveiligGatewayEntity, async_add_device_entities

PARALLEL_UPDATES = 0


def parse_rssi(value: Any) -> int | None:
    """Parse the gateway's signal strength, such as "Strong, 9", into 9."""
    try:
        return int(str(value).rsplit(",", 1)[-1].strip())
    except ValueError:
        return None


def parse_log_time(value: Any) -> datetime | None:
    """Parse a log time such as "2026/12/04 20:48:09" in Home Assistant's time zone."""
    if not isinstance(value, str):
        return None
    try:
        naive = datetime.strptime(value.strip(), "%Y/%m/%d %H:%M:%S")
    except ValueError:
        return None
    return naive.replace(tzinfo=dt_util.get_default_time_zone())


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WoonveiligConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities([WoonveiligLastEventSensor(coordinator)])
    async_add_device_entities(
        coordinator,
        async_add_entities,
        lambda device_id, _device: [WoonveiligSignalSensor(coordinator, device_id)],
    )


class WoonveiligSignalSensor(WoonveiligDeviceEntity, SensorEntity):
    """Radio signal strength of a wireless device, from 0 to 9."""

    _attr_translation_key = "signal_strength"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: WoonveiligCoordinator, device_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"{device_id}_rssi"

    @property
    def native_value(self) -> int | None:
        """Return the signal strength."""
        device = self.device
        return None if device is None else parse_rssi(device.get("rssi"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the gateway's own wording (kept from version 1.0)."""
        device = self.device or {}
        return {"rssi_raw": device.get("rssi", "")}


class WoonveiligLastEventSensor(WoonveiligGatewayEntity, SensorEntity):
    """Time and details of the newest entry in the gateway's event log."""

    _attr_translation_key = "last_event"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: WoonveiligCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_last_event"

    @property
    def _newest(self) -> dict[str, Any]:
        logs = self.coordinator.data.logs
        return logs[0] if logs and isinstance(logs[0], dict) else {}

    @property
    def native_value(self) -> datetime | None:
        """Return the time of the newest event."""
        return parse_log_time(self._newest.get("log_time"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what happened, as worded by the gateway."""
        event = self._newest
        return {
            "action": event.get("action", ""),
            "message": event.get("msg", ""),
            "source": event.get("source", ""),
            "device_type": event.get("device_type", ""),
            "mode": event.get("mode", ""),
            "area": event.get("area", ""),
            "user": event.get("user", ""),
        }
