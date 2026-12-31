"""
FiniexTestingIDE - Backtest Configuration Cascade (#674)
Deep merging utility for multi-level config inheritance: a scenario's blocks over its set's global
block over the app's defaults, each step laying a named layer through the merge walk
"""

import copy
from typing import Any, Dict

from python.configuration.cascade.config_merge_walk import base_layer, merge_layer
from python.framework.types.config_types.config_layer_types import (
    BACKTEST_BLOCK_LAYERS,
    ConfigLayer,
    LayeredValues,
    MergeRule,
    MergeRules,
)

# The layers of each block, bottom up
LAYERS = BACKTEST_BLOCK_LAYERS

# How each block's keys are merged, by block and path
MERGE_RULES: MergeRules = {
    # A scenario's balances replace the parent level, they never accumulate currencies from it
    ('trade_simulator_config', 'balances'): MergeRule.ATOMIC,
    # One rule for the whole strategy: a parameter has none of its own
    ('strategy_config',): MergeRule.DEEP,
    ('stress_test_config', 'stale_data_stress', 'events'): MergeRule.WHOLE_LIST,
}


class BacktestCascade:
    """
    Handles deep merging of configuration dictionaries across multiple levels.

    Supports 3-level cascade for execution_config:
        app_config → global → scenario

    Supports 3-level cascade for trade_simulator_config:
        app_config → global → scenario

    Supports 2-level cascade for strategy_config and stress_test_config:
        global → scenario

    Key principle: Scenario values ALWAYS override global, global ALWAYS overrides app defaults.
    Merging is DEEP - nested dicts are merged recursively, not replaced - except where MERGE_RULES
    says otherwise.

    Each step names the layer it lays, in the order `LAYERS` declares for its block
    (held by tests/framework/config/test_config_layers.py), and every merged block carries the layer
    each of its values came from.
    """

    @staticmethod
    def merge_execution_config(
        app_defaults: LayeredValues,
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> LayeredValues:
        """
        3-level cascade merge for execution_config.

        Args:
            app_defaults: Defaults from app_config.json::scenario_execution_defaults, with their layers
            global_config: Global execution_config from scenario_set
            scenario_config: Scenario-specific execution_config

        Returns:
            Merged execution_config with scenario taking precedence, and the layer of each value
        """
        # Start with app defaults
        result = LayeredValues(values=copy.deepcopy(app_defaults.values),
                               value_layers=dict(app_defaults.value_layers),
                               replaced=dict(app_defaults.replaced))

        # Merge global config (overrides app defaults)
        if global_config:
            result = merge_layer(result, global_config, ConfigLayer.SCENARIO_SET_GLOBAL,
                                 rules=MERGE_RULES)

        # Merge scenario config (overrides everything)
        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 rules=MERGE_RULES)

        return result

    @staticmethod
    def merge_strategy_config(
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> LayeredValues:
        """
        2-level cascade merge for strategy_config.

        Args:
            global_config: Global strategy_config from scenario_set
            scenario_config: Scenario-specific strategy_config

        Returns:
            Merged strategy_config with scenario taking precedence, and the layer of each value
        """
        result = base_layer(global_config, ConfigLayer.SCENARIO_SET_GLOBAL, rules=MERGE_RULES)

        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 rules=MERGE_RULES)

        return result

    @staticmethod
    def merge_trade_simulator_config(
        app_defaults: LayeredValues,
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> LayeredValues:
        """
        3-level cascade merge for trade_simulator_config.

        Args:
            app_defaults: Defaults from app_config.json::default_trade_simulator_config, with their layers
            global_config: Global trade_simulator_config from scenario_set
            scenario_config: Scenario-specific trade_simulator_config

        Returns:
            Merged trade_simulator_config with scenario taking precedence, and the layer of each value
        """
        # Start with app defaults
        result = LayeredValues(values=copy.deepcopy(app_defaults.values),
                               value_layers=dict(app_defaults.value_layers),
                               replaced=dict(app_defaults.replaced))

        # Merge global config (overrides app defaults)
        if global_config:
            result = merge_layer(result, global_config, ConfigLayer.SCENARIO_SET_GLOBAL,
                                 rules=MERGE_RULES)

        # Merge scenario config (overrides everything)
        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 rules=MERGE_RULES)

        return result

    @staticmethod
    def merge_order_guard_config(
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> LayeredValues:
        """
        2-level cascade merge for order_guard_config.

        Args:
            global_config: Global order_guard_config from scenario_set
            scenario_config: Scenario-specific order_guard_config

        Returns:
            Merged order_guard_config with scenario taking precedence, and the layer of each value
        """
        result = base_layer(global_config, ConfigLayer.SCENARIO_SET_GLOBAL, rules=MERGE_RULES)

        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 rules=MERGE_RULES)

        return result

    @staticmethod
    def merge_stress_test_config(
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> LayeredValues:
        """
        2-level cascade merge for stress_test_config.

        Args:
            global_config: Global stress_test_config from scenario_set
            scenario_config: Scenario-specific stress_test_config

        Returns:
            Merged stress_test_config with scenario taking precedence, and the layer of each value
        """
        result = base_layer(global_config, ConfigLayer.SCENARIO_SET_GLOBAL, rules=MERGE_RULES)

        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 rules=MERGE_RULES)

        return result

    @staticmethod
    def apply_variant(block: LayeredValues, variant_block: Dict[str, Any]) -> LayeredValues:
        """
        Lay a variant's block over a scenario's cascaded block — the layer above every layer of
        the base (#674).

        Args:
            block: The scenario's block, cascaded, with its layers
            variant_block: The variant file's block of the same name

        Returns:
            The block with the variant taking precedence, and the layer of each value
        """
        return merge_layer(block, variant_block, ConfigLayer.VARIANT, rules=MERGE_RULES)
