"""
What a run's configuration layers set over one another, shown at its start (#674).

One line per value a file layer sets over a value another file layer set — path · value · layer ·
note, the note saying what it overrides or that it repeats it. A value over a model's or a schema's
default is not shown: `app_config.json` mirrors every default, so each would read as a repeat, and
the display on request shows those. A value written outside a merge — a resolved switch, a
command-line flag, a sweep's grid value — replaced nothing a merge step could name.
"""

from typing import Any, List, Sequence, Tuple

from python.configuration.market_config_loader import MarketConfigFileLoader
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.config_types.config_layer_types import (
    ConfigPath,
    ReplacedValues,
    ValueLayers,
)
from python.framework.types.scenario_types.scenario_set_types import SingleScenario
from python.framework.utils.config_value_text import shown_value

# One section of the display: its path prefix, the values its paths resolve in, their layers and
# what each merge step replaced
LayerSection = Tuple[Tuple[str, ...], Any, ValueLayers, ReplacedValues]

# A value a path does not resolve to — a list entry addressed by its identifier, a key gone
_MISSING = object()

# A value a file set to null, as the display writes it
_NULL_TEXT = 'null'

# One line of the display: path, value, layer, note
_Row = Tuple[str, str, str, str]


def layer_override_lines(heading: str, sections: Sequence[LayerSection]) -> List[str]:
    """
    The display for one configuration: a heading and one line per value a file layer sets over a
    value another file layer set.

    Args:
        heading: What the configuration is — a scenario, a profile, a broker's entry
        sections: Its sections, each with its prefix, values, layers and replaced values

    Returns:
        The lines; empty when no file layer sets a value over another
    """
    return _formatted(heading, _override_rows(sections))


def scenario_set_override_lines(scenarios: Sequence[SingleScenario]) -> List[str]:
    """
    The display for a backtest: what every scenario shares once, then what each scenario sets on its
    own, then each broker's entry once.

    Args:
        scenarios: The set's scenarios, loaded

    Returns:
        The lines; empty when no file layer sets a value over another
    """
    rows = [_override_rows(scenario_sections(scenario)) for scenario in scenarios]
    shared = [row for row in rows[0] if all(row in other for other in rows[1:])] if len(rows) > 1 else []
    lines = _formatted(f'Every scenario of the set ({len(scenarios)})', shared)
    for scenario, own in zip(scenarios, rows):
        lines += _formatted(f"Scenario '{scenario.name}'", [row for row in own if row not in shared])
    for broker_type in sorted({scenario.data_broker_type for scenario in scenarios}):
        lines += layer_override_lines(f"Broker '{broker_type}'", [broker_entry_section(broker_type)])
    return lines


def profile_override_lines(config: AutoTraderConfig) -> List[str]:
    """
    The display for an AutoTrader session: its profile over the app's defaults, then its broker's
    entry.

    Args:
        config: The session's configuration, loaded

    Returns:
        The lines; empty when no file layer sets a value over another
    """
    name = config.config_path.name if config.config_path else config.profile_name
    return (layer_override_lines(f'Profile {name}', [((), config, config.value_layers, config.replaced_values)])
            + layer_override_lines(f"Broker '{config.broker_type}'", [broker_entry_section(config.broker_type)]))


def scenario_sections(scenario: SingleScenario) -> List[LayerSection]:
    """
    A backtest scenario's sections: its five cascaded blocks.

    Args:
        scenario: The scenario, loaded

    Returns:
        One section per block, prefixed with the block's name
    """
    return [((block,), getattr(scenario, block) or {}, scenario.value_layers.get(block, {}),
             scenario.replaced_values.get(block, {}))
            for block in scenario.value_layers]


def broker_entry_section(broker_type: str) -> LayerSection:
    """
    A broker's entry in market_config.json, with what its workspace twin replaced in it.

    Args:
        broker_type: The broker

    Returns:
        The entry's section, prefixed with `market_entry`
    """
    prefix: ConfigPath = ('brokers', broker_type)
    market_config, _ = MarketConfigFileLoader.get_config()
    entries = market_config.get('brokers', [])
    entry = next((entry for entry in entries if entry.get('broker_type') == broker_type), {})
    layers = {path[len(prefix):]: layer for path, layer in MarketConfigFileLoader.get_value_layers().items()
              if path[:len(prefix)] == prefix}
    replaced = {path[len(prefix):]: value for path, value in MarketConfigFileLoader.get_replaced_values().items()
                if path[:len(prefix)] == prefix}
    return (('market_entry',), entry, layers, replaced)


def _override_rows(sections: Sequence[LayerSection]) -> List[_Row]:
    """
    One row per value a file layer sets over a value another file layer set.

    Args:
        sections: The sections, each with its prefix, values, layers and replaced values

    Returns:
        The rows — path, value, layer, note — in path order
    """
    rows: List[_Row] = []
    for prefix, values, value_layers, replaced in sections:
        for path, below in sorted(replaced.items()):
            layer = value_layers.get(path)
            if layer is None or not layer.is_file_layer() or not below.layer.is_file_layer():
                continue
            value = _value_at(values, path)
            if value is _MISSING:
                continue
            note = (f'repeats {below.layer.words()}' if value == below.value
                    else f'overrides {below.layer.words()} ({shown_value(below.value, _NULL_TEXT)})')
            rows.append(('.'.join(prefix + path), shown_value(value, _NULL_TEXT), f'← {layer.words()}', note))
    return rows


def _formatted(heading: str, rows: Sequence[_Row]) -> List[str]:
    """
    A heading and its rows in aligned columns.

    Args:
        heading: What the rows belong to
        rows: The rows

    Returns:
        The lines; empty without rows
    """
    if not rows:
        return []
    widths = [max(len(row[column]) for row in rows) for column in range(3)]
    return [f'🔀 {heading} — values a file layer sets over a layer below:'] + [
        f'   {path:<{widths[0]}}  {value:<{widths[1]}}  {layer:<{widths[2]}}  {note}'
        for path, value, layer, note in rows]


def _value_at(root: Any, path: ConfigPath) -> Any:
    """
    The value at a path, through dicts and the fields of a configuration object.

    Args:
        root: The values — a dict or a configuration object
        path: The keys down to the value

    Returns:
        The value; `_MISSING` where the path does not resolve
    """
    node = root
    for key in path:
        if isinstance(node, dict):
            if key not in node:
                return _MISSING
            node = node[key]
        elif hasattr(node, key):
            node = getattr(node, key)
        else:
            return _MISSING
    return node
