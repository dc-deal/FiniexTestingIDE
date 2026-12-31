"""
Which configuration layer set each value of a backtest's rendered scenario set (#674): the map
beside the document names every value of it, and the run freezes the map as a document of its own,
named by its header beside the rendered document it describes.
"""

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Set, Tuple

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.cascade.backtest_cascade import MERGE_RULES
from python.configuration.cascade.config_merge_walk import atomic_names
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.optimization.grid_expander import expand_grid
from python.framework.optimization.parameter_override import apply_overrides
from python.framework.store.entry_members.run_dir_reader import RunDirReader
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.api.report_types import RunHeader, RunReporting
from python.framework.types.config_types.config_layer_types import (
    BACKTEST_BLOCK_LAYERS,
    ConfigLayer,
    ValueLayers,
)
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.market_types.market_volatility_profile_types import (
    TradingSession,
    VolatilityRegime,
)
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.scenario_types.scenario_generator_types import GenerationStrategy
from python.framework.types.scenario_types.scenario_set_types import LoadedScenarioConfig
from python.framework.types.scenario_types.window_set_types import GeneratedWindow, WindowSet
from python.scenario.rendered_scenario_set_builder import (
    render_scenario_set,
    render_scenario_set_layers,
)
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set import ScenarioSet

_ROOT = Path(__file__).resolve().parents[3]
_SETS = sorted((_ROOT / 'configs' / 'scenario_sets').rglob('*.json'))
_SWEEPS = sorted((_ROOT / 'configs' / 'sweeps').glob('*.json'))
_CENSUS_SET = 'tests/fixtures/run_entry_census/census_set.json'
_PROFILE_BASE = 'backtesting/config_variant_base_test.json'


def _render(loaded: LoadedScenarioConfig) -> Tuple[Dict[str, Any], ValueLayers]:
    """
    Render a loaded set the way the run does, and trace its layers.

    Args:
        loaded: The loaded set

    Returns:
        The rendered document and its layers
    """
    document = render_scenario_set(loaded.scenarios, loaded.run_purpose, loaded.features_beyond_venue,
                                   loaded.robustness or RobustnessConfig(), AppConfigManager(),
                                   variant=loaded.variant)
    return document, render_scenario_set_layers(loaded.scenarios, document, loaded.declaration_layers)


def _leaves(node: Any, path: Tuple[str, ...], atomic_keys: Set[str]) -> Set[Tuple[str, ...]]:
    """
    The values of a rendered section, each by its path — the paths the layer map must name.

    A mapping is opened, except an empty one and one the cascade replaces whole; a list is one value.

    Args:
        node: The section or a value inside it
        path: Its path in the rendered document
        atomic_keys: The keys the section's merge replaces whole

    Returns:
        The paths of its values
    """
    if not isinstance(node, dict) or not node or path[-1] in atomic_keys:
        return {path}
    return {leaf for key, value in node.items() for leaf in _leaves(value, path + (key,), atomic_keys)}


def _document_leaves(document: Dict[str, Any]) -> Set[Tuple[str, ...]]:
    """
    Every value of a rendered scenario set the map must name: all but its `kind` and its `variant`.

    Args:
        document: The rendered scenario set

    Returns:
        The paths of its values
    """
    leaves: Set[Tuple[str, ...]] = set()
    for key, value in document.items():
        if key in ('kind', 'variant'):
            continue
        if key != 'scenarios':
            leaves |= _leaves(value, (key,), set())
            continue
        for name, section in value.items():
            for block, block_value in section.items():
                atomic = atomic_names(MERGE_RULES) if block in BACKTEST_BLOCK_LAYERS else set()
                leaves |= _leaves(block_value, ('scenarios', name, block), atomic)
    return leaves


def _window_set(windows: int) -> WindowSet:
    """
    A generated window set of consecutive six-hour ETHUSD windows on kraken_spot.

    Args:
        windows: How many windows

    Returns:
        The window set
    """
    return WindowSet(
        symbol='ETHUSD', broker_type='kraken_spot', strategy=GenerationStrategy.CONTINUOUS,
        windows=[GeneratedWindow(block_index=index,
                                 start_time=datetime(2025, 10, 1 + index, tzinfo=timezone.utc),
                                 end_time=datetime(2025, 10, 1 + index, 6, tzinfo=timezone.utc),
                                 regime=VolatilityRegime.HIGH, session=TradingSession.LONDON,
                                 estimated_ticks=1000, atr=0.5, split_reason='continuous_region')
                 for index in range(windows)],
        generated_at=datetime(2025, 10, 1, tzinfo=timezone.utc), mode=GenerationStrategy.CONTINUOUS.value)


