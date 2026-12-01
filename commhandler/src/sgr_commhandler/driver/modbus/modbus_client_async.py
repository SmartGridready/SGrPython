"""
Provides the Modbus client implementation.
"""

import logging
import threading
from abc import ABC
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Optional

from pymodbus import FramerType
from pymodbus.client import AsyncModbusSerialClient, AsyncModbusTcpClient
from sgr_specification.v0.product.modbus_types import BitOrder, ModbusDataType

from sgr_commhandler.driver.modbus.modbus_helper import (
    AnyModbusClient,
    decode_bits,
    decode_registers,
    encode_bit,
    encode_registers,
    get_bit_address,
)


logger = logging.getLogger(__name__)


def _is_read_ok(response: Any) -> bool:
    """
    Checks a Modbus read response, logs a warning if there is none or it is an error.
    """
    if response is None:
        logger.warning('Modbus read did not get response')
        return False
    if response.isError():
        logger.warning(f'Modbus read exception {response.function_code}')
        return False
    return True


def _check_write_response(response: Any):
    """
    Checks a Modbus write response, logs a warning if there is none or it is an error.
    """
    if response is None:
        logger.warning('Modbus write did not get response')
    elif response.isError():
        logger.warning(f'Modbus write exception {response.function_code}')


class SGrModbusClient(ABC):
    """
    Defines an abstract base class for Modbus clients.
    """

    def __init__(self, bit_order: BitOrder, addr_offset: int, client: AnyModbusClient):
        self._lock = threading.Lock()
        self._client: AnyModbusClient = client
        self._byte_order: Literal['big', 'little'] = (
            'little'
            if bit_order
            in {BitOrder.CHANGE_BYTE_ORDER, BitOrder.CHANGE_BIT_ORDER}
            else 'big'
        )
        self._word_order: Literal['big', 'little'] = (
            'little'
            if bit_order
            in {BitOrder.CHANGE_WORD_ORDER, BitOrder.CHANGE_DWORD_ORDER}
            else 'big'
        )
        self._addr_offset: int = addr_offset
        self._description: str = 'Modbus'

    async def connect(self):
        with self._lock:
            await self._client.connect()
            logger.debug(f'Connected to {self._description}')

    async def disconnect(self):
        with self._lock:
            self._client.close()
            logger.debug(f'Disconnected from {self._description}')

    def is_connected(self) -> bool:
        return self._client.connected

    async def write_holding_registers(
        self, slave_id: int, address: int, data_type: ModbusDataType, value: Any, size: Optional[int] = None
    ):
        """
        Encodes value to be written to holding register address.

        Parameters
        ----------
        slave_id : int
            The slave ID of the device
        address : int
            The address to read from and decode
        data_type : ModbusDataType
            The modbus type to encode
        value : Any
            The value to be written
        size : Optional[int]
            The number of registers, which defines the size of enum and bitmap types
        """
        registers = encode_registers(
            self._client, value, data_type, word_order=self._word_order, byte_order=self._byte_order,
            register_count=size
        )
        with self._lock:
            response = await self._client.write_registers(
                address+self._addr_offset, registers, device_id=slave_id, no_response_expected=False
            )
        _check_write_response(response)

    async def write_coils(
        self, slave_id: int, address: int, data_type: ModbusDataType, value: Any, bit_rank: Optional[int] = None
    ):
        """
        Encodes value to be written to coil address.

        Parameters
        ----------
        slave_id : int
            The slave ID of the device
        address : int
            The address to read from and decode
        data_type : ModbusDataType
            The modbus type to encode
        value : Any
            The value to be written
        """
        bit = encode_bit(value, data_type)
        with self._lock:
            # Write Single Coil (FC05)
            response = await self._client.write_coil(
                get_bit_address(address, self._addr_offset, bit_rank), bit, device_id=slave_id,
                no_response_expected=False
            )
        _check_write_response(response)

    async def read_input_registers(
        self, slave_id: int, address: int, size: int, data_type: ModbusDataType
    ) -> Any:
        """
        Reads input registers and decodes the value.

        Parameters
        ----------
        slave_id : int
            The slave ID of the device
        address : int
            The address to read from and decode
        size : int
            The number of registers to read
        data_type : ModbusDataType
            The modbus type to decode

        Returns
        -------
        Any
            Decoded value
        """
        return await self._read_registers(self._client.read_input_registers, slave_id, address, size, data_type)

    async def read_holding_registers(
        self, slave_id: int, address: int, size: int, data_type: ModbusDataType
    ) -> Any:
        """
        Reads holding registers and decodes the value.

        Parameters
        ----------
        slave_id : int
            The slave ID of the device
        address : int
            The address to read from and decode
        size : int
            The number of registers to read
        data_type : ModbusDataType
            The modbus type to decode

        Returns
        -------
        Any
            Decoded value
        """
        return await self._read_registers(self._client.read_holding_registers, slave_id, address, size, data_type)

    async def read_coils(
        self, slave_id: int, address: int, size: int, data_type: ModbusDataType, bit_rank: Optional[int] = None
    ) -> Any:
        """
        Reads coils and decodes the value.

        Parameters
        ----------
        slave_id : int
            The slave ID of the device
        address : int
            The address to read from and decode
        size : int
            The number of coils to read
        data_type : ModbusDataType
            The modbus type to decode

        Returns
        -------
        Any
            Decoded value
        """
        return await self._read_bits(self._client.read_coils, slave_id, address, size, data_type, bit_rank)

    async def read_discrete_inputs(
        self, slave_id: int, address: int, size: int, data_type: ModbusDataType, bit_rank: Optional[int] = None
    ) -> Any:
        """
        Reads discrete inputs and decodes the value.

        Parameters
        ----------
        slave_id : int
            The slave ID of the device
        address : int
            The address to read from and decode
        size : int
            The number of inputs to read
        data_type : ModbusDataType
            The modbus type to decode

        Returns
        -------
        Any
            Decoded value
        """
        return await self._read_bits(self._client.read_discrete_inputs, slave_id, address, size, data_type, bit_rank)

    async def _read_registers(
        self, read_fn: Callable[..., Awaitable[Any]], slave_id: int, address: int, size: int,
        data_type: ModbusDataType
    ) -> Any:
        """
        Reads registers with the given pymodbus read function and decodes the value.
        """
        with self._lock:
            response = await read_fn(address+self._addr_offset, count=size, device_id=slave_id)
        if _is_read_ok(response):
            return decode_registers(
                self._client, response.registers, data_type, word_order=self._word_order, byte_order=self._byte_order
            )
        return None

    async def _read_bits(
        self, read_fn: Callable[..., Awaitable[Any]], slave_id: int, address: int, size: int,
        data_type: ModbusDataType, bit_rank: Optional[int]
    ) -> Any:
        """
        Reads coils or discrete inputs with the given pymodbus read function and decodes the value.
        """
        with self._lock:
            response = await read_fn(
                get_bit_address(address, self._addr_offset, bit_rank), count=max(size, 1), device_id=slave_id
            )
        if _is_read_ok(response):
            return decode_bits(response.bits, data_type)
        return None


