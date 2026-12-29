"""
A run's configuration as the API serves it (#674): the frozen document, with no absolute path in it.

A configuration names files — a strategy given as a file, the folder a session keeps its state in —
and one written with an absolute path would put this installation's directory layout on the wire.
Such a path is served the way the run header's are: relative to a repository the run recorded, else
as its file name. The frozen document is never changed, so its id stays the id of what the run
recorded, and a served path can differ from what that id was made over.

Only values are read, never keys: a key names a setting or an entry, and the document that says
which layer set each value is joined to this one by them.
"""

from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional

from python.framework.reporting.store.served_run_header import recorded_repository_roots
from python.framework.types.api.report_types import RunHeader
from python.framework.utils.served_path_utils import served_command_argument


def served_run_config(config: Dict[str, Any], header: Optional[RunHeader]) -> Dict[str, Any]:
    """
    A frozen configuration as it may leave the machine.

    Args:
        config: The configuration as it was frozen
        header: The run's header, whose code identity names the repositories; None where it cannot
            be read, and then an absolute path is served as its file name

    Returns:
        A copy with every absolute path in its values named without the machine's layout
    """
    roots = recorded_repository_roots(header.code_identity if header is not None else None)
    return {key: _served_value(value, roots) for key, value in config.items()}


def _served_value(value: Any, roots: List[PurePosixPath]) -> Any:
    """
    One value of a configuration as it may leave the machine, whatever it holds.

    Args:
        value: The value
        roots: The repositories to name a path relative to

    Returns:
        The served value; anything but an absolute path, alone or behind a `name=`, as it is
    """
    if isinstance(value, dict):
        return {key: _served_value(entry, roots) for key, entry in value.items()}
    if isinstance(value, list):
        return [_served_value(entry, roots) for entry in value]
    if isinstance(value, str):
        return served_command_argument(value, roots)
    return value
