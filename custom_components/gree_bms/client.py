"""Async pymodbus client owned by the integration, not HA's Modbus hub."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
from collections.abc import Callable
from typing import Any

from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

from .const import (
    COIL_UNIT_BASE,
    DEFAULT_TIMEOUT,
    MAX_UNITS,
    WORD_GATEWAY_START,
    WORD_UNIT_BLOCK_SIZE,
)
from .models import GatewayInfo, IndoorUnit
from .protocol import (
    enrich_unit,
    parse_gateway_start,
    parse_presence_bits,
    unit_base_address,
    validate_unit_block,
)

_LOGGER = logging.getLogger(__name__)
_EXPECTED_PROBE_NO_RESPONSE = contextvars.ContextVar(
    "gree_bms_expected_probe_no_response", default=False
)


class _ExpectedProbeNoResponseFilter(logging.Filter):
    """Suppress only expected no-response errors in the active probe task."""

    _gree_bms_probe_filter = True

    def filter(self, record: logging.LogRecord) -> bool:
        if not _EXPECTED_PROBE_NO_RESPONSE.get():
            return True
        message = record.getMessage()
        if record.levelno == logging.ERROR:
            return not message.startswith("No response received after")
        if record.levelno == logging.WARNING:
            return not (
                message == "Repeating...."
                or message == "Not connected, trying to connect!"
                or message.startswith("Failed to connect ")
            )
        return True


@contextlib.contextmanager
def _expect_probe_no_response():
    """Scope expected candidate failures without changing global logger levels."""
    token = _EXPECTED_PROBE_NO_RESPONSE.set(True)
    try:
        yield
    finally:
        _EXPECTED_PROBE_NO_RESPONSE.reset(token)


_PYMODBUS_LOGGER = logging.getLogger("pymodbus.logging")
if not any(
    getattr(item, "_gree_bms_probe_filter", False)
    for item in _PYMODBUS_LOGGER.filters
):
    _PYMODBUS_LOGGER.addFilter(_ExpectedProbeNoResponseFilter())


class GreeModbusError(Exception):
    """A communication or protocol error safe to show in a config flow."""


class GreeModbusClient:
    """Serialize all traffic over one TCP/RS485 path."""

    def __init__(
        self,
        host: str,
        port: int,
        slave: int,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        client_factory: Callable[..., Any] = AsyncModbusTcpClient,
    ) -> None:
        self.host = host
        self.port = port
        self.slave = slave
        self.timeout = timeout
        self._client_factory = client_factory
        self._client: Any | None = None
        self._lock = asyncio.Lock()

    def _new_client(self) -> Any:
        return self._client_factory(
            self.host,
            port=self.port,
            timeout=self.timeout,
            retries=1,
            reconnect_delay=0,
            name="gree_bms",
        )

    async def _ensure_connected(self) -> Any:
        if self._client is None:
            self._client = self._new_client()
        if not self._client.connected:
            connected = await self._client.connect()
            if not connected and not self._client.connected:
                raise GreeModbusError(f"Cannot connect to {self.host}:{self.port}")
        return self._client

    def _close_locked(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    async def async_close(self) -> None:
        async with self._lock:
            self._close_locked()

    async def _async_request(self, operation: str, address: int, **kwargs: Any) -> Any:
        async with self._lock:
            try:
                client = await self._ensure_connected()
                method = getattr(client, operation)
                response = await method(
                    address,
                    device_id=self.slave,
                    **kwargs,
                )
                if response.isError():
                    raise GreeModbusError(
                        f"Modbus error from {self.host}:{self.port} "
                        f"slave {self.slave} address {address}: {response}"
                    )
                return response
            except GreeModbusError:
                self._close_locked()
                raise
            except (TimeoutError, ModbusException, OSError) as err:
                self._close_locked()
                raise GreeModbusError(str(err)) from err

    async def async_read_holding(self, address: int, count: int) -> list[int]:
        response = await self._async_request(
            "read_holding_registers", address, count=count
        )
        values = list(response.registers or [])
        if len(values) != count:
            raise GreeModbusError(
                f"Expected {count} registers at {address}, got {len(values)}"
            )
        return values

    async def async_read_coils(self, address: int, count: int) -> list[bool]:
        response = await self._async_request("read_coils", address, count=count)
        values = list(response.bits or [])
        if len(values) < count:
            raise GreeModbusError(
                f"Expected {count} coils at {address}, got {len(values)}"
            )
        return values[:count]

    async def async_write_words(self, address: int, values: list[int]) -> None:
        """Use FC16 for writes as required by the Gree protocol."""
        await self._async_request("write_registers", address, values=values)

    async def async_read_unit_block(self, index: int) -> list[int]:
        return await self.async_read_holding(
            unit_base_address(index), WORD_UNIT_BLOCK_SIZE
        )

    async def async_discover(self) -> GatewayInfo:
        """Retry the short read-only discovery sequence on transient bus errors."""
        for attempt in range(3):
            try:
                return await self._async_discover_once()
            except (GreeModbusError, ValueError) as err:
                if attempt == 2:
                    raise
                _LOGGER.debug("Retrying Gree discovery after transient error: %s", err)
                await asyncio.sleep(0.2 * (attempt + 1))
        raise AssertionError("unreachable")

    async def _async_discover_once(self) -> GatewayInfo:
        """Read Word101, the presence bitmap, then each present unit once."""
        start = parse_gateway_start(
            await self.async_read_holding(WORD_GATEWAY_START, 1)
        )
        bits = await self.async_read_coils(COIL_UNIT_BASE, MAX_UNITS)
        units = parse_presence_bits(bits, start)
        enriched: list[IndoorUnit] = []
        for unit in units:
            block = await self.async_read_unit_block(unit.index)
            if not validate_unit_block(block):
                raise GreeModbusError(
                    f"Invalid data block for indoor unit {unit.project_number}"
                )
            enriched.append(enrich_unit(unit, block))
        return GatewayInfo(
            host=self.host,
            port=self.port,
            slave=self.slave,
            start=start,
            units=tuple(enriched),
        )


async def async_probe_gateway(
    host: str,
    port: int,
    slave: int,
    *,
    timeout: float,
    client_factory: Callable[..., Any] = AsyncModbusTcpClient,
) -> GatewayInfo | None:
    """Probe Word101 once; retry full discovery only for a Gree candidate."""
    client = GreeModbusClient(
        host,
        port,
        slave,
        timeout=timeout,
        client_factory=client_factory,
    )
    try:
        with _expect_probe_no_response():
            parse_gateway_start(await client.async_read_holding(WORD_GATEWAY_START, 1))
            return await client.async_discover()
    except (GreeModbusError, ValueError):
        return None
    finally:
        await client.async_close()
