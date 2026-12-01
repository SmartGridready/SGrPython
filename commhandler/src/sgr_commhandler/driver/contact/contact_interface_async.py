"""
Provides the digital contact interface implementation.
"""

import logging
from typing import Any, Optional

from sgr_specification.v0.generic import (
    DataPointBase as ContactDataPointSpec,
)
from sgr_specification.v0.product import (
    ContactFunctionalProfile as ContactFunctionalProfileSpec,
)
from sgr_specification.v0.product import (
    DeviceFrame,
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


def build_contact_data_point(
    data_point: ContactDataPointSpec,
    functional_profile: ContactFunctionalProfileSpec,
    interface: 'SGrContactInterface',
) -> DataPoint:
    """
    Builds a data point of a contact interface.
    """
    return build_data_point(ContactDataPoint(data_point, functional_profile, interface))


class ContactDataPoint(DataPointProtocol[ContactFunctionalProfileSpec, ContactDataPointSpec]):
    """
    Implements a data point of a contact interface.
    """

    def __init__(
        self,
        dp_spec: ContactDataPointSpec,
        fp_spec: ContactFunctionalProfileSpec,
        interface: 'SGrContactInterface',
    ):
        super(ContactDataPoint, self).__init__(fp_spec, dp_spec)
        self._interface = interface

    async def get_val(self, parameters: Optional[dict[str, str]] = None, skip_cache: bool = False) -> Any:
        raise Exception('Not implemented')

    async def set_val(self, value: Any):
        raise Exception('Not implemented')


class ContactFunctionalProfile(FunctionalProfile[ContactFunctionalProfileSpec]):
    """
    Implements a functional profile of a contact interface.
    """

    def __init__(
        self,
        fp_spec: ContactFunctionalProfileSpec,
        interface: 'SGrContactInterface',
    ):
        super(ContactFunctionalProfile, self).__init__(fp_spec)
        self._interface = interface
        self._build_data_points(lambda dp: build_contact_data_point(dp, fp_spec, interface))


class SGrContactInterface(SGrBaseInterface):
    """
    SmartGridready External Interface Class for Contact Protocols
    Note: we do not implement a complete driver here, because it is very application-dependent!
    """

    def __init__(
        self, frame: DeviceFrame
    ):
        super(SGrContactInterface, self).__init__(frame)

        if (
            self.device_frame.interface_list is not None
            and self.device_frame.interface_list.contact_interface is not None
        ):
            self._raw_interface = self.device_frame.interface_list.contact_interface
        else:
            raise Exception('No contact interface')
        desc = self._raw_interface.contact_interface_description
        if desc is None:
            raise Exception('No contact interface description')

        # TODO configure interface
        self.number_of_contacts = desc.number_of_contacts
        self.contact_stabilization_time = desc.contact_stabilisation_time_ms

        self._build_functional_profiles(self._raw_interface, lambda fp: ContactFunctionalProfile(fp, self))

    def is_connected(self):
        return False

    async def disconnect_async(self):
        # TODO implement after "driver"
        pass

    async def connect_async(self):
        # TODO implement after "driver"
        pass
