"""
Tests the conversion of enum, bitmap and dateTime values between Modbus registers and data points.

Data point level: a fake interface replaces the register access.
Register level: the Modbus helper encodes and decodes the raw register values.
"""

import copy
import functools
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import pytest
from pymodbus.client.mixin import ModbusClientMixin
from sgr_specification.v0.generic import (
    BitmapEntryProduct,
    BitmapProduct,
    DataDirectionProduct,
    DataTypeProduct,
    EmptyType,
    EnumEntry,
    EnumEntryProductRecord,
    EnumMapProduct,
    EnumType,
)
from sgr_specification.v0.product import ModbusDataType

from sgr_commhandler.api.data_point_api import DataPoint
from sgr_commhandler.device_builder import DeviceBuilder
from sgr_commhandler.driver.modbus.modbus_helper import decode_registers, encode_registers
from sgr_commhandler.driver.modbus.modbus_interface_async import SGrModbusInterface, build_modbus_data_point

EID_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), 'eids', 'SGr_00_0016_dddd_ABB_B23_ModbusTCP_V0.4.xml'
)
FP_NAME = 'VoltageAC'
DP_NAME = 'VoltageACL1_L2'
UTC = timezone.utc


class FakeRegisters:
    """Replaces the register access of a Modbus interface."""

    def __init__(self, read_value: Any = None):
        self.read_value = read_value
        self.written: list[Any] = []
        self.written_sizes: list[Optional[int]] = []

    async def read_data(self, reg_type, address, size, data_type, bit_rank=None) -> Any:
        return self.read_value

    async def write_data(self, reg_type, address, data_type, value, size=None, bit_rank=None):
        self.written.append(value)
        self.written_sizes.append(size)


@functools.cache
def _device() -> SGrModbusInterface:
    # building the device from the EID is slow, the data points of the tests are built from a copy of the spec
    device = DeviceBuilder().eid_path(EID_PATH).properties(
        dict(slave_id='1', tcp_address='127.0.0.1', tcp_port='502')
    ).build()
    assert isinstance(device, SGrModbusInterface)
    return device


def _build_dp(
    dp_type: DataTypeProduct, modbus_type: ModbusDataType, registers: FakeRegisters, number_of_registers: int = 1
) -> DataPoint:
    device = _device()
    device.read_data = registers.read_data  # type: ignore[method-assign]
    device.write_data = registers.write_data  # type: ignore[method-assign]

    fp_spec = device.get_functional_profile(FP_NAME).get_specification()
    dp_spec = copy.deepcopy(device.get_data_point((FP_NAME, DP_NAME)).get_specification())
    assert dp_spec.data_point is not None and dp_spec.modbus_data_point_configuration is not None
    dp_spec.data_point.data_direction = DataDirectionProduct.RW
    dp_spec.data_point.data_type = dp_type
    dp_spec.data_point.unit_conversion_multiplicator = None
    dp_spec.modbus_data_point_configuration.modbus_data_type = modbus_type
    dp_spec.modbus_data_point_configuration.number_of_registers = number_of_registers
    dp_spec.modbus_attributes = None
    return build_modbus_data_point(dp_spec, fp_spec, device)


def _modbus(name: str) -> ModbusDataType:
    return ModbusDataType(**{name: EmptyType()})


def _dp_enum(entries: dict[str, Optional[int]], hex_mask: Optional[str] = None) -> DataTypeProduct:
    return DataTypeProduct(enum=EnumMapProduct(
        enum_entry=[EnumEntryProductRecord(literal=k, ordinal=v) for k, v in entries.items()],
        hex_mask=bytes.fromhex(hex_mask) if hex_mask is not None else None,
    ))


def _modbus_enum(entries: dict[str, int], hex_mask: Optional[str] = None) -> ModbusDataType:
    return ModbusDataType(enum=EnumType(
        enum_entry=[EnumEntry(literal=k, ordinal=v) for k, v in entries.items()],
        hex_mask=bytes.fromhex(hex_mask) if hex_mask is not None else None,
    ))


def _bitmap(entries: dict[str, str]) -> BitmapProduct:
    return BitmapProduct(bitmap_entry=[BitmapEntryProduct(literal=k, hex_mask=bytes.fromhex(v)) for k, v in entries.items()])


DP_ENUM = _dp_enum({'Off': 0, 'On': 1, 'Auto': 2})


