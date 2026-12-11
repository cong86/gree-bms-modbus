from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed
from test_coordinator import make_coordinator

from custom_components.gree_bms.client import GreeModbusError
from custom_components.gree_bms.models import IndoorUnit
from custom_components.gree_bms.sensor import GreePollingSensor
from custom_components.gree_bms.switch import GreePollingSwitch


@pytest.mark.asyncio
async def test_polling_switch_pauses_and_resumes_coordinator(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    switch = GreePollingSwitch(coordinator)
    sensor = GreePollingSensor(coordinator)

    assert switch.is_on
    assert sensor.native_value == "运行"

    await switch.async_turn_off()
    assert not switch.is_on
    assert coordinator.update_interval is None
    assert sensor.native_value == "手动关闭"

    client.async_read_unit_block.reset_mock()
    assert await coordinator._async_update_data() == {}
    client.async_read_unit_block.assert_not_awaited()

    await switch.async_turn_on()
    assert switch.is_on
    assert coordinator.update_interval.total_seconds() == 5
    assert coordinator.refresh_requests == 1
    assert sensor.native_value == "运行"


@pytest.mark.asyncio
async def test_polling_sensor_distinguishes_failure_from_manual_pause(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    sensor = GreePollingSensor(coordinator)
    client.async_read_unit_block.side_effect = GreeModbusError("offline")

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    assert sensor.native_value == "停止"
    assert sensor.extra_state_attributes["next_retry_in"] >= 0


@pytest.mark.asyncio
async def test_write_readback_does_not_restart_manual_paused_polling(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    switch = GreePollingSwitch(coordinator)
    await coordinator._async_update_data()
    await switch.async_turn_off()

    await coordinator.async_refresh_unit(10)

    assert not coordinator.polling_enabled
    assert coordinator.update_interval is None
    assert coordinator.data[10].target_temperature == 25
    assert client.async_read_unit_block.await_count == 2


@pytest.mark.asyncio
async def test_write_failure_does_not_restart_manual_paused_polling(client):
    coordinator = make_coordinator(client, [IndoorUnit(10, 10)])
    switch = GreePollingSwitch(coordinator)
    await switch.async_turn_off()
    coordinator.async_refresh_unit = AsyncMock()
    client.async_write_words.side_effect = GreeModbusError("write failed")

    with pytest.raises(GreeModbusError, match="write failed"):
        await coordinator.async_write_values(10, [(2, 260)])

    assert not coordinator.polling_enabled
    assert coordinator.update_interval is None
    assert coordinator.error_count == 1
