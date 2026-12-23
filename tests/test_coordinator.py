from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.gree_bms.client import GreeModbusError
from custom_components.gree_bms.coordinator import GreeBmsCoordinator
from custom_components.gree_bms.models import IndoorUnit
from custom_components.gree_bms.sensor import GreeCommunicationSensor


def make_coordinator(client, units=None):
    entry = SimpleNamespace(
        entry_id="entry1", title="格力 BMS 网关", options={"scan_interval": 5}
    )
    return GreeBmsCoordinator(
        object(), entry, client, units or [IndoorUnit(10, 10), IndoorUnit(20, 20)]
    )


@pytest.mark.asyncio
async def test_update_reads_each_selected_unit(client):
    coordinator = make_coordinator(client)
    result = await coordinator._async_update_data()
    assert list(result) == [10, 20]
    assert result[10].target_temperature == 25
    assert client.async_read_unit_block.await_args_list[0].args == (10,)
    assert client.async_read_unit_block.await_args_list[1].args == (20,)
    assert coordinator.update_interval == timedelta(seconds=5)


@pytest.mark.asyncio
async def test_invalid_block_raises_update_failed(client):
    client.async_read_unit_block.return_value = [0] * 21
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    with pytest.raises(UpdateFailed, match="indoor unit 10"):
        await coordinator._async_update_data()


@pytest.mark.asyncio
async def test_refresh_unit_preserves_other_units(client):
    coordinator = make_coordinator(client)
    coordinator.data = {10: "old", 20: "unchanged"}
    await coordinator.async_refresh_unit(10)
    assert coordinator.data[20] == "unchanged"
    assert coordinator.data[10].target_temperature == 25


@pytest.mark.asyncio
async def test_write_values_then_read_back(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    coordinator.async_refresh_unit = AsyncMock()
    await coordinator.async_write_values(10, [(0, 0x55), (1, 4)])
    assert client.async_write_words.await_args_list[0].args == (327, [0x55])
    assert client.async_write_words.await_args_list[1].args == (328, [4])
    coordinator.async_refresh_unit.assert_awaited_once_with(10)


@pytest.mark.asyncio
async def test_shutdown_closes_owned_client(client):
    coordinator = make_coordinator(client)
    await coordinator.async_shutdown()
    client.async_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_failure_backoff_and_recovery_diagnostics(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    client.async_read_unit_block.side_effect = [
        GreeModbusError("first"),
        GreeModbusError("second"),
        [0xAA, 4, 250, 5] + [0] * 18,
    ]

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator.error_count == 1
    assert coordinator.retry_seconds == 5
    assert coordinator.last_error_at is not None

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator.error_count == 2
    assert coordinator.retry_seconds == 10
    assert coordinator.update_interval == timedelta(seconds=10)

    result = await coordinator._async_update_data()
    assert result[10].target_temperature == 25
    assert coordinator.error_count == 0
    assert coordinator.retry_seconds == 5
    assert coordinator.update_interval == timedelta(seconds=5)
    assert coordinator.last_success_at is not None
    assert coordinator.last_recovered_at is not None
    assert coordinator.last_recovery_seconds is not None


@pytest.mark.asyncio
async def test_communication_sensor_reflects_failure(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    sensor = GreeCommunicationSensor(coordinator)
    assert sensor.native_value == "online"
    assert sensor.available

    client.async_read_unit_block.side_effect = GreeModbusError("offline")
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    assert sensor.native_value == "interrupted"
    assert sensor.available
    attributes = sensor.extra_state_attributes
    assert attributes["error_count"] == 1
    assert attributes["retry_seconds"] == 5
    assert attributes["max_retry_seconds"] == 120
    assert attributes["last_error"] == "offline"
    assert attributes["last_error_at"] is not None


@pytest.mark.asyncio
async def test_write_failure_is_counted_without_fake_success(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    coordinator.async_refresh_unit = AsyncMock()
    client.async_write_words.side_effect = GreeModbusError("write failed")

    with pytest.raises(GreeModbusError, match="write failed"):
        await coordinator.async_write_values(10, [(2, 260)])

    assert coordinator.error_count == 1
    assert coordinator.last_success_at is None
    coordinator.async_refresh_unit.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_readback_does_not_clear_another_unit_failure(client):
    coordinator = make_coordinator(client)
    block = client.async_read_unit_block.return_value
    coordinator.data = await coordinator._async_update_data()
    client.async_read_unit_block.side_effect = [
        block, GreeModbusError("unit 20"), block, block, block
    ]
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    await coordinator.async_write_values(10, [(2, 250)])
    assert coordinator.communication_state == "interrupted"
    assert coordinator.last_error == "unit 20"
    assert coordinator.last_recovered_at is None
    await coordinator._async_update_data()
    assert coordinator.communication_state == "online"
    assert coordinator.last_recovered_at is not None


@pytest.mark.asyncio
async def test_poll_cannot_overwrite_newer_readback(client):
    import asyncio

    coordinator = make_coordinator(client)
    old = client.async_read_unit_block.return_value
    new = [*old[:2], 270, *old[3:]]
    started = asyncio.Event()
    resume = asyncio.Event()

    async def read(index):
        if index == 20:
            started.set()
            await resume.wait()
        return new if started.is_set() else old

    async def poll():
        coordinator.data = await coordinator._async_update_data()

    client.async_read_unit_block.side_effect = read
    polling = asyncio.create_task(poll())
    await started.wait()
    write = asyncio.create_task(coordinator.async_write_values(10, [(2, 270)]))
    await asyncio.sleep(0)
    resume.set()
    await asyncio.gather(polling, write)
    assert coordinator.data[10].target_temperature == 27


@pytest.mark.asyncio
async def test_single_unit_readback_recovers_while_paused(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    await coordinator.async_set_polling_enabled(False)
    client.async_read_unit_block.side_effect = [
        GreeModbusError("readback failed"),
        client.async_read_unit_block.return_value,
    ]
    with pytest.raises(GreeModbusError, match="readback failed"):
        await coordinator.async_write_values(10, [(2, 250)])
    client.async_write_words.assert_awaited_once()
    assert coordinator.communication_state == "interrupted"
    await coordinator.async_refresh_unit(10)
    assert coordinator.communication_state == "online"
    assert coordinator.update_interval is None
    assert coordinator.last_recovered_at is not None
