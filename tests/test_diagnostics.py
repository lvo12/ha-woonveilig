"""Tests for diagnostics."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.woonveilig.diagnostics import async_get_config_entry_diagnostics

from .conftest import HOST, MAC


async def test_diagnostics_hide_private_data(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    """Login, addresses, device names and panel users are redacted; the rest is kept."""
    diagnostics = await async_get_config_entry_diagnostics(hass, setup_entry)
    text = json.dumps(diagnostics)
    for private in ("secret-password", "admin", HOST, MAC, "203.0.113.10", "Front door", "user2"):
        assert private not in text, private
    assert diagnostics["entry"]["data"]["password"] == "**REDACTED**"
    assert diagnostics["gateway"]["version"].startswith("HSGW-MAX")
    assert len(diagnostics["devices"]) == 14
    assert diagnostics["devices"][0]["type_f"] == "Smoke Detector"
    assert diagnostics["condition"]["mode_a1"] == "Disarm"
    assert diagnostics["logs"][0]["action"] == "Mode Changed"
    assert diagnostics["faults"] == []
    assert diagnostics["last_update_success"] is True
