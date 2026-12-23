from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.climate import HVACMode

from custom_components.gree_bms.climate import GreeClimateEntity
from custom_components.gree_bms.models import IndoorUnit, UnitData


def make_entity(power_on=True, data_available=True):
    data = UnitData(
        power_on=power_on,
        hvac_mode="heat" if power_on else None,
        target_temperature=25,
        fan_mode="medium",
        current_temperature=26.5,
        actual_fan_speed="中档",
        actual_fan_raw=5,
        outdoor_number=1,
        model_code=1,
        capacity=None,
    )
    coordinator = SimpleNamespace(
        entry=SimpleNamespace(entry_id="entry1"),
        data={10: data} if data_available else {},
        async_write_values=AsyncMock(),
        last_update_success=True,
    )
    return GreeClimateEntity(coordinator, IndoorUnit(10, 10, model_code=1))


def test_climate_reads_current_unit_data():
    entity = make_entity()
    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.native_target_temperature == 25
    assert entity.native_current_temperature == 26.5
    assert entity.fan_mode == "medium"
    assert entity.unique_id == "entry1:10:climate"


@pytest.mark.asyncio
async def test_temperature_and_fan_writes():
    entity = make_entity()
    await entity.async_set_temperature(temperature=26)
    await entity.async_set_fan_mode("low")
    assert entity.coordinator.async_write_values.await_args_list[0].args == (
        10,
        [(2, 260)],
    )
    assert entity.coordinator.async_write_values.await_args_list[1].args == (
        10,
        [(3, 2)],
    )


@pytest.mark.asyncio
async def test_mode_write_powers_on_only_when_needed():
    entity = make_entity(power_on=False)
    await entity.async_set_hvac_mode(HVACMode.COOL)
    entity.coordinator.async_write_values.assert_awaited_once_with(
        10, [(0, 0xAA), (1, 1)]
    )


@pytest.mark.asyncio
async def test_turn_off_writes_protocol_value():
    entity = make_entity()
    await entity.async_turn_off()
    entity.coordinator.async_write_values.assert_awaited_once_with(10, [(0, 0x55)])


@pytest.mark.asyncio
async def test_temperature_uses_one_degree_step_and_pending_value():
    entity = make_entity()
    assert entity.target_temperature_step == 1

    await entity.async_set_temperature(temperature=26)
    entity._handle_coordinator_update()

    assert entity.native_target_temperature == 26


@pytest.mark.asyncio
async def test_pending_fan_mode_survives_stale_readback():
    entity = make_entity()
    await entity.async_set_fan_mode("low")

    entity._handle_coordinator_update()

    assert entity.fan_mode == "low"


@pytest.mark.asyncio
async def test_pending_hvac_mode_survives_stale_readback():
    entity = make_entity(power_on=False)
    await entity.async_set_hvac_mode(HVACMode.COOL)

    entity._handle_coordinator_update()

    assert entity.hvac_mode == HVACMode.COOL


@pytest.mark.asyncio
async def test_restore_state_when_no_polled_data_exists():
    entity = make_entity(data_available=False)
    entity.async_get_last_state = AsyncMock(
        return_value=SimpleNamespace(
            state="heat",
            attributes={"temperature": 27, "fan_mode": "high"},
        )
    )

    await entity.async_added_to_hass()

    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.native_target_temperature == 27
    assert entity.fan_mode == "high"


@pytest.mark.asyncio
async def test_real_data_clears_matching_pending_write():
    entity = make_entity()
    await entity.async_set_temperature(temperature=26)
    coordinator_data = entity.coordinator.data[10]
    entity.coordinator.data[10] = replace(
        coordinator_data, target_temperature=26
    )

    entity._handle_coordinator_update()

    assert entity.native_target_temperature == 26
    assert entity._pending_target_temperature is None


@pytest.mark.asyncio
async def test_off_and_invalid_data_keep_last_valid_settings():
    entity = make_entity()
    entity.coordinator.data[10] = replace(
        entity.coordinator.data[10],
        power_on=False,
        hvac_mode=None,
        target_temperature=None,
        fan_mode=None,
    )

    entity._handle_coordinator_update()

    assert entity.hvac_mode == HVACMode.OFF
    assert entity.native_target_temperature == 25
    assert entity.fan_mode == "medium"
    assert entity._last_on_mode == HVACMode.HEAT


@pytest.mark.asyncio
async def test_valid_polled_data_has_priority_over_restored_state():
    entity = make_entity()
    entity.async_get_last_state = AsyncMock(
        return_value=SimpleNamespace(
            state="cool",
            attributes={"temperature": 27, "fan_mode": "high"},
        )
    )

    await entity.async_added_to_hass()

    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.native_target_temperature == 25
    assert entity.fan_mode == "medium"


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["off", "mode", "fan", "temperature"])
async def test_failed_command_republishes_confirmed_state(command):
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.gree_bms.client import GreeModbusError

    entity = make_entity()
    published = []
    entity.async_write_ha_state = lambda: published.append(
        (entity.hvac_mode, entity.fan_mode, entity.native_target_temperature)
    )
    entity.coordinator.async_write_values.side_effect = GreeModbusError("offline")
    with pytest.raises(HomeAssistantError):
        await {
            "off": entity.async_turn_off,
            "mode": lambda: entity.async_set_hvac_mode(HVACMode.COOL),
            "fan": lambda: entity.async_set_fan_mode("low"),
            "temperature": lambda: entity.async_set_temperature(temperature=27),
        }[command]()
    assert published[-1] == (HVACMode.HEAT, "medium", 25)
    assert entity._last_on_mode == HVACMode.HEAT


@pytest.mark.asyncio
async def test_older_failure_preserves_newer_pending_temperature():
    import asyncio

    from homeassistant.exceptions import HomeAssistantError

    from custom_components.gree_bms.client import GreeModbusError

    entity = make_entity()
    started = asyncio.Event()
    release = asyncio.Event()

    async def write(_index, writes):
        if writes == [(2, 260)]:
            started.set()
            await release.wait()
            raise GreeModbusError("offline")

    entity.coordinator.async_write_values.side_effect = write
    first = asyncio.create_task(entity.async_set_temperature(temperature=26))
    await started.wait()
    await entity.async_set_temperature(temperature=28)
    release.set()
    with pytest.raises(HomeAssistantError):
        await first
    assert entity.native_target_temperature == 28
