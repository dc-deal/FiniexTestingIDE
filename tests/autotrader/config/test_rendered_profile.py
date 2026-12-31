"""
An AutoTrader session records what it RAN with, not only what it was given (#547).

The profile file is the input to a cascade: the `app_config.autotrader` defaults lie under it, and
every parameter it leaves unset gets its schema default only when the factory builds the
component. The rendered document is the result, frozen before the header names it. These tests
hold it to what a record must be: it carries every layer, its strategy is exactly what the
factories build, the operational hash the ledger records can be recomputed from it, and the map
beside it names the layer that set each of its values.
"""

import dataclasses
import json
from pathlib import Path

import pytest

from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.cascade.autotrader_cascade import apply_command_line_overrides
from python.configuration.cascade.config_merge_walk import atomic_names
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.autotrader import autotrader_main as autotrader_main_module
from python.framework.autotrader.autotrader_main import AutotraderMain
from python.framework.autotrader.run_record.rendered_profile_builder import (
    SECTION_MERGE_RULES,
    assert_rendered_parameters_match,
    render_autotrader_profile,
    render_profile_layers,
)
from python.framework.decision_logic.core.simple_consensus import SimpleConsensus
from python.framework.exceptions.rendered_config_errors import RenderedConfigMismatchError
from python.framework.factory.decision_logic_factory import DecisionLogicFactory
from python.framework.factory.strategy_config_renderer import LOGIC_TYPE_KEY, WORKER_TYPE_KEY
from python.framework.factory.worker_factory import WorkerFactory
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.reporting.store.run_provenance_builder import (
    _profile_fingerprint,
    operational_blocks,
)
from python.framework.types.config_types.config_layer_types import SESSION_SECTION_LAYERS, ConfigLayer
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint, to_plain

_PROFILE = 'configs/autotrader_profiles/mock/minimal_warmup_test.json'
_MOCK_PROFILES = sorted(Path('configs/autotrader_profiles/mock').glob('*.json'))
# Every shipped AutoTrader profile, in every purpose folder
_ALL_PROFILES = sorted(Path('configs/autotrader_profiles').rglob('*.json'))


def _built_components(config):
    """
    Build the decision logic and the workers the way the session does, without a pipeline.

    Args:
        config: The loaded profile

    Returns:
        (decision logic, workers by instance name)
    """
    logger = get_global_logger()
    strategy = config.strategy_config
    workers = WorkerFactory(logger).create_workers_from_config(strategy_config=strategy)
    logic = DecisionLogicFactory(logger).create_logic(
        logic_type=strategy['decision_logic_type'], logger=logger,
        logic_config=strategy.get('decision_logic_config', {}))
    return logic, workers