# --- enum data point over a Modbus integer type ---

@pytest.mark.asyncio
@pytest.mark.parametrize(('register', 'literal'), [(0, 'Off'), (1, 'On'), (2, 'Auto')])
async def test_read_enum_from_int_register(register, literal):
    dp = _build_dp(DP_ENUM, _modbus('int16_u'), FakeRegisters(read_value=register))
    assert await dp.get_value_async() == literal


@pytest.mark.asyncio
async def test_read_enum_unknown_ordinal_raises():
    dp = _build_dp(DP_ENUM, _modbus('int16_u'), FakeRegisters(read_value=5))
    with pytest.raises(ValueError, match='5'):
        await dp.get_value_async()


@pytest.mark.asyncio
@pytest.mark.parametrize(('literal', 'ordinal'), [('Off', 0), ('On', 1), ('Auto', 2)])
async def test_write_enum_literal_to_int_register(literal, ordinal):
    registers = FakeRegisters()
    dp = _build_dp(DP_ENUM, _modbus('int16_u'), registers)
    await dp.set_value_async(literal)
    assert registers.written == [ordinal]


@pytest.mark.asyncio
@pytest.mark.parametrize('value', [1, 'Unknown'])
async def test_write_enum_requires_known_literal(value):
    registers = FakeRegisters()
    dp = _build_dp(DP_ENUM, _modbus('int16_u'), registers)
    with pytest.raises(Exception):
        await dp.set_value_async(value)
    assert registers.written == []


@pytest.mark.asyncio
async def test_write_enum_ordinal_raises_value_error():
    registers = FakeRegisters()
    dp = _build_dp(DP_ENUM, _modbus('int16_u'), registers)
    with pytest.raises(ValueError, match='literal'):
        await dp._protocol.set_val(1)
    assert registers.written == []


@pytest.mark.asyncio
@pytest.mark.parametrize(('register', 'literal'), [(0x1100, 'Run'), (0xA2FF, 'Stop'), (0x0000, 'Idle')])
async def test_read_enum_applies_dp_hex_mask(register, literal):
    # ordinals are given in place, like in abb_terra_01.xml
    dp_type = _dp_enum({'Idle': 0x0000, 'Run': 0x0100, 'Stop': 0x0200}, hex_mask='0F00')
    dp = _build_dp(dp_type, _modbus('int16_u'), FakeRegisters(read_value=register))
    assert await dp.get_value_async() == literal


@pytest.mark.asyncio
async def test_write_enum_with_hex_mask_writes_ordinal():
    registers = FakeRegisters()
    dp_type = _dp_enum({'Idle': 0x0000, 'Run': 0x0100, 'Stop': 0x0200}, hex_mask='0F00')
    dp = _build_dp(dp_type, _modbus('int16_u'), registers)
    await dp.set_value_async('Stop')
    assert registers.written == [0x0200]


@pytest.mark.asyncio
async def test_write_enum_ordinal_out_of_register_range_raises():
    registers = FakeRegisters()
    dp = _build_dp(_dp_enum({'Big': 70000}), _modbus('int16_u'), registers)
    with pytest.raises(ValueError, match='out of range'):
        await dp.set_value_async('Big')
    assert registers.written == []


# --- enum data point over a Modbus enum type ---

MODBUS_ENUM = _modbus_enum({'Off': 10, 'On': 11, 'Auto': 12})
DP_ENUM_LITERALS = _dp_enum({'Off': None, 'On': None, 'Auto': None})


@pytest.mark.asyncio
@pytest.mark.parametrize(('register', 'literal'), [(10, 'Off'), (11, 'On'), (12, 'Auto')])
async def test_read_enum_from_modbus_enum(register, literal):
    dp = _build_dp(DP_ENUM_LITERALS, MODBUS_ENUM, FakeRegisters(read_value=register))
    assert await dp.get_value_async() == literal


@pytest.mark.asyncio
async def test_read_enum_applies_modbus_hex_mask():
    modbus_type = _modbus_enum({'Off': 10, 'On': 11}, hex_mask='00FF')
    dp = _build_dp(DP_ENUM_LITERALS, modbus_type, FakeRegisters(read_value=0xAB0B))
    assert await dp.get_value_async() == 'On'


@pytest.mark.asyncio
async def test_modbus_enum_ordinals_take_precedence_over_dp_ordinals():
    dp = _build_dp(DP_ENUM, MODBUS_ENUM, FakeRegisters(read_value=12))
    assert await dp.get_value_async() == 'Auto'


