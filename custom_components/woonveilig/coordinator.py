"""Polling coordinator for the Woonveilig / Egardia integration."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    WoonveiligAuthError,
    WoonveiligClient,
    WoonveiligConnectionError,
    WoonveiligError,
    WoonveiligLocalAccessError,
)
from .const import (
    COMMAND_MODELS,
    COMPATIBILITY_URL,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ISSUES_URL,
    LOCAL_ACCESS_ISSUE_AFTER,
    LOCAL_ACCESS_URL,
    LOGS_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type WoonveiligConfigEntry = ConfigEntry[WoonveiligCoordinator]


def local_access_issue_id(entry_id: str) -> str:
    """Return the id of the repair issue about a switched-off web interface."""
    return f"local_access_closed_{entry_id}"


def untested_model_issue_id(entry_id: str) -> str:
    """Return the id of the repair issue about a model that may not arm and disarm."""
    return f"untested_model_{entry_id}"


def command_mismatch_issue_id(entry_id: str) -> str:
    """Return the id of the repair issue about a command the gateway didn't follow."""
    return f"command_mismatch_{entry_id}"


def issue_ids(entry_id: str) -> list[str]:
    """Return the ids of all repair issues a gateway can raise."""
    return [
        local_access_issue_id(entry_id),
        untested_model_issue_id(entry_id),
        command_mismatch_issue_id(entry_id),
    ]


@dataclass
class WoonveiligData:
    """One snapshot of the gateway."""

    devices: dict[str, dict[str, Any]]
    condition: dict[str, Any]
    status: dict[str, Any]
    logs: list[dict[str, Any]] = field(default_factory=list)
    # The gateway's active faults; None when it has no fault list.
    faults: list[dict[str, Any]] | None = None

    def area_status(self, area: int) -> dict[str, Any]:
        """Return the status block of an area (``a1``, ``a2``)."""
        block = self.status.get(f"a{area}")
        return block if isinstance(block, dict) else {}


