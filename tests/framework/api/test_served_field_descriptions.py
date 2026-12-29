"""
A field's description stands on the field, and every model the API serves can carry one.

A comment beside a field reaches a reader of this repository and nobody else. The same sentence as a
docstring under the field reaches the schema — but only where the class carries the setting that reads
it, and a nested model without it stays silent while the report around it speaks. So the SETTING is a
gate, on every model a route hands out. How many fields carry a sentence is a MEASUREMENT, printed and
never judged: a threshold on a set that starts almost empty would only be switched off.
"""

import dataclasses
import re
from collections import Counter
from typing import Dict, Iterator, List, Set, get_args, get_type_hints

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from python.api.api_app import create_app
from python.framework.types.served_model import ServedModel

# The one module served without the base, by decision and not by oversight: the configuration
# directory's rows take it together with the spelling of their absent values (#582). Once they do,
# the exception fails below and goes.
_WITHOUT_THE_BASE = 'python.framework.types.api.directory_types'


def _response_models(app: FastAPI) -> Iterator[object]:
    """
    What the mounted routes declare as their answers, refusals included.

    Args:
        app: The application

    Returns:
        The declared response annotations
    """
    pending = list(app.routes)
    while pending:
        route = pending.pop()
        # An included router stands in `app.routes` as one wrapper that keeps the real one on
        # `original_router`; its routes are not in the flat list.
        nested = getattr(route, 'routes', None) or getattr(
            getattr(route, 'original_router', None), 'routes', None)
        if nested:
            pending.extend(nested)
            continue
        yield getattr(route, 'response_model', None)
        for answer in getattr(route, 'responses', {}).values():
            yield answer.get('model')


def _models_reached_from(annotation: object, reached: Set[type]) -> None:
    """
    Collect every model an annotation holds, nested ones included.

    Args:
        annotation: A response annotation or a field's
        reached: The models found so far, extended in place
    """
    for argument in get_args(annotation):
        _models_reached_from(argument, reached)
    if not isinstance(annotation, type) or annotation in reached:
        return
    if issubclass(annotation, BaseModel):
        reached.add(annotation)
        for field in annotation.model_fields.values():
            _models_reached_from(field.annotation, reached)
        for computed in annotation.model_computed_fields.values():
            _models_reached_from(computed.return_type, reached)
    elif dataclasses.is_dataclass(annotation):
        for held in get_type_hints(annotation).values():
            _models_reached_from(held, reached)


def _served_models(app: FastAPI) -> List[type]:
    """
    Every Pydantic model the application serves, directly or inside another.

    Args:
        app: The application

    Returns:
        The models, by name
    """
    reached: Set[type] = set()
    for annotation in _response_models(app):
        _models_reached_from(annotation, reached)
    return sorted(reached, key=lambda model: model.__name__)


APP = create_app()
SERVED_MODELS = _served_models(APP)
HELD_MODELS = [model for model in SERVED_MODELS if model.__module__ != _WITHOUT_THE_BASE]
SCHEMAS: Dict[str, dict] = APP.openapi()['components']['schemas']


class TestEveryServedModelReadsItsDocstrings:
    """The gate: a model without the base drops its fields' sentences and nothing says so."""

    def test_the_walk_finds_every_model_of_the_schema(self):
        """Held against the schema, so a walk that comes back short cannot pass the cases below."""
        with_fields = {name for name, schema in SCHEMAS.items() if 'properties' in schema}
        assert with_fields
        assert with_fields <= {model.__name__ for model in SERVED_MODELS}

    @pytest.mark.parametrize('model', HELD_MODELS, ids=lambda model: model.__name__)
    def test_it_inherits_the_base(self, model):
        assert issubclass(model, ServedModel), (
            f'{model.__name__} ({model.__module__}) is served and inherits no ServedModel, so a '
            f'docstring under one of its fields never reaches a consumer')
        assert model.model_config.get('use_attribute_docstrings') is True

    @pytest.mark.parametrize('model', HELD_MODELS, ids=lambda model: model.__name__)
    def test_its_bases_read_theirs(self, model):
        """A field inherited from a base without the setting stays undescribed in every subclass."""
        silent = [base.__name__ for base in model.__mro__
                  if issubclass(base, BaseModel) and base is not BaseModel
                  and not issubclass(base, ServedModel)]
        assert not silent

    def test_the_exception_is_still_needed(self):
        left = [model.__name__ for model in SERVED_MODELS
                if model.__module__ == _WITHOUT_THE_BASE and not issubclass(model, ServedModel)]
        assert left, f'every model of {_WITHOUT_THE_BASE} inherits ServedModel — remove the exception'


class _Inner(ServedModel):
    """A model that is only ever served inside another."""

    spread_cost: float = 0.0
    """What crossing the spread cost."""


class _Outer(_Inner):
    """A response with a field of its own, an inherited one and a nested model."""

    parts: List[_Inner] = []
    """The parts it is made of."""

    silent: int = 0      # a comment stays in the repository


class TestADocstringReachesTheSchema:
    """The mechanism itself, over a real route rather than over `model_json_schema()`."""

    def test_on_the_own_the_inherited_and_the_nested_field(self):
        app = FastAPI()

        @app.get('/probe', response_model=_Outer)
        def probe() -> _Outer:
            return _Outer()

        schemas = TestClient(app).get('/openapi.json').json()['components']['schemas']
        outer = schemas['_Outer']['properties']
        assert outer['parts']['description'] == 'The parts it is made of.'
        assert outer['spread_cost']['description'] == 'What crossing the spread cost.'
        assert schemas['_Inner']['properties']['spread_cost']['description'] == (
            'What crossing the spread cost.')
        assert 'description' not in outer['silent']


def test_how_many_served_fields_carry_a_description():
    """
    The measurement, without a threshold: read it with `pytest <this file> -s -k how_many` — the
    suite runner shows no output of a passing test.

    It counts the PROPERTIES of the served schema, not the fields in the source: an inherited field
    counts once per model that serves it, and a field of a model no route serves not at all. The last
    column is what stands only in an `Args:` line of its class: it reaches the schema as part of the
    class's text, where no consumer finds it by the field.
    """
    home = {model.__name__: model.__module__.rsplit('.', 1)[-1] for model in SERVED_MODELS}
    served: Counter = Counter()
    described: Counter = Counter()
    in_the_class_only: Counter = Counter()
    for name, schema in SCHEMAS.items():
        _, _, class_lines = schema.get('description', '').partition('Args:')
        for field_name, declared in schema.get('properties', {}).items():
            served[home[name]] += 1
            described[home[name]] += 'description' in declared
            in_the_class_only[home[name]] += 'description' not in declared and bool(
                re.search(rf'^\s*{field_name}:', class_lines, re.MULTILINE))
    assert served.total()
    print(f'\nserved field descriptions: {described.total()} of {served.total()} schema properties, '
          f'{in_the_class_only.total()} more only in the text of their class')
    for module in sorted(served):
        print(f'  {module:<32} {described[module]:>5} of {served[module]:<5}'
              f'{in_the_class_only[module]:>5}')
