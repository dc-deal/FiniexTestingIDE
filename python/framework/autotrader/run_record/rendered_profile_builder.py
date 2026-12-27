"""
Rendered profile builder (#547) — what an AutoTrader session RUNS with, as one document.

A profile file is the input to a cascade. Under it lie the `app_config.autotrader` defaults the
loader merges in, and every parameter the file leaves unset gets its schema default only when the
factory builds the component. The run-config store froze the input and nothing else, so a month in
which `app_config.json` or a default changed could prove that the configuration moved and never
say what it was. This document is the result: the merged blocks, the strategy with every default
filled in, and the broker's entry in `market_config.json` with its local override.

It is rendered BEFORE the run header is written, because the header names it and has no update
path — so it is built without constructing anything. The factories' own `resolve_parameters`
supply the defaults through the same helper their `create_*` uses, and
`assert_rendered_parameters_match` holds the two together once the components exist.

A record, never a schema: a later version of an algo may rename or drop a parameter, and an old
document stays exactly as true as it was. One reader feeds it back: a backtest of the session's own
window (#512), where it is the strategy the session ran.
"""

from dataclasses import fields
from typing import Any, Dict, List, Tuple

from python.configuration.cascade import autotrader_cascade, market_cascade
from python.configuration.cascade.config_merge_walk import trace_layers
from python.configuration.market_config_loader import MarketConfigFileLoader
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.decision_logic.abstract_decision_logic import AbstractDecisionLogic
from python.framework.exceptions.rendered_config_errors import RenderedConfigMismatchError
from python.framework.factory.strategy_config_renderer import (
    LOGIC_TYPE_KEY,
    WORKER_TYPE_KEY,
    name_injected_types,
    render_strategy_config,
    with_configured_type,
)
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.config_types.config_layer_types import (
    SESSION_SECTION_LAYERS,
    LayeredValues,
    MergeRules,
    ReplacedValues,
    ValueLayers,
)
from python.framework.types.run_config_types import RunConfigKind
from python.framework.utils.config_fingerprint_utils import to_plain
from python.framework.workers.abstract_worker import AbstractWorker

# Fields the document carries elsewhere or not at all: where the profile sits on disk and which
# layer set each value are the SOURCE's provenance — the first kept in the store index under
# `config_id`, the second beside the document (`render_profile_layers`); the strategy is rendered on
# its own, with its defaults filled in. What the session is FOR (#576) is not what it ran with: the
# header carries it. Neither is whose carry-over it continues (#358) — where its state came from.
NOT_A_BLOCK = AutoTraderConfig.SOURCE_PROVENANCE | frozenset({'strategy_config', 'run_purpose', 'carry_over_from'})


def render_autotrader_profile(config: AutoTraderConfig) -> Dict[str, Any]:
    """
    Render the configuration an AutoTrader session runs with.

    Args:
        config: The loaded profile — the `app_config` layer already merged in, the command-line
            overrides already applied

    Returns:
        The rendered document, JSON-serialisable
    """
    blocks = {
        field.name: to_plain(getattr(config, field.name))
        for field in fields(config)
        if field.name not in NOT_A_BLOCK
    }
    return {
        'kind': RunConfigKind.AUTOTRADER_RENDERED.value,
        'blocks': blocks,
        'strategy_config': render_strategy_config(config.strategy_config),
        # The broker's own entry, local override included: `user_configs/market_config.json`
        # decides things like `dry_run` for a real account, and nothing else records them.
        'market_entry': to_plain(MarketConfigManager().get_broker_entry(config.broker_type)),
    }

# The merge rules each section was merged by, so its map names a value replaced whole as one: the
# profile cascade's for the two sections it merges, the market configuration's for the broker's entry.
SECTION_MERGE_RULES: Dict[str, MergeRules] = {
    'blocks': autotrader_cascade.MERGE_RULES,
    'strategy_config': autotrader_cascade.MERGE_RULES,
    'market_entry': market_cascade.MERGE_RULES,
}


def render_profile_layers(config: AutoTraderConfig, rendered: Dict[str, Any]) -> ValueLayers:
    """
    Which configuration layer set each value of a rendered profile — the map beside the document.

    Every leaf of the blocks, the strategy and the broker's entry is named by its path in the
    document: a block or strategy value by the layer the loader and the start's flags recorded, the
    broker's entry by the market configuration's own read, and a value no file sets as the model's
    or the parameter's default. The type a factory injects into a component's parameters takes the
    layer of the configured type it copies.

    Args:
        config: The loaded profile the document was rendered from
        rendered: The document `render_autotrader_profile` produced for it

    Returns:
        The layer of each value, by its path in the document
    """
    layers: ValueLayers = {}
    for section, traced in _traced_sections(config, rendered):
        layers.update({(section,) + path: layer for path, layer in traced.value_layers.items()})
    name_injected_types(layers, rendered['strategy_config'], ('strategy_config',))
    return layers


