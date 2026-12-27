"""
WindowMaterializer Tests
========================
Unit tests for the single home of the generator's cross-cutting plumbing: role assignment
(#367), quote-currency balance seeding (#265), naming, and regime/session passthrough.
"""

from datetime import datetime, timezone

from python.configuration.cascade.backtest_cascade import BacktestCascade
from python.configuration.cascade.config_merge_walk import base_layer
from python.framework.types.config_types.config_layer_types import ConfigLayer, LayeredValues
from python.framework.types.config_types.robustness_config_types import (
    RobustnessConfig,
    RobustnessRole,
)
from python.framework.types.market_types.market_volatility_profile_types import (
    TradingSession,
    VolatilityRegime,
)
from python.framework.types.scenario_types.scenario_generator_types import GenerationStrategy
from python.framework.types.scenario_types.window_set_types import GeneratedWindow, WindowSet
from python.scenario.generator.window_materializer import WindowMaterializer
from tests.data.scenario_generator.conftest import utc

_CASCADE_KEYS = ('strategy_config', 'execution_config', 'trade_simulator_config')


def make_window_set(
    n: int,
    strategy: GenerationStrategy = GenerationStrategy.CONTINUOUS,
    symbol: str = 'ETHUSD',
    broker: str = 'kraken_spot',
) -> WindowSet:
    """Build a WindowSet with n consecutive 6h windows for testing."""
    windows = [
        GeneratedWindow(
            block_index=i,
            start_time=utc(2025, 10, 1 + i),
            end_time=utc(2025, 10, 1 + i, 6),
            regime=VolatilityRegime.HIGH,
            session=TradingSession.LONDON,
            estimated_ticks=1000,
            atr=0.5,
            split_reason='continuous_region',
        )
        for i in range(n)
    ]
    return WindowSet(
        symbol=symbol,
        broker_type=broker,
        strategy=strategy,
        windows=windows,
        generated_at=datetime.now(timezone.utc),
        mode=strategy.value,
    )


# =============================================================================
# ROLE ASSIGNMENT
# =============================================================================

class TestAssignRoles:
    """Tests for time-ordered IS/OOS role assignment."""

    def test_disabled_returns_none(self):
        """Robustness off → no roles."""
        materializer = WindowMaterializer()
        assert materializer.assign_roles(make_window_set(4), None) is None
        assert materializer.assign_roles(
            make_window_set(4), RobustnessConfig(enabled=False)) is None

    def test_enabled_time_ordered(self):
        """Robustness on → time-ordered IS then OOS, correct split."""
        materializer = WindowMaterializer()
        roles = materializer.assign_roles(
            make_window_set(4), RobustnessConfig(enabled=True, oos_split=0.5))
        assert roles == [
            RobustnessRole.IN_SAMPLE, RobustnessRole.IN_SAMPLE,
            RobustnessRole.OUT_OF_SAMPLE, RobustnessRole.OUT_OF_SAMPLE,
        ]


# =============================================================================
# SCENARIO DICTS (save path)
# =============================================================================

class TestToScenarioDicts:
    """Tests for the saved scenario-set dict materialization."""

    def test_no_cascade_keys(self):
        """Generated scenario dicts carry NO per-scenario cascade keys."""
        materializer = WindowMaterializer()
        dicts = materializer.to_scenario_dicts(make_window_set(3))
        for d in dicts:
            assert not any(k in d for k in _CASCADE_KEYS)

    def test_role_present_when_enabled(self):
        """Robustness on → each dict carries a role; off → no role key."""
        materializer = WindowMaterializer()
        with_robust = materializer.to_scenario_dicts(
            make_window_set(4), RobustnessConfig(enabled=True, oos_split=0.5))
        assert [d['role'] for d in with_robust] == [
            'in_sample', 'in_sample', 'out_of_sample', 'out_of_sample']

        without = materializer.to_scenario_dicts(make_window_set(4))
        assert all('role' not in d for d in without)

    def test_blocks_naming_three_part(self):
        """Blocks names are the 3-part symbol_mode_NN form (report-parseable)."""
        materializer = WindowMaterializer()
        dicts = materializer.to_scenario_dicts(
            make_window_set(2, strategy=GenerationStrategy.BLOCKS))
        assert dicts[0]['scenario_name'] == 'ETHUSD_blocks_01'
        assert dicts[1]['scenario_name'] == 'ETHUSD_blocks_02'


