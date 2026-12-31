"""
A comment in a configuration file is no value of a run (#674).

`_comment` is how a configuration file explains itself, so every object of a file may carry one, at
any depth. What a run runs with holds none: a file with comments loads, and names the same rendered
document, the same strategy and the same operational settings as the file without them. The file
itself is recorded as it was written, comments included.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
    render_profile_layers,
)
from python.framework.exceptions.config_conflict_errors import ConfigConflictError
from python.framework.reporting.store.run_provenance_builder import _profile_fingerprint
from python.framework.store.run_config_store import RunConfigStore, param_hash_of
from python.framework.types.config_types.config_layer_types import ValueLayers
from python.framework.types.market_types.market_volatility_profile_types import TradingSession, VolatilityRegime
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.scenario_types.scenario_generator_types import GenerationStrategy
from python.framework.types.scenario_types.scenario_set_types import LoadedScenarioConfig
from python.framework.types.scenario_types.window_set_types import GeneratedWindow, WindowSet
from python.framework.utils.config_check_utils import without_meta_keys
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.scenario.rendered_scenario_set_builder import render_scenario_set_layers
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set_freezer import freeze_named_set

_ROOT = Path(__file__).resolve().parents[3]
_FIXTURE_SET = _ROOT / 'tests' / 'fixtures' / 'scenario_sets' / 'cascade' / 'no_overrides.json'
_PROFILE = _ROOT / 'configs' / 'autotrader_profiles' / 'mock' / 'tick_outage_stress_test.json'
_SWEEP = _ROOT / 'configs' / 'sweeps' / 'cautious_macd_grid.json'
_STRESS = {'stale_data_stress': {'enabled': False, 'events': []}}
_NOTE = 'why this stands here'


def _annotated(value: Any) -> Any:
    """
    The value with a comment in every object of it, a suffixed one beside the plain one.

    Args:
        value: A configuration, or a part of one

    Returns:
        A copy that says nothing else
    """
    if isinstance(value, dict):
        return {'_comment': _NOTE, '_comment_values': [_NOTE],
                **{key: _annotated(item) for key, item in value.items()}}
    if isinstance(value, list):
        return [_annotated(item) for item in value]
    return value


def _full_set() -> Dict[str, Any]:
    """
    A scenario set that sets every block, at the set's level and in its scenario.

    Returns:
        The set's JSON, without a comment
    """
    document = without_meta_keys(json.loads(_FIXTURE_SET.read_text(encoding='utf-8')))
    blocks = {
        'execution_config': {'heartbeat_interval_ms': 2000,
                             'performance_tracking': {'tick_loop_profiling': False}},
        'trade_simulator_config': {'balances': {'USD': 5000.0}, 'seeds': {}},
        'order_guard': {'cooldown_seconds': 30},
        'stress_test_config': _STRESS,
    }
    document['global'] = {**document.get('global', {}), **blocks}
    document['scenarios'][0] = {**document['scenarios'][0], **blocks}
    document['robustness'] = {'enabled': False, 'min_windows': 4}
    return document


def _load_set(path: Path, document: Dict[str, Any]) -> LoadedScenarioConfig:
    """
    Write a scenario set and load it as a run does.

    Args:
        path: Where the file is written
        document: The set's JSON

    Returns:
        The loaded set
    """
    path.write_text(json.dumps(document), encoding='utf-8')
    return ScenarioConfigLoader().load_config(str(path))


def _set_layers(loaded: LoadedScenarioConfig) -> ValueLayers:
    """
    The layer of each value of a loaded set's blocks and declarations.

    Args:
        loaded: The loaded set

    Returns:
        The layers, by scenario block and path
    """
    layers = {('declaration',) + path: layer for path, layer in loaded.declaration_layers.items()}
    for scenario in loaded.scenarios:
        for block, values in scenario.value_layers.items():
            layers.update({(scenario.name, block) + path: layer for path, layer in values.items()})
    return layers


def _comments_in(value: Any) -> List[str]:
    """
    Every comment key anywhere in a value.

    Args:
        value: A document

    Returns:
        The keys found
    """
    if isinstance(value, dict):
        found = [key for key in value if key.startswith('_comment')]
        return found + [key for item in value.values() for key in _comments_in(item)]
    if isinstance(value, list):
        return [key for item in value for key in _comments_in(item)]
    return []


class TestAScenarioSetWithComments:
    """Every object of a set may explain itself, and a run of it is the run without the comments."""

    @pytest.fixture
    def pair(self, tmp_path) -> List[LoadedScenarioConfig]:
        """The same set loaded without and with a comment in every object."""
        return [_load_set(tmp_path / 'plain.json', _full_set()),
                _load_set(tmp_path / 'annotated.json', _annotated(_full_set()))]

    def test_it_names_the_same_rendered_document(self, pair):
        plain, annotated = (freeze_named_set(loaded, write=False) for loaded in pair)

        assert plain.rendered_config_id is not None and not plain.freeze_failure
        assert annotated.rendered_config_id == plain.rendered_config_id
        assert annotated.config_id != plain.config_id, 'the file is recorded as it was written'

    def test_every_value_keeps_its_layer(self, pair):
        plain, annotated = pair

        assert _set_layers(plain)
        assert _set_layers(annotated) == _set_layers(plain)

    def test_the_file_is_hashed_as_the_run_is(self, pair):
        plain, annotated = pair
        expected = generate_config_fingerprint(annotated.scenarios[0].strategy_config)

        assert param_hash_of(_annotated(_full_set())) == expected
        assert param_hash_of(_full_set()) == expected
        assert plain.scenarios[0].strategy_config == annotated.scenarios[0].strategy_config

    def test_the_frozen_file_keeps_its_comments(self, tmp_path):
        source = tmp_path / 'annotated.json'
        source.write_text(json.dumps(_annotated(_full_set())), encoding='utf-8')
        store = RunConfigStore(tmp_path / 'run_configs')

        entry = store.register(source, RunConfigKind.SCENARIO_SET)

        assert store.read_frozen(entry.config_id, RunConfigKind.SCENARIO_SET) == _annotated(_full_set())

    def test_a_misspelt_key_beside_a_comment_is_still_refused(self, tmp_path):
        document = _annotated(_full_set())
        document['robustness']['min_window'] = 4

        with pytest.raises(ConfigConflictError, match='min_window'):
            _load_set(tmp_path / 'set.json', document)

    def test_a_file_that_is_no_object_is_refused_by_name(self, tmp_path):
        with pytest.raises(ConfigConflictError, match='set.json'):
            _load_set(tmp_path / 'set.json', [_full_set()])

    def test_a_profile_run_reads_it_as_without_them(self, tmp_path):
        window = GeneratedWindow(
            block_index=0, start_time=datetime(2025, 10, 1, tzinfo=timezone.utc),
            end_time=datetime(2025, 10, 1, 6, tzinfo=timezone.utc), regime=VolatilityRegime.HIGH,
            session=TradingSession.LONDON, estimated_ticks=1000, atr=0.5, split_reason='continuous_region')
        windows = WindowSet(
            symbol='ETHUSD', broker_type='kraken_spot', strategy=GenerationStrategy.CONTINUOUS,
            windows=[window], generated_at=datetime(2025, 10, 1, tzinfo=timezone.utc),
            mode=GenerationStrategy.CONTINUOUS.value)
        rendered = []
        for name, document in (('plain', _full_set()), ('annotated', _annotated(_full_set()))):
            path = tmp_path / f'{name}.json'
            path.write_text(json.dumps(document), encoding='utf-8')
            loaded = ScenarioConfigLoader().load_from_profiles([windows], str(path))
            rendered.append((loaded.scenarios[0].strategy_config, loaded.scenarios[0].execution_config,
                             loaded.scenarios[0].trade_simulator_config, _set_layers(loaded)))

        assert rendered[1] == rendered[0]
        assert not _comments_in(list(rendered[1][:3]))


class TestAStressVariantWithComments:
    """A variant and its base may both explain themselves."""

    def test_it_names_the_same_rendered_document(self, tmp_path):
        rendered = []
        for name in ('plain', 'annotated'):
            base, variant = _full_set(), {
                'base_scenario_set': str(tmp_path / f'{name}_base.json'), 'variant_kind': 'stress_variant',
                'stress_test_config': {'reject_open_order': {'enabled': True, 'seed': 7, 'probability': 1.0}}}
            if name == 'annotated':
                base, variant = _annotated(base), _annotated(variant)
            (tmp_path / f'{name}_base.json').write_text(json.dumps(base), encoding='utf-8')
            loaded = _load_set(tmp_path / f'{name}.json', variant)
            rendered.append((loaded.variant.base_rendered_config_id,
                             [scenario.stress_test_config for scenario in loaded.scenarios]))

        assert rendered[0][0]
        assert rendered[1] == rendered[0]


class TestAProfileWithComments:
    """The same for an AutoTrader profile, whose shipped example comments an event of its stress test."""

    @pytest.fixture
    def pair(self, tmp_path) -> List[Any]:
        """The same profile loaded without and with a comment in every object."""
        profile = without_meta_keys(json.loads(_PROFILE.read_text(encoding='utf-8')))
        configs = []
        for name, document in (('plain', profile), ('annotated', _annotated(profile))):
            path = tmp_path / f'{name}.json'
            path.write_text(json.dumps(document), encoding='utf-8')
            configs.append(load_autotrader_config(str(path)))
        return configs

    def test_it_renders_the_same_document_with_the_same_layers(self, pair):
        plain, annotated = (render_autotrader_profile(config) for config in pair)

        assert annotated == plain
        assert not _comments_in(annotated)
        assert render_profile_layers(pair[1], annotated) == render_profile_layers(pair[0], plain)

    def test_its_strategy_and_its_operation_are_the_same(self, pair):
        plain, annotated = pair

        assert annotated.strategy_config == plain.strategy_config
        assert _profile_fingerprint(annotated) == _profile_fingerprint(plain)


class TestASweepSpecWithComments:
    """A sweep spec explains itself like any other file."""

    def test_it_loads_as_without_them(self, tmp_path):
        spec = json.loads(_SWEEP.read_text(encoding='utf-8'))
        path = tmp_path / 'annotated.json'
        path.write_text(json.dumps(_annotated({'sweep_name': 'annotated', **spec})), encoding='utf-8')

        loaded = OptimizationConfigLoader().load_spec(str(path))

        assert loaded.grid == spec['grid'] and loaded.base_scenario_set == spec['base_scenario_set']


class TestTheCommentsAreDroppedAtEveryDepth:
    """One function drops them, below a dict and inside a list, and leaves its input as it was."""

    def test_nothing_else_is_dropped(self):
        document = {'_comment': 'a', 'x': {'_comment_y': 'b', 'y': [{'_comment': 'c', 'z': 1}, 2, [None]]},
                    '_active': True}
        before = json.dumps(document)

        cleaned = without_meta_keys(document)

        assert cleaned['x'] == {'y': [{'z': 1}, 2, [None]]}
        assert cleaned['_active'] is True, 'an underscore alone makes no comment'
        assert json.dumps(document) == before
