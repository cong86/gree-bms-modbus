"""Climate entities for Gree indoor units."""

from __future__ import annotations

from time import monotonic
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
from homeassistant.helpers.restore_state import RestoreEntity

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
_PENDING_SECONDS = 20.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: GreeBmsCoordinator = entry.runtime_data
    async_add_entities(
        GreeClimateEntity(coordinator, unit) for unit in coordinator.units
    )


class GreeClimateEntity(GreeUnitEntity, RestoreEntity, ClimateEntity):
    """A climate entity backed by one 22-Word data block."""

    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 16.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 1.0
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
        self._last_on_mode: HVACMode | None = None
        self._fan_mode: str | None = None
        self._target_temperature: float | None = None
        self._pending_hvac_mode: HVACMode | None = None
        self._pending_hvac_until = 0.0
        self._pending_fan_mode: str | None = None
        self._pending_fan_until = 0.0
        self._pending_target_temperature: float | None = None
        self._pending_target_until = 0.0
        self._command_ids: dict[int, int] = {}
        self._apply_data()

    def _apply_data(self) -> None:
        """Cache valid data and confirm matching pending writes."""
        data = self.unit_data
        if data is None:
            return

        real_hvac: HVACMode | None = None
        if data.power_on is False:
            real_hvac = HVACMode.OFF
        elif data.power_on and data.hvac_mode in _HVAC_MODES:
            real_hvac = HVACMode(data.hvac_mode)
        if real_hvac is not None:
            self._hvac_mode = real_hvac
            if real_hvac != HVACMode.OFF:
                self._last_on_mode = real_hvac
            if self._pending_hvac_mode == real_hvac:
                self._pending_hvac_mode = None
                self._pending_hvac_until = 0.0

        if data.target_temperature is not None:
            self._target_temperature = data.target_temperature
            if (
                self._pending_target_temperature is not None
                and abs(self._pending_target_temperature - data.target_temperature)
                < 0.05
            ):
                self._pending_target_temperature = None
                self._pending_target_until = 0.0

        if data.fan_mode in FAN_MODE_TO_RAW:
            self._fan_mode = data.fan_mode
            if self._pending_fan_mode == data.fan_mode:
                self._pending_fan_mode = None
                self._pending_fan_until = 0.0

    async def async_added_to_hass(self) -> None:
        """Restore display settings, then let valid polled data take priority."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            if self._target_temperature is None:
                try:
                    restored_temperature = float(
                        last_state.attributes.get("temperature")
                    )
                except (TypeError, ValueError):
                    restored_temperature = 0.0
                if 16 <= restored_temperature <= 30:
                    self._target_temperature = restored_temperature

            restored_fan = last_state.attributes.get("fan_mode")
            if self._fan_mode is None and restored_fan in FAN_MODE_TO_RAW:
                self._fan_mode = restored_fan

            if self.unit_data is None and last_state.state in _HVAC_MODES:
                restored_hvac = HVACMode(last_state.state)
                self._hvac_mode = restored_hvac
                if restored_hvac != HVACMode.OFF:
                    self._last_on_mode = restored_hvac
        self._apply_data()

    def _handle_coordinator_update(self) -> None:
        self._apply_data()
        super()._handle_coordinator_update()

    @property
    def hvac_mode(self) -> HVACMode:
        if self._pending_hvac_mode is not None:
            if monotonic() < self._pending_hvac_until:
                return self._pending_hvac_mode
            self._pending_hvac_mode = None
            self._pending_hvac_until = 0.0
        return self._hvac_mode

    @property
    def fan_mode(self) -> str | None:
        if self._pending_fan_mode is not None:
            if monotonic() < self._pending_fan_until:
                return self._pending_fan_mode
            self._pending_fan_mode = None
            self._pending_fan_until = 0.0
        return self._fan_mode

    @property
    def native_target_temperature(self) -> float | None:
        if self._pending_target_temperature is not None:
            if monotonic() < self._pending_target_until:
                return self._pending_target_temperature
            self._pending_target_temperature = None
            self._pending_target_until = 0.0
        return self._target_temperature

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

    def _set_pending_hvac(self, mode: HVACMode) -> None:
        self._pending_hvac_mode = mode
        self._pending_hvac_until = monotonic() + _PENDING_SECONDS

    def _set_pending_fan(self, mode: str) -> None:
        self._pending_fan_mode = mode
        self._pending_fan_until = monotonic() + _PENDING_SECONDS

    def _set_pending_temperature(self, temperature: float) -> None:
        self._pending_target_temperature = temperature
        self._pending_target_until = monotonic() + _PENDING_SECONDS

    async def _async_command(self, writes: list[tuple[int, int]]) -> None:
        # A failed request must not cancel a newer pending command.
        # Power and mode share one pending HVAC state.
        offset = writes[0][0]
        channel = 0 if offset == 1 else offset
        command_id = self._command_ids.get(channel, 0) + 1
        self._command_ids[channel] = command_id
        try:
            await self.coordinator.async_write_values(self.unit.index, writes)
        except (GreeModbusError, ValueError) as err:
            if self._command_ids[channel] == command_id:
                if channel == 0:
                    self._pending_hvac_mode = None
                    self._pending_hvac_until = 0.0
                elif channel == 2:
                    self._pending_target_temperature = None
                    self._pending_target_until = 0.0
                elif channel == 3:
                    self._pending_fan_mode = None
                    self._pending_fan_until = 0.0
                self.async_write_ha_state()
            raise HomeAssistantError(
                "Modbus 命令发送或状态回读失败；若已收到写应答，设备状态可能已改变"
            ) from err

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode != HVACMode.OFF and hvac_mode not in HVAC_MODE_TO_RAW:
            raise HomeAssistantError(f"Unsupported HVAC mode: {hvac_mode}")
        was_off = self._hvac_mode == HVACMode.OFF
        self._set_pending_hvac(hvac_mode)
        self.async_write_ha_state()

        if hvac_mode == HVACMode.OFF:
            await self._async_command([(0, POWER_OFF)])
            return
        writes: list[tuple[int, int]] = []
        if was_off:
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
        self._set_pending_temperature(raw / 10)
        self.async_write_ha_state()
        await self._async_command([(2, raw)])

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if fan_mode not in FAN_MODE_TO_RAW:
            raise HomeAssistantError(f"Unsupported fan mode: {fan_mode}")
        self._set_pending_fan(fan_mode)
        self.async_write_ha_state()
        await self._async_command([(3, FAN_MODE_TO_RAW[fan_mode])])

    async def async_turn_on(self) -> None:
        if self._last_on_mode is not None:
            self._set_pending_hvac(self._last_on_mode)
        self.async_write_ha_state()
        await self._async_command([(0, POWER_ON)])

    async def async_turn_off(self) -> None:
        self._set_pending_hvac(HVACMode.OFF)
        self.async_write_ha_state()
        await self._async_command([(0, POWER_OFF)])
