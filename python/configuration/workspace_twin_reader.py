"""
Workspace twin reader (#674) — a shipped configuration file read with the operator's workspace copy
laid over it, in one place.

A configuration file the application ships may have a twin of the same name in the operator's
workspace. Reading both, leaving the twin out while the configuration is isolated (the test session:
the workspace must never decide a test's outcome), refusing broken JSON with the file's path, and
laying the twin over the shipped file happen here. What a missing shipped file means, and what is
logged after the merge, stay with each loader.
"""

import copy
import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from python.configuration.cascade.config_merge_walk import base_layer, deep_merge, merge_layer
from python.configuration.data_home import workspace_path
from python.framework.exceptions.config_file_errors import ConfigFileReadError
from python.framework.types.config_types.config_layer_types import ConfigLayer, WorkspaceTwinRead
from python.framework.utils.config_merge_utils import is_config_isolation_active


def read_with_workspace_twin(
    shipped_path: Path,
    layers: Optional[Tuple[ConfigLayer, ConfigLayer]] = None,
    twin_path: Optional[Path] = None,
    honours_isolation: bool = True,
    list_merge_keys: Optional[Dict[str, str]] = None,
    missing_shipped_reads_empty: bool = False,
) -> WorkspaceTwinRead:
    """
    Read a shipped configuration file and lay its workspace twin over it.

    Args:
        shipped_path: The shipped file
        layers: The shipped file's layer and the twin's, for a file that is a layer of a run's
            configuration; None for a file that is not — its twin is merged without a layer
        twin_path: The twin; the copy of the same name under the data home when omitted
        honours_isolation: False only for a loader that reads its twin in the test session too
        list_merge_keys: Maps list-field name → identifier key for element-wise merge
        missing_shipped_reads_empty: True where a missing shipped file reads as empty and the twin
            is still laid over it; otherwise a missing shipped file reads nothing further

    Returns:
        The read: both files as they hold them, the merge, which twin was read, the layers, and
        which of the two set each merged value
    """
    shipped = _read_json(shipped_path) if shipped_path.exists() else None
    if shipped is None and not missing_shipped_reads_empty:
        return WorkspaceTwinRead(shipped=None, override={}, merged={}, twin_path=None, layers=layers,
                                 value_layers=None if layers is None else {})
    base = shipped if shipped is not None else {}
    layered = None if layers is None else base_layer(base, layers[0], list_merge_keys=list_merge_keys)
    twin = twin_path if twin_path is not None else workspace_path(shipped_path.name)
    if not twin.exists() or (honours_isolation and is_config_isolation_active()):
        return WorkspaceTwinRead(shipped=shipped, override={}, merged=copy.deepcopy(base), twin_path=None,
                                 layers=layers, value_layers=None if layered is None else layered.value_layers)
    override = _read_json(twin)
    if layered is None:
        merged = deep_merge(base, override, list_merge_keys=list_merge_keys)
        return WorkspaceTwinRead(shipped=shipped, override=override, merged=merged, twin_path=twin, layers=None)
    merged_layers = merge_layer(layered, override, layers[1], list_merge_keys=list_merge_keys)
    return WorkspaceTwinRead(shipped=shipped, override=override, merged=merged_layers.values, twin_path=twin,
                             layers=layers, value_layers=merged_layers.value_layers,
                             replaced=merged_layers.replaced)


def _read_json(path: Path) -> Dict[str, Any]:
    """
    Read one configuration file.

    Args:
        path: The file

    Returns:
        Its content
    """
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except json.JSONDecodeError as error:
        raise ConfigFileReadError(
            f'Invalid JSON in {path}\n'
            f'Error: {error}\n'
            f'Fix the syntax or remove the file.'
        ) from error
    except OSError as error:
        raise ConfigFileReadError(f'Cannot read {path}\nError: {error}') from error
