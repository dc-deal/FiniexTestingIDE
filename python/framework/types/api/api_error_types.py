"""
FiniexTestingIDE - API Error Types

The shape of one entry in the API's error vocabulary — the catalog itself is
`python/api/api_error_catalog.py` — and the body every refusal is served in.
"""

from dataclasses import dataclass

from python.framework.types.served_model import ServedModel


@dataclass(frozen=True)
class ApiErrorKind:
    """
    One error the API can answer with: its HTTP status, its machine code and its sentence.

    The code is the CAUSE, never only the status — a consumer renders `run_not_completed` and
    `artifact_not_produced` differently, and a bare `not_found` gives it nothing to render.

    Args:
        status: HTTP status
        code: Machine-readable cause, carried as `error` in the body
        message: The sentence carried as `detail` — a `str.format` template whose placeholders
            the raising route fills
    """
    status: int
    code: str
    message: str


class ApiErrorResponse(ServedModel):
    """
    The body of every answer that is not a success.

    `error` is the cause a program branches on, from the closed vocabulary of the served document
    on errors; `detail` is the sentence for the person reading it.
    """
    error: str
    detail: str
