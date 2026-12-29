"""
FiniexTestingIDE - Config Name Errors

AmbiguousConfigNameError: a reference to a configuration fits several files.
"""

from pathlib import Path
from typing import Sequence

from python.framework.exceptions.finiex_error import FiniexError


class AmbiguousConfigNameError(FiniexError, ValueError):
    """A reference to a configuration fits several files, and which one is meant is not decided."""

    def __init__(self, message: str, matches: Sequence[Path] = ()):
        """
        Args:
            message: The refusal, for the person who wrote the reference
            matches: The files it fits
        """
        super().__init__(message)
        self.matches = tuple(matches)
