"""
Provides the Modbus interface implementation.
"""

import logging
import random
import string
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Union
from math import pow

from sgr_specification.v0.generic import Parity
from sgr_specification.v0.generic.base_types import DataTypeProduct
from sgr_specification.v0.product import (
    DeviceFrame,
)
from sgr_specification.v0.product import (
    ModbusDataPoint as ModbusDataPointSpec,
)
from sgr_specification.v0.product import (
    ModbusFunctionalProfile as ModbusFunctionalProfileSpec,
)
from sgr_specification.v0.product.modbus_types import (
    BitOrder,
    ModbusDataType,
    ModbusInterfaceDescription,
    ModbusInterfaceSelection,
    ModbusRtu,
    ModbusTcp,
    RegisterType,
)
from sgr_commhandler.api.data_point_api import (
    DataPoint,
    DataPointProtocol
)
from sgr_commhandler.api.functional_profile_api import (
    FunctionalProfile
)
from sgr_commhandler.api.device_api import (
    SGrBaseInterface
)
from sgr_commhandler.driver.modbus.modbus_client_async import (
    SGrModbusRTUClient,
    SGrModbusTCPClient,
)
from sgr_commhandler.driver.modbus.shared_client import (
    ModbusClientWrapper,
    register_shared_client,
    unregister_shared_client,
)
from sgr_commhandler.driver.modbus.modbus_helper import (
    check_bit_type,
    get_register_count,
    get_type_name,
    get_value_range,
    is_sized_by_registers,
)
from sgr_commhandler.utils import value_util
from sgr_commhandler.utils.value_util import RoundingScheme
from sgr_commhandler.validators import build_validator

logger = logging.getLogger(__name__)

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def get_rtu_slave_id(modbus_rtu: ModbusRtu) -> int:
    """
    Returns the selected slave address.

    Returns
    -------
    int
        the slave ID
    """
    if modbus_rtu.slave_addr is None:
        raise Exception('No RTU slave address configured')
    return int(modbus_rtu.slave_addr)


def get_tcp_slave_id(modbus_tcp: ModbusTcp) -> int:
    """
    Returns the selected slave address.

    Returns
    -------
    int
        the slave ID
    """
    if modbus_tcp.slave_id is None:
        raise Exception('No slave id configured')
    return int(modbus_tcp.slave_id)


def get_endian(modbus: ModbusInterfaceDescription) -> BitOrder:
    """
    Returns the byte or word order (endianness).

    Returns
    -------
    BitOrder
        the byte or word order
    """
    if modbus.bit_order is not None:
        return modbus.bit_order
    return BitOrder.BIG_ENDIAN


def get_address_offset(modbus: ModbusInterfaceDescription) -> int:
    """
    returns the address offset.
    is 0 by default and -1 when first register address is 1.
    """
    return -1 if modbus.first_register_address_is_one is not None and modbus.first_register_address_is_one else 0


def get_tcp_address(modbus_tcp: ModbusTcp) -> str:
    """
    returns the selected ip address.
    """
    if modbus_tcp.address is None:
        raise Exception('no modbus tcp address configured')
    return modbus_tcp.address


def get_tcp_port(modbus_tcp: ModbusTcp) -> int:
    """
    returns the selected ip port.
    """
    if modbus_tcp.port is None:
        raise Exception('no modbus tcp port configured')
    return int(modbus_tcp.port)


def get_rtu_serial_port(modbus_rtu: ModbusRtu) -> str:
    """
    returns the selected serial port.
    """
    if modbus_rtu.port_name is None:
        raise Exception('no modbus rtu port name configured')
    return modbus_rtu.port_name


def get_rtu_baudrate(modbus_rtu: ModbusRtu) -> int:
    """
    returns the selected baudrate.
    """
    if modbus_rtu.baud_rate_selected is None:
        raise Exception('no modbus rtu baud_rate_selected name configured')
    return int(modbus_rtu.baud_rate_selected)


