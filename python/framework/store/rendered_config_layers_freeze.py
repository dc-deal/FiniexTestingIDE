"""
FiniexTestingIDE - Rendered Configuration Layers Freeze

Keeps which configuration layer set each value of a run's rendered configuration (#674), as a
document of its own beside the rendered one (#547) — one path for both pipelines. The rendered
document stays exactly what the run ran with, so its id and every composite key read from it never
move with where a value came from; the layers document names the rendered document it describes, so
the two pair without the header.
"""

from pathlib import Path
from typing import Any, Dict, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.config_types.config_layer_types import ValueLayers
from python.framework.types.run_config_types import RunConfigKind


def layers_document(layers: ValueLayers, rendered_config_id: str) -> Dict[str, Any]:
    """
    The frozen form of a rendered document's layers: a tree with the rendered document's shape and
    the layer of each value at its leaf, so one path reaches a value there and its layer here. An
    atomic key is one leaf. A map that names a value and another one under it is refused — the leaf
    rule of the merge makes that impossible, and a tree could not hold both.

    Args:
        layers: Which layer set each value, by its path in the rendered document
        rendered_config_id: The id of the rendered document the layers describe

    Returns:
        The document, JSON-serialisable
    """
    tree: Dict[str, Any] = {}
    for path in sorted(layers):
        node = tree
        for depth, key in enumerate(path[:-1]):
            node = node.setdefault(key, {})
            if not isinstance(node, dict):
                raise ValueError(f'the layer map names {".".join(path[:depth + 1])} and a value under it')
        if path[-1] in node:
            raise ValueError(f'the layer map names {".".join(path)} and a value under it')
        node[path[-1]] = layers[path].value
    return {
        'kind': RunConfigKind.RENDERED_CONFIG_LAYERS.value,
        'describes': rendered_config_id,
        'layers': tree,
    }


def freeze_rendered_config_layers(
    layers: Optional[ValueLayers],
    rendered_config_id: str,
    logger: AbstractLogger,
    index_lock_wait_s: Optional[float] = None,
) -> Optional[str]:
    """
    Freeze a run's rendered configuration layers at its start, and name them for the run's header.

    Never fatal: a map that cannot be frozen costs the record, not the run. Nothing is frozen without
    the rendered document it describes — a layers document whose rendered document no reader can open
    would name the layer of values nobody can see.

    Args:
        layers: Which layer set each value of the rendered document; None where the map could not be
            built, which its builder has reported
        rendered_config_id: The id of the frozen rendered document; empty where it was not frozen
        logger: The run's logger
        index_lock_wait_s: How long to wait for the store's index lock; the store's own default
            when None

    Returns:
        The registered id; None where nothing was frozen
    """
    if layers is None or not rendered_config_id:
        return None
    try:
        document = layers_document(layers, rendered_config_id)
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        if index_lock_wait_s is not None:
            store.set_index_lock_wait_s(index_lock_wait_s)
        entry = store.register_document(document, RunConfigKind.RENDERED_CONFIG_LAYERS)
        store.note_run(entry.config_id)
    except (OSError, ValueError, KeyError, FileLockHeldError) as error:
        logger.warning(
            f'⚠️  Which layer set each value of the rendered configuration was not frozen '
            f'({type(error).__name__}: {error}) — the header names the rendered configuration '
            f'{rendered_config_id[:12]}, but not where its values came from; the run is not affected.')
        return None
    logger.info(f'🗂️ Rendered configuration layers frozen as '
                f'{RunConfigKind.RENDERED_CONFIG_LAYERS.value} {entry.config_id[:12]} ({len(layers)} values)')
    return entry.config_id
