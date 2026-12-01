"""
Provides functions shared by all interface drivers.
"""

from sgr_commhandler.api.data_point_api import DataPoint, DataPointProtocol
from sgr_commhandler.validators import build_validator


def build_data_point(protocol: DataPointProtocol) -> DataPoint:
    """
    Builds a data point from a protocol-specific implementation,
    with a validator for the data type of the data point.

    Parameters
    ----------
    protocol : DataPointProtocol
        the protocol-specific data point implementation

    Returns
    -------
    DataPoint
        the data point
    """
    dp = protocol.get_specification().data_point
    return DataPoint(protocol, build_validator(dp.data_type if dp is not None else None))