def get_rtu_parity(modbus_rtu: ModbusRtu) -> str:
    """
    returns the parity.
    """
    parity = modbus_rtu.parity_selected
    if parity is None or parity == Parity.NONE.name:
        return 'N'
    elif parity == Parity.EVEN.name:
        return 'E'
    elif parity == Parity.ODD.name:
        return 'O'
    else:
        raise NotImplementedError


def build_modbus_data_point(
    data_point: ModbusDataPointSpec,
    functional_profile: ModbusFunctionalProfileSpec,
    interface: 'SGrModbusInterface',
) -> DataPoint:
    """
    Builds a data point of a Modbus interface.
    """

    protocol = ModbusDataPoint(data_point, functional_profile, interface)
    validator = build_validator(
        data_point.data_point.data_type if data_point.data_point is not None else None
    )
    return DataPoint(protocol, validator)


def is_integer_type(data_type: Union[DataTypeProduct, ModbusDataType, None]) -> bool:
    """
    Checks if a data type is an integer.

    Returns
    -------
    bool
        True if integer, False otherwise
    """

    if data_type is None:
        return False
    return any(
        (
            data_type.int8 is not None,
            data_type.int8_u is not None,
            data_type.int16 is not None,
            data_type.int16_u is not None,
            data_type.int32 is not None,
            data_type.int32_u is not None,
            data_type.int64 is not None,
            data_type.int64_u is not None,
        )
    )


def is_float_type(data_type: Union[DataTypeProduct, ModbusDataType, None]) -> bool:
    """
    Checks if a data type is a floating point value.

    Returns
    -------
    bool
        True if integer, False otherwise
    """

    if data_type is None:
        return False
    return data_type.float32 is not None or data_type.float64 is not None


