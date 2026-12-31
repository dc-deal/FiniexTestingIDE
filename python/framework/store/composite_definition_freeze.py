"""
FiniexTestingIDE - Composite Definition Freeze

Keeps the composite definition a run's keys are made under, as it stands when the run starts (#615)
— one path for both pipelines, beside the rendered configuration (#547). The definition can be
edited between two runs, and a key made under one definition never reads alike under another; the
frozen copy is what a reader of an old run reads again to know which rules made its keys.
"""

from pathlib import Path
from typing import Optional

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.composite_definition_manager import CompositeDefinitionManager
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.composite_types import CompositeDefinitionStamp, CompositeDocument
from python.framework.types.run_config_types import RunConfigKind
from python.framework.utils.composite_key_builder import KEY_VERSION


def freeze_composite_definition(document: CompositeDocument, logger: AbstractLogger,
                                index_lock_wait_s: Optional[float] = None
                                ) -> CompositeDefinitionStamp:
    """
    Freeze the composite definition at a run's start, and name it for the run's header (#615).

    Never fatal: a definition that cannot be loaded or a store that cannot be written costs the
    record, not the run. What could be determined is still recorded — a store that refuses the
    write leaves the fingerprint and the key version, which come from the definition itself.

    Args:
        document: The run's own rendered document — a backtest's scenarios or a session's profile
        logger: The run's logger
        index_lock_wait_s: How long to wait for the store's index lock; the store's own default
            when None

    Returns:
        The id, the fingerprint and the key version, each None where it could not be determined
    """
    try:
        manager = CompositeDefinitionManager()
        definition = manager.get_definition().model_dump(mode='json')
        fingerprint = manager.get_fingerprint(document)
    except (OSError, ValueError, KeyError) as error:
        logger.warning(
            f'⚠️  The composite definition could not be loaded ({type(error).__name__}: {error})'
            f' — this run records no definition, so its keys cannot be made later either.')
        return CompositeDefinitionStamp()
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        if index_lock_wait_s is not None:
            store.set_index_lock_wait_s(index_lock_wait_s)
        entry = store.register_document(definition, RunConfigKind.COMPOSITE_DEFINITION)
        store.note_run(entry.config_id)
    except (OSError, ValueError, KeyError, FileLockHeldError) as error:
        logger.warning(
            f'⚠️  The composite definition could not be frozen ({type(error).__name__}: {error})'
            f' — the header names its fingerprint and key version, but no copy to read back.')
        return CompositeDefinitionStamp(definition_fingerprint=fingerprint, key_version=KEY_VERSION)
    logger.info(f'🧩 Composite definition frozen as composite_definition {entry.config_id[:12]} '
                f'(rules {fingerprint[:12]}, key version {KEY_VERSION})')
    return CompositeDefinitionStamp(definition_id=entry.config_id,
                                    definition_fingerprint=fingerprint, key_version=KEY_VERSION)