class SGrModbusTCPClient(SGrModbusClient):
    """
    Implements a Modbus TCP client.
    """

    def __init__(self, ip: str, port: int, bit_order: BitOrder = BitOrder.BIG_ENDIAN, addr_offset: int = 0):
        super(SGrModbusTCPClient, self).__init__(
            bit_order,
            addr_offset,
            AsyncModbusTcpClient(
                host=ip,
                port=port,
                timeout=1.0,
                retries=0,
                reconnect_delay=1.0,
                reconnect_delay_max=30.0
            )
        )
        """
        Creates client.

        Parameters
        ----------
        ip : str
            The host to connect to (default 127.0.0.1)
        port : int
            The modbus port to connect to (default 502)
        bit_order : BitOrder
            The data byte or word order
        addr_offset : int
            The address offset
        """
        self._ip = ip
        self._port = port
        self._description = f'ModbusTCP on ip: {ip}'


class SGrModbusRTUClient(SGrModbusClient):
    def __init__(
        self, serial_port: str, parity: str, baudrate: int, bit_order: BitOrder = BitOrder.BIG_ENDIAN, addr_offset: int = 0
    ):
        super(SGrModbusRTUClient, self).__init__(
            bit_order,
            addr_offset,
            AsyncModbusSerialClient(
                port=serial_port,
                framer=FramerType.RTU,
                parity=parity,
                baudrate=baudrate
            )
        )
        """
        Creates client.

        Parameters
        ----------
        serial_port : str
            The serial port to connect to (e.g. COM1)
        parity : str
            The serial parity (e.g. EVEN)
        baudrate : int
            The serial baudrate (e.g. 19200)
        bit_order : BitOrder
            The data byte or word order
        addr_offset : int
            The address offset
        """
        self._serial_port = serial_port
        self._description = f'ModbusRTU on serial port: {serial_port}'
