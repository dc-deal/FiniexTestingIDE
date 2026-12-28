"""
In what the API serves, `origin` alone means who started a run (#582).

The word used to stand for four things — who started a run, where a configuration file lives, whether an
outage was injected, whose recording the data was — and a reader who had learned it in one place
carried the wrong meaning into the next. Every other meaning has a qualified name now; this test holds
the next field to it.
"""

import re
from typing import List, Set, Tuple

import pytest

from python.api.api_app import create_app

# The word's own meaning, and the one field still to be renamed
_MAY_SAY_ORIGIN: Set[Tuple[str, str]] = {
    ('RunHeader', 'origin'),
    ('DirectoryRow', 'origin'),
}
# Unqualified: the bare word, or the class and the evidence of a data origin without the `data_`
_UNQUALIFIED = re.compile(r'^origins?$|^origin_(class|evidence)')


@pytest.fixture(scope='module')
def schema() -> dict:
    """The served schema."""
    return create_app().openapi()


def _served_properties(schema: dict) -> List[Tuple[str, str]]:
    """
    Every (model, property) the API serves.

    Args:
        schema: The served schema

    Returns:
        The pairs
    """
    return [(name, prop) for name, model in schema['components']['schemas'].items()
            for prop in model.get('properties', {})]


def test_only_the_declared_fields_say_origin_alone(schema):
    served = _served_properties(schema)
    assert served, 'the walk found no property at all'
    found = {pair for pair in served if _UNQUALIFIED.match(pair[1])}
    assert found - _MAY_SAY_ORIGIN == set(), 'give the field a qualified name'
    assert _MAY_SAY_ORIGIN - found == set(), 'no longer served — take it out of the declaration'


def test_no_query_parameter_says_it_either(schema):
    names = [parameter['name'] for path in schema['paths'].values() for operation in path.values()
             for parameter in operation.get('parameters', [])]
    assert names, 'the walk found no parameter at all'
    assert [name for name in names if _UNQUALIFIED.match(name)] == []
