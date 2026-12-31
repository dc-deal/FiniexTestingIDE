"""
Configuration layers (#674) — every source a configuration value can come from, named once.

A value of a run's configuration was set in one of these places: a file the run was given, a
file the application ships, the operator's workspace copy of one, a model's default, or worked
out at the start. Each pipeline lays them over one another in a fixed order, and every merge step
in the code names the layer it lays (`base_layer`, `merge_layer`, `fill_layer`,
`read_with_workspace_twin`), held complete by tests/framework/config/test_config_layers.py. A
merge that keeps them apart records, for each value, the layer that set it (`LayeredValues`).

This module imports nothing beyond the standard library: the merge utilities import it, and the
configuration types import those.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union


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
    SCENARIO_SET = 'scenario_set'                        # a scenario set's own top level — a set-wide declaration
    SCENARIO_SET_GLOBAL = 'scenario_set_global'          # a scenario set's `global` block
    SCENARIO = 'scenario'                                # one scenario's own block
    VARIANT = 'variant'                                  # a sweep's grid or a stress variant's block
    PROFILE = 'profile'                                  # an AutoTrader profile file
    RESOLVED = 'resolved'                                # worked out at the start, read from no one place
    COMMAND_LINE = 'command_line'                        # set by a flag the session was started with

    def is_workspace(self) -> bool:
        """
        Whether this layer is the operator's workspace copy of a shipped file.

        Returns:
            True for a workspace override
        """
        return self in _WORKSPACE_LAYERS

    def is_file_layer(self) -> bool:
        """
        Whether a file sets this layer's values — what the display at a run's start compares.

        Returns:
            True for a layer read from a configuration file; False for a model's default, what the
            start works out itself and a command-line flag
        """
        return self not in _NON_FILE_LAYERS

    def words(self) -> str:
        """
        How this layer reads beside a value, for an operator.

        Returns:
            The layer in words
        """
        return _LAYER_WORDS[self]


# Beside the members they describe; held to the workspace reads in both directions, and complete
# over every member, by tests/framework/config/test_config_layers.py
_WORKSPACE_LAYERS = frozenset({ConfigLayer.APP_CONFIG_WORKSPACE, ConfigLayer.MARKET_CONFIG_WORKSPACE})
_NON_FILE_LAYERS = frozenset({ConfigLayer.CODE_DEFAULT, ConfigLayer.RESOLVED, ConfigLayer.COMMAND_LINE})
_LAYER_WORDS = {
    ConfigLayer.CODE_DEFAULT: 'code default — set in no file',
    ConfigLayer.APP_CONFIG: 'app_config.json as shipped',
    ConfigLayer.APP_CONFIG_WORKSPACE: 'app_config.json in your workspace',
    ConfigLayer.MARKET_CONFIG: 'market_config.json as shipped',
    ConfigLayer.MARKET_CONFIG_WORKSPACE: 'market_config.json in your workspace',
    ConfigLayer.SCENARIO_SET: 'the scenario set',
    ConfigLayer.SCENARIO_SET_GLOBAL: "the scenario set's global block",
    ConfigLayer.SCENARIO: 'the scenario',
    ConfigLayer.VARIANT: 'the variant',
    ConfigLayer.PROFILE: 'your profile',
    ConfigLayer.RESOLVED: 'resolved at the start',
    ConfigLayer.COMMAND_LINE: 'a flag the session was started with',
}


# The order each pipeline lays its layers in, from the bottom up: a later layer wins.
#
# A backtest cascades per block. Only the two blocks that carry simulation fidelity have an
# app_config layer; the others start at the scenario set. VARIANT stands only under the blocks a
# variant kind may change (`VariantKind.allowed_blocks()`). A profile run seeds the quote currency's
# balance where no file sets one (RESOLVED).
BACKTEST_BLOCK_LAYERS: Dict[str, Tuple[ConfigLayer, ...]] = {
    'execution_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE,
                         ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO),
    'trade_simulator_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG,
                               ConfigLayer.APP_CONFIG_WORKSPACE, ConfigLayer.SCENARIO_SET_GLOBAL,
                               ConfigLayer.SCENARIO, ConfigLayer.RESOLVED),
    'strategy_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO,
                        ConfigLayer.VARIANT),
    'stress_test_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO,
                           ConfigLayer.VARIANT),
    'order_guard_config': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET_GLOBAL, ConfigLayer.SCENARIO),
}

# An AutoTrader session: the app's defaults under the profile, what the loader resolves on top, and
# the start's flags last — they are applied to the loaded configuration, after the loader decided.
AUTOTRADER_LAYERS: Tuple[ConfigLayer, ...] = (
    ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE, ConfigLayer.PROFILE,
    ConfigLayer.RESOLVED, ConfigLayer.COMMAND_LINE)

# A broker's entry, which both pipelines read from market_config.json.
BROKER_LAYERS: Tuple[ConfigLayer, ...] = (
    ConfigLayer.CODE_DEFAULT, ConfigLayer.MARKET_CONFIG, ConfigLayer.MARKET_CONFIG_WORKSPACE)

# app_config.json, as every pipeline and tool reads it.
APP_CONFIG_LAYERS: Tuple[ConfigLayer, ...] = (
    ConfigLayer.CODE_DEFAULT, ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE)

# The layers each section of an AutoTrader session's rendered profile takes its values from, in order.
SESSION_SECTION_LAYERS: Dict[str, Tuple[ConfigLayer, ...]] = {
    'blocks': AUTOTRADER_LAYERS,
    'strategy_config': AUTOTRADER_LAYERS,
    'market_entry': BROKER_LAYERS,
}

# The layers each section of a backtest's rendered scenario set takes its values from, in order — the
# sections beside the cascaded blocks of BACKTEST_BLOCK_LAYERS: the set's own declarations, the app's
# backtesting settings, each scenario's own fields (a generated window's are worked out by the generator)
# and its broker's entry and market rules.
RENDERED_SET_SECTION_LAYERS: Dict[str, Tuple[ConfigLayer, ...]] = {
    'set_declarations': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO_SET),
    'backtesting': APP_CONFIG_LAYERS,
    'scenario_fields': (ConfigLayer.CODE_DEFAULT, ConfigLayer.SCENARIO, ConfigLayer.RESOLVED),
    'market_entry': BROKER_LAYERS,
    'market_rules': BROKER_LAYERS,
}


# Where a value stands in its block: the keys from the block's top down to it. An entry of a list
# merged by an identifier (`MergeByKey`) is addressed by that identifier. A tuple rather than
# a dotted string, so a key or an identifier that holds a dot needs no escaping.
ConfigPath = Tuple[str, ...]

class MergeRule(StrEnum):
    """
    How a merge lays a key's value over the one below it (#674).

    A configuration declares its rules by path (`MergeRules`); the merge finds a key by the last
    name of its path, at any depth.
    """
    DEEP = 'deep'              # a mapping is opened: each value inside inherits on its own
    ATOMIC = 'atomic'          # a mapping is replaced whole: one value, one layer for all under it
    WHOLE_LIST = 'whole_list'  # a list is replaced whole


@dataclass(frozen=True)
class MergeByKey:
    """
    The rule of a list whose entries are merged one by one (#674).

    Args:
        identifier: The key that names an entry: entries with the same identifier are merged, one
            with a new identifier is appended
    """
    identifier: str


# The merge rules of one configuration, by the path of the key. Every free mapping and every list
# carries one, held by tests/framework/config/test_merge_rules.py; a field that is a model of its
# own merges deep by its structure and carries none. DEEP and WHOLE_LIST state what the merge does
# anyway, ATOMIC and MergeByKey change it.
MergeRules = Dict[ConfigPath, Union[MergeRule, MergeByKey]]


# Which layer set each value of a block. One entry per value, by the leaf rule of the merge
# utilities: a value that is no dict, a list, an empty dict, and the whole value of an atomic key —
# an atomic key is replaced as a whole, so it has one layer for everything under it.
ValueLayers = Dict[ConfigPath, ConfigLayer]


@dataclass(frozen=True)
class ReplacedValue:
    """
    A value a merge step wrote over, and the layer that had set it.

    Args:
        layer: The layer that had set the value
        value: The value it held
    """
    layer: ConfigLayer
    value: Any


# What each merge step wrote over, by the path of the value it wrote: the value and layer directly
# below the one that won. Recorded only where one value replaced one value — a new key, a dict filled
# or replaced whole, and a list entry's identifier have none.
ReplacedValues = Dict[ConfigPath, ReplacedValue]


@dataclass(frozen=True)
class LayeredValues:
    """
    A block's merged values, the layer each of them came from, and what each merge step replaced.

    The layer is the granularity: which file stood behind a layer in a given run is what the run's
    record keeps (its frozen copies, the base of a variant, the workspace twin that was read).

    Args:
        values: The merged values
        value_layers: The layer that set each value, by its path in `values`
        replaced: The value and layer each merge step wrote over, by the same path (#674)
    """
    values: Dict[str, Any]
    value_layers: ValueLayers
    replaced: ReplacedValues = field(default_factory=dict)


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
        value_layers: Which of the two set each value of `merged`; None where `layers` is None
        replaced: The shipped value each value of the twin wrote over; empty where no twin was read
            or `layers` is None
    """
    shipped: Optional[Dict[str, Any]]
    override: Dict[str, Any]
    merged: Dict[str, Any]
    twin_path: Optional[Path]
    layers: Optional[Tuple[ConfigLayer, ConfigLayer]]
    value_layers: Optional[ValueLayers] = None
    replaced: ReplacedValues = field(default_factory=dict)


@dataclass(frozen=True)
class LayerListingRow:
    """
    One value of a configuration's rendered document, with the layer that set it (#674).

    Args:
        path: The value's path in the rendered document
        value: The value
        layer: The layer that set it
        replaced: The value and layer a merge step replaced there; None where no step replaced one
    """
    path: ConfigPath
    value: Any
    layer: ConfigLayer
    replaced: Optional[ReplacedValue] = None


@dataclass(frozen=True)
class ConfigLayerListing:
    """
    Every value of one configuration file with the layer that set it, as a run of it would record
    them (#674).

    Args:
        configuration_name: The file, as the configuration directory names it
        rows: Every value, in the rendered document's order
        scenario_names: A scenario set's scenarios in their order — every one, or the one asked
            for; empty for a profile
    """
    configuration_name: str
    rows: List[LayerListingRow]
    scenario_names: List[str] = field(default_factory=list)
