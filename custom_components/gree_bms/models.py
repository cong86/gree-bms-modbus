"""Data models independent from Home Assistant."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class IndoorUnit:
    """A discovered indoor unit and its stable protocol identity."""

    index: int
    project_number: int
    outdoor_number: int | None = None
    model_code: int | None = None
    capacity: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IndoorUnit:
        return cls(
            index=int(data["index"]),
            project_number=int(data["project_number"]),
            outdoor_number=data.get("outdoor_number"),
            model_code=data.get("model_code"),
            capacity=data.get("capacity"),
        )


@dataclass(frozen=True, slots=True)
class GatewayInfo:
    """A validated gateway and all units reported by its presence bitmap."""

    host: str
    port: int
    slave: int
    start: int
    units: tuple[IndoorUnit, ...]
    mac_address: str | None = None


@dataclass(frozen=True, slots=True)
class UnitData:
    """One decoded 22-register indoor-unit data block."""

    power_on: bool | None
    hvac_mode: str | None
    target_temperature: float | None
    fan_mode: str | None
    current_temperature: float | None
    actual_fan_speed: str | None
    actual_fan_raw: int
    outdoor_number: int | None
    model_code: int | None
    capacity: int | None
