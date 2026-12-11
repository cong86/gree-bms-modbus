"""Shared entity behavior for one indoor unit."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, INDOOR_MODELS
from .coordinator import GreeBmsCoordinator
from .models import IndoorUnit, UnitData


class GreeUnitEntity(CoordinatorEntity[GreeBmsCoordinator]):
    """Bind an entity to its indoor-unit device, not just the gateway."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GreeBmsCoordinator, unit: IndoorUnit) -> None:
        super().__init__(coordinator)
        self.unit = unit
        entry = coordinator.entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}:{unit.index}")},
            name=f"格力内机 {unit.project_number}",
            manufacturer="Gree",
            model=INDOOR_MODELS.get(unit.model_code or -1, "Modbus 内机"),
            via_device=(DOMAIN, f"gateway:{entry.entry_id}"),
        )

    @property
    def unit_data(self) -> UnitData | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self.unit.index)

    @property
    def available(self) -> bool:
        return super().available and self.unit_data is not None
