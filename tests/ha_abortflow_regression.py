"""Run inside HA: AbortFlow must escape manual and scan discovery steps."""

import asyncio
import json
import logging
import sys

sys.path.insert(0, "/src")

from homeassistant import data_entry_flow

from custom_components.gree_bms import climate, config_flow, coordinator, sensor, switch
from custom_components.gree_bms.const import (
    CONF_CIDR,
    CONF_FULL_SCAN,
    CONF_HOST,
    CONF_PORT,
    CONF_SLAVE,
)
from custom_components.gree_bms.models import GatewayInfo, IndoorUnit

assert climate and coordinator and sensor and switch

logging.disable(logging.CRITICAL)


def gateway() -> GatewayInfo:
    return GatewayInfo(
        host="192.0.2.10",
        port=502,
        slave=2,
        start=1,
        units=(
            IndoorUnit(
                index=10,
                project_number=10,
                model_code=1,
                outdoor_number=1,
            ),
        ),
    )


async def reject_gateway(_gateway):
    raise data_entry_flow.AbortFlow("already_in_progress")


async def exercise(flow, step, user_input):
    flow.hass = object()
    flow._async_accept_gateway = reject_gateway
    try:
        result = await step(user_input)
    except data_entry_flow.AbortFlow as err:
        return {"outcome": "propagated", "reason": err.reason}
    return {
        "outcome": "converted",
        "type": result.get("type"),
        "step_id": result.get("step_id"),
        "errors": result.get("errors"),
    }


async def main():
    original_full = config_flow._async_full_discovery
    original_scan = config_flow.async_discover_gateways
    original_ips = config_flow.async_get_enabled_source_ips
    original_cidr = config_flow._async_default_cidr

    async def fake_full(*_args):
        return gateway()

    async def fake_scan(*_args, **_kwargs):
        return [gateway()]

    async def fake_ips(_hass):
        return []

    async def fake_cidr(_hass):
        return "192.0.2.0/24"

    try:
        config_flow._async_full_discovery = fake_full
        config_flow.async_discover_gateways = fake_scan
        config_flow.async_get_enabled_source_ips = fake_ips
        config_flow._async_default_cidr = fake_cidr
        flow_manual = config_flow.GreeBmsConfigFlow()
        manual = await exercise(
            flow_manual,
            flow_manual.async_step_manual,
            {CONF_HOST: "192.0.2.10", CONF_PORT: 502, CONF_SLAVE: 2},
        )
        flow_scan = config_flow.GreeBmsConfigFlow()
        scan = await exercise(
            flow_scan,
            flow_scan.async_step_scan,
            {CONF_CIDR: "192.0.2.0/24", CONF_PORT: 502, CONF_FULL_SCAN: False},
        )
        result = {"manual": manual, "scan": scan}
        print(json.dumps(result, sort_keys=True))
        assert all(item["outcome"] == "propagated" for item in result.values()), result
    finally:
        config_flow._async_full_discovery = original_full
        config_flow.async_discover_gateways = original_scan
        config_flow.async_get_enabled_source_ips = original_ips
        config_flow._async_default_cidr = original_cidr


asyncio.run(main())
