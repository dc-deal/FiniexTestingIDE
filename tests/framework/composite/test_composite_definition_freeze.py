"""
The composite definition frozen at a run's start (#615): never fatal, and what could be determined
is recorded — a store that refuses the write leaves the fingerprint and the key version, a
definition that cannot be loaded leaves nothing, and each failure is said in the run's log.
"""

from unittest.mock import MagicMock, patch

import pytest

from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.store.composite_definition_freeze import freeze_composite_definition
from python.framework.types.composite_types import CompositeDefinitionStamp, CompositeDocument
from python.framework.utils.composite_key_builder import KEY_VERSION

_STORE = 'python.framework.store.composite_definition_freeze.RunConfigStore'
_MANAGER = 'python.framework.store.composite_definition_freeze.CompositeDefinitionManager'


@pytest.mark.parametrize('document', list(CompositeDocument))
def test_a_frozen_definition_is_named_with_its_fingerprint_and_version(document):
    logger = MagicMock()
    store_class = MagicMock()
    store_class.return_value.register_document.return_value.config_id = 'a' * 64
    with patch(_STORE, store_class):
        stamp = freeze_composite_definition(document, logger, index_lock_wait_s=5.0)

    assert stamp.definition_id == 'a' * 64
    assert stamp.definition_fingerprint
    assert stamp.key_version == KEY_VERSION
    store_class.return_value.set_index_lock_wait_s.assert_called_once_with(5.0)
    store_class.return_value.note_run.assert_called_once_with('a' * 64)
    logger.warning.assert_not_called()


@pytest.mark.parametrize('error', [OSError('No space left on device'),
                                   FileLockHeldError('index held')])
def test_a_store_that_refuses_the_write_leaves_only_the_id_empty(error):
    logger = MagicMock()
    store_class = MagicMock()
    store_class.return_value.register_document.side_effect = error
    with patch(_STORE, store_class):
        stamp = freeze_composite_definition(CompositeDocument.SESSION, logger)

    assert stamp.definition_id is None
    assert stamp.definition_fingerprint
    assert stamp.key_version == KEY_VERSION
    logger.warning.assert_called_once()
    assert type(error).__name__ in logger.warning.call_args.args[0]


def test_a_definition_that_cannot_be_loaded_leaves_every_field_empty():
    logger = MagicMock()
    manager_class = MagicMock()
    manager_class.return_value.get_definition.side_effect = ValueError('unknown tier')
    with patch(_MANAGER, manager_class):
        stamp = freeze_composite_definition(CompositeDocument.SCENARIO, logger)

    assert stamp == CompositeDefinitionStamp()
    logger.warning.assert_called_once()
    assert 'ValueError: unknown tier' in logger.warning.call_args.args[0]
