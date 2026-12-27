"""
The layer of every value (#674): the merge records which configuration layer set each value of a
block, and the loaded scenario carries it for every block of the backtest cascade.

The merge walk is the one `deep_merge` runs, so the values never differ from a merge that records
nothing; the leaf rule (a value that is no dict, a list, an empty dict, the whole value of an
atomic key, a list entry by its identifier) decides what one recorded value is.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from python.configuration.cascade.backtest_cascade import BacktestCascade
from python.configuration.cascade.config_merge_walk import (
    base_layer,
    deep_merge,
    merge_layer,
    record_layer,
    trace_layers,
)
from python.framework.constants.scenario_set_constants import VARIANT_MARKER
from python.framework.optimization.parameter_override import apply_overrides
from python.framework.types.config_types.config_layer_types import (
    AUTOTRADER_LAYERS,
    BACKTEST_BLOCK_LAYERS,
    ConfigLayer,
    LayeredValues,
)
from python.framework.types.market_types.market_volatility_profile_types import TradingSession, VolatilityRegime
from python.framework.types.scenario_types.scenario_generator_types import GenerationStrategy
from python.framework.types.scenario_types.scenario_set_types import LoadedScenarioConfig, SingleScenario
from python.framework.types.scenario_types.window_set_types import GeneratedWindow, WindowSet
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.scenario.scenario_config_loader import ScenarioConfigLoader

_ROOT = Path(__file__).resolve().parents[3]
_SETS = _ROOT / 'configs' / 'scenario_sets'
_ATOMIC = BacktestCascade.ATOMIC_KEYS
_BASE = 'backtesting/config_variant_base_test.json'
_VARIANT = 'tests/fixtures/config_variants/config_variant_base_test_rejecting.json'


def _shipped_sets() -> List[Path]:
    """
    Every scenario set the backtest pipeline ships for its tests, and every shipped variant file.

    Returns:
        Their paths
    """
    variants = [path for path in sorted(_SETS.glob('*.json'))
                if VARIANT_MARKER in json.loads(path.read_text(encoding='utf-8'))]
    return sorted((_SETS / 'backtesting').glob('*.json')) + variants


def _load(path: str) -> LoadedScenarioConfig:
    """
    Load a scenario set through the real loader.

    Args:
        path: The set, relative to the project root

    Returns:
        The loaded set
    """
    return ScenarioConfigLoader().load_config(path)


def _block(scenario: SingleScenario, block: str) -> Dict[str, Any]:
    """
    A scenario's block as it holds it; a block it holds none of is empty.

    Args:
        scenario: The scenario
        block: The block's name in BACKTEST_BLOCK_LAYERS

    Returns:
        The block's values
    """
    return getattr(scenario, block) or {}


def _assert_complete(scenario: SingleScenario) -> None:
    """
    Hold a scenario's recorded layers to its values: every block recorded, exactly its values, and
    only layers its block's order lists.

    Args:
        scenario: The loaded scenario
    """
    assert set(scenario.value_layers) == set(BACKTEST_BLOCK_LAYERS), scenario.name
    for block, order in BACKTEST_BLOCK_LAYERS.items():
        recorded = scenario.value_layers[block]
        leaves = base_layer(_block(scenario, block), order[0], _ATOMIC).value_layers
        assert set(recorded) == set(leaves), f'{scenario.name}.{block}'
        assert set(recorded.values()) <= set(order), f'{scenario.name}.{block}'


def _window_set(windows: int) -> WindowSet:
    """
    A generated window set of consecutive six-hour ETHUSD windows on kraken_spot (quote currency USD).

    Args:
        windows: How many windows

    Returns:
        The window set
    """
    return WindowSet(
        symbol='ETHUSD', broker_type='kraken_spot', strategy=GenerationStrategy.CONTINUOUS,
        windows=[GeneratedWindow(block_index=index,
                                 start_time=datetime(2025, 10, 1 + index, tzinfo=timezone.utc),
                                 end_time=datetime(2025, 10, 1 + index, 6, tzinfo=timezone.utc),
                                 regime=VolatilityRegime.HIGH, session=TradingSession.LONDON,
                                 estimated_ticks=1000, atr=0.5, split_reason='continuous_region')
                 for index in range(windows)],
        generated_at=datetime(2025, 10, 1, tzinfo=timezone.utc), mode=GenerationStrategy.CONTINUOUS.value)


class TestTheWalk:

    @pytest.mark.parametrize('base, override, atomic, lists', [
        ({'a': 1, 'b': {'c': 2, 'd': 3}}, {'b': {'c': 9}}, None, None),
        ({'balances': {'USD': 1, 'EUR': 2}}, {'balances': {'BTC': 3}}, {'balances'}, None),
        ({'x': {'y': 1}}, {'x': 5}, None, None),
        ({'x': 5}, {'x': {'y': 1}}, None, None),
        ({'x': {}}, {'x': {'y': 1}}, None, None),
        ({'x': {'y': 1}}, {'x': {}}, None, None),
        ({'brokers': [{'broker_type': 'a', 'fee': 1}, {'broker_type': 'b', 'fee': 2}]},
         {'brokers': [{'broker_type': 'b', 'fee': 5}, {'broker_type': 'c', 'fee': 7}]},
         None, {'brokers': 'broker_type'}),
    ])
    def test_the_values_are_exactly_those_of_a_merge_that_records_nothing(self, base, override, atomic, lists):
        layered = merge_layer(base_layer(base, ConfigLayer.APP_CONFIG, atomic, lists), override,
                              ConfigLayer.APP_CONFIG_WORKSPACE, atomic_keys=atomic, list_merge_keys=lists)
        assert layered.values == deep_merge(base, override, atomic_keys=atomic, list_merge_keys=lists)
        # Every value has a layer, and nothing but a value has one
        assert set(layered.value_layers) == set(base_layer(layered.values, ConfigLayer.APP_CONFIG, atomic,
                                                           lists).value_layers)

    def test_a_value_the_override_sets_takes_its_layer_and_the_rest_keep_theirs(self):
        layered = merge_layer(base_layer({'a': 1, 'b': {'c': 2, 'd': 3}}, ConfigLayer.SCENARIO_SET_GLOBAL),
                              {'b': {'c': 9}}, ConfigLayer.SCENARIO)
        assert layered.value_layers == {('a',): ConfigLayer.SCENARIO_SET_GLOBAL,
                                        ('b', 'c'): ConfigLayer.SCENARIO,
                                        ('b', 'd'): ConfigLayer.SCENARIO_SET_GLOBAL}

    def test_an_atomic_key_is_one_value_with_one_layer(self):
        layered = merge_layer(base_layer({'balances': {'USD': 1, 'EUR': 2}}, ConfigLayer.APP_CONFIG, _ATOMIC),
                              {'balances': {'BTC': 3}}, ConfigLayer.SCENARIO, atomic_keys=_ATOMIC)
        assert layered.value_layers == {('balances',): ConfigLayer.SCENARIO}

    def test_a_replaced_subtree_leaves_nothing_of_what_it_held(self):
        layered = merge_layer(base_layer({'x': {'y': 1, 'z': 2}}, ConfigLayer.APP_CONFIG), {'x': 5},
                              ConfigLayer.SCENARIO)
        assert layered.value_layers == {('x',): ConfigLayer.SCENARIO}

    def test_an_empty_dict_that_gets_values_is_no_value_of_its_own_any_more(self):
        layered = merge_layer(base_layer({'x': {}}, ConfigLayer.APP_CONFIG), {'x': {'y': 1}}, ConfigLayer.SCENARIO)
        assert layered.value_layers == {('x', 'y'): ConfigLayer.SCENARIO}

    def test_an_empty_override_changes_no_layer(self):
        below = base_layer({'x': {'y': 1}, 'e': {}}, ConfigLayer.APP_CONFIG)
        assert merge_layer(below, {'x': {}, 'e': {}}, ConfigLayer.SCENARIO).value_layers == below.value_layers

    def test_a_list_entry_merged_by_its_identifier_is_addressed_by_it(self):
        lists = {'brokers': 'broker_type'}
        below = base_layer({'brokers': [{'broker_type': 'a', 'fee': 1}]}, ConfigLayer.MARKET_CONFIG,
                           list_merge_keys=lists)
        layered = merge_layer(below, {'brokers': [{'broker_type': 'a', 'fee': 2}, {'broker_type': 'b', 'fee': 3}]},
                              ConfigLayer.MARKET_CONFIG_WORKSPACE, list_merge_keys=lists)
        # The twin's entry names its identifier, so the twin sets that value too
        assert layered.value_layers == {
            ('brokers', 'a', 'broker_type'): ConfigLayer.MARKET_CONFIG_WORKSPACE,
            ('brokers', 'a', 'fee'): ConfigLayer.MARKET_CONFIG_WORKSPACE,
            ('brokers', 'b', 'broker_type'): ConfigLayer.MARKET_CONFIG_WORKSPACE,
            ('brokers', 'b', 'fee'): ConfigLayer.MARKET_CONFIG_WORKSPACE,
        }

    def test_a_merge_changes_neither_of_its_inputs(self):
        below = base_layer({'a': {'b': 1}}, ConfigLayer.APP_CONFIG)
        override = {'a': {'b': 2}}
        merge_layer(below, override, ConfigLayer.SCENARIO)
        assert below.values == {'a': {'b': 1}} and below.value_layers == {('a', 'b'): ConfigLayer.APP_CONFIG}
        assert override == {'a': {'b': 2}}

    def test_an_empty_block_holds_no_value(self):
        assert base_layer({}, ConfigLayer.SCENARIO_SET_GLOBAL).value_layers == {}


class TestAValueWrittenOutsideAMerge:

    def test_it_replaces_what_stood_at_and_under_its_path(self):
        layers = base_layer({'a': {'b': 1, 'c': 2}}, ConfigLayer.SCENARIO).value_layers
        record_layer(layers, ('a',), 7, ConfigLayer.VARIANT)
        assert layers == {('a',): ConfigLayer.VARIANT}

    def test_it_replaces_a_value_that_stood_on_its_way(self):
        # A nested write turns a value on the way into a dict, as a sweep's dotted path does
        layers = base_layer({'a': 1}, ConfigLayer.SCENARIO).value_layers
        record_layer(layers, ('a', 'b'), 2, ConfigLayer.VARIANT)
        assert layers == {('a', 'b'): ConfigLayer.VARIANT}


class TestTheLayersOfAModelsBlock:

    def test_a_value_the_file_sets_takes_its_layer_and_one_it_does_not_is_the_models(self):
        file_layers = {('top', 'block', 'a'): ConfigLayer.APP_CONFIG,
                       ('top', 'block', 'b'): ConfigLayer.APP_CONFIG_WORKSPACE,
                       ('top', 'other'): ConfigLayer.APP_CONFIG}
        layered = trace_layers({'a': 1, 'b': 2, 'c': 3}, file_layers, ('top', 'block'),
                               BACKTEST_BLOCK_LAYERS['execution_config'])
        assert layered.value_layers == {('a',): ConfigLayer.APP_CONFIG, ('b',): ConfigLayer.APP_CONFIG_WORKSPACE,
                                        ('c',): ConfigLayer.CODE_DEFAULT}

    def test_an_atomic_key_takes_the_highest_layer_at_or_under_it(self):
        # The twin read merges balances key by key, so the shipped and the twin's currencies meet
        file_layers = {('block', 'balances', 'USD'): ConfigLayer.APP_CONFIG,
                       ('block', 'balances', 'EUR'): ConfigLayer.APP_CONFIG_WORKSPACE}
        layered = trace_layers({'balances': {'USD': 1, 'EUR': 2}}, file_layers, ('block',),
                               BACKTEST_BLOCK_LAYERS['trade_simulator_config'], _ATOMIC)
        assert layered.value_layers == {('balances',): ConfigLayer.APP_CONFIG_WORKSPACE}

    def test_an_empty_dict_the_file_sets_is_the_files(self):
        layered = trace_layers({'balances': {}}, {('block', 'balances'): ConfigLayer.APP_CONFIG}, ('block',),
                               BACKTEST_BLOCK_LAYERS['trade_simulator_config'], _ATOMIC)
        assert layered.value_layers == {('balances',): ConfigLayer.APP_CONFIG}

    def test_an_empty_dict_the_file_sets_claims_none_of_the_defaults_under_it(self):
        # A profile writing `decision_logic_config: {}` sets no parameter — each is its default
        layered = trace_layers({'params': {'period': 14, 'level': 30}}, {('block', 'params'): ConfigLayer.PROFILE},
                               ('block',), AUTOTRADER_LAYERS)
        assert layered.value_layers == {('params', 'period'): ConfigLayer.CODE_DEFAULT,
                                        ('params', 'level'): ConfigLayer.CODE_DEFAULT}


class TestTheTwinReadNamesEachValuesFile:

    def test_the_twin_sets_what_it_holds_and_the_shipped_file_the_rest(self, tmp_path, monkeypatch):
        monkeypatch.setenv('FINIEX_CONFIG_ISOLATION', '0')
        shipped = tmp_path / 'shipped.json'
        twin = tmp_path / 'twin.json'
        shipped.write_text(json.dumps({'a': 1, 'b': {'c': 2, 'd': 3}}), encoding='utf-8')
        twin.write_text(json.dumps({'b': {'c': 9}}), encoding='utf-8')
        read = read_with_workspace_twin(shipped, layers=(ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE),
                                        twin_path=twin)
        assert read.value_layers == {('a',): ConfigLayer.APP_CONFIG, ('b', 'c'): ConfigLayer.APP_CONFIG_WORKSPACE,
                                     ('b', 'd'): ConfigLayer.APP_CONFIG}

    def test_an_isolated_read_names_only_the_shipped_file(self, tmp_path):
        shipped = tmp_path / 'shipped.json'
        twin = tmp_path / 'twin.json'
        shipped.write_text(json.dumps({'a': 1}), encoding='utf-8')
        twin.write_text(json.dumps({'a': 2}), encoding='utf-8')
        read = read_with_workspace_twin(shipped, layers=(ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE),
                                        twin_path=twin)
        assert read.value_layers == {('a',): ConfigLayer.APP_CONFIG}

    def test_a_read_without_layers_names_none(self, tmp_path):
        shipped = tmp_path / 'shipped.json'
        shipped.write_text(json.dumps({'a': 1}), encoding='utf-8')
        assert read_with_workspace_twin(shipped).value_layers is None


class TestEveryLoadedScenarioCarriesItsLayers:
    """The map held to its subject in both directions, over every shipped set and variant."""

    @pytest.mark.parametrize('path', _shipped_sets(), ids=lambda path: path.name)
    def test_every_value_of_every_block_has_exactly_one_listed_layer(self, path):
        loaded = _load(str(path))
        assert loaded.scenarios, f'{path.name} loaded no scenario'
        for scenario in loaded.scenarios:
            _assert_complete(scenario)

    def test_a_profile_run_carries_its_layers_and_names_the_balance_it_seeds(self):
        # The base's global block holds a JPY balance only, so the ETHUSD windows get a USD one
        loaded = ScenarioConfigLoader().load_from_profiles([_window_set(2)], _BASE)
        assert len(loaded.scenarios) == 2
        for scenario in loaded.scenarios:
            _assert_complete(scenario)
            assert 'USD' in scenario.trade_simulator_config['balances']
            assert scenario.value_layers['trade_simulator_config'][('balances',)] is ConfigLayer.RESOLVED
            seeds = scenario.value_layers['trade_simulator_config'][('seeds', 'inbound_latency_seed')]
            assert seeds is ConfigLayer.SCENARIO_SET_GLOBAL

    def test_a_scenario_value_a_global_value_and_an_app_default_are_told_apart(self, tmp_path):
        source = json.loads((_SETS / _BASE).read_text(encoding='utf-8'))
        source['global']['execution_config'] = {'heartbeat_interval_ms': 500}
        source['scenarios'][0]['execution_config'] = {'tick_processing_budget_ms': 2.0}
        path = tmp_path / 'layers_told_apart.json'
        path.write_text(json.dumps(source), encoding='utf-8')
        first, second = _load(str(path)).scenarios[:2]
        layers = first.value_layers['execution_config']
        assert layers[('heartbeat_interval_ms',)] is ConfigLayer.SCENARIO_SET_GLOBAL
        assert layers[('tick_processing_budget_ms',)] is ConfigLayer.SCENARIO
        assert layers[('parallel_workers',)] is ConfigLayer.APP_CONFIG
        assert second.value_layers['execution_config'][('tick_processing_budget_ms',)] is ConfigLayer.APP_CONFIG

    def test_a_stress_variant_lays_its_block_over_the_base(self):
        base, variant = _load(_BASE), _load(_VARIANT)
        spec = json.loads((_ROOT / _VARIANT).read_text(encoding='utf-8'))['stress_test_config']
        for before, after in zip(base.scenarios, variant.scenarios, strict=True):
            laid = base_layer(spec, ConfigLayer.VARIANT, _ATOMIC).value_layers
            for path in laid:
                assert after.value_layers['stress_test_config'][path] is ConfigLayer.VARIANT
            for block in BACKTEST_BLOCK_LAYERS:
                if block != 'stress_test_config':
                    assert after.value_layers[block] == before.value_layers[block]

    def test_a_sweep_combination_is_the_variant_layer_of_its_path(self):
        base = _load(_BASE)
        combination = apply_overrides(base, {'decision_logic_config.lot_size': 0.02}, '_c0')
        for before, after in zip(base.scenarios, combination.scenarios, strict=True):
            layers = after.value_layers['strategy_config']
            assert layers[('decision_logic_config', 'lot_size')] is ConfigLayer.VARIANT
            assert before.value_layers['strategy_config'][('decision_logic_config', 'lot_size')] \
                is not ConfigLayer.VARIANT

    def test_the_cascade_hands_back_a_block_the_caller_owns(self):
        defaults = LayeredValues(values={'a': {'b': 1}}, value_layers={('a', 'b'): ConfigLayer.APP_CONFIG})
        merged = BacktestCascade.merge_execution_config(defaults, {}, {})
        merged.values['a']['b'] = 2
        merged.value_layers[('a', 'b')] = ConfigLayer.SCENARIO
        assert defaults.values == {'a': {'b': 1}}
        assert defaults.value_layers == {('a', 'b'): ConfigLayer.APP_CONFIG}
