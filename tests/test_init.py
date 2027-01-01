"""Tests for setting up, migrating, updating and unloading."""

from __future__ import annotations

from datetime import timedelta

import aiohttp
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.woonveilig.const import (
    CONF_SCAN_INTERVAL,
    DOMAIN,
    LOCAL_ACCESS_ISSUE_AFTER,
    LOCAL_ACCESS_URL,
)

from .conftest import HOST, MAC, USER_INPUT, Gateway, refused


async def test_setup_and_unload(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    """The entry loads and unloads."""
    assert setup_entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(setup_entry.entry_id)
    assert setup_entry.state is ConfigEntryState.NOT_LOADED


async def test_gateway_device(
    hass: HomeAssistant, setup_entry: MockConfigEntry, device_registry: dr.DeviceRegistry
) -> None:
    """The gateway and its devices appear in the device registry."""
    gateway = device_registry.async_get_device_by_identifier(
        (DOMAIN, setup_entry.entry_id), setup_entry.entry_id
    )
    assert gateway is not None
    assert gateway.model == "HSGW-MAX"
    assert gateway.sw_version == "0.0.2.19.10"
    assert (dr.CONNECTION_NETWORK_MAC, MAC) in gateway.connections
    door = device_registry.async_get_device_by_identifier(
        (DOMAIN, "RF:0a1b2c03"), setup_entry.entry_id
    )
    assert door is not None
    assert door.name == "Front door"
    assert door.model == "Door Contact"
    assert door.via_device_id == gateway.id


async def test_setup_retries_when_unreachable(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """An unreachable gateway makes Home Assistant retry later."""
    gateway.status["deviceListGet"] = 500
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_starts_reauth(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """A refused login starts re-authentication."""
    gateway.status["welcomeGet"] = 401
    gateway.body["welcomeGet"] = "Access Denied"
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_migrate_from_1_0(
    hass: HomeAssistant, gateway: Gateway, entity_registry: er.EntityRegistry
) -> None:
    """An entry of version 1.0 keeps its entities and moves to the MAC address and options."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=f"Woonveilig ({HOST})",
        unique_id=HOST,
        data={**USER_INPUT, CONF_SCAN_INTERVAL: 30},
        version=1,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    # Entities as registered by version 1.0, with the entity IDs automations use.
    entity_registry.async_get_or_create(
        "alarm_control_panel",
        DOMAIN,
        f"{entry.entry_id}_alarm_panel",
        config_entry=entry,
        suggested_object_id="woonveilig",
    )
    entity_registry.async_get_or_create(
        "binary_sensor",
        DOMAIN,
        "RF:0a1b2c03_connectivity",
        config_entry=entry,
        suggested_object_id="woonveilig_voordeur_verbinding",
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.minor_version == 2
    assert entry.unique_id == MAC
    assert CONF_SCAN_INTERVAL not in entry.data
    assert entry.options == {CONF_SCAN_INTERVAL: 30}
    assert entry.runtime_data.update_interval == timedelta(seconds=30)
    assert hass.states.get("alarm_control_panel.woonveilig").state == "disarmed"
    assert hass.states.get("binary_sensor.woonveilig_voordeur_verbinding").state == "on"


async def test_migrate_from_future_version(hass: HomeAssistant, gateway: Gateway) -> None:
    """A newer major version is refused."""
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT, version=2)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_update_failure_and_recovery(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Entities become unavailable when the gateway stops answering, and come back."""
    entity = "binary_sensor.front_door"
    assert hass.states.get(entity).state == "off"

    gateway.exception["deviceListGet"] = TimeoutError()
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == STATE_UNAVAILABLE

    del gateway.exception["deviceListGet"]
    gateway.device(3)["status"] = "Door Open"
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == "on"


async def test_refused_login_during_update(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A refused login while running starts re-authentication."""
    gateway.status["panelCondGet"] = 401
    gateway.body["panelCondGet"] = "Access Denied"
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_new_and_removed_devices(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A device added to the gateway appears; a device it no longer lists can be removed."""
    assert await async_setup_component(hass, "config", {})
    devices = gateway.answers["deviceListGet"]["senrows"]
    new = {**gateway.device(3), "zone": 15, "name": "Back door", "id": "RF:0a1b2c0f"}
    devices.append(new)
    devices.remove(gateway.device(14))
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.back_door").state == "off"
    assert hass.states.get("sensor.remote_control_signal_strength").state == STATE_UNAVAILABLE

    removed = device_registry.async_get_device_by_identifier(
        (DOMAIN, "RF:0a1b2c0e"), setup_entry.entry_id
    )
    listed = device_registry.async_get_device_by_identifier(
        (DOMAIN, "RF:0a1b2c03"), setup_entry.entry_id
    )
    gateway_device = device_registry.async_get_device_by_identifier(
        (DOMAIN, setup_entry.entry_id), setup_entry.entry_id
    )
    remove = hass.config_entries.async_get_entry(setup_entry.entry_id)
    from custom_components.woonveilig import async_remove_config_entry_device  # noqa: PLC0415

    assert await async_remove_config_entry_device(hass, remove, removed)
    assert not await async_remove_config_entry_device(hass, remove, listed)
    assert not await async_remove_config_entry_device(hass, remove, gateway_device)


async def test_event_log_is_read_on_changes(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The event log is read at start, after five minutes, and when the mode changes."""
    assert len(gateway.calls("logsGet")) == 1
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(gateway.calls("logsGet")) == 1

    gateway.answers["panelCondGet"]["updates"]["mode_a1"] = "Arm"
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(gateway.calls("logsGet")) == 2

    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(gateway.calls("logsGet")) == 3


async def test_setup_without_gateway_info(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A gateway without the information page still works, as a generic gateway."""
    gateway.status["welcomeGet"] = 404
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.LOADED
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, mock_entry.entry_id), mock_entry.entry_id
    )
    assert device.model == "Gateway"
    assert device.connections == set()


def local_access_issue(issue_registry: ir.IssueRegistry, entry: MockConfigEntry) -> ir.IssueEntry:
    """Return the repair issue about a switched-off web interface, if raised."""
    return issue_registry.async_get_issue(DOMAIN, f"local_access_closed_{entry.entry_id}")


async def test_local_access_closed_at_setup(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A gateway with its web interface off at setup raises a repair issue right away."""
    gateway.exception["deviceListGet"] = refused()
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY
    issue = local_access_issue(issue_registry, mock_entry)
    assert issue is not None
    assert issue.translation_key == "local_access_closed"
    assert issue.translation_placeholders == {"host": HOST, "docs_url": LOCAL_ACCESS_URL}
    assert issue.learn_more_url == LOCAL_ACCESS_URL
    assert issue.severity is ir.IssueSeverity.ERROR
    assert not issue.is_fixable

    # Once customer service switched it on, the next try works and the issue goes away.
    del gateway.exception["deviceListGet"]
    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.LOADED
    assert local_access_issue(issue_registry, mock_entry) is None


async def test_local_access_closed_while_running(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    issue_registry: ir.IssueRegistry,
) -> None:
    """While running, the issue follows a few failed updates, and goes when it answers."""
    for _ in range(LOCAL_ACCESS_ISSUE_AFTER - 1):
        gateway.exception["deviceListGet"] = refused()
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert hass.states.get("binary_sensor.front_door").state == STATE_UNAVAILABLE
        # A restarting gateway also refuses connections for a moment.
        assert local_access_issue(issue_registry, setup_entry) is None

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert local_access_issue(issue_registry, setup_entry) is not None

    del gateway.exception["deviceListGet"]
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.front_door").state == "off"
    assert local_access_issue(issue_registry, setup_entry) is None


async def test_local_access_issue_removed_on_unload(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Unloading the gateway takes its issue along."""
    gateway.exception["deviceListGet"] = aiohttp.ServerDisconnectedError()
    for _ in range(LOCAL_ACCESS_ISSUE_AFTER):
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert local_access_issue(issue_registry, setup_entry) is not None
    assert await hass.config_entries.async_unload(setup_entry.entry_id)
    assert local_access_issue(issue_registry, setup_entry) is None


async def test_local_access_issue_removed_with_entry(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Removing a gateway that never loaded also removes its issue."""
    gateway.exception["deviceListGet"] = refused()
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert local_access_issue(issue_registry, mock_entry) is not None
    await hass.config_entries.async_remove(mock_entry.entry_id)
    assert local_access_issue(issue_registry, mock_entry) is None


async def test_no_deprecated_calls(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Home Assistant reports no deprecated use, such as via_device, by this integration."""
    # Set up here rather than in a fixture: caplog only sees what happens in the test.
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.LOADED
    assert "Detected that custom integration 'woonveilig'" not in caplog.text
