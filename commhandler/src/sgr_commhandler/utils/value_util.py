"""
Provides data value manipulation functions.
"""

import logging
from enum import Enum
from math import ceil, floor
from typing import Any, Optional


logger = logging.getLogger(__name__)


class RoundingScheme(Enum):
    """
    Defines the kind of rounding method.
    """
    floor = "floor"
    ceil = "ceil"
    near = "Near"


def round_to_int(
    value: float, scheme: RoundingScheme = RoundingScheme.floor
) -> int:
    """
    Rounds a floating-point value to an integer, using a given rounding method.

    Parameters
    ----------
    value : float
        the floating-point value to round
    scheme : RoundingScheme
        the method of rounding, defaults to floor
    """
    if scheme == RoundingScheme.floor:
        return floor(value)
    elif scheme == RoundingScheme.ceil:
        return ceil(value)
    elif scheme == RoundingScheme.near:
        return round(value)
    else:
        logger.warning(f'tried rounding with a invalid scheme ({scheme}) using floor instead')
        return int(floor(value))


def convert_to_dp_units(value: Any, unit_conv_factor: Optional[float]) -> Any:
    """
    Converts a value read from a device to the unit of the data point.

    Parameters
    ----------
    value : Any
        the value read from the device
    unit_conv_factor : Optional[float]
        the unit conversion multiplicator of the data point, if it has one

    Returns
    -------
    Any
        the value multiplied by the factor, as float, if it is a number or a numeric string;
        otherwise (no factor, boolean, None, JSON object, text) the value as it is
    """
    if unit_conv_factor is None or isinstance(value, bool):
        return value
    try:
        return float(value) * unit_conv_factor
    except (TypeError, ValueError):
        return value


def convert_to_device_units(value: Any, unit_conv_factor: Optional[float]) -> Any:
    """
    Converts a data point value to the unit of the device.

    Parameters
    ----------
    value : Any
        the data point value
    unit_conv_factor : Optional[float]
        the unit conversion multiplicator of the data point, if it has one

    Returns
    -------
    Any
        the value divided by the factor, as float, or the value as it is if there is no factor
    """
    if unit_conv_factor is None:
        return value
    return float(value) / unit_conv_factor


def to_device_string(value: Any) -> str:
    """
    Converts a data point value to the text sent to a device.
    Booleans are written as 'true' and 'false', like in the EID (e.g. generic values of value mappings).

    Parameters
    ----------
    value : Any
        the data point value

    Returns
    -------
    str
        the value as text
    """
    if isinstance(value, bool):
        return 'true' if value else 'false'
    return str(value)


def map_to_generic(value: Any, value_mapping: Optional[Any]) -> Any:
    """
    Maps a device value to the generic value, using the value mapping of a data point.

    Parameters
    ----------
    value : Any
        the device value
    value_mapping : Optional[Any]
        the value mapping of the data point (with a list of `mapping` entries), if it has one

    Returns
    -------
    Any
        the generic value of the first matching entry, or the value as it is
    """
    if value_mapping is None:
        return value
    return next((m.generic_value for m in value_mapping.mapping if m.device_value == value), value)


def map_to_device(value: Any, value_mapping: Optional[Any]) -> Any:
    """
    Maps a generic value to the device value, using the value mapping of a data point.

    Parameters
    ----------
    value : Any
        the generic value
    value_mapping : Optional[Any]
        the value mapping of the data point (with a list of `mapping` entries), if it has one

    Returns
    -------
    Any
        the device value of the first matching entry, or the value as it is
    """
    if value_mapping is None:
        return value
    return next((m.device_value for m in value_mapping.mapping if m.generic_value == value), value)


def to_bool(value: Any) -> bool:
    """
    Converts a value to a boolean.

    Parameters
    ----------
    value : Any
        a bool, a number (0 is false, other numbers are true),
        or a string "true"/"false"/"1"/"0" (case-insensitive, surrounding whitespace ignored)

    Returns
    -------
    bool
        the boolean value

    Raises
    ------
    ValueError
        if the value cannot be converted to a boolean
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ('true', '1'):
            return True
        if text in ('false', '0'):
            return False
    raise ValueError(f'cannot convert {value!r} to boolean')
