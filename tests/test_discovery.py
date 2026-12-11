import ipaddress
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.gree_bms import discovery
from custom_components.gree_bms.models import GatewayInfo, IndoorUnit


def test_discovery_network_bounds():
    assert discovery.validate_discovery_network("192.168.1.0/24").num_addresses == 256
    with pytest.raises(ValueError):
        discovery.validate_discovery_network("10.0.0.0/8")
    with pytest.raises(ValueError):
        discovery.validate_discovery_network("fe80::/64")


@pytest.mark.asyncio
async def test_port_scan_excludes_ha_source_ips():
    async def open_port(host, _port, _timeout):
        return True

    with patch.object(
        discovery, "_async_has_open_port", side_effect=open_port
    ) as probe:
        result = await discovery.async_find_modbus_endpoints(
            ipaddress.ip_network("192.0.2.0/30"), 502, exclude_hosts={"192.0.2.1"}
        )
    assert result == ["192.0.2.2"]
    probe.assert_awaited_once_with("192.0.2.2", 502, 0.35)


@pytest.mark.asyncio
async def test_slave_probes_are_serial_and_ordered():
    order = []

    async def probe(host, port, slave, *, timeout):
        order.append((host, port, slave, timeout))
        if host == "192.0.2.10" and slave == 2:
            return GatewayInfo(
                host, port, slave, 1, (IndoorUnit(10, 10, model_code=1),)
            )
        return None

    with (
        patch.object(
            discovery,
            "async_find_modbus_endpoints",
            AsyncMock(return_value=["192.0.2.10", "192.0.2.20"]),
        ),
        patch.object(discovery, "async_probe_gateway", side_effect=probe),
        patch.object(
            discovery,
            "async_get_mac_address",
            AsyncMock(return_value="AA:BB:CC:DD:EE:FF"),
        ),
    ):
        result = await discovery.async_discover_gateways(
            "192.0.2.0/24", 502, [1, 2, 3], timeout=0.6
        )
    assert order == [
        ("192.0.2.10", 502, 1, 0.6),
        ("192.0.2.10", 502, 2, 0.6),
        ("192.0.2.10", 502, 3, 0.6),
        ("192.0.2.20", 502, 1, 0.6),
        ("192.0.2.20", 502, 2, 0.6),
        ("192.0.2.20", 502, 3, 0.6),
    ]
    assert len(result) == 1
    assert discovery.gateway_unique_id(result[0]) == "aa:bb:cc:dd:ee:ff:2"


@pytest.mark.asyncio
async def test_probe_closes_client_on_error():
    from custom_components.gree_bms import client as client_module

    fake = SimpleNamespaceWithClose()
    fake.async_read_holding = AsyncMock(
        side_effect=client_module.GreeModbusError("no response")
    )
    fake.async_discover = AsyncMock()
    with patch.object(client_module, "GreeModbusClient", return_value=fake):
        assert (
            await client_module.async_probe_gateway("192.0.2.1", 502, 1, timeout=0.1)
            is None
        )
    fake.async_read_holding.assert_awaited_once_with(101, 1)
    fake.async_discover.assert_not_called()
    fake.async_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_probe_full_discovers_only_valid_word101():
    from custom_components.gree_bms import client as client_module

    expected = GatewayInfo("192.0.2.1", 502, 2, 1, (IndoorUnit(10, 10),))
    fake = SimpleNamespaceWithClose()
    fake.async_read_holding = AsyncMock(return_value=[1])
    fake.async_discover = AsyncMock(return_value=expected)
    with patch.object(client_module, "GreeModbusClient", return_value=fake):
        result = await client_module.async_probe_gateway(
            "192.0.2.1", 502, 2, timeout=0.1
        )
    assert result == expected
    fake.async_read_holding.assert_awaited_once_with(101, 1)
    fake.async_discover.assert_awaited_once()
    fake.async_close.assert_awaited_once()


class SimpleNamespaceWithClose:
    def __init__(self):
        self.async_close = AsyncMock()
