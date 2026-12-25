"""
The display at a run's start (#674): one line per value a file layer sets over a value another file
layer set — what it overrides, or that it repeats it. A value over a model's default, and a value
written outside a merge, are not shown. A backtest shows what every scenario shares once, a sweep
shows its base once, and loading a set without running it shows nothing.
"""

import contextlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.framework.optimization.optimization_runner import OptimizationRunner
from python.framework.reporting.console.config_layer_display import (
    layer_override_lines,
    scenario_set_override_lines,
)
from python.framework.types.api.report_types import RunReporting
from python.framework.types.config_types.config_layer_types import ConfigLayer, ReplacedValue
from python.framework.types.market_types.market_volatility_profile_types import (
    TradingSession,
    VolatilityRegime,
)
from python.framework.types.scenario_types.scenario_generator_types import GenerationStrategy
from python.framework.types.scenario_types.window_set_types import GeneratedWindow, WindowSet
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set import ScenarioSet

_ROOT = Path(__file__).resolve().parents[3]
_CENSUS_SET = 'tests/fixtures/run_entry_census/census_set.json'
_PROFILES = sorted((_ROOT / 'configs' / 'autotrader_profiles').rglob('*.json'))


def _set_with(tmp_path: Path, global_execution: Dict[str, Any], first_scenario_execution: Dict[str, Any]) -> str:
    """
    The census set, its global block and first scenario given execution values of their own.

    Args:
        tmp_path: Where to write it
        global_execution: What the global block's execution_config sets
        first_scenario_execution: What the first scenario's execution_config sets

    Returns:
        The written set's path
    """
    source = json.loads((_ROOT / _CENSUS_SET).read_text(encoding='utf-8'))
    source['global']['execution_config'] = {**source['global'].get('execution_config', {}), **global_execution}
    source['scenarios'][0]['execution_config'] = first_scenario_execution
    path = tmp_path / 'layered_set.json'
    path.write_text(json.dumps(source), encoding='utf-8')
    return str(path)


class TestOneLinePerValueSetOverAnother:

    def test_an_override_names_the_layer_below_and_its_value(self):
        lines = layer_override_lines('Scenario x', [(('execution_config',), {'budget': 0.3},
                                                     {('budget',): ConfigLayer.SCENARIO},
                                                     {('budget',): ReplacedValue(ConfigLayer.SCENARIO_SET_GLOBAL, 0.5)})])

        assert lines[0].startswith('🔀 Scenario x')
        assert 'execution_config.budget' in lines[1]
        assert "← the scenario  overrides the scenario set's global block (0.5)" in lines[1]

    def test_a_repeat_says_so(self):
        lines = layer_override_lines('x', [((), {'workers': False}, {('workers',): ConfigLayer.SCENARIO_SET_GLOBAL},
                                            {('workers',): ReplacedValue(ConfigLayer.APP_CONFIG, False)})])

        assert lines[1].rstrip().endswith('repeats app_config.json as shipped')

    def test_a_value_over_a_default_or_written_outside_a_merge_is_not_shown(self):
        over_default = ((), {'a': 1}, {('a',): ConfigLayer.APP_CONFIG},
                        {('a',): ReplacedValue(ConfigLayer.CODE_DEFAULT, 0)})
        resolved = ((), {'b': 1}, {('b',): ConfigLayer.RESOLVED},
                    {('b',): ReplacedValue(ConfigLayer.PROFILE, 0)})

        assert layer_override_lines('x', [over_default, resolved]) == []

    def test_null_and_a_long_value_are_written_the_way_a_file_writes_them(self):
        lines = layer_override_lines('x', [((), {'a': None, 'b': 'y' * 200},
                                            {('a',): ConfigLayer.SCENARIO, ('b',): ConfigLayer.SCENARIO},
                                            {('a',): ReplacedValue(ConfigLayer.SCENARIO_SET_GLOBAL, 3),
                                             ('b',): ReplacedValue(ConfigLayer.SCENARIO_SET_GLOBAL, 'z')})])

        assert ' null ' in lines[1]
        assert '…' in lines[2] and len(lines[2]) < 200


