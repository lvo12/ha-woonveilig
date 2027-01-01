"""Tests for the gateway client."""

from __future__ import annotations

import re

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest

from custom_components.woonveilig.api import (
    PanelMode,
    WoonveiligAuthError,
    WoonveiligClient,
    WoonveiligCommandRejectedError,
    WoonveiligConnectionError,
    WoonveiligLocalAccessError,
    basic_auth,
)

from .conftest import HOST, Gateway, refused, unreachable


@pytest.fixture
def client(hass: HomeAssistant, gateway: Gateway) -> WoonveiligClient:
    """Return a client for the simulated gateway."""
    return WoonveiligClient(async_get_clientsession(hass), HOST, "admin", "secret-password")


async def test_reads_all_endpoints(client: WoonveiligClient) -> None:
    """Every read returns the decoded part of the answer."""
    assert len(await client.async_get_devices()) == 14
    assert (await client.async_get_condition())["mode_a1"] == "Disarm"
    assert (await client.async_get_status())["a1"]["alarm"] == "0"
    assert (await client.async_get_logs())[0]["action"] == "Mode Changed"
    assert (await client.async_get_info())["version"].startswith("HSGW-MAX")


async def test_expired_session_is_retried_once(client: WoonveiligClient, gateway: Gateway) -> None:
    """The gateway refuses the first request of a new session; the retry gets the data."""
    gateway.session_expired["deviceListGet"] = 1
    assert len(await client.async_get_devices()) == 14
    assert len(gateway.calls("deviceListGet")) == 2


async def test_session_that_stays_expired(client: WoonveiligClient, gateway: Gateway) -> None:
    """Two expired sessions in a row are a connection problem, not a wrong password."""
    gateway.session_expired["deviceListGet"] = 2
    with pytest.raises(WoonveiligConnectionError, match="expired session"):
        await client.async_get_devices()


@pytest.mark.parametrize("status", [401, 403])
async def test_refused_login(client: WoonveiligClient, gateway: Gateway, status: int) -> None:
    """Any other refusal means the user name or password is wrong."""
    gateway.status["deviceListGet"] = status
    gateway.body["deviceListGet"] = "Access Denied"
    with pytest.raises(WoonveiligAuthError):
        await client.async_get_devices()


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (500, "error", "HTTP 500"),
        (200, "<html>not json</html>", "invalid answer"),
        (200, '{"something": "else"}', "no device list"),
    ],
)
async def test_unexpected_answers(
    client: WoonveiligClient, gateway: Gateway, status: int, body: str, message: str
) -> None:
    """Errors and answers that aren't a device list raise a connection error."""
    gateway.status["deviceListGet"] = status
    gateway.body["deviceListGet"] = body
    with pytest.raises(WoonveiligConnectionError, match=message):
        await client.async_get_devices()


@pytest.mark.parametrize(
    "error", [aiohttp.ClientConnectionError("reset"), unreachable(), TimeoutError()]
)
async def test_unreachable(client: WoonveiligClient, gateway: Gateway, error: Exception) -> None:
    """Network errors and timeouts raise a connection error."""
    gateway.exception["panelCondGet"] = error
    with pytest.raises(WoonveiligConnectionError, match="cannot reach") as info:
        await client.async_get_condition()
    assert not isinstance(info.value, WoonveiligLocalAccessError)


async def test_refused_connection(client: WoonveiligClient, gateway: Gateway) -> None:
    """A gateway that refuses the connection has its web interface switched off."""
    gateway.exception["deviceListGet"] = refused()
    with pytest.raises(WoonveiligLocalAccessError, match="refuses connections"):
        await client.async_get_devices()
    assert len(gateway.calls("deviceListGet")) == 1


async def test_closed_without_answer_once(client: WoonveiligClient, gateway: Gateway) -> None:
    """A connection closed without an answer once, such as a stale one, is retried."""
    gateway.exception["deviceListGet"] = [aiohttp.ServerDisconnectedError()]
    assert len(await client.async_get_devices()) == 14
    assert len(gateway.calls("deviceListGet")) == 2


