"""Client for the local web interface of a Woonveilig / Egardia gateway.

The gateway serves JSON under ``http://<host>/action/<name>`` with HTTP basic
authentication. It also keeps a session per client: the first request after a while
can be refused with ``401 Access Denied: Session expired!``, after which the next
request is accepted. The client retries such a request once.

Since firmware 0.0.2.19.10 (March 2024) Woonveilig switches the local web interface
off until the owner asks customer service to switch it on. Such a gateway refuses the
connection, or accepts it and closes it without an answer ("empty reply"). The client
reports both as ``WoonveiligLocalAccessError``.
"""

from __future__ import annotations

import asyncio
import base64
from enum import IntEnum
import json
import logging
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10
SESSION_EXPIRED = "Session expired"


def basic_auth(username: str, password: str) -> str:
    """Return an HTTP basic authorization header value."""
    raw = f"{username}:{password}"
    try:
        encoded = raw.encode("latin-1")
    except UnicodeEncodeError:
        encoded = raw.encode("utf-8")
    return "Basic " + base64.b64encode(encoded).decode("ascii")


class WoonveiligError(Exception):
    """Base class for gateway errors."""


class WoonveiligConnectionError(WoonveiligError):
    """The gateway could not be reached or gave an unexpected answer."""


class WoonveiligLocalAccessError(WoonveiligConnectionError):
    """The gateway refuses or drops connections: its local web interface is switched off."""


class WoonveiligAuthError(WoonveiligError):
    """The gateway refused the user name or password."""


class WoonveiligCommandRejectedError(WoonveiligError):
    """The gateway refused a command; the message is its reason."""


def _command_result(body: str) -> tuple[int | None, str]:
    """Return the result number and message of a panelCondPost answer, if it has them.

    A Climax gateway answers 1 when it accepts a command, and 0 with its reason when it refuses,
    for example to arm with a door open. An answer without a result is not taken as a refusal.
    """
    try:
        data = json.loads(body)
    except ValueError:
        return None, ""
    if not isinstance(data, dict):
        return None, ""
    try:
        result = int(str(data.get("result")).strip())
    except ValueError:
        result = None
    return result, str(data.get("message") or "").strip()


def _refused(err: aiohttp.ClientConnectorError) -> bool:
    """Return True if the host answered the connection attempt with a refusal.

    Python turns an OSError with errno ECONNREFUSED into ConnectionRefusedError, also
    when aiohttp combines the attempts at several addresses of a host name.
    """
    return isinstance(err.os_error, ConnectionRefusedError)


class PanelMode(IntEnum):
    """Modes accepted by ``panelCondPost``.

    The numbers of a GATE-03 and later, checked on an HSGW-MAX: 1 gives *Full Arm* and 2 gives
    *Home Arm 1* in the gateway's event log. The older GATE-01, GATE-02 and WV-1716 number them
    differently; this integration doesn't support those.
    """

    DISARM = 0
    ARM_AWAY = 1
    ARM_HOME = 2


class WoonveiligClient:
    """Talk to one gateway."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self.host = host
        self._headers = {"Authorization": basic_auth(username, password)}

    async def _request(self, action: str, params: dict[str, Any] | None = None) -> str:
        """Call ``/action/<action>`` and return the body."""
        url = f"http://{self.host}/action/{action}"
        retried: set[str] = set()
        while True:
            try:
                async with (
                    asyncio.timeout(REQUEST_TIMEOUT),
                    self._session.get(url, params=params, headers=self._headers) as resp,
                ):
                    status = resp.status
                    body = await resp.text(errors="replace")
            except aiohttp.ServerDisconnectedError as err:
                # Once can be a kept-alive connection the gateway had already closed; a gateway
                # with its web interface switched off closes every connection without answering.
                if "disconnected" not in retried:
                    retried.add("disconnected")
                    _LOGGER.debug("%s closed the connection, retrying %s", self.host, action)
                    continue
                raise WoonveiligLocalAccessError(
                    f"{self.host} closes the connection without answering"
                ) from err
            except aiohttp.ClientConnectorError as err:
                if _refused(err):
                    raise WoonveiligLocalAccessError(
                        f"{self.host} refuses connections to its web interface"
                    ) from err
                raise WoonveiligConnectionError(f"cannot reach {self.host}: {err}") from err
            except (aiohttp.ClientError, TimeoutError) as err:
                raise WoonveiligConnectionError(
                    f"cannot reach {self.host}: {err or type(err).__name__}"
                ) from err

            if status == 401 and SESSION_EXPIRED in body:
                if "session" not in retried:
                    retried.add("session")
                    _LOGGER.debug("Session expired on %s, retrying %s", self.host, action)
                    continue
                raise WoonveiligConnectionError(f"{self.host} keeps reporting an expired session")
            if status in (401, 403):
                raise WoonveiligAuthError(f"{self.host} refused the user name or password")
            if status != 200:
                raise WoonveiligConnectionError(f"{self.host} answered {action} with HTTP {status}")
            return body

    async def _get_json(self, action: str) -> Any:
        """Call ``/action/<action>`` and return the decoded JSON body."""
        body = await self._request(action)
        if not body.strip():
            return {}
        try:
            return json.loads(body)
        except ValueError as err:
            raise WoonveiligConnectionError(
                f"{self.host} sent an invalid answer to {action}"
            ) from err

    async def async_get_devices(self) -> list[dict[str, Any]]:
        """Return the wireless devices known to the gateway."""
        data = await self._get_json("deviceListGet")
        if not isinstance(data, dict) or not isinstance(data.get("senrows"), list):
            raise WoonveiligConnectionError(f"{self.host} sent no device list")
        return data["senrows"]

    async def async_get_condition(self) -> dict[str, Any]:
        """Return the panel condition: mode per area, battery, mains power, tamper."""
        data = await self._get_json("panelCondGet")
        return data.get("updates", {}) if isinstance(data, dict) else {}

    async def async_get_status(self) -> dict[str, Any]:
        """Return the panel status per area, including the alarm flag."""
        data = await self._get_json("panelStatusGet")
        return data if isinstance(data, dict) else {}

    async def async_get_logs(self) -> list[dict[str, Any]]:
        """Return the newest event log entries, newest first."""
        data = await self._get_json("logsGet")
        rows = data.get("logrows", []) if isinstance(data, dict) else []
        return rows if isinstance(rows, list) else []

    async def async_get_info(self) -> dict[str, Any]:
        """Return gateway information: model, firmware, MAC address."""
        data = await self._get_json("welcomeGet")
        return data.get("updates", {}) if isinstance(data, dict) else {}

    async def async_get_faults(self) -> list[dict[str, Any]]:
        """Return the gateway's active faults, such as a low battery; empty when there are none."""
        data = await self._get_json("panelFaultGet")
        rows = data.get("faultrows") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise WoonveiligConnectionError(f"{self.host} sent no fault list")
        return [row for row in rows if isinstance(row, dict)]

    async def async_set_mode(self, area: int, mode: PanelMode) -> None:
        """Arm or disarm an area.

        Raises WoonveiligCommandRejectedError with the gateway's reason when it refuses.
        """
        body = await self._request("panelCondPost", {"area": area, "mode": int(mode)})
        result, message = _command_result(body)
        if result is not None and result <= 0:
            raise WoonveiligCommandRejectedError(message or f"result {result}")
