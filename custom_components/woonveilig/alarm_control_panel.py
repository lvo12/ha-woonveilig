"""Alarm control panel for the Woonveilig / Egardia integration."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
import logging
import re
from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import const
from .api import PanelMode, WoonveiligCommandRejectedError, WoonveiligError
from .const import DOMAIN
from .coordinator import WoonveiligConfigEntry, WoonveiligCoordinator
from .entity import WoonveiligGatewayEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

# The state each command should lead to, and its name in the gateway's event log.
EXPECTED: dict[PanelMode, tuple[AlarmControlPanelState, str]] = {
    PanelMode.DISARM: (AlarmControlPanelState.DISARMED, "Disarm"),
    PanelMode.ARM_AWAY: (AlarmControlPanelState.ARMED_AWAY, "Full Arm"),
    PanelMode.ARM_HOME: (AlarmControlPanelState.ARMED_HOME, "Home Arm"),
}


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


# Event log sources that end a delay; they are not someone arming or disarming.
TIMER_SOURCES = ("Exit Timer", "Entry Timer")
# "Zone8(Keypad back door)" or "User2(name)"; the gateway may cut off the closing parenthesis.
NAMED_SOURCE = re.compile(r"(?:User|Zone|Area\d*Zone)\d+\((.*?)\)?")


def who_changed(logs: Iterable[dict[str, Any]], area: int) -> str | None:
    """Return who last armed or disarmed an area, from the event log (newest first).

    The panel user's name when the log has one, else the keypad, remote or "Web".
    """
    for row in logs:
        if str(row.get("area") or "").strip() not in ("", str(area)):
            continue
        if not str(row.get("action") or "").startswith("Mode Changed"):
            continue
        source = str(row.get("source") or "").strip()
        if source.startswith(TIMER_SOURCES):
            continue
        who = str(row.get("user") or "").strip() or source
        match = NAMED_SOURCE.fullmatch(who)
        if match and match.group(1).strip():
            return match.group(1).strip()
        return who or None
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
    def supported_features(self) -> AlarmControlPanelEntityFeature:
        """Offer arming only on a gateway model whose mode numbers were tested."""
        if self.coordinator.model_tested:
            return AlarmControlPanelEntityFeature.ARM_AWAY | AlarmControlPanelEntityFeature.ARM_HOME
        return AlarmControlPanelEntityFeature(0)

    @property
    def changed_by(self) -> str | None:
        """Return who last armed or disarmed, from the gateway's event log."""
        return who_changed(self.coordinator.data.logs, self._area)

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

    async def _async_read_condition(self) -> tuple[dict[str, Any], str | None]:
        """Read the panel condition, and the area's mode as the gateway names it."""
        condition = await self.coordinator.client.async_get_condition()
        mode = condition.get(f"mode_a{self._area}")
        return condition, mode.strip() if isinstance(mode, str) and mode.strip() else None

    async def _async_read_back(
        self, before: AlarmControlPanelState | None
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Read the condition until the mode is another than before the command.

        Returns the last condition and mode read, or None when none could be read.
        """
        condition: dict[str, Any] | None = None
        mode = None
        for attempt in range(const.CONFIRM_ATTEMPTS):
            if attempt:
                await asyncio.sleep(const.CONFIRM_INTERVAL)
            try:
                condition, mode = await self._async_read_condition()
            except WoonveiligError as err:
                _LOGGER.debug("Reading the mode back failed: %s", err)
                continue
            if mode_to_state(mode) not in (None, before):
                break
        return condition, mode

    async def _async_set_mode(self, mode: PanelMode) -> None:
        """Send a command and check that the gateway followed it."""
        coordinator = self.coordinator
        if not coordinator.model_tested:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="untested_model",
                translation_placeholders={"model": coordinator.model or "?"},
            )
        if coordinator.commands_locked:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="commands_locked"
            )
        wanted, requested = EXPECTED[mode]
        try:
            before = mode_to_state((await self._async_read_condition())[1])
            await coordinator.client.async_set_mode(self._area, mode)
        except WoonveiligCommandRejectedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_rejected",
                translation_placeholders={"reason": str(err)},
            ) from err
        except WoonveiligError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        try:
            # Asked for the mode it is already in: the first read confirms it.
            condition, actual = await self._async_read_back(None if before == wanted else before)
            if condition is not None:
                # Show the new mode now; a refresh within ten seconds of the last one waits.
                coordinator.async_set_condition(condition)
        finally:
            await coordinator.async_request_refresh()
        state = mode_to_state(actual)
        if state == wanted:
            return
        placeholders = {"requested": requested, "actual": actual or "?"}
        if state is not None and state != before:
            # The gateway did something else than asked: the mode numbers don't fit this
            # gateway. Stop before another command makes it worse.
            coordinator.lock_commands(requested, placeholders["actual"])
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_mismatch",
                translation_placeholders=placeholders,
            )
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_not_followed",
            translation_placeholders=placeholders,
        )

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm the area."""
        await self._async_set_mode(PanelMode.DISARM)

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Arm the area fully."""
        await self._async_set_mode(PanelMode.ARM_AWAY)

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Arm the area in home mode."""
        await self._async_set_mode(PanelMode.ARM_HOME)