# =============================================================================
# SINGLE SCENARIOS (profile in-memory path)
# =============================================================================

def _global(values: dict) -> LayeredValues:
    """
    A block as a scenario set's `global` holds it, with its layers.

    Args:
        values: The block

    Returns:
        The block, every value in the scenario set's global layer
    """
    return base_layer(values, ConfigLayer.SCENARIO_SET_GLOBAL, atomic_keys=BacktestCascade.ATOMIC_KEYS)


class TestToSingleScenarios:
    """Tests for the in-memory SingleScenario materialization."""

    def _materialize(self, window_set, robustness=None, balances=None):
        materializer = WindowMaterializer()
        return materializer.to_single_scenarios(
            window_set,
            global_strategy=_global({'worker_instances': {}}),
            global_execution=_global({}),
            merged_trade_simulator=_global({'balances': balances if balances is not None else {}}),
            global_stress=_global({}),
            global_order_guard=_global({}),
            robustness=robustness,
            start_index=0,
        )

    def test_per_scenario_quote_balance(self):
        """Each scenario gets the symbol's authoritative quote-currency balance (#265)."""
        scenarios = self._materialize(make_window_set(2))  # ETHUSD → USD
        for s in scenarios:
            assert 'USD' in s.trade_simulator_config['balances']

    def test_a_seeded_quote_balance_is_the_loaders(self):
        """A balance the profile run seeds makes `balances` the loader's, a single value (#674)."""
        for s in self._materialize(make_window_set(2)):
            assert s.value_layers['trade_simulator_config'][('balances',)] is ConfigLayer.RESOLVED

    def test_a_quote_balance_the_file_sets_keeps_its_layer(self):
        """Where the file already holds the quote currency, nothing is seeded and nothing moves."""
        for s in self._materialize(make_window_set(2), balances={'USD': 5000.0}):
            assert s.trade_simulator_config['balances'] == {'USD': 5000.0}
            assert s.value_layers['trade_simulator_config'][('balances',)] is ConfigLayer.SCENARIO_SET_GLOBAL

    def test_every_block_carries_its_own_layers(self):
        """Each scenario holds its own copy of each block's layers, so one scenario's write stays its own."""
        first, second = self._materialize(make_window_set(2))
        assert set(first.value_layers) == {'strategy_config', 'execution_config', 'trade_simulator_config',
                                           'stress_test_config', 'order_guard_config'}
        for block in first.value_layers:
            assert first.value_layers[block] is not second.value_layers[block]

    def test_regime_session_passthrough(self):
        """Regime / session are carried from the source window."""
        scenarios = self._materialize(make_window_set(2))
        for s in scenarios:
            assert s.regime == VolatilityRegime.HIGH.value
            assert s.session == TradingSession.LONDON.value
            assert s.is_profile_run is True

    def test_index_continuity_and_roles(self):
        """scenario_index is continuous from start_index; roles assigned when enabled."""
        scenarios = self._materialize(
            make_window_set(4), RobustnessConfig(enabled=True, oos_split=0.5))
        assert [s.scenario_index for s in scenarios] == [0, 1, 2, 3]
        assert [s.role for s in scenarios] == [
            RobustnessRole.IN_SAMPLE, RobustnessRole.IN_SAMPLE,
            RobustnessRole.OUT_OF_SAMPLE, RobustnessRole.OUT_OF_SAMPLE,
        ]

    def test_start_index_offset(self):
        """start_index offsets the scenario indices (multi-set merge)."""
        materializer = WindowMaterializer()
        scenarios = materializer.to_single_scenarios(
            make_window_set(2),
            global_strategy=_global({}), global_execution=_global({}),
            merged_trade_simulator=_global({'balances': {}}),
            global_stress=_global({}), global_order_guard=_global({}),
            robustness=None, start_index=5,
        )
        assert [s.scenario_index for s in scenarios] == [5, 6]
