"""
Every value of a configuration file with the layer that set it, without a run (#674).

The values are those of the rendered document a run of the file would freeze, each by its path there,
with the layer that set it — the layer the run's layer document would record — and, where a merge step
replaced a value, the value and layer it replaced. It loads and renders, and writes nothing a run
writes: no store registration, no frozen copy, no run directory. A stress variant is not listed by the
directory, and its load freezes its base, so it is not offered here.
"""

import difflib
from pathlib import Path
from typing import Any, Dict, List, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
    render_profile_layers,
    render_profile_replaced,
)
from python.framework.config_directory.config_directory import ConfigDirectory
from python.framework.exceptions.rendered_config_errors import ConfigLayerListingRefusedError
from python.framework.types.config_directory_types import ConfigKind, ConfigReadStatus
from python.framework.types.config_types.config_layer_types import (
    ConfigLayerListing,
    ConfigPath,
    LayerListingRow,
    ReplacedValues,
    ValueLayers,
)
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.scenario.rendered_scenario_set_builder import (
    render_scenario_set,
    render_scenario_set_layers,
    render_scenario_set_replaced,
)
from python.scenario.scenario_config_loader import ScenarioConfigLoader


def config_layer_listing(directory: ConfigDirectory, file: str, scenario: Optional[str] = None) -> ConfigLayerListing:
    """
    Every value of a configuration file the directory lists, with the layer that set it.

    Args:
        directory: The configuration directory
        file: The file name, as the directory lists it
        scenario: For a scenario set, the one scenario to list; None for all

    Returns:
        The listing; a ConfigLayerListingRefusedError names a file the directory does not list or
        cannot read, and a scenario the set does not hold
    """
    rows = directory.list_configs().rows
    row = next((candidate for candidate in rows if candidate.file == file), None)
    if row is None:
        close = difflib.get_close_matches(file, [candidate.file for candidate in rows], n=3)
        hint = f" — did you mean {', '.join(close)}?" if close else ' — `list` names them'
        raise ConfigLayerListingRefusedError(f"No configuration file '{file}' in the directory{hint}")
    if row.status != ConfigReadStatus.READABLE:
        raise ConfigLayerListingRefusedError(f"'{file}' cannot be read: {row.reason}")
    path = directory.path_of(file)
    if row.kind == ConfigKind.SCENARIO_SET:
        return _scenario_set_listing(file, path, scenario)
    if scenario is not None:
        raise ConfigLayerListingRefusedError(f"'{file}' is an AutoTrader profile — only a scenario set has scenarios")
    return _profile_listing(file, path)


def _scenario_set_listing(file: str, path: Path, scenario: Optional[str]) -> ConfigLayerListing:
    """
    A scenario set's listing.

    Args:
        file: The file name
        path: Where it lives
        scenario: The one scenario to list; None for all

    Returns:
        Its listing
    """
    loaded = ScenarioConfigLoader().load_config(str(path))
    names = [candidate.name for candidate in loaded.scenarios]
    if scenario is not None and scenario not in names:
        raise ConfigLayerListingRefusedError(f"'{file}' holds no scenario '{scenario}' — it holds {', '.join(names)}")
    document = render_scenario_set(loaded.scenarios, loaded.run_purpose, loaded.features_beyond_venue,
                                   loaded.robustness or RobustnessConfig(), AppConfigManager(),
                                   variant=loaded.variant)
    rows = _rows(document,
                 render_scenario_set_layers(loaded.scenarios, document, loaded.declaration_layers),
                 render_scenario_set_replaced(loaded.scenarios, document, loaded.declaration_layers))
    if scenario is not None:
        rows = [row for row in rows if row.path[0] != 'scenarios' or row.path[1] == scenario]
    return ConfigLayerListing(file=file, rows=rows, scenario_names=[scenario] if scenario else names)


def _profile_listing(file: str, path: Path) -> ConfigLayerListing:
    """
    An AutoTrader profile's listing.

    Args:
        file: The file name
        path: Where it lives

    Returns:
        Its listing
    """
    config = load_autotrader_config(str(path))
    rendered = render_autotrader_profile(config)
    return ConfigLayerListing(file=file, rows=_rows(rendered, render_profile_layers(config, rendered),
                                                    render_profile_replaced(config, rendered)))


def _rows(document: Dict[str, Any], layers: ValueLayers, replaced: ReplacedValues) -> List[LayerListingRow]:
    """
    One row per value the layer map names, in its order.

    Args:
        document: The rendered document
        layers: Which layer set each value, by its path in the document
        replaced: What a merge step replaced, by the same path

    Returns:
        The rows
    """
    return [LayerListingRow(path=path, value=_value_at(document, path), layer=layer, replaced=replaced.get(path))
            for path, layer in layers.items()]


def _value_at(document: Dict[str, Any], path: ConfigPath) -> Any:
    """
    The value at a path of a rendered document.

    Args:
        document: The rendered document — dicts all the way down to its values
        path: The keys down to the value

    Returns:
        The value
    """
    node: Any = document
    for key in path:
        node = node[key]
    return node
