"""Polling coordinator for a Gree gateway."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import GreeModbusClient, GreeModbusError
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN
from .models import IndoorUnit, UnitData
from .protocol import parse_unit_block, unit_base_address

_LOGGER = logging.getLogger(__name__)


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

    async def _async_update_data(self) -> dict[int, UnitData]:
        result: dict[int, UnitData] = {}
        for unit in self.units:
            try:
                block = await self.client.async_read_unit_block(unit.index)
                result[unit.index] = parse_unit_block(block)
            except (GreeModbusError, ValueError) as err:
                raise UpdateFailed(
                    f"Failed to poll indoor unit {unit.project_number}: {err}"
                ) from err
        return result

    async def async_refresh_unit(self, index: int) -> None:
        """Read back a unit after a write without stalling other entities."""
        block = await self.client.async_read_unit_block(index)
        updated = dict(self.data or {})
        updated[index] = parse_unit_block(block)
        self.async_set_updated_data(updated)

    async def async_write_values(
        self, index: int, writes: list[tuple[int, int]]
    ) -> None:
        """Write relative Word offsets, then read the real device state once."""
        for offset, value in writes:
            await self.client.async_write_words(
                unit_base_address(index) + offset, [value]
            )
        await self.async_refresh_unit(index)

    async def async_shutdown(self) -> None:
        await self.client.async_close()
