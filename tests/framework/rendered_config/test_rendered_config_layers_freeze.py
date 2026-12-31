"""
The layers of a rendered configuration, frozen as a document of their own (#674): a tree with the
rendered document's shape and a layer at each leaf, naming the rendered document it describes —
and never a reason for a run to fail.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.store.rendered_config_layers_freeze import (
    freeze_rendered_config_layers,
    layers_document,
)
from python.framework.types.config_types.config_layer_types import ConfigLayer
from python.framework.types.run_config_types import RunConfigKind

_STORE = 'python.framework.store.rendered_config_layers_freeze.RunConfigStore'
_LAYERS = {
    ('blocks', 'execution', 'parallel_workers'): ConfigLayer.CODE_DEFAULT,
    ('blocks', 'execution', 'inbound_latency_max_ms'): ConfigLayer.APP_CONFIG_WORKSPACE,
    ('blocks', 'balances'): ConfigLayer.PROFILE,
    ('strategy_config', 'decision_logic_type'): ConfigLayer.PROFILE,
}


class TestTheDocumentMirrorsTheRenderedOne:

    def test_one_path_reaches_each_layer(self):
        document = layers_document(_LAYERS, 'r' * 64)

        assert document['kind'] == RunConfigKind.RENDERED_CONFIG_LAYERS.value
        assert document['describes'] == 'r' * 64
        for path, layer in _LAYERS.items():
            node = document['layers']
            for key in path:
                node = node[key]
            assert node == layer.value

    def test_an_atomic_key_is_one_leaf(self):
        document = layers_document(_LAYERS, 'r' * 64)

        assert document['layers']['blocks']['balances'] == ConfigLayer.PROFILE.value

    @pytest.mark.parametrize('under', [('blocks', 'balances', 'USD'), ('blocks',)])
    def test_a_value_and_another_under_it_are_refused(self, under):
        layers = dict(_LAYERS)
        layers[under] = ConfigLayer.SCENARIO

        with pytest.raises(ValueError, match='and a value under it'):
            layers_document(layers, 'r' * 64)

    def test_the_same_layers_of_two_rendered_documents_are_two_documents(self):
        assert layers_document(_LAYERS, 'a' * 64) != layers_document(_LAYERS, 'b' * 64)


class TestTheFreezeNeverFailsTheRun:

    def test_frozen_layers_are_named_for_the_header(self):
        logger = MagicMock()
        store_class = MagicMock()
        store_class.return_value.register_document.return_value.config_id = 'l' * 64
        with patch(_STORE, store_class):
            layers_id = freeze_rendered_config_layers(_LAYERS, 'r' * 64, logger, index_lock_wait_s=5.0)

        assert layers_id == 'l' * 64
        document, kind = store_class.return_value.register_document.call_args.args
        assert kind is RunConfigKind.RENDERED_CONFIG_LAYERS
        assert document == layers_document(_LAYERS, 'r' * 64)
        store_class.return_value.set_index_lock_wait_s.assert_called_once_with(5.0)
        store_class.return_value.note_run.assert_called_once_with('l' * 64)
        logger.warning.assert_not_called()

    @pytest.mark.parametrize('layers, rendered_config_id', [(None, 'r' * 64), (_LAYERS, '')])
    def test_nothing_is_frozen_without_a_map_and_its_rendered_document(self, layers, rendered_config_id):
        logger = MagicMock()
        store_class = MagicMock()
        with patch(_STORE, store_class):
            layers_id = freeze_rendered_config_layers(layers, rendered_config_id, logger)

        assert layers_id is None
        store_class.assert_not_called()
        logger.warning.assert_not_called()

    @pytest.mark.parametrize('error', [OSError('read-only volume'), ValueError('bad index'),
                                       FileLockHeldError(Path('run_configs_index.lock'))])
    def test_a_store_that_refuses_the_write_leaves_the_id_null(self, error):
        logger = MagicMock()
        store_class = MagicMock()
        store_class.return_value.register_document.side_effect = error
        with patch(_STORE, store_class):
            layers_id = freeze_rendered_config_layers(_LAYERS, 'r' * 64, logger)

        assert layers_id is None
        logger.warning.assert_called_once()
        assert type(error).__name__ in logger.warning.call_args.args[0]
        assert 'the run is not affected' in logger.warning.call_args.args[0]
