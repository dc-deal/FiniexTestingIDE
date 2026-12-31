"""
Every model the API serves, found by walking the mounted routes rather than by listing them.

Two suites ask it: whether each served model can carry its fields' descriptions, and whether a field
key means one thing in all of them.
"""

import dataclasses
from typing import Iterator, List, Set, get_args, get_type_hints

from fastapi import FastAPI
from pydantic import BaseModel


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


def served_models(app: FastAPI) -> List[type]:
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
