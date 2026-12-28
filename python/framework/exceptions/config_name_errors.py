"""
FiniexTestingIDE - Config Name Errors

AmbiguousConfigNameError: a reference to a configuration fits several files.
"""

from python.framework.exceptions.finiex_error import FiniexError


class AmbiguousConfigNameError(FiniexError, ValueError):
    """A reference to a configuration fits several files, and which one is meant is not decided."""
