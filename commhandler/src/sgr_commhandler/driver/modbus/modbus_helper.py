import dataclasses
from typing import Any, Literal, Optional, TypeAlias
from pymodbus.client import AsyncModbusTcpClient, AsyncModbusSerialClient
from pymodbus.client.mixin import ModbusClientMixin
from sgr_specification.v0.product.modbus_types import ModbusBoolean, ModbusDataType

from sgr_commhandler.utils import value_util

AnyModbusClient: TypeAlias = AsyncModbusSerialClient | AsyncModbusTcpClient

FLOAT32_MAX = 3.4028234663852886e38
"""The largest finite value of a 32-bit floating-point number."""

_VALUE_RANGES: dict[str, tuple[float, float]] = {
    'int8': (-2**7, 2**7 - 1),
    'int8_u': (0, 2**8 - 1),
    'int16': (-2**15, 2**15 - 1),
    'int16_u': (0, 2**16 - 1),
    'int32': (-2**31, 2**31 - 1),
    'int32_u': (0, 2**32 - 1),
    'int64': (-2**63, 2**63 - 1),
    'int64_u': (0, 2**64 - 1),
    'float32': (-FLOAT32_MAX, FLOAT32_MAX),
    'date_time': (-2**63, 2**63 - 1),
}

_UNSIGNED_BY_REGISTER_COUNT: dict[int, ModbusClientMixin.DATATYPE] = {
    1: ModbusClientMixin.DATATYPE.UINT16,
    2: ModbusClientMixin.DATATYPE.UINT32,
    4: ModbusClientMixin.DATATYPE.UINT64,
}


def get_type_name(modbus_type: ModbusDataType) -> str:
    """
    Gets the name of the Modbus data type that is set, e.g. 'int16_u'.
    """
    for f in dataclasses.fields(modbus_type):
        if getattr(modbus_type, f.name) is not None:
            return f.name
    return 'undefined'


def is_sized_by_registers(modbus_type: ModbusDataType) -> bool:
    """
    Checks if the size of a Modbus data type is given by the number of registers (enum and bitmap).
    """
    return modbus_type.enum is not None or modbus_type.bitmap is not None


def get_value_range(modbus_type: ModbusDataType, register_count: Optional[int] = None) -> Optional[tuple[float, float]]:
    """
    Gets the range of values a Modbus data type can hold.

    Parameters
    ----------
    modbus_type : ModbusDataType
        the Modbus data type
    register_count : Optional[int]
        the number of registers, which defines the size of enum and bitmap types

    Returns
    -------
    Optional[tuple[float, float]]
        the lowest and highest value, None if the type has no numeric range
    """
    if is_sized_by_registers(modbus_type):
        if register_count not in _UNSIGNED_BY_REGISTER_COUNT:
            return None
        return (0, 2**(16 * register_count) - 1)
    return _VALUE_RANGES.get(get_type_name(modbus_type))


def get_register_count(modbus_type: ModbusDataType) -> Optional[int]:
    """
    Gets the number of registers a Modbus data type needs.

    Returns
    -------
    Optional[int]
        the number of registers, None for strings and enum/bitmap types (variable length), and unsupported types
    """
    if modbus_type.string is not None or is_sized_by_registers(modbus_type):
        return None
    try:
        return get_data_type(modbus_type).value[1]
    except ValueError:
        return None


def decode_registers(client: AnyModbusClient,
                     registers: list[int], data_type: ModbusDataType,
                     word_order: Literal['big', 'little'] = 'big', byte_order: Literal['big', 'little'] = 'big') -> Any:
    # use only the registers the data type needs, otherwise pymodbus returns a list of values
    count = get_register_count(data_type)
    if count is not None and len(registers) > count:
        registers = registers[:count]
    if byte_order == 'little':
        for i in range(0, len(registers)):
            registers[i] = change_byte_order(registers[i])
    value = client.convert_from_registers(
        registers, data_type=get_data_type(data_type, len(registers)), word_order=word_order
    )
    if data_type.int8 is not None or data_type.int8_u is not None:
        # the value is in the low byte, the high byte is ignored
        low_byte = int(value) & 0xFF
        return low_byte - 0x100 if data_type.int8 is not None and low_byte >= 0x80 else low_byte
    if data_type.boolean is not None:
        return decode_boolean(int(value), data_type.boolean)
    return value


def encode_registers(client: AnyModbusClient,
                     value: Any, data_type: ModbusDataType,
                     word_order: Literal['big', 'little'] = 'big', byte_order: Literal['big', 'little'] = 'big',
                     register_count: Optional[int] = None) -> list[int]:
    if data_type.boolean is not None:
        value = encode_boolean(value_util.to_bool(value), data_type.boolean)
    # int8 is written as int16 (sign-extended), int8U as uint16
    registers = client.convert_to_registers(
        value, data_type=get_data_type(data_type, register_count), word_order=word_order
    )
    if byte_order == 'little':
        for i in range(0, len(registers)):
            registers[i] = change_byte_order(registers[i])
    return registers


def check_bit_type(data_type: ModbusDataType):
    """
    Checks that a Modbus data type can be used on coils and discrete inputs.

    Raises
    ------
    ValueError
        if the data type is not boolean
    """
    if data_type.boolean is None:
        raise ValueError(
            f'Modbus type {get_type_name(data_type)} is not supported on coils and discrete inputs, only boolean'
        )


