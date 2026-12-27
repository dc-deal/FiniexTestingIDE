"""
Rendered scenario set builder (#547) — what a backtest RUNS with, as one document.

A scenario set is the input to a cascade: the `app_config` layer under its global block, the
global block under each scenario, and a schema default for every parameter no file sets. The
run-config store freezes the file the run was given; this document is the result. Per scenario it
holds the strategy with every default filled in, each block the scenario's subprocess reads, and
what that subprocess reads outside the blocks — the broker's entry in `market_config.json` and the
market rules of its market type. At run level it holds the `backtesting` settings and the history
limits.

It is rendered where the run header is written, which names it, at the moment the source is
registered: a file edited while the run is in flight must not change what the run says it ran.
Nothing is constructed for it. The strategy goes through the renderer an AutoTrader session uses,
so the strategy of a session and of its backtest read alike; each block is laid over its model's
defaults, the values `ProcessScenarioConfig.from_scenario` falls back to.

A record, never a schema: nothing reads it back into a run. It names no run, time or path, so two
runs given the same configuration name the same document.
"""

from typing import Any, Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.cascade import app_config_cascade, backtest_cascade, market_cascade
from python.configuration.cascade.config_merge_walk import fill_layer, trace_layers
from python.configuration.config_file_loader import ConfigFileLoader
from python.configuration.market_config_loader import MarketConfigFileLoader
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.constants.scenario_set_constants import SET_DECLARATIONS
from python.framework.factory.strategy_config_renderer import (
    name_injected_types,
    render_strategy_config,
)
from python.framework.types.config_types.autotrader_defaults_config_types import OrderGuardDefaults
from python.framework.types.config_types.backtesting_config_types import (
    DefaultScenarioExecutionConfig,
    TradeSimulatorDefaults,
)
from python.framework.types.config_types.config_layer_types import (
    BACKTEST_BLOCK_LAYERS,
    RENDERED_SET_SECTION_LAYERS,
    ConfigLayer,
    ConfigPath,
    LayeredValues,
    ReplacedValues,
    ValueLayers,
)
from python.framework.types.config_types.config_variant_types import VariantBase
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.scenario_types.scenario_set_types import SingleScenario
from python.framework.types.trading_env_types.order_types import OrderFeature
from python.framework.types.trading_env_types.stress_test_types import StressTestConfig
from python.framework.utils.config_fingerprint_utils import to_plain


def render_scenario_set(
    scenarios: List[SingleScenario],
    run_purpose: RunPurpose,
    features_beyond_venue: List[OrderFeature],
    robustness: RobustnessConfig,
    app_config: AppConfigManager,
    variant: Optional[VariantBase] = None,
) -> Dict[str, Any]:
    """
    Render the configuration a backtest runs with.

    Args:
        scenarios: The run's scenarios, cascaded — a sweep combination's with its overrides applied
        run_purpose: What the run is for, as the set declares it
        features_beyond_venue: The order features the set declares its venue need not hold
        robustness: The set-wide robustness block
        app_config: Application configuration
        variant: The base a variant run derives from (#674) — a `variant` block names it, and a
            scenario set given as it is carries none, so its document and its id stay what they were

    Returns:
        The rendered document, JSON-serialisable
    """
    market_config = MarketConfigManager()
    execution_defaults = app_config.get_scenario_execution_defaults()
    document = {
        'kind': RunConfigKind.SCENARIO_SET_RENDERED.value,
        'run_purpose': run_purpose.value,
        'features_beyond_venue': [feature.value for feature in features_beyond_venue],
        'robustness': to_plain(robustness),
        'backtesting': {
            'execution': to_plain(app_config.get_execution_config()),
            'data_validation': to_plain(app_config.get_data_validation_config()),
            'history': {
                'bar_max_history': app_config.get_bar_max_history(),
                'order_history_max': app_config.get_order_history_max(),
                'trade_history_max': app_config.get_trade_history_max(),
            },
        },
        'scenarios': {
            scenario.name: render_scenario(scenario, execution_defaults, market_config)
            for scenario in scenarios
        },
    }
    if variant is not None:
        document['variant'] = variant.to_document()
    return document


