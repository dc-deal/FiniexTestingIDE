"""
Directory API router — every configuration file that can start a run (#554).

The list the run index cannot give: what CAN run, next to what did. One row per scenario set or
AutoTrader profile, including files that never ran — `run_count: 0` is an answer, and a file being
edited that does not parse is a row with its reason rather than an error. Served from the
directory's cache (`ConfigDirectory`), refreshed at most every `FRESHNESS_S` unless `refresh` asks.

A read writes nothing but that cache. A row names its file by its path in the project (#674), the
operator's own folder names included; the absolute path never leaves the server, nor does the folder
of a file outside the project. A caller sees the configurations it holds a grant on.
"""

from fastapi import APIRouter, Query, Request

from python.api.api_error_catalog import CONFIG_FILE_NOT_FOUND, api_error
from python.api.api_route_documents import describes
from python.api.item_grant import permitted_names, require_item_grant
from python.framework.config_directory.config_directory import ConfigDirectory
from python.framework.types.api.directory_types import (
    DirectoryDetailResponse,
    DirectoryListResponse,
)

router = APIRouter()

# The surface a grant on a configuration names, as `api_app.ROUTER_SURFACES` mounts this router
_SURFACE = 'directory'


def _directory() -> ConfigDirectory:
    """The config directory at its configured location."""
    return ConfigDirectory()


@router.get('/directory', response_model=DirectoryListResponse,
            openapi_extra=describes('directory'))
def list_directory(
    request: Request,
    refresh: bool = Query(False, description='Walk the roots now instead of serving a directory '
                                             'refreshed within the last few seconds'),
) -> DirectoryListResponse:
    """
    Every configuration file that can start a run and the caller may see, newest-changed first.

    Args:
        request: Whose grants decide which rows are served
        refresh: Walk the configuration roots now

    Returns:
        One row per file, with its run figures
    """
    listing = _directory().list_configs(refresh=refresh)
    permitted = set(permitted_names(request, _SURFACE,
                                    [row.configuration_name for row in listing.rows]))
    rows = [row for row in listing.rows if row.configuration_name in permitted]
    return DirectoryListResponse(rows=rows, count=len(rows))


@router.get('/directory/entry', response_model=DirectoryDetailResponse,
            openapi_extra=describes('directory'))
def get_directory_entry(
    request: Request,
    configuration_name: str = Query(..., description='The configuration, named as the list names '
                                                     'it: its path in the project'),
) -> DirectoryDetailResponse:
    """
    One configuration file: its row, its scenarios and the runs started from it.

    Args:
        request: Whose grant on this configuration is checked
        configuration_name: Its name, exactly as the list gives it

    Returns:
        The detail
    """
    require_item_grant(request, _SURFACE, configuration_name)
    detail = _directory().detail(configuration_name)
    if detail is None:
        raise api_error(CONFIG_FILE_NOT_FOUND, configuration_name=configuration_name)
    return detail