async def test_closed_without_answer_again(client: WoonveiligClient, gateway: Gateway) -> None:
    """A gateway that closes every connection without answering has local access off."""
    gateway.exception["deviceListGet"] = aiohttp.ServerDisconnectedError()
    with pytest.raises(WoonveiligLocalAccessError, match="without answering"):
        await client.async_get_devices()
    assert len(gateway.calls("deviceListGet")) == 2


async def test_closed_connection_and_expired_session(
    client: WoonveiligClient, gateway: Gateway
) -> None:
    """After a while both can happen: a stale connection, then an expired session."""
    gateway.exception["deviceListGet"] = [aiohttp.ServerDisconnectedError()]
    gateway.session_expired["deviceListGet"] = 1
    assert len(await client.async_get_devices()) == 14
    assert len(gateway.calls("deviceListGet")) == 3


async def test_empty_answers(client: WoonveiligClient, gateway: Gateway) -> None:
    """Empty or odd answers give empty results instead of errors."""
    for action in ("panelCondGet", "panelStatusGet", "logsGet", "welcomeGet"):
        gateway.body[action] = ""
    assert await client.async_get_condition() == {}
    assert await client.async_get_status() == {}
    assert await client.async_get_logs() == []
    assert await client.async_get_info() == {}
    gateway.body["logsGet"] = '{"logrows": "none"}'
    assert await client.async_get_logs() == []


@pytest.mark.parametrize(
    ("mode", "expected"),
    [(PanelMode.DISARM, "0"), (PanelMode.ARM_AWAY, "1"), (PanelMode.ARM_HOME, "2")],
)
async def test_set_mode(
    client: WoonveiligClient, gateway: Gateway, mode: PanelMode, expected: str
) -> None:
    """Arming sends the area and mode; the gateway's answer needn't be JSON."""
    gateway.body["panelCondPost"] = "OK"
    await client.async_set_mode(1, mode)
    (call,) = gateway.calls("panelCondPost")
    assert call[1].query == {"area": "1", "mode": expected}


async def test_set_mode_refused(client: WoonveiligClient, gateway: Gateway) -> None:
    """A refused command raises."""
    gateway.status["panelCondPost"] = 500
    with pytest.raises(WoonveiligConnectionError):
        await client.async_set_mode(1, PanelMode.ARM_AWAY)


def test_basic_auth() -> None:
    """The header is latin-1 like aiohttp did, and UTF-8 for other characters."""
    assert basic_auth("admin", "pässword") == "Basic YWRtaW46cORzc3dvcmQ="
    assert basic_auth("admin", "wachtwoord€") == "Basic YWRtaW46d2FjaHR3b29yZOKCrA=="


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ('{"result" : 0, "message" : "Area1Zone3(Front door) DC Opened"}', "Zone3(Front door)"),
        ('{"result" : "0"}', "result 0"),
        ('{"result" : -1, "message" : " "}', "result -1"),
    ],
)
async def test_set_mode_rejected(
    client: WoonveiligClient, gateway: Gateway, body: str, reason: str
) -> None:
    """A refused command raises with the gateway's reason."""
    gateway.body["panelCondPost"] = body
    with pytest.raises(WoonveiligCommandRejectedError, match=re.escape(reason)):
        await client.async_set_mode(1, PanelMode.ARM_AWAY)


@pytest.mark.parametrize("body", ['{"result" : 1}', '{"result" : "x"}', "[1]", '{"ok": true}'])
async def test_set_mode_accepted(client: WoonveiligClient, gateway: Gateway, body: str) -> None:
    """Only a result of zero or less is a refusal; other answers are accepted."""
    gateway.body["panelCondPost"] = body
    await client.async_set_mode(1, PanelMode.ARM_AWAY)


async def test_faults(client: WoonveiligClient, gateway: Gateway) -> None:
    """The fault list is read; rows that aren't objects are skipped; no list is an error."""
    assert await client.async_get_faults() == []
    gateway.answers["panelFaultGet"] = {"faultrows": [{"id": "1", "reason": "AC"}, "x"]}
    assert await client.async_get_faults() == [{"id": "1", "reason": "AC"}]
    gateway.answers["panelFaultGet"] = {"result": 1}
    with pytest.raises(WoonveiligConnectionError, match="no fault list"):
        await client.async_get_faults()