def _header(scenario_set: ScenarioSet) -> RunHeader:
    """
    The header the scenario set wrote.

    Args:
        scenario_set: A scenario set built for a run

    Returns:
        Its run header
    """
    return RunDirReader(Path(scenario_set.logger.get_log_dir())).read_header()


def _frozen_layers(config_id: str) -> Dict[str, Any]:
    """
    A frozen layers document, read back from the run-config store as the kind it must be.

    Args:
        config_id: Its id

    Returns:
        The document
    """
    store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
    return store.read_frozen(config_id, RunConfigKind.RENDERED_CONFIG_LAYERS)


class TestEveryValueOfABacktestNamesItsLayer:

    def test_the_shipped_sets_are_found(self):
        assert _SETS

    @pytest.mark.parametrize('path', _SETS, ids=lambda path: path.stem)
    def test_the_map_names_every_value_of_the_document_and_nothing_else(self, path):
        document, layers = _render(ScenarioConfigLoader().load_config(str(path)))

        assert set(layers) == _document_leaves(document)

    @pytest.mark.parametrize('path', _SETS, ids=lambda path: path.stem)
    def test_an_injected_type_takes_the_layer_of_the_type_it_copies(self, path):
        document, layers = _render(ScenarioConfigLoader().load_config(str(path)))

        for name, section in document['scenarios'].items():
            strategy = ('scenarios', name, 'strategy_config')
            assert (layers[strategy + ('decision_logic_config', 'decision_logic_type')]
                    is layers[strategy + ('decision_logic_type',)])
            for worker in section['strategy_config']['workers']:
                assert (layers[strategy + ('workers', worker, 'worker_type')]
                        is layers[strategy + ('worker_instances', worker)])

    def test_the_shipped_sweeps_are_found(self):
        assert _SWEEPS

    @pytest.mark.parametrize('path', _SWEEPS, ids=lambda path: path.stem)
    def test_every_combination_of_a_shipped_sweep_names_its_grid_values_variant(self, path):
        spec = OptimizationConfigLoader().load_spec(str(path))
        base = ScenarioConfigLoader().load_config(spec.base_scenario_set)

        for index, combo in enumerate(expand_grid(spec.grid)):
            document, layers = _render(apply_overrides(base, combo, f'__c{index:03d}'))

            assert set(layers) == _document_leaves(document)
            for name in document['scenarios']:
                for dotted_path in combo:
                    leaf = ('scenarios', name, 'strategy_config') + tuple(dotted_path.split('.'))
                    assert layers[leaf] is ConfigLayer.VARIANT, leaf

    def test_a_loaded_scenario_names_its_entry_for_its_own_fields(self):
        document, layers = _render(ScenarioConfigLoader().load_config(_CENSUS_SET))

        name = next(iter(document['scenarios']))
        scenario = ('scenarios', name)
        assert layers[scenario + ('symbol',)] is ConfigLayer.SCENARIO
        assert layers[scenario + ('start_date',)] is ConfigLayer.SCENARIO
        # A loaded scenario never sets a regime or a session: only a generated window carries one
        assert layers[scenario + ('regime',)] is ConfigLayer.CODE_DEFAULT
        assert layers[scenario + ('session',)] is ConfigLayer.CODE_DEFAULT

    def test_every_field_a_scenario_entry_sets_names_its_entry(self, tmp_path):
        # Held to the renderer: a field it starts writing that this entry does not set fails here,
        # so the loader's list of entry fields cannot fall behind and label a scenario's own value
        # a default. A loaded scenario never sets a regime or a session.
        source = json.loads((_ROOT / _CENSUS_SET).read_text(encoding='utf-8'))
        entry = source['scenarios'][0]
        entry['data_sentiment_type'] = 'crypto_sentiment_mock'
        path = tmp_path / 'every_entry_field.json'
        path.write_text(json.dumps(source), encoding='utf-8')

        document, layers = _render(ScenarioConfigLoader().load_config(str(path)))

        section = document['scenarios'][entry['scenario_name']]
        fields = {key for key, value in section.items() if not isinstance(value, dict)}
        assert fields - set(entry) == {'regime', 'session'}
        for field in fields & set(entry):
            assert layers[('scenarios', entry['scenario_name'], field)] is ConfigLayer.SCENARIO, field

    def test_a_generated_window_names_the_generator_for_the_fields_it_works_out(self):
        loaded = ScenarioConfigLoader().load_from_profiles([_window_set(2)], _PROFILE_BASE)
        document, layers = _render(loaded)

        assert set(layers) == _document_leaves(document)
        for name in document['scenarios']:
            scenario = ('scenarios', name)
            for field in ('symbol', 'data_broker_type', 'start_date', 'end_date', 'regime', 'session'):
                assert layers[scenario + (field,)] is ConfigLayer.RESOLVED, field
            # The generator leaves the sentiment source and the tick limit at their defaults
            assert layers[scenario + ('data_sentiment_type',)] is ConfigLayer.CODE_DEFAULT
            assert layers[scenario + ('max_ticks',)] is ConfigLayer.CODE_DEFAULT

    def test_the_set_wide_declarations_name_the_set_file(self, tmp_path):
        source = json.loads((_ROOT / _CENSUS_SET).read_text(encoding='utf-8'))
        source.pop('robustness', None)
        path = tmp_path / 'declarations_named.json'
        path.write_text(json.dumps(source), encoding='utf-8')

        _, layers = _render(ScenarioConfigLoader().load_config(str(path)))

        assert layers[('run_purpose',)] is ConfigLayer.SCENARIO_SET
        robustness = [layer for leaf, layer in layers.items() if leaf[0] == 'robustness']
        assert robustness and set(robustness) == {ConfigLayer.CODE_DEFAULT}

    def test_the_run_level_settings_name_app_config(self):
        _, layers = _render(ScenarioConfigLoader().load_config(_CENSUS_SET))

        assert layers[('backtesting', 'history', 'bar_max_history')] is ConfigLayer.APP_CONFIG


