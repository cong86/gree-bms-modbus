"""Pure Gree Modbus Gateway Mini V2.1 protocol helpers."""

from __future__ import annotations

from .const import (
    ACTUAL_FAN_SPEEDS,
    COIL_UNIT_BASE,
    MAX_UNITS,
    POWER_OFF,
    POWER_ON,
    RAW_TO_FAN_MODE,
    RAW_TO_HVAC_MODE,
    WORD_GATEWAY_START,
    WORD_UNIT_BASE,
    WORD_UNIT_BLOCK_SIZE,
)
from .models import IndoorUnit, UnitData


def unit_base_address(index: int) -> int:
    """Return the first Word address for a gateway-relative unit index."""
    if not 1 <= index <= MAX_UNITS:
        raise ValueError(f"Indoor-unit index must be 1..{MAX_UNITS}: {index}")
    return WORD_UNIT_BASE + 25 * (index - 1)


def parse_gateway_start(values: list[int]) -> int:
    """Validate and decode Word101."""
    if len(values) != 1 or values[0] not in (1, 129):
        raise ValueError(f"Unexpected Word{WORD_GATEWAY_START} value: {values!r}")
    return values[0]


def parse_presence_bits(bits: list[bool | int], start: int) -> list[IndoorUnit]:
    """Decode the 128-bit indoor-unit presence bitmap."""
    if start not in (1, 129):
        raise ValueError(f"Invalid gateway start: {start}")
    if len(bits) < MAX_UNITS:
        raise ValueError(f"Expected {MAX_UNITS} presence bits, got {len(bits)}")
    return [
        IndoorUnit(index=index, project_number=start + index - 1)
        for index in range(1, MAX_UNITS + 1)
        if bool(bits[index - 1])
    ]


def presence_read_address() -> int:
    """Return the first coil address of the presence bitmap."""
    return COIL_UNIT_BASE


def validate_unit_block(registers: list[int]) -> bool:
    """Reject plausible-but-invalid responses during gateway identification."""
    if len(registers) < WORD_UNIT_BLOCK_SIZE:
        return False
    power, mode, target = registers[:3]
    return power in (POWER_OFF, POWER_ON) or 1 <= mode <= 13 or 160 <= target <= 300


def _temperature(raw: int) -> float | None:
    # Documented ambient range is -30..138 °C; target range is 16..30 °C.
    return raw / 10 if 0 < raw <= 1480 else None


def parse_unit_block(registers: list[int]) -> UnitData:
    """Decode Word102..Word123 for one indoor unit."""
    if len(registers) < WORD_UNIT_BLOCK_SIZE:
        raise ValueError(
            f"Expected at least {WORD_UNIT_BLOCK_SIZE} registers, got {len(registers)}"
        )

    power_raw, mode_raw, target_raw, fan_raw = registers[:4]
    target = target_raw / 10 if 160 <= target_raw <= 300 else None
    outdoor = registers[16] if 1 <= registers[16] <= 16 else None
    model = registers[17] if 0 <= registers[17] <= 255 else None
    capacity = registers[21] if registers[21] > 0 else None

    return UnitData(
        power_on=(
            True if power_raw == POWER_ON else False if power_raw == POWER_OFF else None
        ),
        hvac_mode=RAW_TO_HVAC_MODE.get(mode_raw),
        target_temperature=target,
        fan_mode=RAW_TO_FAN_MODE.get(fan_raw),
        current_temperature=_temperature(registers[14]),
        actual_fan_speed=ACTUAL_FAN_SPEEDS.get(fan_raw, f"未知 ({fan_raw})"),
        actual_fan_raw=fan_raw,
        outdoor_number=outdoor,
        model_code=model,
        capacity=capacity,
    )


def enrich_unit(unit: IndoorUnit, registers: list[int]) -> IndoorUnit:
    """Add discovery metadata from the unit's first data block."""
    data = parse_unit_block(registers)
    return IndoorUnit(
        index=unit.index,
        project_number=unit.project_number,
        outdoor_number=data.outdoor_number,
        model_code=data.model_code,
        capacity=data.capacity,
    )
