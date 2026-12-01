"""
Tests the value conversion between Modbus registers and data points,
using a fake interface instead of a Modbus device.
"""

import copy
import logging
import os
from typing import Any, Optional

import pytest
from pymodbus.client import AsyncModbusTcpClient
from sgr_specification.v0.generic import DataDirectionProduct, DataTypeProduct, EmptyType, ScalingFactor
from sgr_specification.v0.product import ModbusDataType
from sgr_specification.v0.product.modbus_types import ModbusAttributes

from sgr_commhandler.api.data_point_api import DataPoint
from sgr_commhandler.device_builder import DeviceBuilder
from sgr_commhandler.driver.modbus.modbus_helper import decode_registers, encode_registers
from sgr_commhandler.driver.modbus.modbus_interface_async import SGrModbusInterface, build_modbus_data_point

EID_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), 'eids', 'SGr_00_0016_dddd_ABB_B23_ModbusTCP_V0.4.xml'
)
FP_NAME = 'VoltageAC'
DP_NAME = 'VoltageACL1_L2'


class FakeRegisters:
    """Replaces the register access of a Modbus interface."""

    def __init__(self, read_value: Any = None):
        self.read_value = read_value
        self.written: list[Any] = []
        self.read_sizes: list[int] = []

    async def read_data(self, reg_type, address, size, data_type, bit_rank=None) -> Any:
        self.read_sizes.append(size)
        return self.read_value

    async def write_data(self, reg_type, address, data_type, value, size=None, bit_rank=None):
        self.written.append(value)


def _type(name: str):
    return {name: EmptyType()}


def _build_dp(
    dp_type: str,
    modbus_type: str,
    registers: FakeRegisters,
    scaling: Optional[tuple[int, int]] = None,
    unit_multiplicator: Optional[float] = None,
    number_of_registers: Optional[int] = None,
) -> DataPoint:
    device = DeviceBuilder().eid_path(EID_PATH).properties(
        dict(slave_id='1', tcp_address='127.0.0.1', tcp_port='502')
    ).build()
    assert isinstance(device, SGrModbusInterface)
    device.read_data = registers.read_data  # type: ignore[method-assign]
    device.write_data = registers.write_data  # type: ignore[method-assign]

    fp_spec = device.get_functional_profile(FP_NAME).get_specification()
    dp_spec = copy.deepcopy(device.get_data_point((FP_NAME, DP_NAME)).get_specification())
    assert dp_spec.data_point is not None and dp_spec.modbus_data_point_configuration is not None
    dp_spec.data_point.data_direction = DataDirectionProduct.RW
    dp_spec.data_point.data_type = DataTypeProduct(**_type(dp_type))
    dp_spec.data_point.unit_conversion_multiplicator = unit_multiplicator
    config = dp_spec.modbus_data_point_configuration
    config.modbus_data_type = ModbusDataType(**_type(modbus_type))
    if number_of_registers is not None:
        config.number_of_registers = number_of_registers
    dp_spec.modbus_attributes = ModbusAttributes(
        scaling_factor=ScalingFactor(multiplicator=scaling[0], powerof10=scaling[1])
    ) if scaling is not None else None
    return build_modbus_data_point(dp_spec, fp_spec, device)


# --- writing integer registers: float values are rounded to the nearest integer ---

@pytest.mark.asyncio
async def test_write_float_dp_to_int_register_rounds_to_nearest():
    # 0.3 / 0.1 = 2.9999999999999996, which floor would write as 2
    registers = FakeRegisters()
    dp = _build_dp('float32', 'int16', registers, scaling=(1, -1))
    await dp.set_value_async(0.3)
    assert registers.written == [3]
    assert isinstance(registers.written[0], int)


@pytest.mark.asyncio
async def test_write_int_dp_with_scaling_to_int_register():
    # an integer DP divided by the scaling factor gives a float, e.g. 7 / 0.1 = 70.00000000000001
    registers = FakeRegisters()
    dp = _build_dp('int16', 'int16', registers, scaling=(1, -1))
    await dp.set_value_async(7)
    assert registers.written == [70]
    assert isinstance(registers.written[0], int)


@pytest.mark.asyncio
async def test_write_int_dp_with_unit_conversion_to_int_register():
    # kW data point, W register: 7 / 0.001 = 7000.000000000001
    registers = FakeRegisters()
    dp = _build_dp('int32', 'int32', registers, unit_multiplicator=0.001)
    await dp.set_value_async(7)
    assert registers.written == [7000]
    assert isinstance(registers.written[0], int)


@pytest.mark.asyncio
async def test_write_float_register_keeps_float():
    registers = FakeRegisters()
    dp = _build_dp('float32', 'float32', registers, scaling=(1, -1))
    await dp.set_value_async(0.25)
    assert registers.written == [pytest.approx(2.5)]