def render_scenario(
    scenario: SingleScenario,
    execution_defaults: Dict[str, Any],
    market_config: MarketConfigManager,
) -> Dict[str, Any]:
    """
    Render one scenario as its subprocess reads it.

    Args:
        scenario: The scenario, cascaded
        execution_defaults: The app's per-scenario execution defaults
        market_config: The market configuration, local override included

    Returns:
        The scenario's section of the document
    """
    return {
        'symbol': scenario.symbol,
        'data_broker_type': scenario.data_broker_type,
        'data_sentiment_type': scenario.data_sentiment_type,
        'start_date': scenario.start_date.isoformat(),
        'end_date': scenario.end_date.isoformat() if scenario.end_date else None,
        'max_ticks': scenario.max_ticks,
        'role': scenario.role.value,
        'regime': scenario.regime,
        'session': scenario.session,
        'strategy_config': render_strategy_config(scenario.strategy_config),
        'execution_config': _over_defaults(
            DefaultScenarioExecutionConfig(), scenario.resolve_execution_config(execution_defaults)),
        'trade_simulator_config': _over_defaults(
            TradeSimulatorDefaults(), scenario.trade_simulator_config or {}),
        'order_guard_config': to_plain(OrderGuardDefaults(**(scenario.order_guard_config or {}))),
        'stress_test_config': to_plain(StressTestConfig.from_dict(scenario.stress_test_config)),
        'market_entry': to_plain(market_config.get_broker_entry(scenario.data_broker_type)),
        'market_rules': to_plain(market_config.get_market_rules_for_broker(scenario.data_broker_type)),
    }


def _over_defaults(defaults: Any, block: Dict[str, Any]) -> Dict[str, Any]:
    """
    Lay a block over its model's defaults, as the subprocess reads it: a value the block holds
    stands as given, a value it lacks — at any depth — is the model's.

    Args:
        defaults: The block's model, constructed with its defaults
        block: The block as the scenario holds it

    Returns:
        The complete block, JSON-serialisable
    """
    return to_plain(fill_layer(block, to_plain(defaults), ConfigLayer.CODE_DEFAULT))


# The run-level sections a rendered scenario set takes from app_config, each with the path the file
# holds it under
_BACKTESTING_SECTIONS: Dict[str, ConfigPath] = {
    'execution': ('backtesting', 'execution'),
    'data_validation': ('backtesting', 'data_validation'),
    'history': ('history',),
}
# A rendered scenario's sections read from the market configuration
_MARKET_SECTIONS = ('market_entry', 'market_rules')


def render_scenario_set_layers(
    scenarios: List[SingleScenario],
    document: Dict[str, Any],
    declaration_layers: ValueLayers,
) -> ValueLayers:
    """
    Which configuration layer set each value of a rendered scenario set — the map beside the document
    (#674).

    Every leaf is named by its path in the document: the set-wide declarations by the set's file, the
    run-level settings by app_config's own read, each scenario's cascaded blocks by the layers its
    cascade recorded, its own fields by its entry or the generator, and its broker's entry and market
    rules by the market configuration's read; a value no file sets is the model's default. The
    document's `kind` is a constant and its `variant` section a reference the run writes, so neither
    is named.

    Args:
        scenarios: The run's scenarios, as the document was rendered from them
        document: The document `render_scenario_set` produced for them
        declaration_layers: Which set-wide declarations the set's file sets

    Returns:
        The layer of each value, by its path in the document
    """
    return _trace_rendered_set(scenarios, document, declaration_layers).value_layers


def render_scenario_set_replaced(
    scenarios: List[SingleScenario],
    document: Dict[str, Any],
    declaration_layers: ValueLayers,
) -> ReplacedValues:
    """
    What a merge step replaced under the values of a rendered scenario set (#674): the workspace twin
    of app_config under the run-level settings, each scenario's cascade under its blocks, the market
    twin under its broker's entry and market rules.

    Args:
        scenarios: The run's scenarios, as the document was rendered from them
        document: The document `render_scenario_set` produced for them
        declaration_layers: Which set-wide declarations the set's file sets

    Returns:
        The replaced value and its layer, by the path in the document the layer map names
    """
    return _trace_rendered_set(scenarios, document, declaration_layers).replaced


