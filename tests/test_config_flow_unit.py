from unittest.mock import AsyncMock

import pytest
from homeassistant import data_entry_flow

from custom_components.gree_bms import config_flow
from custom_components.gree_bms.models import GatewayInfo, IndoorUnit


def make_gateway():
    return GatewayInfo(
        "192.0.2.10",
        502,
        2,
        1,
        (IndoorUnit(10, 10, model_code=1, outdoor_number=1),),
    )


@pytest.mark.asyncio
async def test_unit_form_and_entry_creation():
    flow = config_flow.GreeBmsConfigFlow()
    flow.hass = object()
    flow._gateway = make_gateway()
    form = await flow.async_step_units()
    assert form["step_id"] == "units"
    assert form["description_placeholders"]["count"] == "1"
    created = await flow.async_step_units({"name": "格力", "units": ["10"]})
    assert created["type"] == "create_entry"
    assert created["data"]["units"][0]["project_number"] == 10
    assert created["options"] == {"scan_interval": 5}


@pytest.mark.asyncio
async def test_manual_abortflow_is_not_converted(monkeypatch):
    async def reject(_gateway):
        raise data_entry_flow.AbortFlow("already_in_progress")

    monkeypatch.setattr(
        config_flow, "_async_full_discovery", AsyncMock(return_value=make_gateway())
    )
    flow = config_flow.GreeBmsConfigFlow()
    flow.hass = object()
    flow._async_accept_gateway = reject
    with pytest.raises(data_entry_flow.AbortFlow, match="already_in_progress"):
        await flow.async_step_manual({"host": "192.0.2.10", "port": 502, "slave": 2})


@pytest.mark.asyncio
async def test_scan_abortflow_is_not_converted(monkeypatch):
    async def reject(_gateway):
        raise data_entry_flow.AbortFlow("already_configured")

    monkeypatch.setattr(
        config_flow,
        "async_discover_gateways",
        AsyncMock(return_value=[make_gateway()]),
    )
    monkeypatch.setattr(
        config_flow, "async_get_enabled_source_ips", AsyncMock(return_value=[])
    )
    flow = config_flow.GreeBmsConfigFlow()
    flow.hass = object()
    flow._async_accept_gateway = reject
    with pytest.raises(data_entry_flow.AbortFlow, match="already_configured"):
        await flow.async_step_scan(
            {"cidr": "192.0.2.0/24", "port": 502, "full_scan": False}
        )


def test_unit_label_contains_protocol_metadata():
    label = config_flow._unit_label(
        IndoorUnit(10, 10, model_code=1, capacity=360, outdoor_number=1)
    )
    assert "内机 10" in label
    assert "3.6 kW" in label
    assert "风管机" in label
