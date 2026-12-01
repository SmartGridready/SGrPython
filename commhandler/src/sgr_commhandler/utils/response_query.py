"""
Provides the evaluation of response queries, used by the REST and messaging drivers.
"""

import json
import re
from typing import Any, Optional

import jmespath
import jsonata
import parsel
from sgr_specification.v0.generic import ResponseQuery, ResponseQueryType

from sgr_commhandler.utils import jmespath_mapping, template, value_util


NO_RESULT = object()
"""Returned by `evaluate` when there is no query or the query does not match the response."""


def evaluate(
    response_query: Optional[ResponseQuery],
    body: Any,
    unit_conv_factor: Optional[float] = None,
    substitutions: Optional[dict[str, str]] = None,
) -> Any:
    """
    Extracts a value from a response body using a response query,
    and converts it to the unit of the data point.

    Parameters
    ----------
    response_query : Optional[ResponseQuery]
        the response query of the data point
    body : Any
        the response body or message payload
    unit_conv_factor : Optional[float]
        the unit conversion multiplicator of the data point.
        It is not applied to JMESPath mappings, which only restructure the JSON.
    substitutions : Optional[dict[str, str]]
        dynamic parameters substituted into the query expression

    Returns
    -------
    Any
        the extracted value, or `NO_RESULT` if there is no query or a regular expression does not match
    """
    if response_query is None or response_query.query_type is None:
        return NO_RESULT

    query_type = response_query.query_type
    if query_type == ResponseQueryType.JMESPATH_MAPPING:
        # JMESPath mappings, only restructure the JSON, the values are not converted
        mappings = response_query.jmes_path_mappings.mapping if response_query.jmes_path_mappings is not None else []
        return jmespath_mapping.map_json_response(str(body), mappings)

    expression = template.substitute(response_query.query or '', substitutions or {})
    if query_type == ResponseQueryType.JMESPATH_EXPRESSION:
        value = jmespath.search(expression, json.loads(body))
    elif query_type == ResponseQueryType.REGULAR_EXPRESSION:
        match = re.match(expression, str(body))
        if match is None:
            return NO_RESULT
        value = match.group()
    elif query_type == ResponseQueryType.XPATH_EXPRESSION:
        value = parsel.Selector(str(body)).xpath(expression).get()
    elif query_type == ResponseQueryType.JSONATA_EXPRESSION:
        value = jsonata.Jsonata(expression).evaluate(json.loads(body))
    else:
        return NO_RESULT
    return value_util.convert_to_dp_units(value, unit_conv_factor)
