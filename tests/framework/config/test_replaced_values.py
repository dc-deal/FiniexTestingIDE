"""
What each merge step replaced (#674): beside the layer of every value, the merge keeps the value and
layer it wrote over, so the display at a run's start can say what a value overrides or that it
repeats it. Values and layers never change for it.
"""

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.cascade import autotrader_cascade
from python.configuration.cascade.backtest_cascade import MERGE_RULES
from python.configuration.cascade.config_merge_walk import (
    base_layer,
    deep_merge,
    merge_layer,
    record_layer,
    trace_layers,
)
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.optimization.parameter_override import apply_overrides
from python.framework.types.config_types.config_layer_types import (
    ConfigLayer,
    MergeByKey,
    ReplacedValue,
)
from python.scenario.scenario_config_loader import ScenarioConfigLoader

_ROOT = Path(__file__).resolve().parents[3]
_SETS = sorted((_ROOT / 'configs' / 'scenario_sets').rglob('*.json'))
_PROFILES = sorted((_ROOT / 'configs' / 'autotrader_profiles').rglob('*.json'))


def _write(path: Path, content: Dict[str, Any]) -> Path:
    """
    Write one configuration file.

    Args:
        path: Where
        content: What it holds

    Returns:
        The path
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding='utf-8')
    return path


class TestTheMergeKeepsWhatItReplaced:

    def test_a_layer_over_a_value_keeps_the_value_and_its_layer(self):
        below = base_layer({'a': 1, 'b': {'c': 2}}, ConfigLayer.APP_CONFIG)
        merged = merge_layer(below, {'a': 5, 'b': {'c': 2}}, ConfigLayer.SCENARIO_SET_GLOBAL)

        assert merged.replaced == {('a',): ReplacedValue(ConfigLayer.APP_CONFIG, 1),
                                   ('b', 'c'): ReplacedValue(ConfigLayer.APP_CONFIG, 2)}

    def test_each_step_names_the_layer_directly_below(self):
        below = base_layer({'a': 1}, ConfigLayer.SCENARIO_SET_GLOBAL)
        merged = merge_layer(merge_layer(below, {'a': 2}, ConfigLayer.SCENARIO), {'a': 3}, ConfigLayer.VARIANT)

        assert merged.replaced[('a',)] == ReplacedValue(ConfigLayer.SCENARIO, 2)

    def test_a_new_key_and_a_filled_empty_dict_replaced_nothing(self):
        below = base_layer({'a': 1, 'e': {}}, ConfigLayer.APP_CONFIG)
        merged = merge_layer(below, {'n': 1, 'e': {'x': 1}}, ConfigLayer.SCENARIO_SET_GLOBAL)

        assert merged.replaced == {}

    def test_an_atomic_key_is_replaced_as_one_value(self):
        below = base_layer({'balances': {'USD': 100}}, ConfigLayer.APP_CONFIG, rules=MERGE_RULES)
        merged = merge_layer(below, {'balances': {'EUR': 5}}, ConfigLayer.SCENARIO_SET_GLOBAL, rules=MERGE_RULES)

        assert merged.replaced == {('balances',): ReplacedValue(ConfigLayer.APP_CONFIG, {'USD': 100})}

    def test_a_value_turned_into_a_dict_keeps_nothing(self):
        below = base_layer({'a': 1, 'b': {'c': 2}}, ConfigLayer.APP_CONFIG)
        merged = merge_layer(below, {'a': {'deep': 1}, 'b': 7}, ConfigLayer.SCENARIO_SET_GLOBAL)

        assert ('a',) not in merged.replaced and ('b', 'c') not in merged.replaced
        assert ('b',) not in merged.replaced

    def test_a_subtree_written_whole_forgets_what_was_kept_under_it(self):
        below = base_layer({'b': {'c': 1}}, ConfigLayer.APP_CONFIG)
        overridden = merge_layer(below, {'b': {'c': 2}}, ConfigLayer.SCENARIO_SET_GLOBAL)
        merged = merge_layer(overridden, {'b': 5}, ConfigLayer.SCENARIO)

        assert ('b', 'c') in overridden.replaced
        assert merged.replaced == {}

    def test_a_list_entry_keeps_its_fields_and_never_its_identifier(self):
        rules = {('brokers',): MergeByKey('broker_type')}
        below = base_layer({'brokers': [{'broker_type': 'k', 'fee': 1}]}, ConfigLayer.MARKET_CONFIG,
                           rules=rules)
        merged = merge_layer(below, {'brokers': [{'broker_type': 'k', 'fee': 3}]},
                             ConfigLayer.MARKET_CONFIG_WORKSPACE, rules=rules)

        assert merged.replaced == {('brokers', 'k', 'fee'): ReplacedValue(ConfigLayer.MARKET_CONFIG, 1)}

    def test_a_value_written_outside_a_merge_drops_what_was_kept(self):
        below = base_layer({'a': 1}, ConfigLayer.SCENARIO_SET_GLOBAL)
        merged = merge_layer(below, {'a': 2}, ConfigLayer.SCENARIO)
        layers, replaced = dict(merged.value_layers), dict(merged.replaced)

        record_layer(layers, ('a',), 9, ConfigLayer.VARIANT, replaced=replaced)

        assert replaced == {}

    def test_the_values_and_layers_are_what_a_merge_without_the_map_gives(self):
        base = {'a': 1, 'b': {'c': 2, 'd': [1]}, 'balances': {'USD': 1}}
        override = {'a': 3, 'b': {'c': 2, 'd': [2]}, 'balances': {'EUR': 1}, 'n': {'x': 1}}
        merged = merge_layer(base_layer(base, ConfigLayer.APP_CONFIG, rules=MERGE_RULES), override,
                             ConfigLayer.SCENARIO, rules=MERGE_RULES)

        assert merged.values == deep_merge(base, override, rules=MERGE_RULES)


class TestTheTwinReadKeepsWhatTheWorkspaceReplaced:

    def test_the_twin_over_the_shipped_file(self, tmp_path):
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1, 'b': {'c': 2, 'd': 3}})
        twin = _write(tmp_path / 'workspace' / 'x.json', {'b': {'c': 20}})

        read = read_with_workspace_twin(shipped, layers=(ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE),
                                        twin_path=twin, honours_isolation=False)

        assert read.replaced == {('b', 'c'): ReplacedValue(ConfigLayer.APP_CONFIG, 2)}

    def test_a_block_traced_from_the_file_keeps_what_the_twin_replaced_under_it(self):
        file_layers = {('x', 'a'): ConfigLayer.APP_CONFIG_WORKSPACE, ('x', 'b'): ConfigLayer.APP_CONFIG,
                       ('y', 'a'): ConfigLayer.APP_CONFIG_WORKSPACE}
        file_replaced = {('x', 'a'): ReplacedValue(ConfigLayer.APP_CONFIG, 1),
                         ('y', 'a'): ReplacedValue(ConfigLayer.APP_CONFIG, 7)}

        traced = trace_layers({'a': 2, 'b': 3}, file_layers, ('x',),
                              (ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE),
                              file_replaced=file_replaced)

        assert traced.replaced == {('a',): ReplacedValue(ConfigLayer.APP_CONFIG, 1)}


class TestTheLoadersCarryIt:

    def test_a_scenario_carries_what_its_entry_replaced_in_global(self, tmp_path):
        source = json.loads((_ROOT / 'tests/fixtures/run_entry_census/census_set.json').read_text(encoding='utf-8'))
        source['global'].setdefault('execution_config', {})['parallel_workers'] = False
        entry = source['scenarios'][0]
        entry['execution_config'] = {'parallel_workers': True}
        path = _write(tmp_path / 'overrides.json', source)

        scenario = next(s for s in ScenarioConfigLoader().load_config(str(path)).scenarios
                        if s.name == entry['scenario_name'])

        assert scenario.replaced_values['execution_config'][('parallel_workers',)] == ReplacedValue(
            ConfigLayer.SCENARIO_SET_GLOBAL, False)

    def test_a_sweep_grid_value_keeps_nothing_below_it(self):
        base = ScenarioConfigLoader().load_config('tests/fixtures/run_entry_census/census_set.json')
        combination = apply_overrides(base, {'decision_logic_config.open_tick': 25}, '__c000')

        for scenario in combination.scenarios:
            assert ('decision_logic_config', 'open_tick') not in scenario.replaced_values.get('strategy_config', {})

    @pytest.mark.parametrize('path', _PROFILES, ids=lambda path: path.stem)
    def test_a_profile_keeps_what_it_replaced_in_the_app_defaults(self, path):
        config = load_autotrader_config(str(path))
        defaults = AppConfigManager().get_autotrader_defaults_layered(autotrader_cascade.MERGE_RULES)

        for setting, below in config.replaced_values.items():
            assert config.value_layers[setting] is not below.layer, setting
            if below.layer in (ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE):
                assert defaults.value_layers.get(setting) is below.layer, setting

    @pytest.mark.parametrize('path', _SETS, ids=lambda path: path.stem)
    def test_every_kept_value_names_a_value_of_the_scenario(self, path):
        for scenario in ScenarioConfigLoader().load_config(str(path)).scenarios:
            for block, replaced in scenario.replaced_values.items():
                assert set(replaced) <= set(scenario.value_layers[block]), block