def decode_bits(bits: list[bool], data_type: ModbusDataType) -> bool:
    """
    Converts coils or discrete inputs to a value. Only boolean is supported, using the first bit.
    """
    check_bit_type(data_type)
    if len(bits) == 0:
        raise ValueError('no coil or discrete input value received')
    return bool(bits[0])


def encode_bit(value: Any, data_type: ModbusDataType) -> bool:
    """
    Converts a value to a coil value. Only boolean is supported.
    """
    check_bit_type(data_type)
    return value_util.to_bool(value)


def get_bit_address(address: int, addr_offset: int, bit_rank: Optional[int]) -> int:
    """
    Gets the protocol address of a coil or discrete input.

    Parameters
    ----------
    address : int
        the address from the EID
    addr_offset : int
        the address offset, -1 if the first register address is 1, 0 otherwise
    bit_rank : Optional[int]
        the bit rank from the EID; if given, the address is a register address and the
        bit address is register address x 16 + bit rank

    Returns
    -------
    int
        the protocol address of the bit
    """
    if bit_rank is None:
        return address + addr_offset
    return (address + addr_offset) * 16 + bit_rank


def decode_boolean(register: int, modbus_boolean: ModbusBoolean) -> bool:
    """
    Converts a register value to a boolean, using the optional trueValue and falseValue of the EID.

    - falseValue defined: any value other than falseValue is true
    - only trueValue defined: only trueValue is true
    - none defined: any value other than 0 is true
    """
    if modbus_boolean.false_value is not None:
        return register != modbus_boolean.false_value
    if modbus_boolean.true_value is not None:
        return register == modbus_boolean.true_value
    return register != 0


def encode_boolean(value: bool, modbus_boolean: ModbusBoolean) -> int:
    """
    Converts a boolean to a register value, using the optional trueValue and falseValue of the EID.

    - true: trueValue if defined, otherwise 1, or 0 if falseValue is 1
    - false: falseValue if defined, otherwise 0, or 1 if trueValue is 0
    """
    if value:
        if modbus_boolean.true_value is not None:
            return modbus_boolean.true_value
        return 0 if modbus_boolean.false_value == 1 else 1
    if modbus_boolean.false_value is not None:
        return modbus_boolean.false_value
    return 1 if modbus_boolean.true_value == 0 else 0


def change_byte_order(word: int) -> int:
    # pymodbus delivers register values as uint16 (0..65535)
    if word < 0 or word > 65535:
        raise Exception(f'value {word} out of bounds')
    lb = word & 0xFF
    hb = word >> 8 & 0xFF
    return lb << 8 | hb


def registers_as_hex(registers: list[int]) -> str:
    registers_str = map(lambda rr: f'{rr:04x}', registers)
    return str.join(' ', registers_str)


def get_data_type(modbus_type: ModbusDataType, register_count: Optional[int] = None) -> ModbusClientMixin.DATATYPE:
    """
    Gets the pymodbus data type of a Modbus data type.

    Parameters
    ----------
    modbus_type : ModbusDataType
        the Modbus data type
    register_count : Optional[int]
        the number of registers, which defines the size of enum and bitmap types (1, 2 or 4)

    Raises
    ------
    ValueError
        if the data type is not supported, or the number of registers does not fit an enum or bitmap type
    """
    if is_sized_by_registers(modbus_type):
        if register_count not in _UNSIGNED_BY_REGISTER_COUNT:
            raise ValueError(
                f'Modbus type {get_type_name(modbus_type)} needs 1, 2 or 4 registers, got {register_count} registers'
            )
        return _UNSIGNED_BY_REGISTER_COUNT[register_count]
    if modbus_type.int8 is not None:
        return ModbusClientMixin.DATATYPE.INT16
    elif modbus_type.int8_u is not None:
        return ModbusClientMixin.DATATYPE.UINT16
    elif modbus_type.int16 is not None:
        return ModbusClientMixin.DATATYPE.INT16
    elif modbus_type.int16_u is not None:
        return ModbusClientMixin.DATATYPE.UINT16
    elif modbus_type.int32 is not None:
        return ModbusClientMixin.DATATYPE.INT32
    elif modbus_type.int32_u is not None:
        return ModbusClientMixin.DATATYPE.UINT32
    elif modbus_type.int64 is not None:
        return ModbusClientMixin.DATATYPE.INT64
    elif modbus_type.int64_u is not None:
        return ModbusClientMixin.DATATYPE.UINT64
    elif modbus_type.float32 is not None:
        return ModbusClientMixin.DATATYPE.FLOAT32
    elif modbus_type.float64 is not None:
        return ModbusClientMixin.DATATYPE.FLOAT64
    elif modbus_type.boolean is not None:
        return ModbusClientMixin.DATATYPE.UINT16
    elif modbus_type.string is not None:
        return ModbusClientMixin.DATATYPE.STRING
    elif modbus_type.date_time is not None:
        # epoch milliseconds, as in SGrJava
        return ModbusClientMixin.DATATYPE.INT64
    else:
        raise ValueError("No supported modbus data type")