class TestTheSessionShowsItsProfile:

    @pytest.mark.parametrize('path', _PROFILES, ids=lambda path: path.stem)
    def test_every_value_the_profile_set_over_a_file_has_its_line(self, path):
        # The display reads a session's values from its built configuration; a replaced path that
        # did not resolve there would drop its line without a word
        config = load_autotrader_config(str(path))
        expected = [setting for setting, below in config.replaced_values.items()
                    if config.value_layers[setting].is_file_layer() and below.layer.is_file_layer()]

        lines = layer_override_lines('x', [((), config, config.value_layers, config.replaced_values)])

        assert len(lines[1:]) == len(expected)


class TestTheBacktestShowsItAtItsStart:

    def test_what_every_scenario_shares_stands_once(self, tmp_path):
        path = _set_with(tmp_path, {'parallel_workers': False}, {'tick_processing_budget_ms': 0.4})
        scenarios = ScenarioConfigLoader().load_config(path).scenarios

        lines = scenario_set_override_lines(scenarios)
        shared = [line for line in lines if 'parallel_workers' in line]

        assert len(shared) == 1 and 'repeats app_config.json as shipped' in shared[0]
        assert any(line.startswith(f"🔀 Scenario '{scenarios[0].name}'") for line in lines)

    def test_a_run_logs_it_and_a_sweep_combination_does_not(self, tmp_path, monkeypatch):
        shown: List[str] = []
        monkeypatch.setattr('python.scenario.scenario_set.scenario_set_override_lines',
                            lambda scenarios: shown.append('set') or ['🔀 marker'])
        loaded = ScenarioConfigLoader().load_config(_CENSUS_SET)

        ScenarioSet(loaded, AppConfigManager(), reporting=RunReporting.NONE)
        ScenarioSet(loaded, AppConfigManager(), sweep_id='sweep_test', reporting=RunReporting.NONE)

        assert shown == ['set']

    def test_a_profile_built_run_shows_what_its_base_sets(self):
        window_set = WindowSet(
            symbol='ETHUSD', broker_type='kraken_spot', strategy=GenerationStrategy.CONTINUOUS,
            windows=[GeneratedWindow(block_index=0, start_time=datetime(2025, 10, 1, tzinfo=timezone.utc),
                                     end_time=datetime(2025, 10, 1, 6, tzinfo=timezone.utc),
                                     regime=VolatilityRegime.HIGH, session=TradingSession.LONDON,
                                     estimated_ticks=1000, atr=0.5, split_reason='continuous_region')],
            generated_at=datetime(2025, 10, 1, tzinfo=timezone.utc), mode=GenerationStrategy.CONTINUOUS.value)
        loaded = ScenarioConfigLoader().load_from_profiles([window_set], 'backtesting/config_variant_base_test.json')

        assert scenario_set_override_lines(loaded.scenarios)

    def test_a_sweep_shows_its_base_once(self, monkeypatch):
        shown: List[int] = []
        monkeypatch.setattr('python.framework.optimization.optimization_runner.scenario_set_override_lines',
                            lambda scenarios: shown.append(len(scenarios)) or [])
        monkeypatch.setattr(OptimizationRunner, '_run_combinations',
                            lambda self, spec, base, combos, sweep_id: sweep_id)
        monkeypatch.setattr('python.framework.optimization.optimization_runner.ActivityRegistry',
                            lambda: type('_NoList', (), {'running': lambda *a, **k: contextlib.nullcontext()})())

        OptimizationRunner().run('cautious_macd_grid.json')

        assert len(shown) == 1

    def test_loading_a_set_alone_shows_nothing(self, tmp_path, capsys):
        path = _set_with(tmp_path, {'parallel_workers': False}, {'tick_processing_budget_ms': 0.4})

        ScenarioConfigLoader().load_config(path)

        assert '🔀' not in capsys.readouterr().out
