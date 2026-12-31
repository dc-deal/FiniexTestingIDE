"""
FiniexTestingIDE - Report Artifact Errors
Raised when a persisted run artifact exists but cannot be read.
"""

from typing import Optional

from pydantic import ValidationError

from python.framework.exceptions.finiex_error import FiniexError

# Served causes more than one reader gives
WRITTEN_IN_ANOTHER_FORMAT = 'it was written in another format version than this server reads'
RECORDS_WITHOUT_HEADER = 'it holds records and no header line'
HEADER_OF_ANOTHER_STREAM = 'its header names another stream'
DOCUMENT_OF_ANOTHER_KIND = 'it is a document of another kind than the run names it as'
DOCUMENT_NOT_ITS_ID = 'its content is not what its id was made over'

# How many of the fields that do not match a served cause names
_NAMED_FIELDS = 5


class RenderedConfigMissingError(FiniexError):
    """
    A known run whose rendered configuration cannot be resolved (#674): it names none, being older
    than the record or having failed to freeze it, or the store no longer holds the document.
    """

    def __init__(self, run_id: str):
        """
        Args:
            run_id: The run
        """
        super().__init__(f"Run '{run_id}' has no rendered configuration that can be resolved")


class ReportArtifactUnreadableError(FiniexError):
    """
    A run artifact is present but does not match the model that reads it.

    The usual cause is age: the artifact was written before a model field changed shape, and
    the project keeps no compatibility layer for run output (§27) — artifacts are development
    output and are rewritten by every run. What must NOT happen is that this surfaces as an
    unexplained server error, so the read path names the condition instead of letting a
    validation failure escape.

    The message is for this project's own logs and consoles: it names the path and quotes the
    failure, and a parse failure quotes the record. What may leave the process is
    `get_served_cause()`.
    """

    def __init__(self, artifact: str, path: str, reason: str, served_cause: Optional[str] = None):
        """
        Args:
            artifact: The artifact's file name
            path: Where it was read from
            reason: The underlying parse failure
            served_cause: The failure in words that hold neither a path nor a stored value; None
                where the exception this one was raised from tells it
        """
        self.artifact = artifact
        self.path = path
        self.reason = reason
        self._served_cause = served_cause
        super().__init__(
            f"Run artifact '{artifact}' at {path} cannot be read with the current model — "
            f'it was most likely written by an older schema. A backtest can be run again; a '
            f"session's record cannot, and stays as it was written. "
            f'Cause: {reason}')

    def get_served_cause(self) -> str:
        """
        Why the artifact cannot be read, for a reader outside this process.

        Returns:
            The cause without a path and without a stored value
        """
        if self._served_cause is not None:
            return self._served_cause
        if isinstance(self.__cause__, ValidationError):
            return _fields_that_do_not_match(self.__cause__)
        # The parquet library raises an OSError for damaged content as well as for a failed read
        if isinstance(self.__cause__, OSError):
            return 'the file could not be read, or its content is damaged'
        return 'its content is damaged'


def _fields_that_do_not_match(error: ValidationError) -> str:
    """
    The fields a validation failure names, cut to the names the model itself declares.

    Only the first step of a location is certain to be one: further down a step may be the key of
    a stored mapping, and a field the model does not know is a name out of the record.

    Args:
        error: The validation failure

    Returns:
        The top-level fields that do not match, or that the record as a whole does not
    """
    fields = []
    for fault in error.errors(include_input=False, include_url=False):
        location = fault['loc']
        if not location or (len(location) == 1 and fault['type'] == 'extra_forbidden'):
            continue
        if location[0] not in fields:
            fields.append(location[0])
    if not fields:
        return 'it does not match the current model as a whole'
    return f"fields that do not match: {', '.join(str(field) for field in fields[:_NAMED_FIELDS])}"
