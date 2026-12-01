"""
Tests that write-only data points are not read:
get_val() returns None, and get_values_async() of functional profiles and devices skips them.

The test EIDs have no write-only data points, so the data direction is changed in the parsed specification.
"""

import os
import re

import pytest

from sgr_specification.v0.generic import DataDirectionProduct

from sgr_commhandler.api.data_point_api import DataPoint
from sgr_commhandler.api.device_api import SGrBaseInterface
from sgr_commhandler.device_builder import DeviceBuilder

EID_BASE_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'eids')
INI_BASE_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'ini')


def _build_modbus() -> SGrBaseInterface:
    return DeviceBuilder().eid_path(
        os.path.join(EID_BASE_PATH, 'SGr_00_0016_dddd_ABB_B23_ModbusTCP_V0.4.xml')
    ).properties(dict(slave_id='1', tcp_address='127.0.0.1', tcp_port='502')).build()


def _build_rest() -> SGrBaseInterface:
    return DeviceBuilder().eid_path(
        os.path.join(EID_BASE_PATH, 'SGr_01_mmmm_dddd_Shelly_1PM_RestAPILocal_V0.1.xml')
    ).properties(dict(base_uri='http://127.0.0.1')).build()


def _build_messaging() -> SGrBaseInterface:
    return DeviceBuilder().eid_path(
        os.path.join(EID_BASE_PATH, 'SGr_XX_HiveMQ_MQTT_Cloud.xml')
    ).properties_path(os.path.join(INI_BASE_PATH, 'SGr_XX_HiveMQ_MQTT_Cloud.ini')).build()


def _build_contact() -> SGrBaseInterface:
    return DeviceBuilder().eid_path(os.path.join(EID_BASE_PATH, 'test_eid_contacts_V0.1.xml')).build()


def _build_generic() -> SGrBaseInterface:
    return DeviceBuilder().eid_path(os.path.join(EID_BASE_PATH, 'test_eid_generic_V0.1.xml')).build()


def _make_write_only(dp: DataPoint):
    dp_spec = dp.get_specification().data_point
    assert dp_spec is not None
    dp_spec.data_direction = DataDirectionProduct.W


def _first_data_point(device: SGrBaseInterface) -> DataPoint:
    return next(iter(device.get_data_points().values()))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'build_device',
    [_build_modbus, _build_rest, _build_messaging, _build_contact, _build_generic],
    ids=['modbus', 'rest', 'messaging', 'contact', 'generic'],
)
async def test_write_only_get_val_returns_none(build_device):
    # the device is not connected, so reading would fail if it were attempted
    device = build_device()
    dp = _first_data_point(device)
    _make_write_only(dp)

    assert dp.is_write_only()
    assert await dp.get_value_async() is None


@pytest.mark.asyncio
async def test_readable_data_point_is_not_write_only():
    dp = _first_data_point(_build_generic())
    assert not dp.is_write_only()


def _build_generic_with_two_constants() -> tuple[SGrBaseInterface, DataPoint, DataPoint]:
    """
    Builds the generic test device with a copy of its constant data point TestConst, named TestConst2.
    Constant data points are read without I/O (as strings), so get_values_async() works without a connection.
    """
    with open(os.path.join(EID_BASE_PATH, 'test_eid_generic_V0.1.xml'), encoding='utf-8') as eid_file:
        eid_xml = eid_file.read()
    match = re.search(r'<dataPointListElement>.*?</dataPointListElement>', eid_xml, re.DOTALL)
    assert match is not None and '<dataPointName>TestConst</dataPointName>' in match.group(0)
    copy = match.group(0).replace('<dataPointName>TestConst</dataPointName>', '<dataPointName>TestConst2</dataPointName>')
    eid_xml = eid_xml[:match.end()] + copy + eid_xml[match.end():]

    device = DeviceBuilder().eid(eid_xml).build()
    return device, device.get_data_point(('Test', 'TestConst')), device.get_data_point(('Test', 'TestConst2'))


@pytest.mark.asyncio
async def test_functional_profile_get_values_skips_write_only():
    device, write_only_dp, _ = _build_generic_with_two_constants()
    _make_write_only(write_only_dp)

    values = await device.get_functional_profile('Test').get_values_async()

    assert values == {'TestConst2': '1337'}


@pytest.mark.asyncio
async def test_device_get_values_skips_write_only():
    device, write_only_dp, _ = _build_generic_with_two_constants()
    _make_write_only(write_only_dp)

    values = await device.get_values_async()

    assert values == {('Test', 'TestConst2'): '1337'}
