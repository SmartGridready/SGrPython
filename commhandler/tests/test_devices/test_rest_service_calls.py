"""
Tests the value mappings and the request body of REST service calls
against a local HTTP server that plays the device.
"""

import os
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from sgr_commhandler.device_builder import DeviceBuilder

EID_BASE_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), 'eids'
)
SHELLY_1PM_EID = 'SGr_01_mmmm_dddd_Shelly_1PM_RestAPILocal_V0.1.xml'

# Functional profile list with the data point Mode (read/write).
# The read and the write call have different value mappings, the write call sends the value in the request body.
_FUNCTIONAL_PROFILE_LIST = """<functionalProfileList>
  <functionalProfileListElement>
    <functionalProfile>
      <functionalProfileName>Test</functionalProfileName>
      <functionalProfileIdentification>
        <specificationOwnerIdentification>0</specificationOwnerIdentification>
        <functionalProfileCategory>Metering</functionalProfileCategory>
        <functionalProfileType>ActivePowerAC</functionalProfileType>
        <levelOfOperation>m</levelOfOperation>
        <versionNumber>
          <primaryVersionNumber>1</primaryVersionNumber>
          <secondaryVersionNumber>1</secondaryVersionNumber>
          <subReleaseVersionNumber>0</subReleaseVersionNumber>
        </versionNumber>
      </functionalProfileIdentification>
    </functionalProfile>
    <dataPointList>
      <dataPointListElement>
        <dataPoint>
          <dataPointName>Mode</dataPointName>
          <dataDirection>RW</dataDirection>
          <dataType><string /></dataType>
          <unit>NONE</unit>
        </dataPoint>
        <restApiDataPointConfiguration>
          <dataType>JSON_string</dataType>
          <restApiReadServiceCall>
            <requestMethod>GET</requestMethod>
            <requestPath>/mode</requestPath>
            <valueMapping>
              <mapping>
                <genericValue>ON</genericValue>
                <deviceValue>1</deviceValue>
              </mapping>
              <mapping>
                <genericValue>OFF</genericValue>
                <deviceValue>0</deviceValue>
              </mapping>
            </valueMapping>
          </restApiReadServiceCall>
          <restApiWriteServiceCall>
            <requestMethod>POST</requestMethod>
            <requestPath>/mode</requestPath>
            <requestBody>{"mode": "[[value]]"}</requestBody>
            <valueMapping>
              <mapping>
                <genericValue>ON</genericValue>
                <deviceValue>enable</deviceValue>
              </mapping>
              <mapping>
                <genericValue>OFF</genericValue>
                <deviceValue>disable</deviceValue>
              </mapping>
            </valueMapping>
          </restApiWriteServiceCall>
        </restApiDataPointConfiguration>
      </dataPointListElement>
    </dataPointList>
  </functionalProfileListElement>
</functionalProfileList>"""


def _eid() -> str:
    """
    Builds an EID from the Shelly EID, with the functional profiles of this test.
    """
    with open(os.path.join(EID_BASE_PATH, SHELLY_1PM_EID), encoding='utf-8') as eid_file:
        eid_xml = eid_file.read()
    start = eid_xml.index('<functionalProfileList>')
    end = eid_xml.index('</functionalProfileList>') + len('</functionalProfileList>')
    return eid_xml[:start] + _FUNCTIONAL_PROFILE_LIST + eid_xml[end:]


class _FakeDevice:
    """Plays the device: reports a mode, records the written request bodies."""

    def __init__(self, mode: str):
        self.mode = mode
        self.written: list[str] = []

    async def get_mode(self, request: web.Request) -> web.Response:
        return web.Response(text=self.mode, content_type='text/plain')

    async def post_mode(self, request: web.Request) -> web.Response:
        self.written.append(await request.text())
        return web.Response(text='ok', content_type='text/plain')


async def _run(fake: _FakeDevice, action) -> Any:
    app = web.Application()
    app.router.add_get('/mode', fake.get_mode)
    app.router.add_post('/mode', fake.post_mode)
    server = TestServer(app)
    await server.start_server()
    try:
        base_uri = f'http://{server.host}:{server.port}'
        device = DeviceBuilder().eid(_eid()).properties(dict(base_uri=base_uri)).build()
        await device.connect_async()
        try:
            return await action(device.get_data_point(('Test', 'Mode')))
        finally:
            await device.disconnect_async()
    finally:
        await server.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('device_value, expected', [('1', 'ON'), ('0', 'OFF'), ('2', '2')])
async def test_read_applies_value_mapping_of_read_call(device_value, expected):
    value = await _run(_FakeDevice(device_value), lambda dp: dp.get_value_async(skip_cache=True))

    assert value == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('value, device_value', [('ON', 'enable'), ('OFF', 'disable'), ('AUTO', 'AUTO')])
async def test_write_applies_value_mapping_of_write_call_and_sends_body(value, device_value):
    fake = _FakeDevice('1')
    await _run(fake, lambda dp: dp.set_value_async(value))

    assert fake.written == [f'{{"mode": "{device_value}"}}']


@pytest.mark.asyncio
@pytest.mark.parametrize('value, turn', [(True, 'on'), (False, 'off')])
async def test_write_boolean_with_value_mapping_shelly_eid(value, turn):
    # Shelly 1PM: the relay is switched with turn=on or turn=off, mapped from the generic values true and false
    turns: list[str] = []

    async def relay(request: web.Request) -> web.Response:
        turns.append(request.query.get('turn', ''))
        return web.json_response({'ison': value})

    app = web.Application()
    app.router.add_get('/relay/0', relay)
    server = TestServer(app)
    await server.start_server()
    try:
        with open(os.path.join(EID_BASE_PATH, SHELLY_1PM_EID), encoding='utf-8') as eid_file:
            eid_xml = eid_file.read()
        base_uri = f'http://{server.host}:{server.port}'
        device = DeviceBuilder().eid(eid_xml).properties(dict(base_uri=base_uri)).build()
        await device.connect_async()
        try:
            await device.get_data_point(('Relais', 'Relais')).set_value_async(value)
        finally:
            await device.disconnect_async()
    finally:
        await server.close()

    assert turns == [turn]
