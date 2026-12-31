"""Client for the local web interface of a Woonveilig / Egardia gateway.

The gateway serves JSON under ``http://<host>/action/<name>`` with HTTP basic
authentication. It also keeps a session per client: the first request after a while
can be refused with ``401 Access Denied: Session expired!``, after which the next
request is accepted. The client retries such a request once.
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


class WoonveiligAuthError(WoonveiligError):
    """The gateway refused the user name or password."""


class PanelMode(IntEnum):
    """Modes accepted by ``panelCondPost``."""

    ARM_AWAY = 0
    ARM_HOME = 1
    DISARM = 2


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
        for attempt in range(2):
            try:
                async with (
                    asyncio.timeout(REQUEST_TIMEOUT),
                    self._session.get(url, params=params, headers=self._headers) as resp,
                ):
                    status = resp.status
                    body = await resp.text(errors="replace")
            except (aiohttp.ClientError, TimeoutError) as err:
                raise WoonveiligConnectionError(
                    f"cannot reach {self.host}: {err or type(err).__name__}"
                ) from err

            if status == 401 and SESSION_EXPIRED in body:
                if attempt == 0:
                    _LOGGER.debug("Session expired on %s, retrying %s", self.host, action)
                    continue
                raise WoonveiligConnectionError(f"{self.host} keeps reporting an expired session")
            if status in (401, 403):
                raise WoonveiligAuthError(f"{self.host} refused the user name or password")
            if status != 200:
                raise WoonveiligConnectionError(f"{self.host} answered {action} with HTTP {status}")
            return body
        raise WoonveiligConnectionError(f"no answer from {self.host}")  # pragma: no cover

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

    async def async_set_mode(self, area: int, mode: PanelMode) -> None:
        """Arm or disarm an area. The gateway answers a refused command with an error status."""
        await self._request("panelCondPost", {"area": area, "mode": int(mode)})
