"""
FiniexTestingIDE — Grants On A Thing Named By A Query Parameter

The shared auth package reads what a route addresses from its first path parameter. A configuration
is named by its path in the project (#674), and slashes do not survive a path segment through every
proxy, so its route takes the name as a query parameter — which the package cannot see: it holds
such a route to the surface alone. The name half of the grant is therefore checked here, against the
same registry and answered in the same words.
"""

from typing import List

from fastapi import Request

from python.api.api_auth_setup import auth_exception
from python.framework.logging.bootstrap_logger import get_global_logger


def require_item_grant(request: Request, surface: str, name: str) -> None:
    """
    Refuse a caller that does not hold the grant on one named thing.

    Called BEFORE the thing is looked up, so a refusal says nothing about whether it exists.

    Args:
        request: The request being answered
        surface: The router's surface
        name: What the request names
    """
    consumer = getattr(request.state, 'consumer', None)
    if consumer is None:
        # Gating is off, as in the package's own check: nobody is there to hold a grant
        return
    registry = request.app.state.token_registry
    grant = f'{surface}:{name}'
    if not registry.may(consumer, grant):
        # As the package logs its own refusals. Quoted, because the name is the caller's own text
        get_global_logger().warning(f'[AUTH] {consumer} denied {grant!r}')
        raise auth_exception(403, 'forbidden',
                             f'token {consumer!r} does not hold {grant!r} · holds: '
                             f'{registry.grants_of(consumer)}')


def permitted_names(request: Request, surface: str, names: List[str]) -> List[str]:
    """
    The part of a list its caller may see.

    Args:
        request: The request being answered
        surface: The router's surface
        names: What the list holds

    Returns:
        The names the caller holds a grant on; all of them while gating is off
    """
    consumer = getattr(request.state, 'consumer', None)
    if consumer is None:
        return names
    return request.app.state.token_registry.permitted(consumer, surface, names)
