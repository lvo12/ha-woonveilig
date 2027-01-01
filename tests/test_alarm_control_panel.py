"""Tests for the alarm control panel."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.alarm_control_panel import (
    DOMAIN as ALARM_DOMAIN,
    AlarmControlPanelState,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_ALARM_ARM_AWAY,
    SERVICE_ALARM_ARM_HOME,
    SERVICE_ALARM_DISARM,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.woonveilig.alarm_control_panel import mode_to_state

from .conftest import Gateway

ENTITY = "alarm_control_panel.woonveilig"


async def refresh(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the coordinator poll once."""
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("Disarm", AlarmControlPanelState.DISARMED),
        ("Home", AlarmControlPanelState.ARMED_HOME),
        ("Arm", AlarmControlPanelState.ARMED_AWAY),
        ("Full Arm", AlarmControlPanelState.ARMED_AWAY),
        ("Home Arm 1", AlarmControlPanelState.ARMED_HOME),
        ("", None),
        ("Something new", None),
        (None, None),
    ],
)
def test_mode_to_state(mode: str | None, expected: AlarmControlPanelState | None) -> None:
    """Modes map to states; an unknown mode is never reported as disarmed."""
    assert mode_to_state(mode) == expected


async def test_state_and_attributes(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    """The panel shows the mode and the panel condition."""
    state = hass.states.get(ENTITY)
    assert state.state == AlarmControlPanelState.DISARMED
    assert state.attributes["ac_ok"] is True
    assert state.attributes["battery_ok"] is True
    assert state.attributes["countdown"] == "0"


@pytest.mark.parametrize(
    ("mode", "alarm", "expected"),
    [
        ("Arm", "0", AlarmControlPanelState.ARMED_AWAY),
        ("Home", "0", AlarmControlPanelState.ARMED_HOME),
        ("Arm", "1", AlarmControlPanelState.TRIGGERED),
        ("Disarm", "1", AlarmControlPanelState.TRIGGERED),
        ("Unexpected", "0", STATE_UNKNOWN),
    ],
)
async def test_states(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    mode: str,
    alarm: str,
    expected: str,
) -> None:
    """The alarm flag wins over the mode."""
    gateway.answers["panelCondGet"]["updates"]["mode_a1"] = mode
    gateway.answers["panelStatusGet"]["a1"]["alarm"] = alarm
    await refresh(hass, freezer)
    assert hass.states.get(ENTITY).state == expected


@pytest.mark.parametrize(
    ("service", "mode"),
    [(SERVICE_ALARM_DISARM, "0"), (SERVICE_ALARM_ARM_AWAY, "1"), (SERVICE_ALARM_ARM_HOME, "2")],
)
async def test_commands(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    service: str,
    mode: str,
) -> None:
    """Commands go to area 1 and the state is read again right after."""
    before = len(gateway.calls("panelCondGet"))
    await hass.services.async_call(ALARM_DOMAIN, service, {ATTR_ENTITY_ID: ENTITY}, blocking=True)
    (call,) = gateway.calls("panelCondPost")
    assert call[1].query == {"area": "1", "mode": mode}
    await hass.async_block_till_done()
    assert len(gateway.calls("panelCondGet")) > before


async def test_command_refused(
    hass: HomeAssistant, gateway: Gateway, setup_entry: MockConfigEntry
) -> None:
    """A refused command is reported to the user."""
    gateway.status["panelCondPost"] = 500
    with pytest.raises(HomeAssistantError, match="did not accept the command"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_AWAY, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )


async def test_second_area(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """Devices in area 2 add a second panel, and both panels get an area name."""
    gateway.device(4)["area"] = 2
    gateway.answers["panelCondGet"]["updates"]["mode_a2"] = "Arm"
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("alarm_control_panel.woonveilig_area_1").state == "disarmed"
    assert hass.states.get("alarm_control_panel.woonveilig_area_2").state == "armed_away"
    await hass.services.async_call(
        ALARM_DOMAIN,
        SERVICE_ALARM_DISARM,
        {ATTR_ENTITY_ID: "alarm_control_panel.woonveilig_area_2"},
        blocking=True,
    )
    (call,) = gateway.calls("panelCondPost")
    assert call[1].query == {"area": "2", "mode": "0"}


async def test_unreadable_area(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """A device with an unreadable area doesn't add a panel."""
    gateway.device(4)["area"] = "x"
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "disarmed"
    assert hass.states.async_entity_ids("alarm_control_panel") == [ENTITY]