class TestTheDocumentCarriesEveryLayer:

    def test_a_default_no_file_sets_is_in_the_document(self):
        config = load_autotrader_config(_PROFILE)
        raw = json.loads(Path(_PROFILE).read_text())['strategy_config']['decision_logic_config']
        schema = SimpleConsensus.get_parameter_schema()
        unset = sorted(set(schema) - set(raw))
        assert unset, 'the fixture profile has to leave at least one parameter to its default'

        rendered = render_autotrader_profile(config)['strategy_config']['decision_logic_config']
        for name in unset:
            assert rendered[name] == to_plain(schema[name].default)

    def test_the_app_config_layer_is_merged_into_the_blocks(self):
        # The fixture sets ONE execution key and no order guard at all — so the rest of
        # `execution` and the whole `order_guard` block can only have come from app_config.
        config = load_autotrader_config(_PROFILE)
        raw = json.loads(Path(_PROFILE).read_text())
        assert set(raw['execution']) == {'bar_max_history'} and 'order_guard' not in raw

        blocks = render_autotrader_profile(config)['blocks']
        assert blocks['execution']['bar_max_history'] == raw['execution']['bar_max_history']
        assert set(blocks['execution']) > set(raw['execution'])
        assert blocks['order_guard'] == to_plain(config.order_guard)
        assert 'config_path' not in blocks and 'strategy_config' not in blocks

    def test_every_type_key_is_the_one_the_configuration_names(self):
        config = load_autotrader_config(_PROFILE)
        strategy = render_autotrader_profile(config)['strategy_config']

        assert (strategy['decision_logic_config']['decision_logic_type']
                == config.strategy_config['decision_logic_type'])
        for name, worker_type in config.strategy_config['worker_instances'].items():
            assert strategy['workers'][name]['worker_type'] == worker_type

    def test_the_broker_entry_is_recorded_with_its_resolved_values(self):
        config = load_autotrader_config(_PROFILE)
        entry = render_autotrader_profile(config)['market_entry']

        assert entry == to_plain(MarketConfigManager().get_broker_entry(config.broker_type))
        assert {'dry_run', 'config_mode'} <= set(entry)

    def test_the_operational_hash_can_be_recomputed_from_the_document(self):
        # One projection for both: the ledger's profile_hash and the rendered blocks go through
        # the same `to_plain`, so the hash a run recorded is checkable against what it froze.
        config = load_autotrader_config(_PROFILE)
        blocks = render_autotrader_profile(config)['blocks']

        assert generate_config_fingerprint(operational_blocks(blocks)) == _profile_fingerprint(config)

    def test_the_backtest_a_profile_names_moves_no_operational_hash(self):
        # Naming a backtest changes nothing a session does (#628), and a profile that names none
        # hashes as it did before the field existed
        config = load_autotrader_config(_PROFILE)
        named = dataclasses.replace(config, deployment=dataclasses.replace(
            config.deployment, tested_by='my_confirmation_set.json'))
        blocks = render_autotrader_profile(config)['blocks']
        before_the_field = dict(blocks, deployment={'continuous': config.deployment.continuous})

        assert _profile_fingerprint(named) == _profile_fingerprint(config)
        assert _profile_fingerprint(config) == generate_config_fingerprint(
            operational_blocks(before_the_field))

    def test_the_same_profile_renders_the_same_document(self):
        config = load_autotrader_config(_PROFILE)
        first = render_autotrader_profile(config)
        second = render_autotrader_profile(config)

        assert generate_config_fingerprint(first) == generate_config_fingerprint(second)
        json.dumps(first)


class TestTheRecordIsWhatWasBuilt:

    @pytest.mark.parametrize('profile', _MOCK_PROFILES, ids=lambda p: p.stem)
    def test_the_rendered_strategy_matches_the_constructed_components(self, profile):
        # Every shipped mock profile, so every CORE logic and worker they name is covered: the
        # renderer asks the factories' `resolve_parameters`, construction runs `create_*`, and
        # both go through one helper. A drift between the two is what this catches.
        config = load_autotrader_config(profile)
        logic, workers = _built_components(config)

        assert_rendered_parameters_match(render_autotrader_profile(config), logic, workers)

    def test_a_parameter_that_moved_after_rendering_refuses_the_session(self):
        config = load_autotrader_config(_PROFILE)
        rendered = render_autotrader_profile(config)
        logic, workers = _built_components(config)
        rendered['strategy_config']['decision_logic_config']['min_confidence'] = 0.99

        with pytest.raises(RenderedConfigMismatchError, match="'min_confidence'"):
            assert_rendered_parameters_match(rendered, logic, workers)

    def test_a_worker_the_record_does_not_name_refuses_the_session(self):
        config = load_autotrader_config(_PROFILE)
        rendered = render_autotrader_profile(config)
        logic, workers = _built_components(config)
        rendered['strategy_config']['workers'].pop(next(iter(workers)))

        with pytest.raises(RenderedConfigMismatchError, match='worker set'):
            assert_rendered_parameters_match(rendered, logic, workers)


def _leaves(node, path, atomic_keys):
    """
    The values of a rendered section, each by its path — the paths the layer map must name.

    A mapping is opened, except an empty one and one the section's merge replaces whole; a list
    and a comment are one value each.

    Args:
        node: The section or a value inside it
        path: Its path in the rendered document
        atomic_keys: The keys the section's merge replaces whole

    Returns:
        The paths of its values
    """
    if not isinstance(node, dict) or not node or path[-1] in atomic_keys:
        return {path}
    return {leaf for key, value in node.items() for leaf in _leaves(value, path + (key,), atomic_keys)}