class ModbusDataPoint(DataPointProtocol[ModbusFunctionalProfileSpec, ModbusDataPointSpec]):
    """
    Implements a data point of a Modbus interface.
    """

    def __init__(
        self,
        dp_spec: ModbusDataPointSpec,
        fp_spec: ModbusFunctionalProfileSpec,
        interface: 'SGrModbusInterface',
    ):
        super(ModbusDataPoint, self).__init__(fp_spec, dp_spec)
        self._interface = interface

        self._address: int = -1
        if (
            self._dp_spec.modbus_data_point_configuration is not None
            and self._dp_spec.modbus_data_point_configuration.address is not None
        ):
            self._address = (
                self._dp_spec.modbus_data_point_configuration.address
            )

        self._data_type: ModbusDataType
        if (
            self._dp_spec.modbus_data_point_configuration is not None
            and self._dp_spec.modbus_data_point_configuration.modbus_data_type is not None
        ):
            self._data_type = (
                self._dp_spec.modbus_data_point_configuration.modbus_data_type
            )
        else:
            raise ValueError('Modbus data type not defined')

        self._size = 0
        if (
            self._dp_spec.modbus_data_point_configuration is not None
            and self._dp_spec.modbus_data_point_configuration.number_of_registers is not None
        ):
            self._size = self._dp_spec.modbus_data_point_configuration.number_of_registers

        self._register_type: RegisterType
        if (
            self._dp_spec.modbus_data_point_configuration is not None
            and self._dp_spec.modbus_data_point_configuration.register_type is not None
        ):
            self._register_type = (
                self._dp_spec.modbus_data_point_configuration.register_type
            )
        else:
            raise ValueError('Modbus register type not defined')

        # the number of registers must match the data type, except for strings
        needed_registers = get_register_count(self._data_type)
        if (
            self._register_type in (RegisterType.HOLD_REGISTER, RegisterType.INPUT_REGISTER)
            and needed_registers is not None
            and self._size != needed_registers
        ):
            if self._size < needed_registers:
                logger.warning(
                    f'data point {self._fp_name}/{self._dp_name}: numberOfRegisters is {self._size}, '
                    f'but Modbus type {get_type_name(self._data_type)} needs {needed_registers}; '
                    f'reading {needed_registers} registers'
                )
                self._size = needed_registers
            else:
                logger.warning(
                    f'data point {self._fp_name}/{self._dp_name}: numberOfRegisters is {self._size}, '
                    f'but Modbus type {get_type_name(self._data_type)} needs {needed_registers}; '
                    f'using the first {needed_registers} registers'
                )
        self._bit_rank: Optional[int] = self._dp_spec.modbus_data_point_configuration.bit_rank
        if self._register_type in (RegisterType.COIL, RegisterType.DISCRETE_INPUT):
            try:
                check_bit_type(self._data_type)
            except ValueError as e:
                logger.warning(f'data point {self._fp_name}/{self._dp_name}: {e}; reading and writing will fail')
        if is_sized_by_registers(self._data_type) and self._size not in (1, 2, 4):
            logger.warning(
                f'data point {self._fp_name}/{self._dp_name}: numberOfRegisters is {self._size}, '
                f'but Modbus type {get_type_name(self._data_type)} needs 1, 2 or 4 registers; '
                f'reading and writing will fail'
            )

    def _dp_data_type(self) -> Optional[DataTypeProduct]:
        return self._dp_spec.data_point.data_type if self._dp_spec.data_point is not None else None

    def _is_boolean(self) -> bool:
        dp_type = self._dp_data_type()
        return self._data_type.boolean is not None or (dp_type is not None and dp_type.boolean is not None)

    def _is_enum(self) -> bool:
        dp_type = self._dp_data_type()
        return self._data_type.enum is not None or (dp_type is not None and dp_type.enum is not None)

    def _is_bitmap(self) -> bool:
        dp_type = self._dp_data_type()
        return self._data_type.bitmap is not None or (dp_type is not None and dp_type.bitmap is not None)

    def _is_date_time(self) -> bool:
        dp_type = self._dp_data_type()
        return self._data_type.date_time is not None or (dp_type is not None and dp_type.date_time is not None)

    def _enum_mapping(self) -> tuple[list[tuple[str, int]], Optional[int]]:
        """
        Gets the (literal, ordinal) pairs and the hex mask of the enum.
        A Modbus enum defines the device ordinals, otherwise the enum of the data point.
        """
        dp_type = self._dp_data_type()
        enum_spec = self._data_type.enum if self._data_type.enum is not None else (
            dp_type.enum if dp_type is not None else None
        )
        if enum_spec is None:
            return [], None
        entries = [
            (e.literal, e.ordinal) for e in enum_spec.enum_entry if e.literal is not None and e.ordinal is not None
        ]
        mask = int.from_bytes(enum_spec.hex_mask, 'big') if enum_spec.hex_mask else None
        return entries, mask

    def _bitmap_mapping(self) -> list[tuple[str, int]]:
        """
        Gets the (literal, mask) pairs of the bitmap.
        A Modbus bitmap defines the device masks, otherwise the bitmap of the data point.
        """
        dp_type = self._dp_data_type()
        bitmap_spec = self._data_type.bitmap if self._data_type.bitmap is not None else (
            dp_type.bitmap if dp_type is not None else None
        )
        if bitmap_spec is None:
            return []
        return [
            (e.literal, int.from_bytes(e.hex_mask, 'big'))
            for e in bitmap_spec.bitmap_entry if e.literal is not None and e.hex_mask is not None
        ]

    def _date_time_unit(self) -> timedelta:
        """
        Gets the epoch unit of date/time values: milliseconds for 64-bit types, seconds otherwise.
        """
        if any((
            self._data_type.int64 is not None,
            self._data_type.int64_u is not None,
            self._data_type.date_time is not None,
        )):
            return timedelta(milliseconds=1)
        return timedelta(seconds=1)

    def _encode_enum(self, value: Any) -> int:
        if not isinstance(value, str):
            raise ValueError(
                f'enum data point {self._fp_name}/{self._dp_name} needs a literal (string), got {value!r}'
            )
        entries, _ = self._enum_mapping()
        ordinal = next((o for (lit, o) in entries if lit == value), None)
        if ordinal is None:
            raise ValueError(f'enum data point {self._fp_name}/{self._dp_name} has no literal {value!r}')
        return ordinal

    def _decode_enum(self, value: Any) -> str:
        entries, mask = self._enum_mapping()
        ordinal = int(value)
        if mask is not None:
            ordinal &= mask
        literal = next((lit for (lit, o) in entries if o == ordinal), None)
        if literal is None:
            raise ValueError(
                f'enum data point {self._fp_name}/{self._dp_name} has no literal for value {ordinal}'
            )
        return literal

    def _encode_bitmap(self, value: Any) -> int:
        if not isinstance(value, dict):
            raise ValueError(
                f'bitmap data point {self._fp_name}/{self._dp_name} needs a dict of literals, got {value!r}'
            )
        masks = dict(self._bitmap_mapping())
        unknown = [str(literal) for literal in value if literal not in masks]
        if unknown:
            raise ValueError(
                f'bitmap data point {self._fp_name}/{self._dp_name} has no literal(s) {", ".join(unknown)}'
            )
        result = 0
        for (literal, bit_value) in value.items():
            if value_util.to_bool(bit_value):
                result |= masks[literal]
        return result

    def _decode_bitmap(self, value: Any) -> dict[str, bool]:
        register_value = int(value)
        return {literal: (register_value & mask) != 0 for (literal, mask) in self._bitmap_mapping()}

    def _encode_date_time(self, value: Any) -> int:
        if not isinstance(value, datetime):
            raise ValueError(
                f'dateTime data point {self._fp_name}/{self._dp_name} needs a datetime, got {value!r}'
            )
        if value.tzinfo is None:
            # naive date/time values are taken as UTC
            value = value.replace(tzinfo=timezone.utc)
        return (value - _EPOCH) // self._date_time_unit()

    def _decode_date_time(self, value: Any) -> datetime:
        return _EPOCH + int(value) * self._date_time_unit()

    async def set_val(self, value: Any):
        if self._is_enum():
            value = self._encode_enum(value)
        elif self._is_bitmap():
            value = self._encode_bitmap(value)
        elif self._is_date_time():
            value = self._encode_date_time(value)
        else:
            value = self._to_device_number(value)

        # check that the value fits into the modbus type
        value_range = get_value_range(self._data_type, self._size)
        if (
            value_range is not None
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
            and not (value_range[0] <= value <= value_range[1])
        ):
            raise ValueError(
                f'value {value} of data point {self._fp_name}/{self._dp_name} is out of range '
                f'[{value_range[0]}, {value_range[1]}] of Modbus type {get_type_name(self._data_type)}'
            )

        return await self._interface.write_data(
            self._register_type, self._address, self._data_type, value, size=self._size, bit_rank=self._bit_rank
        )

    def _to_device_number(self, value: Any) -> Any:
        """
        Converts a number to the device value: unit conversion, scaling, and rounding for integer registers.
        """
        # convert to device units
        unit_conv_factor = self._dp_spec.data_point.unit_conversion_multiplicator if (
            self._dp_spec.data_point is not None
            and self._dp_spec.data_point.unit_conversion_multiplicator is not None
        ) else None
        if unit_conv_factor is not None:
            value = float(value) / unit_conv_factor

        # scaling
        scaling_factor = self._dp_spec.modbus_attributes.scaling_factor if (
            self._dp_spec.modbus_attributes is not None
            and self._dp_spec.modbus_attributes.scaling_factor is not None
        ) else None
        if scaling_factor is not None:
            sf = (scaling_factor.multiplicator if scaling_factor.multiplicator is not None else 1) * (pow(10, scaling_factor.powerof10) if scaling_factor.powerof10 is not None else 1)
            value = float(value) / sf

        # round to the nearest int if the modbus type is int, e.g. after scaling or unit conversion
        if is_integer_type(self._data_type) and not isinstance(value, int):
            value = value_util.round_to_int(float(value), RoundingScheme.near)
        return value

    async def get_val(self, parameters: Optional[dict[str, str]] = None, skip_cache: bool = False) -> Any:
        # TODO implement skip_cache
        ret_value = await self._interface.read_data(
            self._register_type, self._address, self._size, self._data_type, bit_rank=self._bit_rank
        )

        if self._is_boolean():
            return value_util.to_bool(ret_value)
        if self._is_enum():
            return self._decode_enum(ret_value)
        if self._is_bitmap():
            return self._decode_bitmap(ret_value)
        if self._is_date_time():
            return self._decode_date_time(ret_value)

        # scaling
        scaling_factor = self._dp_spec.modbus_attributes.scaling_factor if (
            self._dp_spec.modbus_attributes is not None
            and self._dp_spec.modbus_attributes.scaling_factor is not None
        ) else None
        if scaling_factor is not None:
            sf = (scaling_factor.multiplicator if scaling_factor.multiplicator is not None else 1) * (pow(10, scaling_factor.powerof10) if scaling_factor.powerof10 is not None else 1)
            ret_value = float(ret_value) * sf

        # convert to DP units
        unit_conv_factor = self._dp_spec.data_point.unit_conversion_multiplicator if (
            self._dp_spec.data_point is not None
            and self._dp_spec.data_point.unit_conversion_multiplicator is not None
        ) else None
        if unit_conv_factor is not None:
            ret_value = float(ret_value) * unit_conv_factor

        # round to the nearest int if DP type is int, e.g. after scaling or unit conversion
        if is_integer_type(
            self._dp_spec.data_point.data_type
            if self._dp_spec.data_point is not None else None
        ) and isinstance(ret_value, float):
            ret_value = value_util.round_to_int(ret_value, RoundingScheme.near)

        return ret_value