# --- reading into integer data points: values are rounded to the nearest integer ---

@pytest.mark.asyncio
async def test_read_int_register_with_scaling_into_int_dp_rounds():
    dp = _build_dp('int16', 'int16', FakeRegisters(read_value=127), scaling=(1, -1))
    value = await dp.get_value_async()
    assert value == 13
    assert isinstance(value, int)


@pytest.mark.asyncio
async def test_read_float_register_into_int_dp_rounds_to_nearest():
    # the previous floor rounding returned 12
    dp = _build_dp('int16', 'float32', FakeRegisters(read_value=12.7))
    value = await dp.get_value_async()
    assert value == 13
    assert isinstance(value, int)


@pytest.mark.asyncio
async def test_read_int_register_with_scaling_into_float_dp_keeps_fraction():
    dp = _build_dp('float32', 'int16', FakeRegisters(read_value=125), scaling=(1, -1))
    assert await dp.get_value_async() == pytest.approx(12.5)


# --- writing values outside the register range ---

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('modbus_type', 'value'),
    [
        ('int8', 128), ('int8', -129), ('int8U', 256), ('int8U', -1),
        ('int16', 32768), ('int16', -32769), ('int16U', 65536), ('int16U', -1),
        ('int32', 2**31), ('int32U', 2**32), ('int64', 2**63), ('int64U', -1),
    ],
)
async def test_write_out_of_range_raises(modbus_type, value):
    registers = FakeRegisters()
    dp = _build_dp('float64', _snake(modbus_type), registers)
    with pytest.raises(ValueError, match=rf'{FP_NAME}.*{DP_NAME}.*out of range'):
        await dp.set_value_async(value)
    assert registers.written == []


@pytest.mark.asyncio
async def test_write_out_of_range_after_scaling_raises():
    # 7000 / 0.1 = 70000, which does not fit uint16
    registers = FakeRegisters()
    dp = _build_dp('int32', 'int16_u', registers, scaling=(1, -1))
    with pytest.raises(ValueError, match='out of range'):
        await dp.set_value_async(7000)
    assert registers.written == []


@pytest.mark.asyncio
async def test_write_out_of_range_float32_raises():
    registers = FakeRegisters()
    dp = _build_dp('float64', 'float32', registers)
    with pytest.raises(ValueError, match='out of range'):
        await dp.set_value_async(1e39)
    assert registers.written == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('modbus_type', 'value'),
    [('int8', -128), ('int8U', 255), ('int16', -32768), ('int16U', 65535), ('int32U', 2**32 - 1)],
)
async def test_write_range_limits_are_allowed(modbus_type, value):
    registers = FakeRegisters()
    dp = _build_dp('float64', _snake(modbus_type), registers)
    await dp.set_value_async(value)
    assert registers.written == [value]


def _snake(name: str) -> str:
    return name[:-1] + '_u' if name.endswith('U') else name


# --- number of registers ---

def test_decode_uses_registers_needed_by_type():
    int16 = ModbusDataType(int16=EmptyType())
    assert decode_registers(AsyncModbusTcpClient, [1, 2], int16) == 1  # type: ignore[arg-type]


def test_decode_uses_registers_needed_by_type_with_word_order():
    int32 = ModbusDataType(int32=EmptyType())
    registers = encode_registers(AsyncModbusTcpClient, 70000, int32, word_order='little')  # type: ignore[arg-type]
    assert decode_registers(
        AsyncModbusTcpClient, registers + [0xFFFF, 0xFFFF], int32, word_order='little'  # type: ignore[arg-type]
    ) == 70000


def test_decode_string_uses_all_registers():
    string = ModbusDataType(string=EmptyType())
    assert decode_registers(AsyncModbusTcpClient, [0x4142, 0x4344], string) == 'ABCD'  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_too_many_registers_logs_warning(caplog):
    with caplog.at_level(logging.WARNING):
        registers = FakeRegisters(read_value=5)
        dp = _build_dp('int16', 'int16', registers, number_of_registers=2)
    assert 'numberOfRegisters' in caplog.text
    assert await dp.get_value_async() == 5
    assert registers.read_sizes == [2]


@pytest.mark.asyncio
@pytest.mark.parametrize('number_of_registers', [0, 1])
async def test_too_few_registers_reads_needed_count(caplog, number_of_registers):
    with caplog.at_level(logging.WARNING):
        registers = FakeRegisters(read_value=70000)
        dp = _build_dp('int32', 'int32', registers, number_of_registers=number_of_registers)
    assert 'numberOfRegisters' in caplog.text
    assert await dp.get_value_async() == 70000
    assert registers.read_sizes == [2]
