"""Alarm control panel for the Woonveilig / Egardia integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import PanelMode, WoonveiligError
from .const import DOMAIN
from .coordinator import WoonveiligConfigEntry, WoonveiligCoordinator
from .entity import WoonveiligGatewayEntity

PARALLEL_UPDATES = 1


def mode_to_state(mode: Any) -> AlarmControlPanelState | None:
    """Translate a mode from ``panelCondGet`` ("Disarm", "Home", "Arm", "Full Arm")."""
    if not isinstance(mode, str) or not mode.strip():
        return None
    text = mode.strip().lower()
    if "disarm" in text:
        return AlarmControlPanelState.DISARMED
    if "home" in text:
        return AlarmControlPanelState.ARMED_HOME
    if "arm" in text:
        return AlarmControlPanelState.ARMED_AWAY
    return None


def areas_in_use(coordinator: WoonveiligCoordinator) -> list[int]:
    """Return the areas that have devices; area 1 is always included."""
    areas = {1}
    for device in coordinator.data.devices.values():
        try:
            areas.add(int(device.get("area") or 1))
        except (TypeError, ValueError):
            continue
    return sorted(areas)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WoonveiligConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one alarm panel per area."""
    coordinator = entry.runtime_data
    areas = areas_in_use(coordinator)
    async_add_entities(
        WoonveiligAlarmPanel(coordinator, area, named=len(areas) > 1) for area in areas
    )


class WoonveiligAlarmPanel(WoonveiligGatewayEntity, AlarmControlPanelEntity):
    """Arm, disarm and follow one area of the gateway."""

    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_AWAY | AlarmControlPanelEntityFeature.ARM_HOME
    )
    _attr_code_arm_required = False

    def __init__(self, coordinator: WoonveiligCoordinator, area: int, *, named: bool) -> None:
        """Initialize the panel."""
        super().__init__(coordinator)
        self._area = area
        entry_id = coordinator.config_entry.entry_id
        # Area 1 keeps the unique ID of version 1.0, so existing installations keep their entity.
        self._attr_unique_id = (
            f"{entry_id}_alarm_panel" if area == 1 else f"{entry_id}_alarm_panel_{area}"
        )
        if named:
            self._attr_translation_key = "area"
            self._attr_translation_placeholders = {"area": str(area)}
        else:
            self._attr_name = None

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the state; an unknown mode is reported as unknown, never as disarmed."""
        data = self.coordinator.data
        alarm = str(data.area_status(self._area).get("alarm", "0")).strip()
        if alarm not in ("", "0"):
            return AlarmControlPanelState.TRIGGERED
        return mode_to_state(data.condition.get(f"mode_a{self._area}"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the panel condition as attributes (kept from version 1.0)."""
        condition = self.coordinator.data.condition
        status = self.coordinator.data.area_status(self._area)
        return {
            "battery": condition.get("battery", ""),
            "battery_ok": condition.get("battery_ok") == "1",
            "ac_ok": condition.get("ac_activation_ok") == "1",
            "interference_ok": condition.get("interference_ok") == "1",
            "tamper_ok": condition.get("tamper_ok") == "1",
            "timer": status.get("timer"),
            "countdown": status.get("countdown"),
        }

    async def _async_set_mode(self, mode: PanelMode) -> None:
        try:
            await self.coordinator.client.async_set_mode(self._area, mode)
        except WoonveiligError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        await self.coordinator.async_request_refresh()

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm the area."""
        await self._async_set_mode(PanelMode.DISARM)

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Arm the area fully."""
        await self._async_set_mode(PanelMode.ARM_AWAY)

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Arm the area in home mode."""
        await self._async_set_mode(PanelMode.ARM_HOME)