class TestTheLayerOfEveryValueIsRecorded:
    """The map beside the rendered profile: which layer set each of its values (#674)."""

    @pytest.mark.parametrize('profile', _ALL_PROFILES, ids=lambda path: f'{path.parent.name}/{path.stem}')
    def test_the_map_names_every_value_of_the_document_and_nothing_else(self, profile):
        config = load_autotrader_config(str(profile))
        document = render_autotrader_profile(config)
        layers = render_profile_layers(config, document)

        values = set()
        for section in SESSION_SECTION_LAYERS:
            values |= _leaves(document[section], (section,), atomic_names(SECTION_MERGE_RULES[section]))
        assert set(layers) == values
        for path, layer in layers.items():
            assert layer in SESSION_SECTION_LAYERS[path[0]], f'{".".join(path)}: {layer}'

    @pytest.mark.parametrize('profile', _ALL_PROFILES, ids=lambda path: f'{path.parent.name}/{path.stem}')
    def test_an_injected_type_takes_the_layer_of_the_type_it_copies(self, profile):
        """The renderer copies each component's configured type into its parameters; so does the map."""
        config = load_autotrader_config(str(profile))
        document = render_autotrader_profile(config)
        layers = render_profile_layers(config, document)
        strategy = document['strategy_config']

        copies = {('workers', name, WORKER_TYPE_KEY): ('worker_instances', name) for name in strategy['workers']}
        if 'decision_logic_config' in strategy:
            copies[('decision_logic_config', LOGIC_TYPE_KEY)] = (LOGIC_TYPE_KEY,)
        for copy_path, source in copies.items():
            assert ('strategy_config',) + source in layers, f'{".".join(source)} is not in the map'
            assert layers[('strategy_config',) + copy_path] is layers[('strategy_config',) + source]

    def test_a_map_that_cannot_be_built_leaves_the_rendered_profile_standing(self, monkeypatch):
        """The labels fail on their own: the record, the twin pairing and the comparison keep it."""
        def _fails(config, rendered):
            raise KeyError('a section the map does not know')

        monkeypatch.setattr(autotrader_main_module, 'render_profile_layers', _fails)
        session = AutotraderMain.__new__(AutotraderMain)
        session._config = load_autotrader_config(_PROFILE)

        assert session._render_profile() is None
        failure = session._trace_profile_layers()

        assert isinstance(failure, KeyError)
        assert session._rendered_profile == render_autotrader_profile(session._config)
        assert session._rendered_profile_layers is None

    def test_the_map_is_no_part_of_the_document_or_the_operational_hash(self):
        config = load_autotrader_config(_PROFILE)
        document = render_autotrader_profile(config)
        emptied = dataclasses.replace(config, value_layers={})

        assert config.value_layers
        assert 'value_layers' not in document['blocks']
        assert render_autotrader_profile(emptied) == document
        assert _profile_fingerprint(emptied) == _profile_fingerprint(config)

    def test_a_flag_the_session_was_started_with_is_its_own_layer(self):
        config = load_autotrader_config(_PROFILE)
        apply_command_line_overrides(config, display=True, tick_delay_ms=250)
        layers = render_profile_layers(config, render_autotrader_profile(config))

        assert layers[('blocks', 'display', 'enabled')] is ConfigLayer.COMMAND_LINE
        assert layers[('blocks', 'tick_source', 'tick_delay_ms')] is ConfigLayer.COMMAND_LINE

    def test_a_flag_not_given_leaves_the_layer_alone(self):
        config = load_autotrader_config(_PROFILE)
        before = dict(config.value_layers)
        apply_command_line_overrides(config, display=False, tick_delay_ms=None)

        assert config.value_layers == before

    def test_a_profile_cannot_set_the_map(self, tmp_path):
        raw = json.loads(Path(_PROFILE).read_text())
        raw['value_layers'] = {}
        profile = tmp_path / 'my_bot.json'
        profile.write_text(json.dumps(raw))

        with pytest.raises(ValueError, match='value_layers'):
            load_autotrader_config(str(profile))
