"""Constants for the Gree BMS Modbus integration."""

from __future__ import annotations

DOMAIN = "gree_bms"
DEFAULT_NAME = "格力 BMS 网关"
DEFAULT_PORT = 502
DEFAULT_SLAVE = 2
DEFAULT_SCAN_INTERVAL = 5
DEFAULT_TIMEOUT = 3.0
DISCOVERY_TIMEOUT = 0.6
MAX_SUBNET_ADDRESSES = 256
COMMON_SLAVE_IDS = tuple(range(1, 17))
ALL_SLAVE_IDS = tuple(range(1, 248))

CONF_HOST = "host"
CONF_PORT = "port"
CONF_SLAVE = "slave"
CONF_START = "start"
CONF_UNITS = "units"
CONF_NAME = "name"
CONF_CIDR = "cidr"
CONF_FULL_SCAN = "full_scan"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SELECTED_GATEWAY = "selected_gateway"

WORD_GATEWAY_START = 101
WORD_UNIT_BASE = 102
WORD_UNIT_BLOCK_SIZE = 22
COIL_UNIT_BASE = 120
MAX_UNITS = 128

POWER_OFF = 0x55
POWER_ON = 0xAA

HVAC_MODE_TO_RAW = {
    "cool": 1,
    "dry": 2,
    "fan_only": 3,
    "heat": 4,
    "auto": 5,
}
RAW_TO_HVAC_MODE = {
    1: "cool",
    2: "dry",
    3: "fan_only",
    4: "heat",
    5: "auto",
    6: "auto",
    7: "heat",
    8: "heat",
    9: "heat",
    10: "dry",
    12: "fan_only",
    13: "dry",
}

FAN_MODE_TO_RAW = {
    "auto": 1,
    "low": 2,
    "medium_low": 3,
    "medium": 4,
    "medium_high": 5,
    "high": 6,
    "powerful": 7,
}
RAW_TO_FAN_MODE = {
    3: "low",
    4: "medium_low",
    5: "medium",
    6: "medium_high",
    7: "high",
    8: "powerful",
}
ACTUAL_FAN_SPEEDS = {
    1: "风机停",
    2: "超低速",
    3: "低档",
    4: "中低档",
    5: "中档",
    6: "中高档",
    7: "高档",
    8: "超高速",
    9: "静音 R1",
    10: "静音 R2",
    11: "静音 R3",
}

INDOOR_MODELS = {
    1: "风管机",
    2: "天井机",
    3: "壁挂机",
    4: "座吊机",
    5: "柜机",
    6: "多联新风内机",
    7: "热水发生器",
    8: "热水转接器",
    9: "全热回收新风",
    10: "全热回收新风+换热器",
    11: "AHU 适配器",
    12: "户式内机",
    13: "座挂式内机",
    14: "暗藏式内机",
    255: "其他内机",
}
