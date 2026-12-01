import pytest
from sgr_specification.v0.generic import ResponseQuery, ResponseQueryType
from sgr_specification.v0.generic.base_types import JmespathMapping, JmespathMappingRecord

from sgr_commhandler.utils import response_query

"""
Test the evaluation of response queries.
"""

_JSON_BODY = '{"power": 3000, "name": "pump"}'
_XML_BODY = '<status><power>3000</power></status>'


def _query(query_type: ResponseQueryType, query: str) -> ResponseQuery:
    return ResponseQuery(query_type=query_type, query=query)


@pytest.mark.parametrize(
    'query, body',
    [
        (_query(ResponseQueryType.JMESPATH_EXPRESSION, 'power'), _JSON_BODY),
        (_query(ResponseQueryType.JSONATA_EXPRESSION, 'power'), _JSON_BODY),
        (_query(ResponseQueryType.XPATH_EXPRESSION, '//power/text()'), _XML_BODY),
        (_query(ResponseQueryType.REGULAR_EXPRESSION, r'\d+'), '3000 W'),
    ],
)
def test_evaluate_converts_to_dp_units(query, body):
    assert response_query.evaluate(query, body, 0.001) == pytest.approx(3.0)


def test_evaluate_without_factor():
    query = _query(ResponseQueryType.JMESPATH_EXPRESSION, 'power')
    assert response_query.evaluate(query, _JSON_BODY) == 3000


def test_evaluate_non_numeric_value_is_not_converted():
    query = _query(ResponseQueryType.JMESPATH_EXPRESSION, 'name')
    assert response_query.evaluate(query, _JSON_BODY, 0.001) == 'pump'


def test_evaluate_substitutes_dynamic_parameters():
    query = _query(ResponseQueryType.JMESPATH_EXPRESSION, '[[field]]')
    assert response_query.evaluate(query, _JSON_BODY, None, {'field': 'name'}) == 'pump'


def test_evaluate_jmespath_mapping_is_not_converted():
    query = ResponseQuery(
        query_type=ResponseQueryType.JMESPATH_MAPPING,
        jmes_path_mappings=JmespathMapping(mapping=[JmespathMappingRecord(from_value='[*].power', to='[*].value')]),
    )
    assert response_query.evaluate(query, '[{"power": 3000}]', 0.001) == [{'value': 3000}]


def test_evaluate_no_result():
    assert response_query.evaluate(None, _JSON_BODY) is response_query.NO_RESULT
    assert response_query.evaluate(ResponseQuery(), _JSON_BODY) is response_query.NO_RESULT
    regex = _query(ResponseQueryType.REGULAR_EXPRESSION, r'\d+')
    assert response_query.evaluate(regex, 'n/a') is response_query.NO_RESULT
