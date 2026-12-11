"""Actual fan-speed sensors; no additional Modbus requests."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GreeBmsCoordinator
from .entity import GreeUnitEntity
from .models import IndoorUnit


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: GreeBmsCoordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        GreeActualFanSensor(coordinator, unit) for unit in coordinator.units
    ]
    entities.append(GreeCommunicationSensor(coordinator))
    entities.append(GreePollingSensor(coordinator))
    async_add_entities(entities)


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


class GreeCommunicationSensor(CoordinatorEntity[GreeBmsCoordinator], SensorEntity):
    """Expose gateway communication health without extra Modbus requests."""

    _attr_name = "通信状态"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True

    def __init__(self, coordinator: GreeBmsCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.entry
        self._attr_unique_id = f"{entry.entry_id}:communication"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"gateway:{entry.entry_id}")},
            name=entry.title,
            manufacturer="Gree",
            model="Modbus Gateway Mini",
        )

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> str:
        return self.coordinator.communication_state

    @property
    def icon(self) -> str:
        return (
            "mdi:check-circle"
            if self.coordinator.communication_state == "online"
            else "mdi:close-circle"
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        coordinator = self.coordinator
        return {
            "error_count": coordinator.error_count,
            "retry_seconds": coordinator.retry_seconds,
            "max_retry_seconds": coordinator.max_retry_seconds,
            "next_retry_in": coordinator.next_retry_in,
            "last_error": coordinator.last_error,
            "last_error_at": self._iso(coordinator.last_error_at),
            "last_success_at": self._iso(coordinator.last_success_at),
            "last_recovered_at": self._iso(coordinator.last_recovered_at),
            "last_recovery_seconds": coordinator.last_recovery_seconds,
        }

    @staticmethod
    def _iso(value: Any) -> str | None:
        return value.isoformat() if value is not None else None


class GreePollingSensor(GreeCommunicationSensor):
    """Expose scheduler state separately from the last communication result."""

    _attr_name = "轮询状态"

    def __init__(self, coordinator: GreeBmsCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}:polling"

    @property
    def native_value(self) -> str:
        return self.coordinator.polling_state

    @property
    def icon(self) -> str:
        if not self.coordinator.polling_enabled:
            return "mdi:pause-circle"
        return (
            "mdi:close-circle" if self.coordinator.error_count else "mdi:check-circle"
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes = super().extra_state_attributes
        attributes["manual_polling_enabled"] = self.coordinator.polling_enabled
        return attributes
