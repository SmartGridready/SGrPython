"""
Provides the HTTP/REST interface implementation.
"""

import json
import logging
import ssl
from typing import Any, Optional

import aiohttp
import certifi
from aiohttp import ClientConnectionError, ClientResponseError
from cachetools import TTLCache
from multidict import CIMultiDict
from sgr_specification.v0.product import (
    DeviceFrame,
)
from sgr_specification.v0.product import (
    RestApiDataPoint as RestApiDataPointSpec,
)
from sgr_specification.v0.product import (
    RestApiFunctionalProfile as RestApiFunctionalProfileSpec,
)
from sgr_specification.v0.product.rest_api_types import (
    RestApiServiceCall,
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
from sgr_commhandler.api.dynamic_parameter import (
    build_dynamic_parameter_substitutions
)
from sgr_commhandler.driver.rest.request import (
    RestRequest,
    RestResponse,
    build_rest_request
)
from sgr_commhandler.driver.rest.authentication import setup_authentication
from sgr_commhandler.driver.common import build_data_point
from sgr_commhandler.utils import response_query, value_util

logger = logging.getLogger(__name__)


def build_rest_data_point(
    data_point: RestApiDataPointSpec,
    functional_profile: RestApiFunctionalProfileSpec,
    interface: 'SGrRestInterface',
) -> DataPoint:
    """
    Builds a data point of a REST API interface.
    """
    return build_data_point(RestDataPoint(data_point, functional_profile, interface))


class RestDataPoint(DataPointProtocol[RestApiFunctionalProfileSpec, RestApiDataPointSpec]):
    """
    Implements a data point of a REST API interface.
    """

    def __init__(
        self,
        dp_spec: RestApiDataPointSpec,
        fp_spec: RestApiFunctionalProfileSpec,
        interface: 'SGrRestInterface',
    ):
        super(RestDataPoint, self).__init__(fp_spec, dp_spec)

        dp_config = self._dp_spec.rest_api_data_point_configuration
        if dp_config is None:
            raise Exception('REST service call configuration missing')

        # build_rest_request applies the defaults of missing request properties
        self._read_call: Optional[RestApiServiceCall] = (
            dp_config.rest_api_read_service_call[0] if dp_config.rest_api_read_service_call
            # old spec, for compatibility reasons
            else dp_config.rest_api_service_call
        )
        self._write_call: Optional[RestApiServiceCall] = (
            dp_config.rest_api_write_service_call[0] if dp_config.rest_api_write_service_call else None
        )
        if self._read_call is None and self._write_call is None:
            logger.warning(f'data point {self._fp_name}/{self._dp_name}: no REST service call configured')

        self._interface = interface

    async def get_val(self, parameters: Optional[dict[str, str]] = None, skip_cache: bool = False) -> Any:
        if self._read_call is None:
            raise Exception('No read call')

        substitutions = build_dynamic_parameter_substitutions(self._dynamic_parameters, parameters)

        request = build_rest_request(self._read_call, str(self._interface.base_url), substitutions)

        response = await self._interface.execute_request(request, skip_cache)
        if response.body is None:
            return None

        unit_conv_factor = self._unit_conversion_factor()
        ret_value = response_query.evaluate(
            self._read_call.response_query, response.body, unit_conv_factor, substitutions
        )
        if ret_value is not response_query.NO_RESULT:
            return ret_value

        # plain response
        ret_value = value_util.map_to_generic(response.body, self._read_call.value_mapping)
        return value_util.convert_to_dp_units(ret_value, unit_conv_factor)

    async def set_val(self, value: Any):
        if self._write_call is None:
            raise Exception('No write call')

        value = value_util.convert_to_device_units(value, self._unit_conversion_factor())
        value = value_util.map_to_device(value_util.to_device_string(value), self._write_call.value_mapping)
        # add value to substitutions
        substitutions = {
            'value': value
        }
        request = build_rest_request(self._write_call, str(self._interface.base_url), substitutions=substitutions)
        # TODO use response body
        await self._interface.execute_request(request, skip_cache=True)


class RestFunctionalProfile(FunctionalProfile[RestApiFunctionalProfileSpec]):
    """
    Implements a functional profile of a REST API interface.
    """

    def __init__(
        self,
        fp_spec: RestApiFunctionalProfileSpec,
        interface: 'SGrRestInterface',
    ):
        super(RestFunctionalProfile, self).__init__(fp_spec)
        self._interface = interface
        self._build_data_points(lambda dp: build_rest_data_point(dp, fp_spec, interface))


class SGrRestInterface(SGrBaseInterface):
    """
    Implements a REST API device interface.
    """

    def __init__(
        self, frame: DeviceFrame
    ):
        super(SGrRestInterface, self).__init__(frame)
        self._session = None
        self._cache = TTLCache(maxsize=100, ttl=5)

        if (
            self.device_frame.interface_list is not None
            and self.device_frame.interface_list.rest_api_interface is not None
        ):
            self._raw_interface = self.device_frame.interface_list.rest_api_interface
        else:
            raise Exception('No REST interface')
        desc = self._raw_interface.rest_api_interface_description
        if desc is None:
            raise Exception('No REST interface description')
        self.base_url = desc.rest_api_uri
        if self.base_url is None:
            raise Exception('Invalid base URL')
        ssl_verify = (desc.rest_api_verify_certificate.strip().lower() == 'true') if desc.rest_api_verify_certificate is not None else True
        if ssl_verify:
            ssl_context = ssl.create_default_context(cafile=certifi.where())
            self._connector = aiohttp.TCPConnector(ssl=ssl_context)
        else:
            self._connector = aiohttp.TCPConnector(verify_ssl=False)

        self._build_functional_profiles(self._raw_interface, lambda fp: RestFunctionalProfile(fp, self))

    def is_connected(self):
        return self._session is not None and not self._session.closed

    async def disconnect_async(self):
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def connect_async(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(connector=self._connector)
            await self.authenticate()

    async def authenticate(self):
        if self._session is not None:
            await setup_authentication(self._raw_interface, self._session)

    async def execute_request(
        self, request: RestRequest, skip_cache: bool
    ) -> RestResponse:
        try:
            if self._session is None:
                raise Exception('no connection to device established')

            cache_key = (frozenset(request.headers), request.url)
            if not skip_cache and cache_key in self._cache:
                return self._cache[cache_key]

            async with self._session.request(
                request.method,
                request.url,
                headers=request.headers,
                params=request.query_parameters,
                data=request.body
            ) as req:
                req.raise_for_status()  # Raises an HTTPError if the HTTP request returned an unsuccessful status code
                logger.debug(f'execute_request status: {req.status}')
                res_body = await req.text()

                res_headers = CIMultiDict()
                for name, value in req.headers.items():
                    res_headers.add(name, value)
                response = RestResponse(headers=res_headers, body=res_body)
                if not skip_cache:
                    self._cache[cache_key] = response
                return response

        except ClientResponseError as e:
            logger.error(f'HTTP error occurred: {e}')
            raise e
        except ClientConnectionError as e:
            logger.error(f'Connection error occurred: {e}')
            raise e
        except json.JSONDecodeError as e:
            logger.error(f'Failed to decode JSON: {e}')
            raise e
        except Exception as e:
            logger.error(f'An unexpected error occurred: {e}')
            raise e
