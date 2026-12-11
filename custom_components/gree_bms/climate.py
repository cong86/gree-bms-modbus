"""Climate entities for Gree indoor units."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import GreeModbusError
from .const import (
    FAN_MODE_TO_RAW,
    HVAC_MODE_TO_RAW,
    POWER_OFF,
    POWER_ON,
)
from .coordinator import GreeBmsCoordinator
from .entity import GreeUnitEntity
from .models import IndoorUnit

_HVAC_MODES = [
    HVACMode.OFF,
    HVACMode.COOL,
    HVACMode.DRY,
    HVACMode.FAN_ONLY,
    HVACMode.HEAT,
    HVACMode.AUTO,
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: GreeBmsCoordinator = entry.runtime_data
    async_add_entities(
        GreeClimateEntity(coordinator, unit) for unit in coordinator.units
    )


class GreeClimateEntity(GreeUnitEntity, ClimateEntity):
    """A climate entity backed by one 22-Word data block."""

    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 16.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 0.1
    _attr_hvac_modes = _HVAC_MODES
    _attr_fan_modes = list(FAN_MODE_TO_RAW)
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: GreeBmsCoordinator, unit: IndoorUnit) -> None:
        super().__init__(coordinator, unit)
        self._attr_unique_id = f"{coordinator.entry.entry_id}:{unit.index}:climate"
        self._hvac_mode = HVACMode.OFF
        self._fan_mode: str | None = None
        self._apply_data()

    def _apply_data(self) -> None:
        data = self.unit_data
        if data is None:
            return
        if data.power_on is False:
            self._hvac_mode = HVACMode.OFF
        elif data.power_on and data.hvac_mode in _HVAC_MODES:
            self._hvac_mode = HVACMode(data.hvac_mode)
        if data.fan_mode in FAN_MODE_TO_RAW:
            self._fan_mode = data.fan_mode

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._apply_data()

    def _handle_coordinator_update(self) -> None:
        self._apply_data()
        super()._handle_coordinator_update()

    @property
    def hvac_mode(self) -> HVACMode:
        return self._hvac_mode

    @property
    def fan_mode(self) -> str | None:
        return self._fan_mode

    @property
    def native_target_temperature(self) -> float | None:
        return self.unit_data.target_temperature if self.unit_data else None

    @property
    def native_current_temperature(self) -> float | None:
        return self.unit_data.current_temperature if self.unit_data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.unit_data
        return {
            "project_number": self.unit.project_number,
            "outdoor_number": self.unit.outdoor_number,
            "actual_fan_speed": data.actual_fan_speed if data else None,
        }

    async def _async_command(self, writes: list[tuple[int, int]]) -> None:
        try:
            await self.coordinator.async_write_values(self.unit.index, writes)
        except GreeModbusError as err:
            raise HomeAssistantError(
                "Modbus 命令发送或状态回读失败；若已收到写应答，设备状态可能已改变"
            ) from err

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self._async_command([(0, POWER_OFF)])
            return
        if hvac_mode not in HVAC_MODE_TO_RAW:
            raise HomeAssistantError(f"Unsupported HVAC mode: {hvac_mode}")
        writes: list[tuple[int, int]] = []
        if self._hvac_mode == HVACMode.OFF:
            writes.append((0, POWER_ON))
        writes.append((1, HVAC_MODE_TO_RAW[hvac_mode]))
        await self._async_command(writes)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        raw = round(float(temperature) * 10)
        if not 160 <= raw <= 300:
            raise HomeAssistantError("Target temperature must be 16..30 °C")
        await self._async_command([(2, raw)])

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if fan_mode not in FAN_MODE_TO_RAW:
            raise HomeAssistantError(f"Unsupported fan mode: {fan_mode}")
        await self._async_command([(3, FAN_MODE_TO_RAW[fan_mode])])
        self._fan_mode = fan_mode
        self.async_write_ha_state()

    async def async_turn_on(self) -> None:
        await self._async_command([(0, POWER_ON)])

    async def async_turn_off(self) -> None:
        await self._async_command([(0, POWER_OFF)])
