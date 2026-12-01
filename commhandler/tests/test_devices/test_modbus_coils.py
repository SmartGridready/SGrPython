"""
Tests coils and discrete inputs, from the data point down to a fake pymodbus transport.
"""

import copy
import functools
import logging
import os
from typing import Optional

import pytest
from sgr_specification.v0.generic import DataDirectionProduct, DataTypeProduct, EmptyType
from sgr_specification.v0.product import ModbusDataType
from sgr_specification.v0.product.modbus_types import ModbusBoolean, RegisterType

from sgr_commhandler.api.data_point_api import DataPoint
from sgr_commhandler.device_builder import DeviceBuilder
from sgr_commhandler.driver.modbus.modbus_interface_async import SGrModbusInterface, build_modbus_data_point

EID_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), 'eids', 'SGr_00_0016_dddd_ABB_B23_ModbusTCP_V0.4.xml'
)
FP_NAME = 'VoltageAC'
DP_NAME = 'VoltageACL1_L2'


class _Response:
    def __init__(self, bits: Optional[list[bool]] = None, error: bool = False):
        self.bits = bits or []
        self.function_code = 0x81 if error else 0x01
        self._error = error

    def isError(self) -> bool:
        return self._error


class FakePymodbusClient:
    """Plays a device with coils and discrete inputs, and records the requests."""

    def __init__(self, bits: Optional[list[bool]] = None, error: bool = False):
        self.bits = bits or []
        self.error = error
        self.requests: list[tuple] = []

    async def read_coils(self, address, count=1, device_id=1, no_response_expected=False):
        self.requests.append(('read_coils', address, count))
        return _Response(self._padded(count), self.error)

    async def read_discrete_inputs(self, address, count=1, device_id=1, no_response_expected=False):
        self.requests.append(('read_discrete_inputs', address, count))
        return _Response(self._padded(count), self.error)

    async def write_coil(self, address, value, device_id=1, no_response_expected=False):
        self.requests.append(('write_coil', address, value, no_response_expected))
        return _Response(error=self.error)

    async def write_coils(self, address, values, device_id=1, no_response_expected=False):
        self.requests.append(('write_coils', address, list(values), no_response_expected))
        return _Response(error=self.error)

    def _padded(self, count: int) -> list[bool]:
        # pymodbus returns the bits padded to a multiple of 8
        bits = (self.bits + [False] * count)[:count]
        return bits + [False] * (-len(bits) % 8)


@functools.cache
def _device() -> SGrModbusInterface:
    device = DeviceBuilder().eid_path(EID_PATH).properties(
        dict(slave_id='1', tcp_address='127.0.0.1', tcp_port='502')
    ).build()
    assert isinstance(device, SGrModbusInterface)
    return device


def _build_dp(
    register_type: RegisterType,
    fake: FakePymodbusClient,
    address: int = 10,
    bit_rank: Optional[int] = None,
    modbus_type: Optional[ModbusDataType] = None,
    first_register_is_one: bool = False,
) -> DataPoint:
    device = _device()
    device._client_wrapper.client._client = fake  # type: ignore[assignment]
    device._client_wrapper.client._addr_offset = -1 if first_register_is_one else 0

    fp_spec = device.get_functional_profile(FP_NAME).get_specification()
    dp_spec = copy.deepcopy(device.get_data_point((FP_NAME, DP_NAME)).get_specification())
    assert dp_spec.data_point is not None and dp_spec.modbus_data_point_configuration is not None
    dp_spec.data_point.data_direction = DataDirectionProduct.RW
    dp_spec.data_point.data_type = DataTypeProduct(boolean=EmptyType())
    dp_spec.data_point.unit_conversion_multiplicator = None
    config = dp_spec.modbus_data_point_configuration
    config.register_type = register_type
    config.address = address
    config.bit_rank = bit_rank
    config.number_of_registers = 1
    config.modbus_data_type = modbus_type if modbus_type is not None else ModbusDataType(boolean=ModbusBoolean())
    dp_spec.modbus_attributes = None
    return build_modbus_data_point(dp_spec, fp_spec, device)


# --- reading ---

