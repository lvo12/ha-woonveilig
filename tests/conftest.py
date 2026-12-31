"""Shared fixtures: a simulated gateway built from anonymised real answers."""

from __future__ import annotations

from collections.abc import Callable
import copy
import json
from pathlib import Path
import re
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.woonveilig.const import CONF_SCAN_INTERVAL, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "192.168.1.50"
MAC = "00:1d:94:0a:1b:2c"
USER_INPUT = {CONF_HOST: HOST, CONF_USERNAME: "admin", CONF_PASSWORD: "secret-password"}

ENDPOINTS = {
    "deviceListGet": "device_list.json",
    "panelCondGet": "panel_condition.json",
    "panelStatusGet": "panel_status.json",
    "logsGet": "logs.json",
    "welcomeGet": "welcome.json",
}


def load_fixture(name: str) -> Any:
    """Return a fixture file as JSON."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


class Gateway:
    """A simulated gateway on the aiohttp mocker; tests change ``answers`` to vary it."""

    def __init__(self, aioclient_mock: AiohttpClientMocker) -> None:
        """Register all endpoints."""
        self.mock = aioclient_mock
        self.answers: dict[str, Any] = {
            action: copy.deepcopy(load_fixture(name)) for action, name in ENDPOINTS.items()
        }
        self.status: dict[str, int] = {}
        self.body: dict[str, str] = {}
        self.session_expired: dict[str, int] = {}
        self.exception: dict[str, Exception] = {}
        for action in [*ENDPOINTS, "panelCondPost"]:
            # Answer on any host, so tests can change the gateway address.
            url = re.compile(rf"^http://[^/]+/action/{action}(\?.*)?$")
            aioclient_mock.get(url, side_effect=self._responder(action))

    def _responder(self, action: str) -> Callable[..., Any]:
        async def respond(method: str, url: Any, data: Any) -> Any:
            from pytest_homeassistant_custom_component.test_util.aiohttp import (  # noqa: PLC0415
                AiohttpClientMockResponse,
            )

            if action in self.exception:
                raise self.exception[action]
            if self.session_expired.get(action, 0) > 0:
                self.session_expired[action] -= 1
                return AiohttpClientMockResponse(
                    method, url, status=401, text="Access Denied: Session expired!"
                )
            status = self.status.get(action, 200)
            if action in self.body:
                text = self.body[action]
            elif action == "panelCondPost":
                text = '{"result" : 1}'
            else:
                text = json.dumps(self.answers[action])
            return AiohttpClientMockResponse(method, url, status=status, text=text)

        return respond

    def calls(self, action: str) -> list[tuple[Any, ...]]:
        """Return the requests made to one endpoint."""
        return [
            call for call in self.mock.mock_calls if str(call[1]).split("?")[0].endswith(action)
        ]

    def device(self, zone: int) -> dict[str, Any]:
        """Return the device list entry of a zone, to change it."""
        return next(d for d in self.answers["deviceListGet"]["senrows"] if d["zone"] == zone)


@pytest.fixture
def gateway(aioclient_mock: AiohttpClientMocker) -> Gateway:
    """Return the simulated gateway."""
    return Gateway(aioclient_mock)


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Return a config entry as created by version 1.1."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Woonveilig",
        unique_id=MAC,
        data=dict(USER_INPUT),
        options={CONF_SCAN_INTERVAL: 60},
        version=1,
        minor_version=2,
    )


@pytest.fixture
async def setup_entry(
    hass: HomeAssistant,
    gateway: Gateway,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> MockConfigEntry:
    """Set up the integration against the simulated gateway, with a frozen clock."""
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    return mock_entry
