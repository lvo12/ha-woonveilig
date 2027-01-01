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
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.woonveilig.alarm_control_panel import mode_to_state, who_changed
from custom_components.woonveilig.const import DOMAIN

from .conftest import Gateway, unreachable

ENTITY = "alarm_control_panel.woonveilig"
# The state after a command, by the mode number it sends.
STATE_AFTER = {"0": "disarmed", "1": "armed_away", "2": "armed_home"}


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
    assert hass.states.get(ENTITY).state == STATE_AFTER[mode]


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


def mismatch_issue(issue_registry: ir.IssueRegistry, entry: MockConfigEntry) -> ir.IssueEntry:
    """Return the repair issue about a command the gateway didn't follow."""
    return issue_registry.async_get_issue(DOMAIN, f"command_mismatch_{entry.entry_id}")


def model_issue(issue_registry: ir.IssueRegistry, entry: MockConfigEntry) -> ir.IssueEntry:
    """Return the repair issue about a model that may not arm and disarm."""
    return issue_registry.async_get_issue(DOMAIN, f"untested_model_{entry.entry_id}")


async def test_tested_model(
    hass: HomeAssistant, setup_entry: MockConfigEntry, issue_registry: ir.IssueRegistry
) -> None:
    """An HSGW-MAX arms and disarms, without a repair issue."""
    assert hass.states.get(ENTITY).attributes["supported_features"] == 3
    assert model_issue(issue_registry, setup_entry) is None


