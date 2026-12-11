"""Discovery logging must not hide errors from unrelated Modbus tasks."""

import asyncio
import logging

import pytest
from pymodbus.exceptions import ModbusIOException
from pymodbus.logging import Log

from custom_components.gree_bms.client import GreeModbusClient, async_probe_gateway

NO_RESPONSE = "No response received after 1 retries, continue with next request"
MISMATCH = "ERROR: request ask for id=1 but got id=2, Skipping."


class CaptureHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def test_client_disables_pymodbus_background_reconnect():
    captured = {}

    def factory(*args, **kwargs):
        captured.update(kwargs)
        return object()

    client = GreeModbusClient("192.0.2.1", 502, 13, client_factory=factory)
    client._new_client()

    assert captured["reconnect_delay"] == 0


@pytest.mark.asyncio
async def test_probe_no_response_filter_is_limited_to_discovery_task():
    logger = logging.getLogger("pymodbus.logging")
    capture = CaptureHandler()
    previous_level = logger.level
    previous_propagate = logger.propagate
    logger.addHandler(capture)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    probe_logged = asyncio.Event()
    runtime_logged = asyncio.Event()

    async def runtime_error():
        await probe_logged.wait()
        Log.error(NO_RESPONSE)
        runtime_logged.set()

    # Create the unrelated task before entering the discovery context.
    runtime_task = asyncio.create_task(runtime_error())

    class MissingCandidate:
        connected = True

        def __init__(self, *args, **kwargs):
            pass

        async def connect(self):
            return True

        def close(self):
            self.connected = False

        async def read_holding_registers(self, _address, *, device_id, count):
            assert device_id == 13
            assert count == 1
            Log.error(NO_RESPONSE)
            Log.error(MISMATCH)
            Log.warning("Not connected, trying to connect!")
            Log.warning("Not connected, trying to connect!")
            probe_logged.set()
            await asyncio.wait_for(runtime_logged.wait(), timeout=1)
            raise ModbusIOException(NO_RESPONSE)

    try:
        result = await async_probe_gateway(
            "192.0.2.1", 502, 13, timeout=0.1, client_factory=MissingCandidate
        )
        await runtime_task
    finally:
        logger.removeHandler(capture)
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate

    assert result is None
    assert capture.messages.count(NO_RESPONSE) == 1  # Only the unrelated task.
    assert MISMATCH in capture.messages
    assert "Not connected, trying to connect!" not in capture.messages
    assert "Repeating...." not in capture.messages
