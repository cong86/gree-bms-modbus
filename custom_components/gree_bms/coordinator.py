"""Polling coordinator for a Gree gateway."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import GreeModbusClient, GreeModbusError
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN
from .models import IndoorUnit, UnitData
from .protocol import parse_unit_block, unit_base_address

_LOGGER = logging.getLogger(__name__)
MAX_RETRY_SECONDS = 120


class GreeBmsCoordinator(DataUpdateCoordinator[dict[int, UnitData]]):
    """Read one block per selected unit and share it with all entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: GreeModbusClient,
        units: list[IndoorUnit],
    ) -> None:
        self.entry = entry
        self.client = client
        self.units = units
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}:{entry.entry_id}",
            update_interval=timedelta(seconds=interval),
        )
        self._base_retry_seconds = interval
        self.retry_seconds = interval
        self.max_retry_seconds = MAX_RETRY_SECONDS
        self.error_count = 0
        self.last_error: str | None = None
        self.last_error_at: datetime | None = None
        self.last_success_at: datetime | None = None
        self.last_recovered_at: datetime | None = None
        self.last_recovery_seconds: float | None = None
        self._failure_started_at: float | None = None
        self._next_retry_at: float | None = None

    @property
    def communication_state(self) -> str:
        return "interrupted" if self.error_count else "online"

    @property
    def next_retry_in(self) -> int:
        if self._next_retry_at is None:
            return 0
        return max(0, int(self._next_retry_at - monotonic()))

    def _mark_failure(self, err: Exception) -> None:
        now = monotonic()
        if self._failure_started_at is None:
            self._failure_started_at = now
        self.error_count += 1
        self.retry_seconds = min(
            self.max_retry_seconds, self._base_retry_seconds * self.error_count
        )
        self._next_retry_at = now + self.retry_seconds
        self.update_interval = timedelta(seconds=self.retry_seconds)
        self.last_error = str(err)
        self.last_error_at = datetime.now().astimezone()

    def _mark_success(self) -> None:
        now = monotonic()
        if self.error_count:
            self.last_recovered_at = datetime.now().astimezone()
            if self._failure_started_at is not None:
                self.last_recovery_seconds = round(now - self._failure_started_at, 1)
        self.error_count = 0
        self.retry_seconds = self._base_retry_seconds
        self.update_interval = timedelta(seconds=self._base_retry_seconds)
        self._failure_started_at = None
        self._next_retry_at = None
        self.last_error = None
        self.last_success_at = datetime.now().astimezone()

    async def _async_update_data(self) -> dict[int, UnitData]:
        result: dict[int, UnitData] = {}
        for unit in self.units:
            try:
                block = await self.client.async_read_unit_block(unit.index)
                result[unit.index] = parse_unit_block(block)
            except (GreeModbusError, ValueError) as err:
                self._mark_failure(err)
                raise UpdateFailed(
                    f"Failed to poll indoor unit {unit.project_number}: {err}"
                ) from err
        self._mark_success()
        return result

    async def async_refresh_unit(self, index: int) -> None:
        """Read back a unit after a write without stalling other entities."""
        block = await self.client.async_read_unit_block(index)
        updated = dict(self.data or {})
        updated[index] = parse_unit_block(block)
        self._mark_success()
        self.async_set_updated_data(updated)

    async def async_write_values(
        self, index: int, writes: list[tuple[int, int]]
    ) -> None:
        """Write relative Word offsets, then read the real device state once."""
        try:
            for offset, value in writes:
                await self.client.async_write_words(
                    unit_base_address(index) + offset, [value]
                )
            await self.async_refresh_unit(index)
        except (GreeModbusError, ValueError) as err:
            self._mark_failure(err)
            raise

    async def async_shutdown(self) -> None:
        await self.client.async_close()
