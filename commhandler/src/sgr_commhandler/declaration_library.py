"""
Provides a client for the declaration library's REST API.
"""

import json
import urllib.error
import urllib.request
from typing import Any


LIB_BASE_URL = 'https://library.smartgridready.ch'
"""The base URL of the library REST API."""

REQUEST_TIMEOUT = 10
"""The timeout of library requests, in seconds."""


def _get_text(url: str, accept: str) -> str:
    request = urllib.request.Request(url, headers={'Accept': accept})
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            status = response.status
            charset = response.headers.get_content_charset() or 'utf-8'
            body = response.read().decode(charset)
    except urllib.error.HTTPError as e:
        status = e.code
        body = ''
    if status == 200:
        return body
    raise Exception(f'request failed with status={status}')


def get_product_eid_xml(name: str) -> str:
    """
    Gets the XML data of a product EID.

    Parameters
    ----------
    name : str
        the EID name

    Returns
    -------
    str
        an XML string
    """
    return _get_text(f'{LIB_BASE_URL}/prodx/{name}', 'application/xml;charset=UTF-8')


def get_product_info(name: str) -> Any:
    """
    Gets information about a product EID.

    Parameters
    ----------
    name : str
        the EID name

    Returns
    -------
    str
        a JSON object
    """
    return json.loads(_get_text(f'{LIB_BASE_URL}/prods/{name}', 'application/json;charset=UTF-8'))