def render_profile_replaced(config: AutoTraderConfig, rendered: Dict[str, Any]) -> ReplacedValues:
    """
    What a merge step replaced under the values of a rendered profile (#674): the profile's cascade
    under its blocks and strategy, the market twin under the broker's entry.

    Args:
        config: The loaded profile the document was rendered from
        rendered: The document `render_autotrader_profile` produced for it

    Returns:
        The replaced value and its layer, by the path in the document the layer map names
    """
    replaced: ReplacedValues = {}
    for section, traced in _traced_sections(config, rendered):
        replaced.update({(section,) + path: entry for path, entry in traced.replaced.items()})
    return replaced


def _traced_sections(config: AutoTraderConfig, rendered: Dict[str, Any]) -> List[Tuple[str, LayeredValues]]:
    """
    Each section of a rendered profile with the layer of its values and what a merge step replaced.

    Args:
        config: The loaded profile the document was rendered from
        rendered: The document `render_autotrader_profile` produced for it

    Returns:
        Each section's name and its traced values
    """
    sections = (
        ('blocks', config.value_layers, config.replaced_values, ()),
        ('strategy_config', config.value_layers, config.replaced_values, ('strategy_config',)),
        ('market_entry', MarketConfigFileLoader.get_value_layers(), MarketConfigFileLoader.get_replaced_values(),
         ('brokers', config.broker_type)),
    )
    return [(section, trace_layers(rendered[section], file_layers, prefix, SESSION_SECTION_LAYERS[section],
                                   SECTION_MERGE_RULES[section], file_replaced=file_replaced))
            for section, file_layers, file_replaced, prefix in sections]


def assert_rendered_parameters_match(
    rendered: Dict[str, Any],
    decision_logic: AbstractDecisionLogic,
    workers: Dict[str, AbstractWorker],
) -> None:
    """
    Refuse a session whose record would misstate what its components were built with.

    Both sides come from the same factory helper, so this cannot fire on a setting — it fires on
    a defect: a construction step that changed a parameter after the factory filled it, or a
    renderer that drifted from the factory. The record names each component as the strategy
    configures it, where the factory injected the path it resolved, so the built side is
    projected the same way before the two are compared.

    Args:
        rendered: The document `render_autotrader_profile` produced for this session
        decision_logic: The constructed decision logic
        workers: The constructed workers, by instance name
    """
    strategy = rendered.get('strategy_config', {})
    difference = _first_difference(
        strategy.get('decision_logic_config', {}),
        with_configured_type(
            to_plain(decision_logic.config), LOGIC_TYPE_KEY, strategy.get(LOGIC_TYPE_KEY, '')))
    if difference:
        raise RenderedConfigMismatchError('the decision logic', difference)

    recorded_workers = strategy.get('workers', {})
    if set(recorded_workers) != set(workers):
        raise RenderedConfigMismatchError(
            'the worker set',
            f'recorded {sorted(recorded_workers)}, built {sorted(workers)}')
    configured_workers = strategy.get('worker_instances', {})
    for name, worker in workers.items():
        difference = _first_difference(
            recorded_workers[name],
            with_configured_type(
                to_plain(worker.parameters), WORKER_TYPE_KEY, configured_workers.get(name, '')))
        if difference:
            raise RenderedConfigMismatchError(f"worker '{name}'", difference)


def _first_difference(recorded: Dict[str, Any], built: Dict[str, Any]) -> str:
    """
    Name the first parameter the two sides disagree on.

    Args:
        recorded: The rendered parameters
        built: The constructed component's parameters, projected the same way

    Returns:
        A short description of the first difference, or an empty string when they agree
    """
    keys: List[str] = sorted(set(recorded) | set(built))
    for key in keys:
        if key not in built:
            return f"'{key}' is recorded but was not built"
        if key not in recorded:
            return f"'{key}' was built but is not recorded"
        if recorded[key] != built[key]:
            return f"'{key}': recorded {recorded[key]!r}, built {built[key]!r}"
    return ''
