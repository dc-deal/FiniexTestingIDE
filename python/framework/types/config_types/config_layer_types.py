"""
Configuration layers (#674) — every source a configuration value can come from, named once.

A value of a run's configuration was set in one of these places: a file the run was given, a
file the application ships, the operator's workspace copy of one, a model's default, or worked
out at the start. Each pipeline lays them over one another in a fixed order, and every merge step
in the code names the layer it lays (`merge_layer`, `fill_layer`, `read_with_workspace_twin`),
held complete by tests/framework/config/test_config_layers.py.

This module imports nothing beyond the standard library: the merge utilities import it, and the
configuration types import those.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


class ConfigLayer(StrEnum):
    """
    One source a configuration value can come from.

    The values are stored: a carry-over comparison records the layer each changed value came from.
    """
    CODE_DEFAULT = 'code_default'                        # set in no file — a model or parameter default
    APP_CONFIG = 'app_config'                            # app_config.json as shipped
    APP_CONFIG_WORKSPACE = 'app_config_workspace'        # the workspace override of app_config.json
    MARKET_CONFIG = 'market_config'                      # the broker's entry in market_config.json
    MARKET_CONFIG_WORKSPACE = 'market_config_workspace'  # its workspace override
    SCENARIO_SET_GLOBAL = 'scenario_set_global'          # a scenario set's `global` block
    SCENARIO = 'scenario'                                # one scenario's own block
    VARIANT = 'variant'                                  # a sweep's grid or a stress variant's block
    PROFILE = 'profile'                                  # an AutoTrader profile file
    RESOLVED = 'resolved'                                # worked out at the start, read from no one place

    def is_workspace(self) -> bool:
        """
        Whether this layer is the operator's workspace copy of a shipped file.

        Returns:
            True for a workspace override
        """
        return self in _WORKSPACE_LAYERS


# Beside the members they describe; held to the workspace reads in both directions by
# tests/framework/config/test_config_layers.py
_WORKSPACE_LAYERS = frozenset({ConfigLayer.APP_CONFIG_WORKSPACE, ConfigLayer.MARKET_CONFIG_WORKSPACE})


# The order each pipeline lays its layers in, from the bottom up: a later layer wins.
#
# A backtest cascades per block. Only the two blocks that carry simulation fidelity have an
# app_config layer; the others start at the scenario set. VARIANT stands only under the blocks a
# variant kind may change (`VariantKind.allowed_blocks()`).
BACKTEST_BLOCK_LAYERS: Dict[str, Tuple[ConfigLayer, ...]] = {
    'execution_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE,
                         ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO),
    'trade_simulator_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG,
                               ConfigLayer.APP_CONFIG_WORKSPACE, ConfigLayer.SCENARIO_SET_GLOBAL,
                               ConfigLayer.SCENARIO),
    'strategy_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO,
                        ConfigLayer.VARIANT),
    'stress_test_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO,
                           ConfigLayer.VARIANT),
    'order_guard_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO),
}

# An AutoTrader session: the app's defaults under the profile, and what the loader resolves on top.
AUTOTRADER_LAYERS: Tuple[ConfigLayer, ...] = (
    ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE, ConfigLayer.PROFILE,
    ConfigLayer.RESOLVED)

# A broker's entry, which both pipelines read from market_config.json.
BROKER_LAYERS: Tuple[ConfigLayer, ...] = (
    ConfigLayer.CODE_DEFAULT, ConfigLayer.MARKET_CONFIG, ConfigLayer.MARKET_CONFIG_WORKSPACE)


@dataclass(frozen=True)
class WorkspaceTwinRead:
    """
    A shipped configuration file read with its workspace twin laid over it.

    Args:
        shipped: The shipped file as it holds it; None when it does not exist
        override: The workspace twin as it holds it; empty when none was read
        merged: The twin laid over the shipped file; the shipped file alone when no twin was read
        twin_path: The twin that was read; None when none exists, the configuration is isolated, or
            the shipped file is missing
        layers: The two layers the read names — the shipped file's and the twin's; None for a file
            that is no layer of a run's configuration
    """
    shipped: Optional[Dict[str, Any]]
    override: Dict[str, Any]
    merged: Dict[str, Any]
    twin_path: Optional[Path]
    layers: Optional[Tuple[ConfigLayer, ConfigLayer]]
