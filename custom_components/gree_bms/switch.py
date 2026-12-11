"""Manual polling control for a Gree BMS gateway."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_HOST, DOMAIN
from .coordinator import GreeBmsCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the independent polling switch for this config entry."""
    coordinator: GreeBmsCoordinator = entry.runtime_data
    async_add_entities([GreePollingSwitch(coordinator)])


class GreePollingSwitch(CoordinatorEntity[GreeBmsCoordinator], SwitchEntity):
    """Pause scheduled reads without disabling explicit climate control."""

    _attr_name = "轮询开关"
    _attr_has_entity_name = True

    def __init__(self, coordinator: GreeBmsCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.entry
        self._attr_unique_id = f"{entry.entry_id}:polling_switch"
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
    def is_on(self) -> bool:
        return self.coordinator.polling_enabled

    @property
    def icon(self) -> str:
        return "mdi:play-circle" if self.is_on else "mdi:pause-circle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "host": self.coordinator.entry.data[CONF_HOST],
            "polling_state": self.coordinator.polling_state,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Resume scheduled polling and request an immediate refresh."""
        await self.coordinator.async_set_polling_enabled(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop scheduled polling; explicit writes can still read back once."""
        await self.coordinator.async_set_polling_enabled(False)
        self.async_write_ha_state()
