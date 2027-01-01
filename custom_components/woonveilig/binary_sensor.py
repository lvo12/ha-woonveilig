"""Binary sensors for the Woonveilig / Egardia integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import TYPE_CO, TYPE_DOOR_CONTACT, TYPE_MOTION, TYPE_SMOKE
from .coordinator import WoonveiligConfigEntry, WoonveiligCoordinator
from .entity import WoonveiligDeviceEntity, WoonveiligGatewayEntity, async_add_device_entities

PARALLEL_UPDATES = 0

# Device type -> device class of the device's own state ("Door Open", motion, smoke, CO).
STATE_DEVICE_CLASS: dict[int, BinarySensorDeviceClass] = {
    TYPE_DOOR_CONTACT: BinarySensorDeviceClass.DOOR,
    TYPE_MOTION: BinarySensorDeviceClass.MOTION,
    TYPE_SMOKE: BinarySensorDeviceClass.SMOKE,
    TYPE_CO: BinarySensorDeviceClass.CO,
}
IDLE_STATUS = ("", "Normal", "Door Close")


@dataclass(frozen=True, kw_only=True)
class WoonveiligBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a binary sensor."""

    is_on_fn: Callable[[dict[str, Any]], bool | None]
    attributes_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


# Health of every wireless device. The keys are also the unique ID suffixes of version 1.0.
DEVICE_SENSORS: tuple[WoonveiligBinarySensorDescription, ...] = (
    WoonveiligBinarySensorDescription(
        key="battery",
        device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda d: d.get("battery_ok") != "1",
        attributes_fn=lambda d: {"battery_status": d.get("battery", "")},
    ),
    WoonveiligBinarySensorDescription(
        key="connectivity",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda d: d.get("cond_ok") == "1",
        attributes_fn=lambda d: {"condition": d.get("cond", "")},
    ),
    WoonveiligBinarySensorDescription(
        key="tamper",
        device_class=BinarySensorDeviceClass.TAMPER,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda d: d.get("tamper_ok") != "1",
    ),
)

# Health of the gateway itself, from panelCondGet.
GATEWAY_SENSORS: tuple[WoonveiligBinarySensorDescription, ...] = (
    WoonveiligBinarySensorDescription(
        key="power",
        device_class=BinarySensorDeviceClass.POWER,
        is_on_fn=lambda c: c.get("ac_activation_ok") == "1" if "ac_activation_ok" in c else None,
        attributes_fn=lambda c: {"status": c.get("ac_activation", "")},
    ),
    WoonveiligBinarySensorDescription(
        key="battery",
        device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda c: c.get("battery_ok") != "1" if "battery_ok" in c else None,
        attributes_fn=lambda c: {"battery_status": c.get("battery", "")},
    ),
    WoonveiligBinarySensorDescription(
        key="tamper",
        device_class=BinarySensorDeviceClass.TAMPER,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda c: c.get("tamper_ok") != "1" if "tamper_ok" in c else None,
    ),
    WoonveiligBinarySensorDescription(
        key="interference",
        translation_key="interference",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda c: c.get("interference_ok") != "1" if "interference_ok" in c else None,
        attributes_fn=lambda c: {"status": c.get("interference", "")},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WoonveiligConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors for the gateway and its devices."""
    coordinator = entry.runtime_data
    async_add_entities(
        WoonveiligGatewayBinarySensor(coordinator, description) for description in GATEWAY_SENSORS
    )
    if coordinator.data.faults is not None:
        async_add_entities([WoonveiligFaultsBinarySensor(coordinator)])

    def device_entities(device_id: str, device: dict[str, Any]) -> list[BinarySensorEntity]:
        entities: list[BinarySensorEntity] = [
            WoonveiligDeviceBinarySensor(coordinator, device_id, description)
            for description in DEVICE_SENSORS
        ]
        if device.get("type") in STATE_DEVICE_CLASS:
            entities.append(WoonveiligStateBinarySensor(coordinator, device_id))
        return entities

    async_add_device_entities(coordinator, async_add_entities, device_entities)


class WoonveiligGatewayBinarySensor(WoonveiligGatewayEntity, BinarySensorEntity):
    """A health sensor of the gateway."""

    entity_description: WoonveiligBinarySensorDescription

    def __init__(
        self,
        coordinator: WoonveiligCoordinator,
        description: WoonveiligBinarySensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.is_on_fn(self.coordinator.data.condition)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the gateway's own wording of the state."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data.condition)


class WoonveiligFaultsBinarySensor(WoonveiligGatewayEntity, BinarySensorEntity):
    """On while the gateway's own fault list has entries, such as a low battery."""

    _attr_translation_key = "faults"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: WoonveiligCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_faults"

    @property
    def is_on(self) -> bool | None:
        """Return whether the gateway reports a fault."""
        faults = self.coordinator.data.faults
        return None if faults is None else bool(faults)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the faults in the gateway's own words."""
        return {
            "faults": [
                str(fault.get("reason") or "").strip()
                for fault in self.coordinator.data.faults or []
            ]
        }


class WoonveiligDeviceBinarySensor(WoonveiligDeviceEntity, BinarySensorEntity):
    """A health sensor of a wireless device."""

    entity_description: WoonveiligBinarySensorDescription

    def __init__(
        self,
        coordinator: WoonveiligCoordinator,
        device_id: str,
        description: WoonveiligBinarySensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_id)
        self.entity_description = description
        self._attr_unique_id = f"{device_id}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        device = self.device
        return None if device is None else self.entity_description.is_on_fn(device)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the gateway's own wording of the state (kept from version 1.0)."""
        device = self.device
        if device is None or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(device)


class WoonveiligStateBinarySensor(WoonveiligDeviceEntity, BinarySensorEntity):
    """The state of a door contact, motion, smoke or CO detector."""

    _attr_name = None

    def __init__(self, coordinator: WoonveiligCoordinator, device_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"{device_id}_state"
        self._attr_device_class = STATE_DEVICE_CLASS[coordinator.data.devices[device_id]["type"]]

    @property
    def is_on(self) -> bool | None:
        """Return True when the door is open or the detector reports something."""
        device = self.device
        if device is None:
            return None
        status = str(device.get("status") or "")
        if self.device_class == BinarySensorDeviceClass.DOOR:
            return status == "Door Open"
        return status not in IDLE_STATUS

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the gateway's own wording of the state (kept from version 1.0)."""
        device = self.device or {}
        return {"raw_status": device.get("status", "")}