@pytest.mark.asyncio
@pytest.mark.parametrize('register_type', [RegisterType.COIL, RegisterType.DISCRETE_INPUT])
@pytest.mark.parametrize('bit', [True, False])
async def test_read_boolean(register_type, bit):
    fake = FakePymodbusClient(bits=[bit])
    dp = _build_dp(register_type, fake)
    value = await dp.get_value_async()
    assert value is bit
    function = 'read_coils' if register_type == RegisterType.COIL else 'read_discrete_inputs'
    assert fake.requests == [(function, 10, 1)]


@pytest.mark.asyncio
async def test_read_uses_first_bit_only():
    # the padding of pymodbus and further coils must not make the value true
    fake = FakePymodbusClient(bits=[False, True, True])
    dp = _build_dp(RegisterType.COIL, fake)
    assert await dp.get_value_async() is False


# --- writing ---

@pytest.mark.asyncio
@pytest.mark.parametrize(('value', 'expected'), [(True, True), (False, False), ('true', True), ('false', False), (0, False)])
async def test_write_coil_single(value, expected):
    fake = FakePymodbusClient()
    dp = _build_dp(RegisterType.COIL, fake)
    await dp.set_value_async(value)
    # Write Single Coil (FC05), waiting for the response
    assert fake.requests == [('write_coil', 10, expected, False)]


@pytest.mark.asyncio
async def test_write_coil_invalid_string_raises():
    fake = FakePymodbusClient()
    dp = _build_dp(RegisterType.COIL, fake)
    with pytest.raises(ValueError, match='boolean'):
        await dp.set_value_async('yes')
    assert fake.requests == []


@pytest.mark.asyncio
async def test_write_discrete_input_raises():
    fake = FakePymodbusClient()
    dp = _build_dp(RegisterType.DISCRETE_INPUT, fake)
    with pytest.raises(Exception, match='cannot write'):
        await dp.set_value_async(True)
    assert fake.requests == []


@pytest.mark.asyncio
async def test_write_coil_error_response_is_logged(caplog):
    fake = FakePymodbusClient(error=True)
    dp = _build_dp(RegisterType.COIL, fake)
    with caplog.at_level(logging.WARNING):
        await dp.set_value_async(True)
    assert 'Modbus write exception' in caplog.text


# --- bit address from bitRank: address x 16 + bitRank ---

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('address', 'bit_rank', 'first_register_is_one', 'expected'),
    [
        (10, None, False, 10),
        (10, None, True, 9),
        (2, 3, False, 35),
        (2, 0, False, 32),
        (2, 15, False, 47),
        (2, 3, True, 19),  # the register address is 1-based: (2 - 1) x 16 + 3
    ],
)
async def test_bit_address(address, bit_rank, first_register_is_one, expected):
    fake = FakePymodbusClient(bits=[True])
    dp = _build_dp(RegisterType.COIL, fake, address, bit_rank, first_register_is_one=first_register_is_one)
    await dp.get_value_async()
    await dp.set_value_async(False)
    dp = _build_dp(RegisterType.DISCRETE_INPUT, fake, address, bit_rank, first_register_is_one=first_register_is_one)
    await dp.get_value_async()
    assert [r[1] for r in fake.requests] == [expected, expected, expected]


# --- only boolean is supported ---

@pytest.mark.asyncio
@pytest.mark.parametrize('register_type', [RegisterType.COIL, RegisterType.DISCRETE_INPUT])
async def test_non_boolean_type_warns_and_raises(caplog, register_type):
    fake = FakePymodbusClient(bits=[True])
    with caplog.at_level(logging.WARNING):
        dp = _build_dp(register_type, fake, modbus_type=ModbusDataType(int16_u=EmptyType()))
    assert 'only boolean' in caplog.text
    with pytest.raises(ValueError, match='only boolean'):
        await dp._protocol.get_val()
    if register_type == RegisterType.COIL:
        with pytest.raises(ValueError, match='only boolean'):
            await dp._protocol.set_val(1)
        assert [r[0] for r in fake.requests if r[0].startswith('write')] == []


@pytest.mark.asyncio
async def test_boolean_coil_does_not_warn(caplog):
    with caplog.at_level(logging.WARNING):
        _build_dp(RegisterType.COIL, FakePymodbusClient())
    assert caplog.text == ''