@pytest.mark.asyncio
@pytest.mark.parametrize(('literal', 'ordinal'), [('Off', 10), ('On', 11), ('Auto', 12)])
async def test_write_enum_to_modbus_enum(literal, ordinal):
    registers = FakeRegisters()
    dp = _build_dp(DP_ENUM_LITERALS, MODBUS_ENUM, registers, number_of_registers=2)
    await dp.set_value_async(literal)
    assert registers.written == [ordinal]
    assert registers.written_sizes == [2]


@pytest.mark.asyncio
async def test_write_enum_literal_missing_in_modbus_enum_raises():
    registers = FakeRegisters()
    dp = _build_dp(_dp_enum({'Off': None, 'Eco': None}), _modbus_enum({'Off': 10}), registers)
    with pytest.raises(ValueError, match='Eco'):
        await dp.set_value_async('Eco')
    assert registers.written == []


@pytest.mark.asyncio
async def test_write_negative_ordinal_to_modbus_enum_raises():
    registers = FakeRegisters()
    dp = _build_dp(_dp_enum({'Neg': None}), _modbus_enum({'Neg': -1}), registers)
    with pytest.raises(ValueError, match='out of range'):
        await dp.set_value_async('Neg')
    assert registers.written == []


# --- bitmap ---

DP_BITMAP = DataTypeProduct(bitmap=_bitmap({'A': '0001', 'B': '0002', 'C': '0004'}))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('register', 'expected'),
    [
        (0x0000, {'A': False, 'B': False, 'C': False}),
        (0x0005, {'A': True, 'B': False, 'C': True}),
        (0xFFFF, {'A': True, 'B': True, 'C': True}),
    ],
)
async def test_read_bitmap_from_int_register(register, expected):
    dp = _build_dp(DP_BITMAP, _modbus('int16_u'), FakeRegisters(read_value=register))
    assert await dp.get_value_async() == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        ({'A': True, 'B': False, 'C': True}, 0x0005),
        ({'B': True}, 0x0002),  # missing literals are false
        ({'A': 'true', 'B': 'false', 'C': 1}, 0x0005),
        ({}, 0),
    ],
)
async def test_write_bitmap_to_int_register(value, expected):
    registers = FakeRegisters()
    dp = _build_dp(DP_BITMAP, _modbus('int16_u'), registers)
    await dp.set_value_async(value)
    assert registers.written == [expected]


@pytest.mark.asyncio
async def test_write_bitmap_unknown_literal_raises():
    registers = FakeRegisters()
    dp = _build_dp(DP_BITMAP, _modbus('int16_u'), registers)
    with pytest.raises(ValueError, match='D'):
        await dp.set_value_async({'A': True, 'D': True})
    assert registers.written == []


@pytest.mark.asyncio
async def test_bitmap_over_modbus_bitmap_uses_modbus_masks():
    # the Modbus bitmap defines the device masks, over 2 registers
    modbus_type = ModbusDataType(bitmap=_bitmap({'A': '00010000', 'B': '00000001'}))
    dp_type = DataTypeProduct(bitmap=_bitmap({'A': '0001', 'B': '0002'}))
    dp = _build_dp(dp_type, modbus_type, FakeRegisters(read_value=0x00010000), number_of_registers=2)
    assert await dp.get_value_async() == {'A': True, 'B': False}

    registers = FakeRegisters()
    dp = _build_dp(dp_type, modbus_type, registers, number_of_registers=2)
    await dp.set_value_async({'A': True, 'B': True})
    assert registers.written == [0x00010001]
    assert registers.written_sizes == [2]


# --- dateTime ---

TIMESTAMP = datetime(2023, 11, 14, 22, 13, 20, tzinfo=UTC)
TIMESTAMP_S = 1700000000
DP_DATE_TIME = DataTypeProduct(date_time=EmptyType())


@pytest.mark.asyncio
@pytest.mark.parametrize('modbus_type', ['int32_u', 'int32'])
async def test_read_date_time_from_32_bit_register_in_seconds(modbus_type):
    dp = _build_dp(DP_DATE_TIME, _modbus(modbus_type), FakeRegisters(read_value=TIMESTAMP_S), number_of_registers=2)
    assert await dp.get_value_async() == TIMESTAMP


