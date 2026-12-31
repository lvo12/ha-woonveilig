"""Base entities for the Woonveilig / Egardia integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, GATEWAY_NAME, MANUFACTURER
from .coordinator import WoonveiligCoordinator


def gateway_device_info(coordinator: WoonveiligCoordinator) -> DeviceInfo:
    """Return the device info of the gateway itself."""
    entry = coordinator.config_entry
    info = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=GATEWAY_NAME,
        manufacturer=MANUFACTURER,
        model=coordinator.model or "Gateway",
        configuration_url=f"http://{coordinator.client.host}",
    )
    if mac := coordinator.mac:
        info["connections"] = {(CONNECTION_NETWORK_MAC, mac)}
    if firmware := coordinator.info.get("em_ver"):
        info["sw_version"] = str(firmware)
    return info


class WoonveiligEntity(CoordinatorEntity[WoonveiligCoordinator]):
    """Base for all entities of this integration."""

    _attr_has_entity_name = True


class WoonveiligGatewayEntity(WoonveiligEntity):
    """An entity of the gateway itself."""

    def __init__(self, coordinator: WoonveiligCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._attr_device_info = gateway_device_info(coordinator)


class WoonveiligDeviceEntity(WoonveiligEntity):
    """An entity of a wireless device in the gateway's device list."""

    def __init__(self, coordinator: WoonveiligCoordinator, device_id: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._device_id = device_id
        device = coordinator.data.devices[device_id]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=str(device.get("name") or device_id),
            manufacturer=MANUFACTURER,
            model=str(device.get("type_f") or "Unknown"),
            serial_number=device_id,
            via_device=(DOMAIN, coordinator.config_entry.entry_id),
        )

    @property
    def device(self) -> dict[str, Any] | None:
        """Return the newest data of this device."""
        return self.coordinator.data.devices.get(self._device_id)

    @property
    def available(self) -> bool:
        """Return True while the gateway still lists the device."""
        return super().available and self.device is not None


def async_add_device_entities(
    coordinator: WoonveiligCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
    factory: Callable[[str, dict[str, Any]], Iterable[Entity]],
) -> None:
    """Add entities for every listed device, also for devices added to the gateway later."""
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = [device_id for device_id in coordinator.data.devices if device_id not in known]
        if not new:
            return
        known.update(new)
        async_add_entities(
            entity
            for device_id in new
            for entity in factory(device_id, coordinator.data.devices[device_id])
        )

    _add_new()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(_add_new))
