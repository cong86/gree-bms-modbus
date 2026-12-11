"""Actual fan-speed sensors; no additional Modbus requests."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import GreeBmsCoordinator
from .entity import GreeUnitEntity
from .models import IndoorUnit


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: GreeBmsCoordinator = entry.runtime_data
    async_add_entities(
        GreeActualFanSensor(coordinator, unit) for unit in coordinator.units
    )


class GreeActualFanSensor(GreeUnitEntity, SensorEntity):
    _attr_name = "实际风速"
    _attr_icon = "mdi:fan"

    def __init__(self, coordinator: GreeBmsCoordinator, unit: IndoorUnit) -> None:
        super().__init__(coordinator, unit)
        self._attr_unique_id = f"{coordinator.entry.entry_id}:{unit.index}:actual_fan"

    @property
    def native_value(self) -> str | None:
        return self.unit_data.actual_fan_speed if self.unit_data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.unit_data
        return {
            "raw_value": data.actual_fan_raw if data else None,
            "project_number": self.unit.project_number,
        }
