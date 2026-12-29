"""
FiniexTestingIDE - Config Conflict Errors

ConfigConflictError: a configuration file holds something no run accepts, named by its kind.
"""

from python.framework.exceptions.finiex_error import FiniexError
from python.framework.types.config_directory_types import ConfigConflictId


class ConfigConflictError(FiniexError, ValueError):
    """A configuration file is refused, and `conflict_id` says for which kind of reason."""

    def __init__(self, conflict_id: ConfigConflictId, message: str):
        """
        Args:
            conflict_id: The kind of conflict
            message: What is wrong and where, for the person who wrote the file
        """
        super().__init__(message)
        self.conflict_id = conflict_id
