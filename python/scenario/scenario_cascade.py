"""
FiniexTestingIDE - Scenario Configuration Cascade System
Deep merging utility for multi-level config inheritance
"""

import copy
from typing import Any, Dict

from python.framework.types.config_types.config_layer_types import ConfigLayer
from python.framework.utils.config_merge_utils import merge_layer


class ScenarioCascade:
    """
    Handles deep merging of configuration dictionaries across multiple levels.

    Supports 3-level cascade for execution_config:
        app_config → global → scenario

    Supports 3-level cascade for trade_simulator_config:
        app_config → global → scenario

    Supports 2-level cascade for strategy_config and stress_test_config:
        global → scenario

    Key principle: Scenario values ALWAYS override global, global ALWAYS overrides app defaults.
    Merging is DEEP - nested dicts are merged recursively, not replaced.

    Each step names the layer it lays, in the order `BACKTEST_BLOCK_LAYERS` declares for its block
    (held by tests/framework/config/test_config_layers.py).
    """

    @staticmethod
    def merge_execution_config(
        app_defaults: Dict[str, Any],
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        3-level cascade merge for execution_config.

        Args:
            app_defaults: Defaults from app_config.json::scenario_execution_defaults
            global_config: Global execution_config from scenario_set
            scenario_config: Scenario-specific execution_config

        Returns:
            Merged execution_config with scenario taking precedence
        """
        # Start with app defaults
        result = copy.deepcopy(app_defaults)

        # Merge global config (overrides app defaults)
        if global_config:
            result = merge_layer(result, global_config, ConfigLayer.SCENARIO_SET_GLOBAL,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        # Merge scenario config (overrides everything)
        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        return result

    @staticmethod
    def merge_strategy_config(
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        2-level cascade merge for strategy_config.

        Args:
            global_config: Global strategy_config from scenario_set
            scenario_config: Scenario-specific strategy_config

        Returns:
            Merged strategy_config with scenario taking precedence
        """
        result = copy.deepcopy(global_config)

        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        return result

    @staticmethod
    def merge_trade_simulator_config(
        app_defaults: Dict[str, Any],
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        3-level cascade merge for trade_simulator_config.

        Args:
            app_defaults: Defaults from app_config.json::default_trade_simulator_config
            global_config: Global trade_simulator_config from scenario_set
            scenario_config: Scenario-specific trade_simulator_config

        Returns:
            Merged trade_simulator_config with scenario taking precedence
        """
        # Start with app defaults
        result = copy.deepcopy(app_defaults)

        # Merge global config (overrides app defaults)
        if global_config:
            result = merge_layer(result, global_config, ConfigLayer.SCENARIO_SET_GLOBAL,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        # Merge scenario config (overrides everything)
        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        return result

    @staticmethod
    def merge_order_guard_config(
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        2-level cascade merge for order_guard_config.

        Args:
            global_config: Global order_guard_config from scenario_set
            scenario_config: Scenario-specific order_guard_config

        Returns:
            Merged order_guard_config with scenario taking precedence
        """
        result = copy.deepcopy(global_config)

        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        return result

    @staticmethod
    def merge_stress_test_config(
        global_config: Dict[str, Any],
        scenario_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        2-level cascade merge for stress_test_config.

        Args:
            global_config: Global stress_test_config from scenario_set
            scenario_config: Scenario-specific stress_test_config

        Returns:
            Merged stress_test_config with scenario taking precedence
        """
        result = copy.deepcopy(global_config)

        if scenario_config:
            result = merge_layer(result, scenario_config, ConfigLayer.SCENARIO,
                                 atomic_keys=ScenarioCascade.ATOMIC_KEYS)

        return result

    @staticmethod
    def apply_variant(block: Dict[str, Any], variant_block: Dict[str, Any]) -> Dict[str, Any]:
        """
        Lay a variant's block over a scenario's cascaded block — the layer above every layer of
        the base (#674).

        Args:
            block: The scenario's block, cascaded
            variant_block: The variant file's block of the same name

        Returns:
            The block with the variant taking precedence
        """
        return merge_layer(block, variant_block, ConfigLayer.VARIANT, atomic_keys=ScenarioCascade.ATOMIC_KEYS)

    # Keys that are replaced entirely during merge, never deep-merged.
    # balances: a scenario's balances dict must replace the parent level,
    # not accumulate currencies from app_config defaults.
    ATOMIC_KEYS = {'balances'}
