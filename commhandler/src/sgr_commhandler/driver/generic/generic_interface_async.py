"""
Provides the generic interface implementation.
"""

import logging
from typing import Any, Optional

from sgr_specification.v0.generic import (
    DataDirectionProduct
)
from sgr_specification.v0.generic import (
    DataPointBase as GenericDataPointSpec,
)
from sgr_specification.v0.product import (
    DeviceFrame,
)
from sgr_specification.v0.product import (
    GenericFunctionalProfile as GenericFunctionalProfileSpec
)
from sgr_commhandler.api.data_point_api import (
    DataPoint,
    DataPointProtocol,
)
from sgr_commhandler.api.functional_profile_api import (
    FunctionalProfile
)
from sgr_commhandler.api.device_api import (
    SGrBaseInterface
)
from sgr_commhandler.driver.common import build_data_point

logger = logging.getLogger(__name__)


def build_generic_data_point(
    data_point: GenericDataPointSpec,
    functional_profile: GenericFunctionalProfileSpec,
    interface: 'SGrGenericInterface',
) -> DataPoint:
    """
    Builds a data point of a generic interface.
    """
    return build_data_point(GenericDataPoint(data_point, functional_profile, interface))


class GenericDataPoint(DataPointProtocol[GenericFunctionalProfileSpec, GenericDataPointSpec]):
    """
    Implements a data point of a generic interface.
    """

    def __init__(
        self,
        dp_spec: GenericDataPointSpec,
        fp_spec: GenericFunctionalProfileSpec,
        interface: 'SGrGenericInterface',
    ):
        super(GenericDataPoint, self).__init__(fp_spec, dp_spec)
        self._interface = interface

    async def get_val(self, parameters: Optional[dict[str, str]] = None, skip_cache: bool = False) -> Any:
        # supports at least constant DPs
        if (
            self._dp_spec.data_point is not None
            and self._dp_spec.data_point.data_direction
            is DataDirectionProduct.C
        ):
            return self._dp_spec.data_point.value
        raise Exception('Not supported')

    async def set_val(self, value: Any):
        raise Exception('Not supported')


class GenericFunctionalProfile(FunctionalProfile[GenericFunctionalProfileSpec]):
    """
    Implements a functional profile of a generic interface.
    """

    def __init__(
        self,
        fp_spec: GenericFunctionalProfileSpec,
        interface: 'SGrGenericInterface',
    ):
        super(GenericFunctionalProfile, self).__init__(fp_spec)
        self._interface = interface
        self._build_data_points(lambda dp: build_generic_data_point(dp, fp_spec, interface))


class SGrGenericInterface(SGrBaseInterface):
    """
    SmartGridready External Interface Class for Generic Protocols
    Actually has no communication protocol, just generic data
    """

    def __init__(
        self, frame: DeviceFrame
    ):
        super(SGrGenericInterface, self).__init__(frame)

        if (
            self.device_frame.interface_list is not None
            and self.device_frame.interface_list.generic_interface is not None
        ):
            self._raw_interface = self.device_frame.interface_list.generic_interface
        else:
            raise Exception('No generic interface')

        self._build_functional_profiles(self._raw_interface, lambda fp: GenericFunctionalProfile(fp, self))

    def is_connected(self):
        return False

    async def disconnect_async(self):
        pass

    async def connect_async(self):
        pass
