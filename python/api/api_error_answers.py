"""
FiniexTestingIDE - API Error Answers

Every answer that is not a success leaves the API in one shape, `{"error": …, "detail": …}`, whoever
raised it: a route, a store underneath it, the web framework in front of it. A route raises
`api_error(KIND, …)`; the conditions a route never sees are turned into a catalogue entry here. The
one answer that is not made here is a fault nobody names (`unhandled_fault_middleware.py`).
"""

from pathlib import PurePath
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from python.api.api_error_catalog import (
    ARTIFACT_UNREADABLE,
    INTERNAL_ERROR,
    INVALID_REQUEST,
    METHOD_NOT_ALLOWED,
    ROUTE_NOT_FOUND,
    STORE_INDEX_BUSY,
    api_error,
)
from python.framework.exceptions.api_errors import ApiException
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.exceptions.report_artifact_errors import ReportArtifactUnreadableError
from python.framework.logging.bootstrap_logger import get_global_logger

# What a busy index answer tells a client to wait before it asks again
STORE_INDEX_RETRY_AFTER_S = 5

# How much of a refused value its sentence repeats: enough to recognise what was sent
_REPEATED_VALUE_CHARS = 60


def register_error_answers(app: FastAPI) -> None:
    """
    Put every error the application can answer with into the one envelope.

    Args:
        app: The application
    """

    @app.exception_handler(ApiException)
    async def api_exception_handler(request: Request, exc: ApiException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={'error': exc.error, 'detail': exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(ReportArtifactUnreadableError)
    async def artifact_unreadable_handler(
        request: Request, exc: ReportArtifactUnreadableError,
    ) -> JSONResponse:
        # One answer for every route that reads a stored artifact: a record that no longer matches
        # its model is a known condition, never an unexplained server error. The full text quotes
        # the record and names its path: it stays in this server's log and is never served (#572)
        get_global_logger().warning(f'⚠️ {request.url.path} answered 409: {exc}')
        run_id = request.path_params.get('run_id')
        return await api_exception_handler(request, api_error(
            ARTIFACT_UNREADABLE, artifact=_name_in_run(exc, run_id),
            run=f" of run '{run_id}'" if run_id else '', cause=exc.get_served_cause()))

    @app.exception_handler(FileLockHeldError)
    async def store_index_busy_handler(request: Request, exc: FileLockHeldError) -> JSONResponse:
        # A store index another process held past the server's wait (#650). The holder's note names a
        # process and its command line: it stays in this server's log and is never served
        get_global_logger().warning(f'⚠️ {request.url.path} answered 503: {exc}')
        index = exc.path.stem.replace('_', ' ')
        return await api_exception_handler(request, api_error(
            STORE_INDEX_BUSY, headers={'Retry-After': str(STORE_INDEX_RETRY_AFTER_S)}, index=index))

    @app.exception_handler(RequestValidationError)
    async def invalid_request_handler(
        request: Request, exc: RequestValidationError,
    ) -> JSONResponse:
        return await api_exception_handler(request, api_error(
            INVALID_REQUEST, faults=' '.join(_fault_sentences(exc.errors()))))

    @app.exception_handler(HTTPException)
    async def framework_refusal_handler(request: Request, exc: HTTPException) -> JSONResponse:
        # The two refusals the framework makes before a route is reached. No route raises one of its
        # own, so any other status is a fault on this side
        if exc.status_code == ROUTE_NOT_FOUND.status:
            answer = api_error(ROUTE_NOT_FOUND, path=request.url.path)
        elif exc.status_code == METHOD_NOT_ALLOWED.status:
            answer = api_error(METHOD_NOT_ALLOWED, headers=exc.headers,
                               path=request.url.path, method=request.method)
        else:
            get_global_logger().error(
                f'❌ {request.url.path} answered 500: the framework raised {exc.status_code}: '
                f'{exc.detail}')
            answer = api_error(INTERNAL_ERROR)
        return await api_exception_handler(request, answer)


def _name_in_run(exc: ReportArtifactUnreadableError, run_id: Optional[str]) -> str:
    """
    The artifact as a reader may name it: its path inside the run's directory.

    A sealed day repeats its file names per day, so the bare name would not say which one it is.

    Args:
        exc: The unreadable artifact
        run_id: The run the request names, None where its route names none

    Returns:
        The path inside the run's directory, or the file name where the path does not hold the run
    """
    parts = PurePath(exc.path).parts
    if run_id not in parts:
        return exc.artifact
    return '/'.join(parts[parts.index(run_id) + 1:]) or exc.artifact


def _fault_sentences(faults: List[Dict[str, Any]]) -> List[str]:
    """
    What was wrong with a request, one sentence per fault.

    Args:
        faults: The framework's own description of each fault

    Returns:
        The sentences, each naming the parameter, what it takes and what was sent
    """
    sentences = []
    for fault in faults:
        parameter = f"'{fault['loc'][-1]}'"
        if fault['type'] == 'missing':
            sentences.append(f'{parameter} is required.')
            continue
        # 'Input should be a valid integer, unable to parse string as an integer'
        expected = fault['msg'].replace('Input should be', 'must be', 1).split(', unable to')[0]
        sent = str(fault.get('input'))
        if len(sent) > _REPEATED_VALUE_CHARS:
            sent = f'{sent[:_REPEATED_VALUE_CHARS]}…'
        sentences.append(f"{parameter} {expected}, got '{sent}'.")
    return sentences
