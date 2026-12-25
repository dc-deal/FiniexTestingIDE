"""
The strategy lifecycle as the repository ships it (#628): one reference strategy carried from its
backtest through a sweep, a confirmation over a week the sweep never saw and a stress variant, to a
dry run and a real-money template — each profile naming the confirmation in `deployment.tested_by`.

Nothing here runs a backtest: the chain's runs take minutes, and what decays unseen is how its
files refer to each other, which loading them shows.
"""

import copy
import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
)
from python.framework.types.composite_types import TwinPairingState
from python.framework.types.config_types.config_variant_types import VariantKind
from python.framework.validators.twin_pairing_validator import compare_twin
from python.scenario.scenario_config_loader import ScenarioConfigLoader

_ROOT = Path(__file__).resolve().parents[3]
_SETS = _ROOT / 'configs' / 'scenario_sets'
_BACKTEST = 'trend_channel_reference_ethusd_backtest.json'
_SWEEP = 'trend_channel_reference_ethusd_grid.json'
_CONFIRMATION = 'trend_channel_reference_ethusd_confirmation.json'
_STRESS_VARIANT = 'trend_channel_reference_ethusd_confirmation_stress.json'
# The chain's AutoTrader profiles, in the order the lifecycle reaches them
_PROFILES = [
    'configs/autotrader_profiles/observation/trend_channel_reference_ethusd_dry_run.json',
    'configs/autotrader_profiles/production/trend_channel_reference_ethusd_production.json',
]


def _strategy_of(set_file: str) -> Dict[str, Any]:
    """
    The strategy a chain set declares for all its scenarios.

    Args:
        set_file: The scenario set's file name

    Returns:
        Its global strategy_config, as written
    """
    document = json.loads((_SETS / set_file).read_text(encoding='utf-8'))
    return document['global']['strategy_config']


def _with_grid_point(strategy: Dict[str, Any], grid: Dict[str, List[Any]],
                     point_source: Dict[str, Any]) -> Dict[str, Any]:
    """
    A strategy with the values another strategy holds at the grid's paths.

    Args:
        strategy: The strategy the grid varies
        grid: The sweep's grid, dotted path to its candidate values
        point_source: The strategy whose values at those paths are taken

    Returns:
        A copy of the strategy with those values
    """
    result = copy.deepcopy(strategy)
    for dotted_path in grid:
        *parents, key = dotted_path.split('.')
        target, source = result, point_source
        for part in parents:
            target, source = target[part], source[part]
        target[key] = source[key]
    return result


def _grid_value(strategy: Dict[str, Any], dotted_path: str) -> Any:
    """
    The value a strategy holds at one of the grid's paths.

    Args:
        strategy: The strategy
        dotted_path: The grid's path, e.g. decision_logic_config.sl_mult

    Returns:
        The value there
    """
    value: Any = strategy
    for part in dotted_path.split('.'):
        value = value[part]
    return value


class TestEveryProfileRunsTheConfirmedStrategy:

    @pytest.mark.parametrize('profile', _PROFILES)
    def test_it_names_the_confirmation_and_pairs_with_it(self, profile):
        config = load_autotrader_config(profile)
        pairing = compare_twin(config.deployment.tested_by, render_autotrader_profile(config))

        assert config.deployment.tested_by == _CONFIRMATION
        assert pairing.state is TwinPairingState.SAME, (pairing.reason, pairing.changes)
        assert pairing.left_out == ()

    @pytest.mark.parametrize('profile', _PROFILES)
    def test_it_trades_the_symbol_the_confirmation_traded(self, profile):
        """The pairing compares the strategy part only, so the market is held here."""
        config = load_autotrader_config(profile)
        scenarios = ScenarioConfigLoader().load_config(_CONFIRMATION).scenarios

        assert {(s.symbol, s.data_broker_type) for s in scenarios} == {
            (config.symbol, config.broker_type)}


class TestEachSetBuildsOnTheOneBefore:

    def test_the_sweep_varies_the_backtest(self):
        assert OptimizationConfigLoader().load_spec(_SWEEP).base_scenario_set == _BACKTEST

    def test_the_confirmation_is_the_backtest_at_one_point_of_the_grid(self):
        """It is copied from the sweep's ranking by hand, so only the grid's paths may move."""
        grid = OptimizationConfigLoader().load_spec(_SWEEP).grid
        backtest = _strategy_of(_BACKTEST)
        confirmation = _strategy_of(_CONFIRMATION)

        assert _with_grid_point(backtest, grid, confirmation) == confirmation
        for dotted_path, candidates in grid.items():
            assert _grid_value(confirmation, dotted_path) in candidates, dotted_path

    def test_the_confirmation_week_comes_after_every_window_the_sweep_saw(self):
        loader = ScenarioConfigLoader()
        swept = loader.load_config(_BACKTEST).scenarios
        confirmed = loader.load_config(_CONFIRMATION).scenarios

        last_swept = max(scenario.end_date for scenario in swept)
        assert all(scenario.start_date > last_swept for scenario in confirmed)

    def test_the_stress_variant_lays_a_stress_test_over_the_confirmation(self):
        loader = ScenarioConfigLoader()
        variant = loader.load_config(_STRESS_VARIANT)
        confirmation = loader.load_config(_CONFIRMATION)

        assert variant.variant.variant_kind is VariantKind.STRESS_VARIANT
        assert variant.variant.base_scenario_set == _CONFIRMATION
        assert ([s.name for s in variant.scenarios]
                == [s.name for s in confirmation.scenarios])
        assert all(s.stress_test_config for s in variant.scenarios)