class WoonveiligCoordinator(DataUpdateCoordinator[WoonveiligData]):
    """Read the gateway's device list, condition, status and event log."""

    config_entry: WoonveiligConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: WoonveiligConfigEntry,
        client: WoonveiligClient,
    ) -> None:
        """Initialize the coordinator."""
        interval = entry.options.get(
            CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.info: dict[str, Any] = {}
        # The gateway's id in the device registry, set during setup; devices link to it.
        self.gateway_device_id: str | None = None
        self._logs: list[dict[str, Any]] = []
        self._faults: list[dict[str, Any]] | None = None
        self._logs_read_at: datetime | None = None
        self._logs_key: tuple[Any, ...] | None = None
        self._info_read_at: datetime | None = None
        self._local_access_failures = 0
        # Set when the gateway went to another mode than a command asked for. Arming and
        # disarming then stay off until the integration is reloaded.
        self.commands_locked = False

    @property
    def local_access_issue_id(self) -> str:
        """Return the id of the repair issue about a switched-off web interface."""
        return local_access_issue_id(self.config_entry.entry_id)

    @property
    def model_tested(self) -> bool:
        """Return whether this gateway model may arm and disarm."""
        return self.model in COMMAND_MODELS

    @callback
    def async_set_condition(self, condition: dict[str, Any]) -> None:
        """Show a panel condition read after a command right away."""
        if self.data is not None:
            self.data = replace(self.data, condition=condition)
            self.async_update_listeners()

    def lock_commands(self, requested: str, actual: str) -> None:
        """Switch arming and disarming off after the gateway didn't follow a command."""
        self.commands_locked = True
        _LOGGER.error(
            "The gateway at %s went to %s instead of %s; arming and disarming from Home "
            "Assistant are off until the integration is reloaded",
            self.client.host,
            actual,
            requested,
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            command_mismatch_issue_id(self.config_entry.entry_id),
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            learn_more_url=ISSUES_URL,
            translation_key="command_mismatch",
            translation_placeholders={
                "host": self.client.host,
                "requested": requested,
                "actual": actual,
                "issue_url": ISSUES_URL,
            },
        )

    def _update_model_issue(self) -> None:
        """Tell the user when this gateway model may not arm and disarm."""
        issue_id = untested_model_issue_id(self.config_entry.entry_id)
        if self.model_tested:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            learn_more_url=COMPATIBILITY_URL,
            translation_key="untested_model",
            translation_placeholders={
                "host": self.client.host,
                "model": self.model or "?",
                "issue_url": ISSUES_URL,
            },
        )

    @property
    def mac(self) -> str | None:
        """Return the gateway's MAC address, if it reported one."""
        mac = self.info.get("mac")
        return format_mac(mac) if isinstance(mac, str) and mac.strip() else None

    @property
    def model(self) -> str | None:
        """Return the gateway model, such as HSGW-MAX."""
        version = self.info.get("version")
        if isinstance(version, str) and version.split():
            return version.split()[0]
        return None

    async def _async_setup(self) -> None:
        """Read the gateway information once."""
        try:
            await self._async_read_info()
        except WoonveiligAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err

    async def _async_read_info(self) -> None:
        """Read the model, firmware and MAC address."""
        self._info_read_at = dt_util.utcnow()
        try:
            self.info = await self.client.async_get_info()
        except WoonveiligConnectionError as err:
            # Not every gateway may offer this page; the integration works without it.
            _LOGGER.debug("No gateway information from %s: %s", self.client.host, err)

    def _info_due(self) -> bool:
        """Try again every few minutes when the gateway information couldn't be read."""
        return not self.info and (
            self._info_read_at is None or dt_util.utcnow() - self._info_read_at >= LOGS_INTERVAL
        )

    async def _async_read_faults(self) -> None:
        """Read the fault list; keep the last one when it can't be read."""
        try:
            self._faults = await self.client.async_get_faults()
        except WoonveiligConnectionError as err:
            # Not every gateway may offer this page.
            _LOGGER.debug("No fault list from %s: %s", self.client.host, err)

    def _logs_due(self, condition: dict[str, Any], status: dict[str, Any]) -> bool:
        """Read the event log and faults every few minutes, or when something changes.

        Something is the mode, the alarm flag, or the gateway's health (power, battery, tamper,
        interference).
        """
        key = (
            tuple(
                sorted(
                    (k, v)
                    for k, v in condition.items()
                    if k.startswith("mode_") or k.endswith("_ok")
                )
            ),
            tuple(
                sorted(
                    (area, block.get("alarm"))
                    for area, block in status.items()
                    if isinstance(block, dict) and "alarm" in block
                )
            ),
        )
        changed = key != self._logs_key
        self._logs_key = key
        return (
            changed
            or self._logs_read_at is None
            or dt_util.utcnow() - self._logs_read_at >= LOGS_INTERVAL
        )

    async def _async_update_data(self) -> WoonveiligData:
        """Fetch a new snapshot."""
        try:
            if self._info_due():
                await self._async_read_info()
            devices = await self.client.async_get_devices()
            condition = await self.client.async_get_condition()
            status = await self.client.async_get_status()
            if self._logs_due(condition, status):
                self._logs = await self.client.async_get_logs()
                await self._async_read_faults()
                self._logs_read_at = dt_util.utcnow()
        except WoonveiligAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except WoonveiligLocalAccessError as err:
            self._local_access_failures += 1
            # Right away if the gateway was never read since setup; while running only after
            # a few updates in a row, so a restarting gateway doesn't raise the issue.
            if self.data is None or self._local_access_failures >= LOCAL_ACCESS_ISSUE_AFTER:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    self.local_access_issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.ERROR,
                    learn_more_url=LOCAL_ACCESS_URL,
                    translation_key="local_access_closed",
                    translation_placeholders={
                        "host": self.client.host,
                        "docs_url": LOCAL_ACCESS_URL,
                    },
                )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="local_access_closed",
                translation_placeholders={"host": self.client.host},
            ) from err
        except WoonveiligError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err

        self._local_access_failures = 0
        ir.async_delete_issue(self.hass, DOMAIN, self.local_access_issue_id)
        self._update_model_issue()
        return WoonveiligData(
            devices={str(d["id"]): d for d in devices if isinstance(d, dict) and d.get("id")},
            condition=condition,
            status=status,
            logs=self._logs,
            faults=self._faults,
        )