class TestTheLayersAreFrozenBesideTheDocument:

    def test_a_run_freezes_the_layers_and_names_them(self):
        loaded = ScenarioConfigLoader().load_config(_CENSUS_SET)
        _, expected = _render(copy.deepcopy(loaded))

        header = _header(ScenarioSet(loaded, AppConfigManager(), reporting=RunReporting.NONE))

        assert header.rendered_config_id and header.rendered_config_layers_id
        document = _frozen_layers(header.rendered_config_layers_id)
        assert document['describes'] == header.rendered_config_id
        for path, layer in expected.items():
            node = document['layers']
            for key in path:
                node = node[key]
            assert node == layer.value, path

    def test_a_sweep_combination_names_its_own_layers(self):
        base = ScenarioConfigLoader().load_config(_CENSUS_SET)
        combination = copy.deepcopy(base)
        for scenario in combination.scenarios:
            scenario.strategy_config['decision_logic_config']['open_tick'] = 25

        base_header = _header(ScenarioSet(base, AppConfigManager(), reporting=RunReporting.NONE))
        combination_header = _header(ScenarioSet(combination, AppConfigManager(),
                                                 reporting=RunReporting.NONE))

        assert base_header.rendered_config_layers_id != combination_header.rendered_config_layers_id
        assert (_frozen_layers(combination_header.rendered_config_layers_id)['describes']
                == combination_header.rendered_config_id)

    def test_a_map_that_cannot_be_built_leaves_the_rendered_document_standing(self, monkeypatch):
        def refuse(*args):
            raise RuntimeError('a section the map does not know')
        monkeypatch.setattr('python.scenario.scenario_set.render_scenario_set_layers', refuse)

        header = _header(ScenarioSet(ScenarioConfigLoader().load_config(_CENSUS_SET), AppConfigManager(),
                                     reporting=RunReporting.NONE))

        assert header.rendered_config_id
        assert header.rendered_config_layers_id is None

    def test_a_store_that_refuses_the_map_leaves_the_rendered_document_standing(self, monkeypatch):
        class _RefusingStore:
            def __init__(self, *args):
                pass

            def register_document(self, *args):
                raise OSError('the store cannot be written')
        monkeypatch.setattr('python.framework.store.rendered_config_layers_freeze.RunConfigStore',
                            _RefusingStore)

        header = _header(ScenarioSet(ScenarioConfigLoader().load_config(_CENSUS_SET), AppConfigManager(),
                                     reporting=RunReporting.NONE))

        assert header.rendered_config_id
        assert header.rendered_config_layers_id is None

    def test_no_rendered_document_freezes_no_layers(self, monkeypatch):
        def refuse(*args, **kwargs):
            raise RuntimeError('cannot resolve the strategy')
        monkeypatch.setattr('python.scenario.scenario_set.render_scenario_set', refuse)

        header = _header(ScenarioSet(ScenarioConfigLoader().load_config(_CENSUS_SET), AppConfigManager(),
                                     reporting=RunReporting.NONE))

        assert header.rendered_config_id == ''
        assert header.rendered_config_layers_id is None
