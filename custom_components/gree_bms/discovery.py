"""Read-only LAN and Modbus gateway discovery."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
from collections.abc import Iterable

from .client import async_probe_gateway
from .const import DISCOVERY_TIMEOUT, MAX_SUBNET_ADDRESSES
from .models import GatewayInfo

_LOGGER = logging.getLogger(__name__)


def validate_discovery_network(cidr: str) -> ipaddress.IPv4Network:
    """Bound active scanning to a small local IPv4 network."""
    network = ipaddress.ip_network(cidr, strict=False)
    if network.version != 4:
        raise ValueError("Only IPv4 discovery is supported")
    if network.num_addresses > MAX_SUBNET_ADDRESSES:
        raise ValueError(f"Discovery network exceeds {MAX_SUBNET_ADDRESSES} addresses")
    return network


async def _async_has_open_port(host: str, port: int, timeout: float) -> bool:
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
    except (TimeoutError, OSError):
        return False
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True


async def async_find_modbus_endpoints(
    network: ipaddress.IPv4Network,
    port: int,
    *,
    timeout: float = 0.35,
    concurrency: int = 32,
    exclude_hosts: Iterable[str] = (),
) -> list[str]:
    """Find TCP/485 candidates without sending any Modbus frames."""
    excluded = set(exclude_hosts)
    semaphore = asyncio.Semaphore(concurrency)

    async def probe(host: str) -> str | None:
        async with semaphore:
            return host if await _async_has_open_port(host, port, timeout) else None

    hosts = [str(host) for host in network.hosts() if str(host) not in excluded]
    results = await asyncio.gather(*(probe(host) for host in hosts))
    return [host for host in results if host is not None]


async def async_discover_gateways(
    cidr: str,
    port: int,
    slave_ids: Iterable[int],
    *,
    timeout: float = DISCOVERY_TIMEOUT,
    exclude_hosts: Iterable[str] = (),
) -> list[GatewayInfo]:
    """Discover gateways using only read operations."""
    network = validate_discovery_network(cidr)
    endpoints = await async_find_modbus_endpoints(
        network, port, timeout=min(timeout, 0.5), exclude_hosts=exclude_hosts
    )
    gateways: list[GatewayInfo] = []
    for host in endpoints:
        # Serialise slave probes: all of them share the same RS485 bus.
        for slave in slave_ids:
            gateway = await async_probe_gateway(host, port, slave, timeout=timeout)
            if gateway is not None:
                mac = await async_get_mac_address(host)
                gateways.append(
                    GatewayInfo(
                        host=gateway.host,
                        port=gateway.port,
                        slave=gateway.slave,
                        start=gateway.start,
                        units=gateway.units,
                        mac_address=mac,
                    )
                )
    return gateways


def _read_mac_from_arp(host: str) -> str | None:
    """Best-effort stable identity from Linux's existing ARP table."""
    try:
        with open("/proc/net/arp", encoding="ascii") as arp_file:
            next(arp_file, None)
            for line in arp_file:
                fields = line.split()
                if len(fields) >= 4 and fields[0] == host:
                    mac = fields[3].lower()
                    if mac != "00:00:00:00:00:00":
                        return mac
    except OSError:
        pass
    return None


async def async_get_mac_address(host: str) -> str | None:
    return await asyncio.to_thread(_read_mac_from_arp, host)


def gateway_unique_id(gateway: GatewayInfo) -> str:
    """Prefer MAC + slave; retain an explicit host fallback when ARP is unavailable."""
    identity = gateway.mac_address or f"{gateway.host}:{gateway.port}"
    return f"{identity.lower()}:{gateway.slave}"
