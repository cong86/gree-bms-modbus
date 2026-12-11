"""Set up Gree BMS config entries.

Home Assistant imports are intentionally local to setup so protocol helpers can
be tested with a small, independent Python environment.
"""

from __future__ import annotations

from typing import Any

PLATFORMS = ["climate", "sensor", "switch"]


async def async_setup_entry(hass: Any, entry: Any) -> bool:
    from homeassistant.helpers import device_registry as dr

    from .client import GreeModbusClient
    from .const import CONF_HOST, CONF_PORT, CONF_SLAVE, CONF_UNITS, DOMAIN
    from .coordinator import GreeBmsCoordinator
    from .models import IndoorUnit

    units = [IndoorUnit.from_dict(data) for data in entry.data[CONF_UNITS]]
    client = GreeModbusClient(
        entry.data[CONF_HOST], entry.data[CONF_PORT], entry.data[CONF_SLAVE]
    )
    coordinator = GreeBmsCoordinator(hass, entry, client, units)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.async_close()
        raise

    entry.runtime_data = coordinator
    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"gateway:{entry.entry_id}")},
        name=entry.title,
        manufacturer="Gree",
        model="Modbus Gateway Mini",
        configuration_url=f"http://{entry.data[CONF_HOST]}",
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: Any, entry: Any) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: Any, entry: Any) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded
