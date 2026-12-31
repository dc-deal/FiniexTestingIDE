"""
Every value of a configuration file with the layer that set it, without a run (#674).

The values are those of the rendered document a run of the file would freeze, each by its path there,
with the layer that set it — the layer the run's layer document would record — and, where a merge step
replaced a value, the value and layer it replaced. It loads and renders, and writes nothing a run
writes: no store registration, no frozen copy, no run directory. A stress variant is listed as it runs, its
stress test laid over its base, and its base is not frozen.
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
        file: Its configuration name, or its file name where one file has it
        scenario: For a scenario set, the one scenario to list; None for all

    Returns:
        The listing; a ConfigLayerListingRefusedError names a file the directory does not list or
        cannot read, and a scenario the set does not hold, an AmbiguousConfigNameError the files a
        file name fits
    """
    rows = directory.list_configs().rows
    name = directory.name_of(file)
    row = next((candidate for candidate in rows if candidate.configuration_name == name), None)
    if row is None:
        # Compared as it was typed: a file name against file names, a path against whole names
        called = {candidate.configuration_name if '/' in file
                  else Path(candidate.configuration_name).name: candidate.configuration_name
                  for candidate in rows}
        close = [called[match] for match in difflib.get_close_matches(file, called, n=3)]
        hint = f" — did you mean {', '.join(close)}?" if close else ' — `list` names them'
        raise ConfigLayerListingRefusedError(f"No configuration file '{file}' in the directory{hint}")
    if row.read_status != ConfigReadStatus.READABLE:
        raise ConfigLayerListingRefusedError(f"'{name}' cannot be read: {row.reason}")
    path = directory.path_of(name)
    if row.kind == ConfigKind.SCENARIO_SET:
        return _scenario_set_listing(name, path, scenario)
    if scenario is not None:
        raise ConfigLayerListingRefusedError(f"'{name}' is an AutoTrader profile — only a scenario set has scenarios")
    return _profile_listing(name, path)


def _scenario_set_listing(name: str, path: Path, scenario: Optional[str]) -> ConfigLayerListing:
    """
    A scenario set's listing.

    Args:
        name: Its configuration name
        path: Where it lives
        scenario: The one scenario to list; None for all

    Returns:
        Its listing
    """
    loaded = ScenarioConfigLoader().load_config(str(path), freeze_base=False)
    scenarios = [candidate.name for candidate in loaded.scenarios]
    if scenario is not None and scenario not in scenarios:
        raise ConfigLayerListingRefusedError(f"'{name}' holds no scenario '{scenario}' — it holds {', '.join(scenarios)}")
    document = render_scenario_set(loaded.scenarios, loaded.run_purpose, loaded.features_beyond_venue,
                                   loaded.robustness or RobustnessConfig(), AppConfigManager(),
                                   variant=loaded.variant)
    rows = _rows(document,
                 render_scenario_set_layers(loaded.scenarios, document, loaded.declaration_layers),
                 render_scenario_set_replaced(loaded.scenarios, document, loaded.declaration_layers))
    if scenario is not None:
        rows = [row for row in rows if row.path[0] != 'scenarios' or row.path[1] == scenario]
    return ConfigLayerListing(configuration_name=name, rows=rows,
                              scenario_names=[scenario] if scenario else scenarios)


def _profile_listing(name: str, path: Path) -> ConfigLayerListing:
    """
    An AutoTrader profile's listing.

    Args:
        name: Its configuration name
        path: Where it lives

    Returns:
        Its listing
    """
    config = load_autotrader_config(str(path))
    rendered = render_autotrader_profile(config)
    return ConfigLayerListing(configuration_name=name,
                              rows=_rows(rendered, render_profile_layers(config, rendered),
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
