"""Tests for the config flow, re-authentication, reconfiguration and options."""

from __future__ import annotations

from collections.abc import Callable
from unittest.mock import patch

import aiohttp
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.woonveilig.const import CONF_SCAN_INTERVAL, DOMAIN, LOCAL_ACCESS_URL

from .conftest import HOST, MAC, USER_INPUT, Gateway, refused


async def test_user_flow(hass: HomeAssistant, gateway: Gateway) -> None:
    """A working gateway creates an entry identified by its MAC address."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_HOST: f" {HOST} "}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Woonveilig"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == MAC


async def test_user_flow_expired_session(hass: HomeAssistant, gateway: Gateway) -> None:
    """An expired session on the first request isn't reported as a wrong password."""
    gateway.session_expired["deviceListGet"] = 1
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_without_gateway_info(hass: HomeAssistant, gateway: Gateway) -> None:
    """Without the information page the address identifies the gateway."""
    gateway.status["welcomeGet"] = 404
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == HOST


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, "Access Denied", "invalid_auth"),
        (500, "error", "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, gateway: Gateway, status: int, body: str, error: str
) -> None:
    """Errors are shown on the form, and the flow recovers once they're fixed."""
    gateway.status["deviceListGet"] = status
    gateway.body["deviceListGet"] = body
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    del gateway.status["deviceListGet"], gateway.body["deviceListGet"]
    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("error", [refused, aiohttp.ServerDisconnectedError])
async def test_user_flow_local_access_closed(
    hass: HomeAssistant, gateway: Gateway, error: Callable[[], Exception]
) -> None:
    """A gateway with its web interface switched off gets its own error, with the docs link."""
    gateway.exception["deviceListGet"] = error()
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["description_placeholders"] == {"docs_url": LOCAL_ACCESS_URL}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "local_access_closed"}
    assert result["description_placeholders"] == {"docs_url": LOCAL_ACCESS_URL}

    del gateway.exception["deviceListGet"]
    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_unexpected_error(hass: HomeAssistant, gateway: Gateway) -> None:
    """An unexpected exception shows a generic error."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with patch(
        "custom_components.woonveilig.config_flow.WoonveiligClient.async_get_devices",
        side_effect=RuntimeError("boom"),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": "unknown"}


async def test_user_flow_already_configured(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """The same gateway at a new address updates the existing entry."""
    mock_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_HOST: "gateway.local"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_entry.data[CONF_HOST] == "gateway.local"


async def test_user_flow_same_address(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """An address that is already set up is refused before contacting it."""
    mock_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert gateway.calls("deviceListGet") == []


async def test_reauth(hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry) -> None:
    """A new password is checked and stored."""
    mock_entry.add_to_hass(hass)
    result = await mock_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    placeholders = result["description_placeholders"]
    assert (placeholders["docs_url"], placeholders["host"]) == (LOCAL_ACCESS_URL, HOST)

    gateway.exception["deviceListGet"] = refused()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "admin", CONF_PASSWORD: "new-password"}
    )
    assert result["errors"] == {"base": "local_access_closed"}

    del gateway.exception["deviceListGet"]
    gateway.status["deviceListGet"] = 401
    gateway.body["deviceListGet"] = "Access Denied"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "admin", CONF_PASSWORD: "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    del gateway.status["deviceListGet"], gateway.body["deviceListGet"]
    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_USERNAME: "admin", CONF_PASSWORD: "new-password"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_PASSWORD] == "new-password"


async def test_reconfigure(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """A new address of the same gateway is stored."""
    mock_entry.add_to_hass(hass)
    result = await mock_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    with patch("custom_components.woonveilig.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.60"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_entry.data[CONF_HOST] == "192.168.1.60"


async def test_reconfigure_errors(
    hass: HomeAssistant, gateway: Gateway, mock_entry: MockConfigEntry
) -> None:
    """An unreachable address shows an error; another gateway is refused."""
    mock_entry.add_to_hass(hass)
    result = await mock_entry.start_reconfigure_flow(hass)
    gateway.status["deviceListGet"] = 500
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.168.1.60"}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    del gateway.status["deviceListGet"]
    gateway.exception["deviceListGet"] = refused()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.168.1.60"}
    )
    assert result["errors"] == {"base": "local_access_closed"}
    assert result["description_placeholders"] == {"docs_url": LOCAL_ACCESS_URL}

    del gateway.exception["deviceListGet"]
    gateway.answers["welcomeGet"]["updates"]["mac"] = "00:1d:94:ff:ff:ff"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.168.1.60"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert mock_entry.data[CONF_HOST] == HOST


async def test_options(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    """The update interval can be changed, and the entry reloads with it."""
    result = await hass.config_entries.options.async_init(setup_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 30}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert setup_entry.options == {CONF_SCAN_INTERVAL: 30}
    assert setup_entry.runtime_data.update_interval.total_seconds() == 30
