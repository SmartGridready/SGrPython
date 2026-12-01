"""
Tests how the Modbus client handles missing and error responses, and its connection handling,
using a fake pymodbus transport.
"""

import logging
from typing import Any, Optional

import pytest
from pymodbus.client.mixin import ModbusClientMixin
from sgr_specification.v0.generic import EmptyType
from sgr_specification.v0.product import ModbusDataType
from sgr_specification.v0.product.modbus_types import BitOrder, ModbusBoolean

from sgr_commhandler.driver.modbus.modbus_client_async import SGrModbusClient

INT16 = ModbusDataType(int16=EmptyType())
BOOLEAN = ModbusDataType(boolean=ModbusBoolean())


class _ErrorResponse:
    function_code = 0x83

    def isError(self) -> bool:
        return True


class FakePymodbusClient:
    """Answers every request with the same response, None meaning no response."""

    def __init__(self, response: Optional[Any]):
        self.response = response
        self.connected = False
        self.convert_to_registers = ModbusClientMixin.convert_to_registers

    async def _respond(self, *args, **kwargs):
        return self.response

    read_input_registers = read_holding_registers = read_coils = read_discrete_inputs = _respond
    write_registers = write_coil = _respond

    async def connect(self):
        self.connected = True

    def close(self):
        self.connected = False


def _client(response: Optional[Any]) -> SGrModbusClient:
    return SGrModbusClient(BitOrder.BIG_ENDIAN, 0, FakePymodbusClient(response))  # type: ignore[arg-type]


_READS = [
    ('read_input_registers', (1, 0, 1, INT16)),
    ('read_holding_registers', (1, 0, 1, INT16)),
    ('read_coils', (1, 0, 1, BOOLEAN)),
    ('read_discrete_inputs', (1, 0, 1, BOOLEAN)),
]


@pytest.mark.asyncio
@pytest.mark.parametrize('method, args', _READS)
@pytest.mark.parametrize(
    'response, message',
    [(None, 'Modbus read did not get response'), (_ErrorResponse(), 'Modbus read exception 131')],
)
async def test_read_without_valid_response(method, args, response, message, caplog):
    with caplog.at_level(logging.WARNING):
        assert await getattr(_client(response), method)(*args) is None
    assert message in caplog.text


_WRITES = [
    ('write_holding_registers', (1, 0, INT16, 5)),
    ('write_coils', (1, 0, BOOLEAN, True)),
]


@pytest.mark.asyncio
@pytest.mark.parametrize('method, args', _WRITES)
@pytest.mark.parametrize(
    'response, message',
    [(None, 'Modbus write did not get response'), (_ErrorResponse(), 'Modbus write exception 131')],
)
async def test_write_without_valid_response(method, args, response, message, caplog):
    with caplog.at_level(logging.WARNING):
        await getattr(_client(response), method)(*args)
    assert message in caplog.text


@pytest.mark.asyncio
async def test_connect_and_disconnect():
    client = _client(None)
    assert not client.is_connected()
    await client.connect()
    assert client.is_connected()
    await client.disconnect()
    assert not client.is_connected()