async def test_command_read_back_later(
    hass: HomeAssistant, gateway: Gateway, setup_entry: MockConfigEntry
) -> None:
    """The gateway may report the new mode a moment after the command."""
    gateway.command_delay = 3
    await hass.services.async_call(
        ALARM_DOMAIN, SERVICE_ALARM_ARM_AWAY, {ATTR_ENTITY_ID: ENTITY}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "armed_away"


async def test_command_not_followed(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A gateway that stays in its mode, say with a door open, gives an error but no lock."""
    gateway.modes = {}
    with pytest.raises(HomeAssistantError, match="didn't switch to Full Arm; it reports Disarm"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_AWAY, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    assert mismatch_issue(issue_registry, setup_entry) is None
    gateway.modes = {"2": "Home Arm 1"}
    await hass.services.async_call(
        ALARM_DOMAIN, SERVICE_ALARM_ARM_HOME, {ATTR_ENTITY_ID: ENTITY}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "armed_home"


async def test_command_mismatch_locks_commands(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A gateway that goes to another mode than asked stops all commands until a reload."""
    # How pythonegardia numbers the modes of a WV-1716.
    gateway.modes = {"0": "Full Arm", "1": "Home Arm 1", "2": "Disarm"}
    with pytest.raises(HomeAssistantError, match="went to Home Arm 1 instead of Full Arm"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_AWAY, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "armed_home"
    issue = mismatch_issue(issue_registry, setup_entry)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.ERROR
    assert issue.translation_placeholders["requested"] == "Full Arm"
    assert issue.translation_placeholders["actual"] == "Home Arm 1"
    assert "went to Home Arm 1 instead of Full Arm" in caplog.text

    with pytest.raises(ServiceValidationError, match="didn't follow an earlier command"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_DISARM, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    assert len(gateway.calls("panelCondPost")) == 1

    gateway.modes = {"0": "Disarm"}
    assert await hass.config_entries.async_reload(setup_entry.entry_id)
    await hass.async_block_till_done()
    assert mismatch_issue(issue_registry, setup_entry) is None
    await hass.services.async_call(
        ALARM_DOMAIN, SERVICE_ALARM_DISARM, {ATTR_ENTITY_ID: ENTITY}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "disarmed"


async def test_read_back_survives_a_failed_read(
    hass: HomeAssistant, gateway: Gateway, setup_entry: MockConfigEntry
) -> None:
    """A failed read after the command is skipped; the next read confirms it."""
    gateway.exception["panelCondGet"] = [None, unreachable()]
    await hass.services.async_call(
        ALARM_DOMAIN, SERVICE_ALARM_ARM_HOME, {ATTR_ENTITY_ID: ENTITY}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "armed_home"


async def test_mode_unreadable_after_command(
    hass: HomeAssistant, gateway: Gateway, setup_entry: MockConfigEntry
) -> None:
    """When the mode can't be read after the command, that is an error, not a lock."""
    gateway.exception["panelCondGet"] = [None] + [unreachable()] * 10
    with pytest.raises(HomeAssistantError, match=r"didn't switch to Home Arm; it reports \?"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_HOME, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    assert not setup_entry.runtime_data.commands_locked


async def test_mode_unreadable_before_command(
    hass: HomeAssistant, gateway: Gateway, setup_entry: MockConfigEntry
) -> None:
    """When the mode can't be read first, no command is sent."""
    gateway.exception["panelCondGet"] = [unreachable()]
    with pytest.raises(HomeAssistantError, match="did not accept the command"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_HOME, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    assert gateway.calls("panelCondPost") == []


async def test_untested_model(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Another gateway model shows the state but doesn't arm or disarm."""
    gateway.answers["welcomeGet"]["updates"]["version"] = "GATE-05 1.0.0"
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY)
    assert state.state == "disarmed"
    assert state.attributes["supported_features"] == 0
    issue = model_issue(issue_registry, mock_entry)
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_placeholders["model"] == "GATE-05"
    with pytest.raises(ServiceValidationError, match=r"this gateway model \(GATE-05\)"):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_DISARM, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_AWAY, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    assert gateway.calls("panelCondPost") == []

    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert model_issue(issue_registry, mock_entry) is None


async def test_model_read_later(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without gateway information commands stay off; a later read switches them on."""
    gateway.status["welcomeGet"] = 404
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).attributes["supported_features"] == 0
    assert model_issue(issue_registry, mock_entry).translation_placeholders["model"] == "?"

    del gateway.status["welcomeGet"]
    await refresh(hass, freezer)
    assert len(gateway.calls("welcomeGet")) == 1  # not read again within five minutes
    for _ in range(5):
        await refresh(hass, freezer)
    assert len(gateway.calls("welcomeGet")) == 2
    assert hass.states.get(ENTITY).attributes["supported_features"] == 3
    assert model_issue(issue_registry, mock_entry) is None


async def test_command_rejected(
    hass: HomeAssistant, gateway: Gateway, setup_entry: MockConfigEntry
) -> None:
    """A command the gateway refuses shows its reason, without reading the mode back."""
    gateway.body["panelCondPost"] = '{"result" : 0, "message" : "Area1Zone3(Front door) DC Opened"}'
    reads = len(gateway.calls("panelCondGet"))
    with pytest.raises(
        HomeAssistantError, match=r"refused the command: Area1Zone3\(Front door\) DC Opened"
    ):
        await hass.services.async_call(
            ALARM_DOMAIN, SERVICE_ALARM_ARM_AWAY, {ATTR_ENTITY_ID: ENTITY}, blocking=True
        )
    assert len(gateway.calls("panelCondGet")) == reads + 1  # only the read before the command
    assert not setup_entry.runtime_data.commands_locked


async def test_changed_by(
    hass: HomeAssistant,
    gateway: Gateway,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Who last armed or disarmed comes from the event log."""
    assert hass.states.get(ENTITY).attributes["changed_by"] == "Keypad back door"
    logs = gateway.answers["logsGet"]["logrows"]
    logs.insert(
        0,
        {**logs[0], "log_time": "2026/12/04 21:00:00", "mode": "Full Arm", "source": "Web"},
    )
    gateway.answers["panelCondGet"]["updates"]["mode_a1"] = "Full Arm"
    await refresh(hass, freezer)
    assert hass.states.get(ENTITY).attributes["changed_by"] == "Web"


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([], None),
        # The end of the exit delay is not who armed; the keypad before it is.
        (
            [
                {"area": "1", "action": "Mode Changed", "source": "Exit Timer", "user": ""},
                {"area": "1", "action": "Mode Changed", "source": "Zone8(Keypad)", "user": ""},
            ],
            "Keypad",
        ),
        # A panel user's name wins over the keypad.
        (
            [
                {
                    "area": "1",
                    "action": "Mode Changed With Fault",
                    "source": "Zone8(Keypad)",
                    "user": "User2(anna)",
                }
            ],
            "anna",
        ),
        # Another area, and rows that aren't mode changes, are skipped.
        (
            [
                {"area": "2", "action": "Mode Changed", "source": "Web", "user": ""},
                {"area": "1", "action": "Response", "source": "Zone6(Motion", "user": ""},
                {"area": "1", "action": "Mode Changed", "source": "Zone6(Remote", "user": ""},
            ],
            "Remote",
        ),
        ([{"area": "1", "action": "Mode Changed", "source": "XML Command"}], "XML Command"),
        ([{"area": "1", "action": "Mode Changed", "source": "", "user": ""}], None),
    ],
)
def test_who_changed(rows: list[dict[str, str]], expected: str | None) -> None:
    """The log row of the last mode change names who made it."""
    assert who_changed(rows, 1) == expected
