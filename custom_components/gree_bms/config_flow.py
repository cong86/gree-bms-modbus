"""Config and options flows for Gree BMS Modbus."""

from __future__ import annotations

import ipaddress
import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries, data_entry_flow
from homeassistant.components.network import (
    async_get_adapters,
    async_get_enabled_source_ips,
)
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv

from .client import GreeModbusClient, GreeModbusError
from .const import (
    ALL_SLAVE_IDS,
    COMMON_SLAVE_IDS,
    CONF_CIDR,
    CONF_FULL_SCAN,
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SELECTED_GATEWAY,
    CONF_SLAVE,
    CONF_START,
    CONF_UNITS,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLAVE,
    DEFAULT_TIMEOUT,
    DOMAIN,
    INDOOR_MODELS,
)
from .discovery import (
    async_discover_gateways,
    async_get_mac_address,
    gateway_unique_id,
)
from .models import GatewayInfo, IndoorUnit

_LOGGER = logging.getLogger(__name__)


async def _async_default_cidr(hass: Any) -> str:
    """Use HA's enabled adapter and cap large networks to one /24."""
    adapters = await async_get_adapters(hass)
    candidates: list[ipaddress.IPv4Interface] = []
    for adapter in adapters:
        if not adapter.get("enabled"):
            continue
        for ip_info in adapter.get("ipv4", []):
            interface = ipaddress.ip_interface(
                f"{ip_info['address']}/{ip_info['network_prefix']}"
            )
            if not interface.ip.is_loopback and not interface.ip.is_link_local:
                candidates.append(interface)
    if not candidates:
        return "192.168.1.0/24"
    interface = candidates[0]
    network = interface.network
    if network.num_addresses > 256:
        network = ipaddress.ip_network(f"{interface.ip}/24", strict=False)
    return str(network)


async def _async_full_discovery(
    hass: Any, host: str, port: int, slave: int
) -> GatewayInfo:
    client = GreeModbusClient(host, port, slave, timeout=DEFAULT_TIMEOUT)
    try:
        gateway = await client.async_discover()
    finally:
        await client.async_close()
    mac = await async_get_mac_address(host)
    return GatewayInfo(
        host=gateway.host,
        port=gateway.port,
        slave=gateway.slave,
        start=gateway.start,
        units=gateway.units,
        mac_address=mac,
    )


def _unit_label(unit: IndoorUnit) -> str:
    model = INDOOR_MODELS.get(unit.model_code or -1, "机型未知")
    capacity = f"{unit.capacity / 100:g} kW" if unit.capacity else "容量未知"
    outdoor = f"外机 {unit.outdoor_number}" if unit.outdoor_number else "外机未知"
    return f"内机 {unit.project_number} · {model} · {capacity} · {outdoor}"


class GreeBmsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure a gateway without YAML."""

    VERSION = 1

    def __init__(self) -> None:
        self._gateway: GatewayInfo | None = None
        self._gateways: list[GatewayInfo] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Offer automatic discovery and an explicit manual fallback."""
        return self.async_show_menu(step_id="user", menu_options=["scan", "manual"])

    async def async_step_scan(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                slave_ids = (
                    ALL_SLAVE_IDS if user_input[CONF_FULL_SCAN] else COMMON_SLAVE_IDS
                )
                source_ips = await async_get_enabled_source_ips(self.hass)
                self._gateways = await async_discover_gateways(
                    user_input[CONF_CIDR],
                    user_input[CONF_PORT],
                    slave_ids,
                    exclude_hosts={str(ip) for ip in source_ips},
                )
                if not self._gateways:
                    errors["base"] = "no_gateway"
                elif len(self._gateways) == 1:
                    return await self._async_accept_gateway(self._gateways[0])
                else:
                    return await self.async_step_select_gateway()
            except ValueError:
                errors[CONF_CIDR] = "invalid_cidr"
            except data_entry_flow.AbortFlow:
                # Flow cancellation is control flow, not a discovery failure.
                raise
            except Exception:  # Discovery must never strand the UI flow.
                _LOGGER.exception("Unexpected Gree gateway discovery failure")
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="scan",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_CIDR,
                        default=await _async_default_cidr(self.hass),
                    ): str,
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                    vol.Required(CONF_FULL_SCAN, default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_select_gateway(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            index = int(user_input[CONF_SELECTED_GATEWAY])
            return await self._async_accept_gateway(self._gateways[index])

        options = {
            str(index): (
                f"{gateway.host}:{gateway.port} · Slave {gateway.slave} · "
                f"{len(gateway.units)} 台内机"
            )
            for index, gateway in enumerate(self._gateways)
        }
        return self.async_show_form(
            step_id="select_gateway",
            data_schema=vol.Schema(
                {vol.Required(CONF_SELECTED_GATEWAY): vol.In(options)}
            ),
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                gateway = await _async_full_discovery(
                    self.hass,
                    user_input[CONF_HOST],
                    user_input[CONF_PORT],
                    user_input[CONF_SLAVE],
                )
                return await self._async_accept_gateway(gateway)
            except GreeModbusError:
                errors["base"] = "cannot_connect"
            except ValueError:
                errors["base"] = "invalid_gateway"
            except data_entry_flow.AbortFlow:
                # Flow cancellation is control flow, not a discovery failure.
                raise
            except Exception:
                _LOGGER.exception("Unexpected manual gateway validation failure")
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default="192.168.1.221"): str,
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                    vol.Required(CONF_SLAVE, default=DEFAULT_SLAVE): int,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Re-discover after an IP, slave or indoor-unit topology change."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                gateway = await _async_full_discovery(
                    self.hass,
                    user_input[CONF_HOST],
                    user_input[CONF_PORT],
                    user_input[CONF_SLAVE],
                )
                return await self._async_accept_gateway(gateway)
            except GreeModbusError:
                errors["base"] = "cannot_connect"
            except ValueError:
                errors["base"] = "invalid_gateway"

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                    vol.Required(CONF_PORT, default=entry.data[CONF_PORT]): int,
                    vol.Required(CONF_SLAVE, default=entry.data[CONF_SLAVE]): int,
                }
            ),
            errors=errors,
        )

    async def _async_accept_gateway(
        self, gateway: GatewayInfo
    ) -> config_entries.ConfigFlowResult:
        if not gateway.units:
            if self.source == config_entries.SOURCE_RECONFIGURE:
                return self.async_abort(reason="no_units")
            return self.async_show_form(
                step_id="manual",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_HOST, default=gateway.host): str,
                        vol.Required(CONF_PORT, default=gateway.port): int,
                        vol.Required(CONF_SLAVE, default=gateway.slave): int,
                    }
                ),
                errors={"base": "no_units"},
            )

        self._gateway = gateway
        unique_id = gateway_unique_id(gateway)
        await self.async_set_unique_id(unique_id)
        if self.source == config_entries.SOURCE_RECONFIGURE:
            self._abort_if_unique_id_mismatch()
        else:
            self._abort_if_unique_id_configured()
        return await self.async_step_units()

    async def async_step_units(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        assert self._gateway is not None
        errors: dict[str, str] = {}
        gateway = self._gateway
        options = {str(unit.index): _unit_label(unit) for unit in gateway.units}

        if user_input is not None:
            selected = set(user_input[CONF_UNITS])
            if not selected:
                errors[CONF_UNITS] = "no_units_selected"
            else:
                units = [
                    unit.as_dict()
                    for unit in gateway.units
                    if str(unit.index) in selected
                ]
                data = {
                    CONF_HOST: gateway.host,
                    CONF_PORT: gateway.port,
                    CONF_SLAVE: gateway.slave,
                    CONF_START: gateway.start,
                    CONF_UNITS: units,
                }
                title = user_input[CONF_NAME]
                if self.source == config_entries.SOURCE_RECONFIGURE:
                    entry = self._get_reconfigure_entry()
                    return self.async_update_reload_and_abort(
                        entry,
                        title=title,
                        data=data,
                    )
                return self.async_create_entry(
                    title=title,
                    data=data,
                    options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
                )

        if self.source == config_entries.SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            selected_default = [str(unit["index"]) for unit in entry.data[CONF_UNITS]]
            title_default = entry.title
        else:
            selected_default = list(options)
            title_default = DEFAULT_NAME

        return self.async_show_form(
            step_id="units",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=title_default): str,
                    vol.Required(CONF_UNITS, default=selected_default): cv.multi_select(
                        options
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "host": gateway.host,
                "slave": str(gateway.slave),
                "count": str(len(gateway.units)),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> GreeBmsOptionsFlow:
        return GreeBmsOptionsFlow()


class GreeBmsOptionsFlow(config_entries.OptionsFlow):
    """Runtime options that do not change entity identity."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SCAN_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=2, max=300))
                }
            ),
        )
