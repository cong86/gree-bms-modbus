"""Small HA API doubles for pure unit tests; HA smoke tests use the real image."""

import sys
from enum import IntFlag, StrEnum
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest


def install(name: str) -> ModuleType:
    module = sys.modules.get(name)
    if module is None:
        module = ModuleType(name)
        sys.modules[name] = module
    return module


ha = install("homeassistant")
ha.__path__ = []
config_entries = install("homeassistant.config_entries")
data_entry_flow = install("homeassistant.data_entry_flow")
core = install("homeassistant.core")
const = install("homeassistant.const")
exceptions = install("homeassistant.exceptions")
components = install("homeassistant.components")
components.__path__ = []
network = install("homeassistant.components.network")
climate = install("homeassistant.components.climate")
sensor = install("homeassistant.components.sensor")
switch = install("homeassistant.components.switch")
helpers = install("homeassistant.helpers")
helpers.__path__ = []
config_validation = install("homeassistant.helpers.config_validation")
update_coordinator = install("homeassistant.helpers.update_coordinator")
device_registry = install("homeassistant.helpers.device_registry")
entity_platform = install("homeassistant.helpers.entity_platform")
restore_state = install("homeassistant.helpers.restore_state")


class AbortFlow(Exception):
    def __init__(self, reason: str, description_placeholders=None):
        super().__init__(reason)
        self.reason = reason
        self.description_placeholders = description_placeholders


class ConfigFlow:
    source = "user"

    def __init_subclass__(cls, **_kwargs):
        super().__init_subclass__()

    def async_show_form(self, **kwargs):
        return {"type": "form", **kwargs}

    def async_show_menu(self, **kwargs):
        return {"type": "menu", **kwargs}

    def async_create_entry(self, **kwargs):
        return {"type": "create_entry", **kwargs}

    def async_abort(self, **kwargs):
        return {"type": "abort", **kwargs}

    async def async_set_unique_id(self, unique_id):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self):
        return None


class OptionsFlow:
    def async_create_entry(self, **kwargs):
        return {"type": "create_entry", **kwargs}


class ConfigEntry:
    pass


class DataUpdateCoordinator:
    @classmethod
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, hass, logger, *, name=None, update_interval=None):
        self.hass = hass
        self.logger = logger
        self.name = name
        self.update_interval = update_interval
        self.data = None
        self.last_update_success = True
        self.refresh_requests = 0

    def async_update_listeners(self):
        pass

    def async_set_updated_data(self, data):
        self.data = data
        self.last_update_success = True

    async def async_request_refresh(self):
        self.refresh_requests += 1


class UpdateFailed(Exception):
    pass


class CoordinatorEntity:
    @classmethod
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, coordinator):
        self.coordinator = coordinator

    @property
    def available(self):
        return self.coordinator.last_update_success

    async def async_added_to_hass(self):
        return None

    def _handle_coordinator_update(self):
        return None

    def async_write_ha_state(self):
        return None


class HVACMode(StrEnum):
    OFF = "off"
    COOL = "cool"
    DRY = "dry"
    FAN_ONLY = "fan_only"
    HEAT = "heat"
    AUTO = "auto"


class ClimateEntityFeature(IntFlag):
    TARGET_TEMPERATURE = 1
    FAN_MODE = 2
    TURN_ON = 4
    TURN_OFF = 8


class ClimateEntity:
    @property
    def unique_id(self):
        return getattr(self, "_attr_unique_id", None)

    @property
    def target_temperature_step(self):
        return getattr(self, "_attr_target_temperature_step", None)


class SensorEntity:
    pass


class SwitchEntity:
    def async_write_ha_state(self):
        return None


class RestoreEntity:
    async def async_get_last_state(self):
        return None


class EntityCategory:
    DIAGNOSTIC = "diagnostic"


class UnitOfTemperature:
    CELSIUS = "°C"


class HomeAssistantError(Exception):
    pass


async def async_get_adapters(_hass):
    return []


async def async_get_enabled_source_ips(_hass):
    return []


config_entries.ConfigFlow = ConfigFlow
config_entries.OptionsFlow = OptionsFlow
config_entries.ConfigEntry = ConfigEntry
config_entries.ConfigFlowResult = dict
config_entries.SOURCE_RECONFIGURE = "reconfigure"
data_entry_flow.AbortFlow = AbortFlow
core.HomeAssistant = object
core.callback = lambda function: function
const.UnitOfTemperature = UnitOfTemperature
const.EntityCategory = EntityCategory
exceptions.HomeAssistantError = HomeAssistantError
network.async_get_adapters = async_get_adapters
network.async_get_enabled_source_ips = async_get_enabled_source_ips
climate.ClimateEntity = ClimateEntity
climate.ClimateEntityFeature = ClimateEntityFeature
climate.HVACMode = HVACMode
sensor.SensorEntity = SensorEntity
switch.SwitchEntity = SwitchEntity
restore_state.RestoreEntity = RestoreEntity
helpers.config_validation = config_validation
config_validation.multi_select = lambda options: options
update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
update_coordinator.CoordinatorEntity = CoordinatorEntity
update_coordinator.UpdateFailed = UpdateFailed
device_registry.DeviceInfo = lambda **kwargs: kwargs
entity_platform.AddEntitiesCallback = Any
ha.config_entries = config_entries
ha.data_entry_flow = data_entry_flow
ha.core = core
ha.helpers = helpers


@pytest.fixture
def client():
    raw = [0] * 22
    raw[:4] = [0xAA, 4, 250, 5]
    return SimpleNamespace(
        async_read_unit_block=AsyncMock(return_value=raw),
        async_write_words=AsyncMock(),
        async_close=AsyncMock(),
    )