@pytest.mark.asyncio
@pytest.mark.parametrize('modbus_type', ['int64_u', 'int64', 'date_time'])
async def test_read_date_time_from_64_bit_register_in_milliseconds(modbus_type):
    dp = _build_dp(
        DP_DATE_TIME, _modbus(modbus_type), FakeRegisters(read_value=TIMESTAMP_S * 1000 + 123), number_of_registers=4
    )
    value = await dp.get_value_async()
    assert value == TIMESTAMP + timedelta(milliseconds=123)
    assert value.tzinfo == UTC


@pytest.mark.asyncio
async def test_write_date_time_to_32_bit_register_in_seconds():
    registers = FakeRegisters()
    dp = _build_dp(DP_DATE_TIME, _modbus('int32_u'), registers, number_of_registers=2)
    await dp.set_value_async(TIMESTAMP)
    assert registers.written == [TIMESTAMP_S]
    assert isinstance(registers.written[0], int)


@pytest.mark.asyncio
@pytest.mark.parametrize('modbus_type', ['int64', 'date_time'])
async def test_write_date_time_to_64_bit_register_in_milliseconds(modbus_type):
    registers = FakeRegisters()
    dp = _build_dp(DP_DATE_TIME, _modbus(modbus_type), registers, number_of_registers=4)
    await dp.set_value_async(TIMESTAMP + timedelta(milliseconds=123))
    assert registers.written == [TIMESTAMP_S * 1000 + 123]


@pytest.mark.asyncio
async def test_write_date_time_converts_time_zones_and_treats_naive_as_utc():
    registers = FakeRegisters()
    dp = _build_dp(DP_DATE_TIME, _modbus('int32_u'), registers, number_of_registers=2)
    await dp.set_value_async(TIMESTAMP.astimezone(timezone(timedelta(hours=2))))
    await dp.set_value_async(TIMESTAMP.replace(tzinfo=None))
    assert registers.written == [TIMESTAMP_S, TIMESTAMP_S]


@pytest.mark.asyncio
async def test_write_date_time_out_of_register_range_raises():
    registers = FakeRegisters()
    dp = _build_dp(DP_DATE_TIME, _modbus('int16_u'), registers)
    with pytest.raises(ValueError, match='out of range'):
        await dp.set_value_async(TIMESTAMP)
    assert registers.written == []


# --- register level: size of Modbus enum and bitmap from the number of registers, unsigned ---

CLIENT: Any = ModbusClientMixin


@pytest.mark.parametrize('modbus_type', [MODBUS_ENUM, ModbusDataType(bitmap=_bitmap({'A': '0001'}))])
@pytest.mark.parametrize(
    ('registers', 'expected'),
    [
        ([0xFFFF], 0xFFFF),
        ([0x0001, 0x0000], 0x00010000),
        ([0xFFFF, 0xFFFF], 0xFFFFFFFF),
        ([0x8000, 0x0000, 0x0000, 0x0001], 0x8000000000000001),
    ],
)
def test_decode_enum_and_bitmap_unsigned_by_register_count(modbus_type, registers, expected):
    assert decode_registers(CLIENT, registers, modbus_type) == expected


@pytest.mark.parametrize('modbus_type', [MODBUS_ENUM, ModbusDataType(bitmap=_bitmap({'A': '0001'}))])
@pytest.mark.parametrize(
    ('value', 'count', 'expected'),
    [(0xFFFF, 1, [0xFFFF]), (0x00010000, 2, [0x0001, 0x0000]), (1, 4, [0, 0, 0, 1])],
)
def test_encode_enum_and_bitmap_by_register_count(modbus_type, value, count, expected):
    assert encode_registers(CLIENT, value, modbus_type, register_count=count) == expected


@pytest.mark.parametrize('count', [0, 3, 5])
def test_enum_with_unsupported_register_count_raises(count):
    with pytest.raises(ValueError, match='registers'):
        decode_registers(CLIENT, [0] * count, MODBUS_ENUM)
    with pytest.raises(ValueError, match='registers'):
        encode_registers(CLIENT, 0, MODBUS_ENUM, register_count=count)


def test_date_time_register_is_int64():
    registers = encode_registers(CLIENT, -1, _modbus('date_time'))
    assert registers == [0xFFFF] * 4
    assert decode_registers(CLIENT, registers, _modbus('date_time')) == -1