def _trace_rendered_set(
    scenarios: List[SingleScenario],
    document: Dict[str, Any],
    declaration_layers: ValueLayers,
) -> LayeredValues:
    """
    The layer of each value of a rendered scenario set, and what a merge step replaced under it.

    Args:
        scenarios: The run's scenarios, as the document was rendered from them
        document: The document `render_scenario_set` produced for them
        declaration_layers: Which set-wide declarations the set's file sets

    Returns:
        The document's values with their layers and replaced values, by their paths in it
    """
    layers: ValueLayers = {}
    replaced: ReplacedValues = {}
    declarations = {key: document[key] for key in SET_DECLARATIONS}
    layers.update(trace_layers(declarations, declaration_layers, (),
                               RENDERED_SET_SECTION_LAYERS['set_declarations']).value_layers)
    for section, file_prefix in _BACKTESTING_SECTIONS.items():
        traced = trace_layers(document['backtesting'][section], ConfigFileLoader.get_value_layers(), file_prefix,
                              RENDERED_SET_SECTION_LAYERS['backtesting'], app_config_cascade.MERGE_RULES,
                              file_replaced=ConfigFileLoader.get_replaced_values())
        _add_prefixed(layers, replaced, ('backtesting', section), traced)
    for scenario in scenarios:
        prefix = ('scenarios', scenario.name)
        for traced_prefix, traced in _scenario_traced(scenario, document['scenarios'][scenario.name]):
            _add_prefixed(layers, replaced, prefix + traced_prefix, traced)
        name_injected_types(layers, document['scenarios'][scenario.name]['strategy_config'],
                            prefix + ('strategy_config',))
    return LayeredValues(values=document, value_layers=layers, replaced=replaced)


def _scenario_traced(scenario: SingleScenario, section: Dict[str, Any]) -> List[Tuple[ConfigPath, LayeredValues]]:
    """
    Each part of one rendered scenario with the layer of its values and what a merge step replaced.

    Args:
        scenario: The scenario, cascaded
        section: Its section of the rendered document

    Returns:
        Each part's path in the section and its traced values
    """
    fields = {key: value for key, value in section.items()
              if key not in BACKTEST_BLOCK_LAYERS and key not in _MARKET_SECTIONS}
    parts: List[Tuple[ConfigPath, LayeredValues]] = [
        ((), trace_layers(fields, scenario.field_layers, (), RENDERED_SET_SECTION_LAYERS['scenario_fields']))]
    for block, order in BACKTEST_BLOCK_LAYERS.items():
        parts.append(((block,), trace_layers(section[block], scenario.value_layers.get(block, {}), (), order,
                                             backtest_cascade.MERGE_RULES,
                                             file_replaced=scenario.replaced_values.get(block, {}))))
    market_type = MarketConfigManager().get_market_type(scenario.data_broker_type).value
    market_prefixes: Dict[str, ConfigPath] = {
        'market_entry': ('brokers', scenario.data_broker_type),
        'market_rules': ('market_rules', market_type),
    }
    for market_section, file_prefix in market_prefixes.items():
        parts.append(((market_section,), trace_layers(
            section[market_section], MarketConfigFileLoader.get_value_layers(), file_prefix,
            RENDERED_SET_SECTION_LAYERS[market_section], market_cascade.MERGE_RULES,
            file_replaced=MarketConfigFileLoader.get_replaced_values())))
    return parts


def _add_prefixed(layers: ValueLayers, replaced: ReplacedValues, prefix: ConfigPath, traced: LayeredValues) -> None:
    """
    Add one traced part's layers and replaced values under its path in the document.

    Args:
        layers: The document's layer map, updated in place
        replaced: The document's replaced values, updated in place
        prefix: The part's path in the document
        traced: The part, traced
    """
    layers.update({prefix + path: layer for path, layer in traced.value_layers.items()})
    replaced.update({prefix + path: entry for path, entry in traced.replaced.items()})