class ModbusFunctionalProfile(FunctionalProfile[ModbusFunctionalProfileSpec]):
    """
    Implements a functional profile of a Modbus interface.
    """

    def __init__(
        self,
        fp_spec: ModbusFunctionalProfileSpec,
        interface: 'SGrModbusInterface',
    ):
        super(ModbusFunctionalProfile, self).__init__(fp_spec)
        self._interface = interface
        dps = [
            build_modbus_data_point(dp, self._fp_spec, self._interface)
            for dp in (
                self._fp_spec.data_point_list.data_point_list_element
                if self._fp_spec.data_point_list is not None else []
            )
        ]
        self._data_points = {dp.name(): dp for dp in dps}

    def get_data_points(self) -> dict[tuple[str, str], DataPoint]:
        return self._data_points


class SGrModbusInterface(SGrBaseInterface):
    """
    Implements a Modbus device interface.
    """

    def __init__(
        self,
        frame: DeviceFrame,
        sharedRTU: bool = False,
    ):
        super(SGrModbusInterface, self).__init__(frame)
        self._client_wrapper: ModbusClientWrapper = None  # type: ignore
        if (
            self.device_frame.interface_list is None
            or self.device_frame.interface_list.modbus_interface is None
            or self.device_frame.interface_list.modbus_interface.modbus_interface_description
            is None
        ):
            raise Exception('Modbus interface is undefined')

        if self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_rtu is not None:
            self.slave_id = get_rtu_slave_id(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_rtu
            )
            self.serial_port = get_rtu_serial_port(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_rtu
            )
            self.baudrate = get_rtu_baudrate(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_rtu
            )
            self.parity = get_rtu_parity(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_rtu
            )
        elif self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_tcp is not None:
            self.slave_id = get_tcp_slave_id(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_tcp
            )
            self.ip_address = get_tcp_address(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_tcp
            )
            self.ip_port = get_tcp_port(
                self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_tcp
            )
        else:
            raise Exception('not Modbus RTU or TCP!')

        self.bit_order = get_endian(
            self.device_frame.interface_list.modbus_interface.modbus_interface_description
        )

        self.address_offset = get_address_offset(
            self.device_frame.interface_list.modbus_interface.modbus_interface_description
        )

        # build functional profiles
        fps = [
            ModbusFunctionalProfile(fp, self)
            for fp in (
                self.device_frame.interface_list.modbus_interface.functional_profile_list.functional_profile_list_element
                if self.device_frame.interface_list.modbus_interface.functional_profile_list is not None else []
            )
        ]
        self.functional_profiles = {fp.name(): fp for fp in fps}

        # unique string used in combination with shared Modbus client
        self._device_id = ''.join(random.choices(string.ascii_letters, k=8))
        if (
            self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_interface_selection
            == ModbusInterfaceSelection.TCPIP
        ):
            self._client_wrapper = ModbusClientWrapper(
                '',
                SGrModbusTCPClient(
                    self.ip_address, self.ip_port, bit_order=self.bit_order, addr_offset=self.address_offset
                ),
                shared=False,
            )
        elif (
            self.device_frame.interface_list.modbus_interface.modbus_interface_description.modbus_interface_selection
            == ModbusInterfaceSelection.RTU
        ):
            if sharedRTU:
                logger.debug('using shared RTU client')
                self._client_wrapper = register_shared_client(
                    self.serial_port,
                    self.parity,
                    self.baudrate,
                    device_id=self._device_id,
                )
            else:
                self._client_wrapper = ModbusClientWrapper(
                    '',
                    SGrModbusRTUClient(
                        self.serial_port,
                        self.parity,
                        self.baudrate,
                        bit_order=self.bit_order,
                        addr_offset=self.address_offset
                    ),
                    shared=False,
                )
        else:
            raise Exception('Unsupported Modbus interface type')

    def __del__(self):
        if self._client_wrapper is not None and self._client_wrapper.shared:
            unregister_shared_client(
                self.serial_port, device_id=self._device_id
            )

    def is_connected(self) -> bool:
        return self._client_wrapper.is_connected(self._device_id)

    async def connect_async(self):
        await self._client_wrapper.connect_async(self._device_id)

    async def disconnect_async(self):
        await self._client_wrapper.disconnect_async(self._device_id)

    async def read_data(
        self,
        reg_type: RegisterType,
        address: int,
        size: int,
        data_type: ModbusDataType,
        bit_rank: Optional[int] = None,
    ) -> Any:
        """
        Reads data from the given Modbus address(es).
        The bit rank is used for coils and discrete inputs (bit address = address x 16 + bit rank).
        """
        slave_id = self.slave_id
        if reg_type == RegisterType.INPUT_REGISTER:
            return await self._client_wrapper.client.read_input_registers(
                slave_id, address, size, data_type
            )
        elif reg_type == RegisterType.HOLD_REGISTER:
            return await self._client_wrapper.client.read_holding_registers(
                slave_id, address, size, data_type
            )
        elif reg_type == RegisterType.COIL:
            return await self._client_wrapper.client.read_coils(
                slave_id, address, size, data_type, bit_rank
            )
        elif reg_type == RegisterType.DISCRETE_INPUT:
            return await self._client_wrapper.client.read_discrete_inputs(
                slave_id, address, size, data_type, bit_rank
            )
        else:
            raise Exception(f'cannot read from register type {reg_type}')

    async def write_data(
        self,
        reg_type: RegisterType,
        address: int,
        data_type: ModbusDataType,
        value: Any,
        size: Optional[int] = None,
        bit_rank: Optional[int] = None,
    ):
        """
        Writes data to the given Modbus address(es).
        The number of registers (size) defines the size of enum and bitmap types.
        The bit rank is used for coils (bit address = address x 16 + bit rank).
        """
        slave_id = self.slave_id
        if reg_type == RegisterType.HOLD_REGISTER:
            await self._client_wrapper.client.write_holding_registers(
                slave_id, address, data_type, value, size
            )
        elif reg_type == RegisterType.COIL:
            await self._client_wrapper.client.write_coils(
                slave_id, address, data_type, value, bit_rank
            )
        else:
            raise Exception(f'cannot write to register type {reg_type}')

    def set_slave_id(self, slave_id: int):
        self.slave_id = slave_id
