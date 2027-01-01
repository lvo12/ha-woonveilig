"""Tests for the binary sensors and sensors."""

from __future__ import annotations

from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.woonveilig.sensor import parse_log_time, parse_rssi

from .conftest import Gateway


async def refresh(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the coordinator poll once (and read the log, which is due after five minutes)."""
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_entities_per_device(
    hass: HomeAssistant, setup_entry: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    """Every device gets health sensors; detectors and contacts also get their state."""
    entities = er.async_entries_for_config_entry(entity_registry, setup_entry.entry_id)
    by_unique_id = {entity.unique_id: entity for entity in entities}
    # 14 devices x (battery, connectivity, tamper, signal) + 11 state sensors
    # (1 door, 4 motion, 5 smoke, 1 CO) + 4 gateway sensors + faults + last event + 1 panel.
    assert len(entities) == 14 * 4 + 11 + 4 + 1 + 1 + 1
    assert by_unique_id["RF:0a1b2c03_battery"].entity_category is EntityCategory.DIAGNOSTIC
    assert "RF:0a1b2c02_state" not in by_unique_id  # a keypad has no state of its own
    assert "RF:0a1b2c03_state" in by_unique_id


async def test_device_states(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    """Healthy devices: connected, battery fine, not tampered, signal 9, door closed."""
    assert hass.states.get("binary_sensor.front_door").state == "off"
    assert hass.states.get("binary_sensor.front_door").attributes["device_class"] == "door"
    assert hass.states.get("binary_sensor.front_door_battery").state == "off"
    assert hass.states.get("binary_sensor.front_door_connectivity").state == "on"
    assert hass.states.get("binary_sensor.front_door_tamper").state == "off"
    signal = hass.states.get("sensor.front_door_signal_strength")
    assert signal.state == "9"
    assert signal.attributes["rssi_raw"] == "Strong, 9"
    assert hass.states.get("binary_sensor.motion_living_room").attributes["device_class"] == (
        "motion"
    )
    assert hass.states.get("binary_sensor.co_detector_kitchen").attributes["device_class"] == (
        "carbon_monoxide"
    )


async def test_device_problems(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Out of order, low battery, tamper, open door and smoke are reported."""
    motion = gateway.device(6)
    motion.update(cond="Out Of Order", cond_ok="0", rssi="")
    door = gateway.device(3)
    door.update(status="Door Open", battery="Low", battery_ok="0", tamper="Open", tamper_ok="0")
    gateway.device(9)["status"] = "Smoke Detected"
    await refresh(hass, freezer)

    connectivity = hass.states.get("binary_sensor.motion_living_room_connectivity")
    assert connectivity.state == "off"
    assert connectivity.attributes["condition"] == "Out Of Order"
    assert hass.states.get("sensor.motion_living_room_signal_strength").state == STATE_UNKNOWN
    assert hass.states.get("binary_sensor.front_door").state == "on"
    battery = hass.states.get("binary_sensor.front_door_battery")
    assert battery.state == "on"
    assert battery.attributes["battery_status"] == "Low"
    assert hass.states.get("binary_sensor.front_door_tamper").state == "on"
    assert hass.states.get("binary_sensor.smoke_detector_hall").state == "on"


async def test_gateway_sensors(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Mains power, battery, tamper and interference of the gateway itself."""
    assert hass.states.get("binary_sensor.woonveilig_power").state == "on"
    assert hass.states.get("binary_sensor.woonveilig_battery").state == "off"
    assert hass.states.get("binary_sensor.woonveilig_tamper").state == "off"
    assert hass.states.get("binary_sensor.woonveilig_interference").state == "off"

    condition = gateway.answers["panelCondGet"]["updates"]
    condition.update(ac_activation_ok="0", ac_activation="Power Fail", interference_ok="0")
    del condition["tamper_ok"]
    await refresh(hass, freezer)
    assert hass.states.get("binary_sensor.woonveilig_power").state == "off"
    assert hass.states.get("binary_sensor.woonveilig_interference").state == "on"
    assert hass.states.get("binary_sensor.woonveilig_tamper").state == STATE_UNKNOWN


async def test_last_event(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The newest log entry becomes a timestamp with its details."""
    state = hass.states.get("sensor.woonveilig_last_event")
    expected = datetime(2026, 12, 4, 20, 48, 9, tzinfo=dt_util.get_default_time_zone())
    assert dt_util.parse_datetime(state.state) == expected
    assert state.attributes["action"] == "Mode Changed"
    assert state.attributes["source"] == "Zone8(Keypad back door)"
    assert state.attributes["mode"] == "Disarm"

    gateway.answers["logsGet"]["logrows"] = []
    await refresh(hass, freezer)
    assert hass.states.get("sensor.woonveilig_last_event").state == STATE_UNKNOWN


@pytest.mark.parametrize(
    ("value", "expected"),
    [("Strong, 9", 9), ("Weak, 2", 2), ("7", 7), ("", None), (None, None), ("Strong", None)],
)
def test_parse_rssi(value: str | None, expected: int | None) -> None:
    """Signal strength is the number after the comma."""
    assert parse_rssi(value) == expected


@pytest.mark.parametrize("value", ["", "yesterday", None, "2026-12-04 20:48:09"])
def test_parse_log_time_invalid(value: str | None) -> None:
    """Unreadable log times give no timestamp."""
    assert parse_log_time(value) is None


async def test_faults(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The gateway's fault list: off when empty, on with the faults in its own words."""
    state = hass.states.get("binary_sensor.woonveilig_faults")
    assert state.state == "off"
    assert state.attributes["faults"] == []
    assert state.attributes["device_class"] == "problem"

    gateway.answers["panelFaultGet"]["faultrows"] = [
        {"id": "3", "reason": " Low battery in panel ", "clear": 0}
    ]
    await refresh(hass, freezer)
    state = hass.states.get("binary_sensor.woonveilig_faults")
    assert state.state == "on"
    assert state.attributes["faults"] == ["Low battery in panel"]

    # A fault list that can't be read keeps the last one.
    gateway.status["panelFaultGet"] = 500
    await refresh(hass, freezer)
    assert hass.states.get("binary_sensor.woonveilig_faults").state == "on"


async def test_faults_read_when_health_changes(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A change in the gateway's health reads the fault list at once, not after minutes."""
    before = len(gateway.calls("panelFaultGet"))
    gateway.answers["panelCondGet"]["updates"]["battery_ok"] = "0"
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(gateway.calls("panelFaultGet")) == before + 1


async def test_no_fault_list(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """A gateway without a fault list gets no faults sensor."""
    gateway.status["panelFaultGet"] = 404
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.woonveilig_faults") is None
    assert hass.states.get("binary_sensor.woonveilig_power").state == "on"
