"""
Tests the register conversion of the Modbus data types int8, int8U and boolean,
using a Modbus client with a fake pymodbus transport.
"""

from typing import Optional

import pytest
from pymodbus.client.mixin import ModbusClientMixin
from sgr_specification.v0.generic import EmptyType
from sgr_specification.v0.product import ModbusDataType
from sgr_specification.v0.product.modbus_types import BitOrder, ModbusBoolean

from sgr_commhandler.driver.modbus.modbus_client_async import SGrModbusClient


class _Response:
    def __init__(self, registers: list[int]):
        self.registers = registers

    def isError(self) -> bool:
        return False


class FakePymodbusClient:
    """Plays a device with registers, using the real pymodbus register conversion."""

    def __init__(self, registers: Optional[list[int]] = None):
        self.registers = registers or []
        self.written: list[list[int]] = []
        self.convert_from_registers = ModbusClientMixin.convert_from_registers
        self.convert_to_registers = ModbusClientMixin.convert_to_registers

    async def read_holding_registers(self, address, count, device_id):
        return _Response(list(self.registers[:count]))

    async def write_registers(self, address, registers, device_id, no_response_expected):
        self.written.append(list(registers))
        return _Response([])


def _client(fake: FakePymodbusClient, bit_order: BitOrder = BitOrder.BIG_ENDIAN) -> SGrModbusClient:
    return SGrModbusClient(bit_order, 0, fake)  # type: ignore[arg-type]


INT8 = ModbusDataType(int8=EmptyType())
INT8_U = ModbusDataType(int8_u=EmptyType())


def _boolean(true_value: Optional[int] = None, false_value: Optional[int] = None) -> ModbusDataType:
    return ModbusDataType(boolean=ModbusBoolean(true_value=true_value, false_value=false_value))


async def _read(register: int, data_type: ModbusDataType, bit_order: BitOrder = BitOrder.BIG_ENDIAN):
    return await _client(FakePymodbusClient([register]), bit_order).read_holding_registers(1, 0, 1, data_type)


async def _write(value, data_type: ModbusDataType, bit_order: BitOrder = BitOrder.BIG_ENDIAN) -> list[int]:
    fake = FakePymodbusClient()
    await _client(fake, bit_order).write_holding_registers(1, 0, data_type, value)
    assert len(fake.written) == 1
    return fake.written[0]


# --- int8 / int8U: the value is in the low byte of the register ---

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('register', 'expected'),
    [
        (0x0000, 0), (0x007F, 127), (0x0080, -128), (0x00FF, -1),
        (0xFFFF, -1), (0xFF80, -128),  # sign-extended by the device
        (0x1205, 5),  # high byte is ignored
    ],
)
async def test_read_int8(register, expected):
    assert await _read(register, INT8) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('register', 'expected'),
    [(0x0000, 0), (0x007F, 127), (0x0080, 128), (0x00FF, 255), (0xFFFF, 255), (0x1205, 5)],
)
async def test_read_int8_u(register, expected):
    assert await _read(register, INT8_U) == expected


@pytest.mark.asyncio
async def test_read_int8_with_changed_byte_order():
    # with changed byte order, the device sends the value in the first byte
    assert await _read(0xFF00, INT8, BitOrder.CHANGE_BYTE_ORDER) == -1
    assert await _read(0x0500, INT8_U, BitOrder.CHANGE_BYTE_ORDER) == 5


@pytest.mark.asyncio
@pytest.mark.parametrize(('value', 'expected'), [(0, 0x0000), (127, 0x007F), (-1, 0xFFFF), (-128, 0xFF80)])
async def test_write_int8_sign_extended(value, expected):
    assert await _write(value, INT8) == [expected]


@pytest.mark.asyncio
@pytest.mark.parametrize(('value', 'expected'), [(0, 0x0000), (128, 0x0080), (255, 0x00FF)])
async def test_write_int8_u(value, expected):
    assert await _write(value, INT8_U) == [expected]


@pytest.mark.asyncio
async def test_int8_round_trip_with_changed_byte_order():
    registers = await _write(-2, INT8, BitOrder.CHANGE_BYTE_ORDER)
    assert await _read(registers[0], INT8, BitOrder.CHANGE_BYTE_ORDER) == -2


# --- boolean with optional trueValue / falseValue ---

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('true_value', 'false_value', 'register', 'expected'),
    [
        # no mapping: any value other than 0 is true
        (None, None, 0, False), (None, None, 1, True), (None, None, 7, True),
        # falseValue defined: any value other than falseValue is true
        (None, 2, 2, False), (None, 2, 0, True), (None, 2, 1, True),
        # only trueValue defined: only trueValue is true
        (2, None, 2, True), (2, None, 1, False), (2, None, 0, False),
        # both defined: falseValue decides
        (1, 0, 1, True), (1, 0, 0, False), (1, 0, 5, True),
        # inverted logic
        (0, 1, 0, True), (0, 1, 1, False),
    ],
)
async def test_read_boolean(true_value, false_value, register, expected):
    value = await _read(register, _boolean(true_value, false_value))
    assert value is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('true_value', 'false_value', 'value', 'expected'),
    [
        (None, None, True, 1), (None, None, False, 0),
        (2, None, True, 2), (2, None, False, 0),
        (None, 2, True, 1), (None, 2, False, 2),
        # both defined (SGrJava writes 0 for true here)
        (1, 0, True, 1), (1, 0, False, 0),
        # inverted logic, with only one of the values defined
        (0, 1, True, 0), (0, 1, False, 1),
        (0, None, True, 0), (0, None, False, 1),
        (None, 1, True, 0), (None, 1, False, 1),
    ],
)
async def test_write_boolean(true_value, false_value, value, expected):
    assert await _write(value, _boolean(true_value, false_value)) == [expected]


@pytest.mark.asyncio
@pytest.mark.parametrize(('true_value', 'false_value'), [(None, None), (2, None), (None, 2), (1, 0), (0, 1)])
@pytest.mark.parametrize('value', [True, False])
async def test_boolean_round_trip(true_value, false_value, value):
    data_type = _boolean(true_value, false_value)
    registers = await _write(value, data_type)
    assert await _read(registers[0], data_type) is value


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('value', 'expected'),
    [('true', 1), ('false', 0), ('True', 1), ('FALSE', 0), (' true ', 1), ('1', 1), ('0', 0), (1, 1), (0, 0)],
)
async def test_write_boolean_from_string_or_int(value, expected):
    assert await _write(value, _boolean()) == [expected]


@pytest.mark.asyncio
async def test_write_boolean_from_string_with_mapping():
    assert await _write('false', _boolean(true_value=2, false_value=3)) == [3]


@pytest.mark.asyncio
@pytest.mark.parametrize('value', ['yes', '', 'truthy', '2'])
async def test_write_boolean_from_invalid_string_raises(value):
    fake = FakePymodbusClient()
    with pytest.raises(ValueError, match='boolean'):
        await _client(fake).write_holding_registers(1, 0, _boolean(), value)
    assert fake.written == []
