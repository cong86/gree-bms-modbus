from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.gree_bms.coordinator import GreeBmsCoordinator
from custom_components.gree_bms.models import IndoorUnit


@pytest.fixture
def client():
    raw = [0] * 22
    raw[:4] = [0xAA, 4, 250, 5]
    return SimpleNamespace(
        async_read_unit_block=AsyncMock(return_value=raw),
        async_write_words=AsyncMock(),
        async_close=AsyncMock(),
    )


def make_coordinator(client, units=None):
    entry = SimpleNamespace(entry_id="entry1", options={"scan_interval": 5})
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
