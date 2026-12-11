import pytest

from custom_components.gree_bms.protocol import (
    parse_gateway_start,
    parse_presence_bits,
    parse_unit_block,
    unit_base_address,
    validate_unit_block,
)


def test_unit_addresses_match_gateway_mini_layout():
    assert unit_base_address(1) == 102
    assert unit_base_address(10) == 327
    assert unit_base_address(50) == 1327
    with pytest.raises(ValueError):
        unit_base_address(0)


def test_gateway_start_validation():
    assert parse_gateway_start([1]) == 1
    assert parse_gateway_start([129]) == 129
    for invalid in ([], [0], [1, 129]):
        with pytest.raises(ValueError):
            parse_gateway_start(invalid)


def test_presence_bitmap_decoding():
    bits = [False] * 128
    bits[9] = bits[19] = bits[49] = True
    units = parse_presence_bits(bits, 1)
    assert [unit.index for unit in units] == [10, 20, 50]
    assert [unit.project_number for unit in units] == [10, 20, 50]
    with pytest.raises(ValueError):
        parse_presence_bits(bits[:127], 1)


def test_unit_block_decoding():
    raw = [0] * 22
    raw[:4] = [0xAA, 4, 250, 5]
    raw[14] = 270
    raw[16] = 1
    raw[17] = 1
    data = parse_unit_block(raw)
    assert data.power_on is True
    assert data.hvac_mode == "heat"
    assert data.target_temperature == 25
    assert data.fan_mode == "medium"
    assert data.current_temperature == 27
    assert data.actual_fan_speed == "中档"
    assert data.outdoor_number == 1
    assert data.model_code == 1
    assert data.capacity is None


def test_block_validation_and_length():
    raw = [0] * 22
    raw[0] = 0x55
    assert validate_unit_block(raw) is True
    assert parse_unit_block(raw).power_on is False
    assert validate_unit_block([0] * 22) is False
    with pytest.raises(ValueError):
        parse_unit_block(raw[:21])
