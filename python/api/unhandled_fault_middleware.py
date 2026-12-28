"""
FiniexTestingIDE - Unhandled Fault Middleware

A fault no handler names is answered in the API's own error envelope, and its traceback goes to the
server's log. An exception handler for `Exception` could not do that: Starlette runs it outside
every middleware, so the answer would carry neither the contract header nor the CORS headers, and a
browser client would see a network error instead of a cause. Added FIRST, which makes it the
innermost middleware, so everything around it still treats the answer like any other.
"""

import traceback

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from python.api.api_error_catalog import INTERNAL_ERROR, api_error
from python.framework.logging.bootstrap_logger import get_global_logger


class UnhandledFaultMiddleware:
    """Answer an exception nobody handled as `internal_error`, and log it."""

    def __init__(self, app: ASGIApp) -> None:
        """
        Wrap the application.

        Args:
            app: The wrapped ASGI application
        """
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """
        Pass the request on, and answer it here when an exception comes back.

        A response that has begun cannot be replaced: its status is already sent, so the fault is
        raised again and the server ends the connection.

        Args:
            scope: The ASGI connection scope
            receive: The ASGI receive channel
            send: The ASGI send channel
        """
        if scope['type'] != 'http':
            await self._app(scope, receive, send)
            return
        response_started = False

        async def note_the_start(message: Message) -> None:
            nonlocal response_started
            response_started = response_started or message['type'] == 'http.response.start'
            await send(message)

        try:
            await self._app(scope, receive, note_the_start)
        except Exception:
            if response_started:
                raise
            get_global_logger().error(
                f"❌ {scope['method']} {scope['path']} answered 500: an unhandled fault\n"
                f'{traceback.format_exc()}')
            fault = api_error(INTERNAL_ERROR)
            answer = JSONResponse(status_code=fault.status_code,
                                  content={'error': fault.error, 'detail': fault.detail})
            await answer(scope, receive, send)
