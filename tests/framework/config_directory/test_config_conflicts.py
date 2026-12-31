"""
What the configuration directory says about a file no run accepts (#674) — where the file is listed,
before anybody starts it — and how it lists a stress variant.

Every kind of conflict has a file here that has it, and the loader is asked about the same file: a
conflict the loader would not refuse is a false alarm, and one kind without a file is a kind nobody
can receive. Every test builds its own tree under tmp.
"""

import json
from pathlib import Path

import pytest

from python.configuration.data_home import DATA_HOME_ENV
from python.framework.config_directory import config_directory_validation
from python.framework.config_directory.config_directory import (
    ConfigDirectory,
    clear_config_directory_memo,
)
from python.framework.config_directory.config_layer_listing import config_layer_listing
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.config_directory_types import (
    ConfigConflictId,
    ConfigKind,
    ConfigReadStatus,
)
from python.framework.types.config_types.config_layer_types import ConfigLayer
from python.framework.types.config_types.config_variant_types import VariantKind
from python.framework.types.run_purpose_types import RunPurpose
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from tests.shared.config_tree_roots import ConfigTreeRoots

_SETS = 'configs/scenario_sets'
_STRESS = {'reject_open_order': {'enabled': True, 'seed': 1, 'probability': 0.5}}


def _set(**extra) -> dict:
    """A scenario set of two scenarios, one of them switched off."""
    return {'scenario_set_name': 'my_set', 'run_purpose': 'fixture',
            'global': {'strategy_config': {'decision_logic_type': 'CORE/aggressive_trend',
                                           'worker_instances': {'rsi_fast': 'CORE/rsi'}}},
            'scenarios': [_entry('one'), _entry('two', enabled=False)], **extra}


def _entry(name: str, **extra) -> dict:
    """One scenario's entry."""
    return {'scenario_name': name, 'symbol': 'EURUSD', 'data_broker_type': 'mt5',
            'start_date': '2026-01-01T00:00:00+00:00', 'end_date': '2026-01-02T00:00:00+00:00', **extra}


def _variant(base: object = 'base.json', **extra) -> dict:
    """A stress variant of a base."""
    return {'base_scenario_set': base, 'variant_kind': 'stress_variant',
            'stress_test_config': _STRESS, **extra}


def _write(path: Path, content: object) -> Path:
    """Write a file's JSON, creating its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding='utf-8')
    return path


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A tree standing for the project, holding one scenario set to derive from."""
    monkeypatch.setenv(DATA_HOME_ENV, str(tmp_path))
    clear_config_directory_memo()
    _write(tmp_path / _SETS / 'base.json', _set())
    yield tmp_path
    clear_config_directory_memo()


def _row(tree: Path, name: str):
    """One served row, walked now."""
    rows = ConfigDirectory(ConfigTreeRoots(tree)).list_configs(refresh=True).rows
    return next(row for row in rows if row.configuration_name == name)


def _conflicts(tree: Path, name: str) -> list:
    """What kinds of conflict a row carries, and that each says something."""
    conflicts = _row(tree, name).config_conflicts
    assert all(conflict.message for conflict in conflicts)
    return [conflict.conflict_id for conflict in conflicts]


# A file per kind of conflict, and the files that must lie beside it
_CASES = {
    ConfigConflictId.UNKNOWN_KEY: (_set(scenarios=[_entry('one', stress_test_confg=_STRESS)]), {}),
    ConfigConflictId.MALFORMED_SECTION: (_set(robustness=['a list']), {}),
    ConfigConflictId.VARIANT_KIND_UNKNOWN: (_variant(variant_kind='stress_varient'), {}),
    ConfigConflictId.SECTION_NOT_ALLOWED: (_variant(strategy_config={}), {}),
    ConfigConflictId.BASE_IS_A_VARIANT: (_variant('other.json'), {'other.json': _variant()}),
    ConfigConflictId.BASE_NOT_FOUND: (_variant('nowhere.json'), {}),
    ConfigConflictId.BASE_NOT_A_SCENARIO_SET: (_variant('other.json'), {'other.json': {'a': 1}}),
    ConfigConflictId.BASE_NAME_AMBIGUOUS: (_variant('twice.json'), {'a/twice.json': _set(),
                                                                    'b/twice.json': _set()}),
    ConfigConflictId.BASE_REFUSED: (_variant('other.json'), {'other.json': _set(robustnes={})}),
}


class TestEveryKindOfConflict:

    def test_every_kind_has_a_file_that_has_it(self):
        assert set(_CASES) == set(ConfigConflictId)

    @pytest.mark.parametrize('conflict_id', list(_CASES), ids=lambda conflict_id: conflict_id.value)
    def test_the_row_names_it_and_stays_readable(self, tree, conflict_id):
        content, beside = _CASES[conflict_id]
        for name, other in beside.items():
            _write(tree / _SETS / name, other)
        _write(tree / _SETS / 'file.json', content)

        assert _conflicts(tree, f'{_SETS}/file.json') == [conflict_id]
        assert _row(tree, f'{_SETS}/file.json').read_status is ConfigReadStatus.READABLE

    @pytest.mark.parametrize('conflict_id', list(_CASES), ids=lambda conflict_id: conflict_id.value)
    def test_the_loader_refuses_the_same_file(self, tree, conflict_id, monkeypatch):
        """A base is searched below the tree the file lies in, as the directory searches it."""
        content, beside = _CASES[conflict_id]
        for name, other in beside.items():
            _write(tree / _SETS / name, other)
        path = _write(tree / _SETS / 'file.json', content)
        loader = ScenarioConfigLoader()
        monkeypatch.setattr(loader, '_roots', [tree / _SETS])

        with pytest.raises(ValueError):
            loader.load_config(str(path), freeze_base=False)

    def test_a_file_without_one_carries_none(self, tree):
        _write(tree / _SETS / 'file.json', _variant(_comment='why', description='half the orders'))

        assert _conflicts(tree, f'{_SETS}/base.json') == []
        assert _conflicts(tree, f'{_SETS}/file.json') == []


class TestWhatAFileShowsByItself:

    def test_a_scenario_set_names_every_section_at_once(self, tree):
        """Not the first one only, as a loader does: the file is mended in one go."""
        _write(tree / _SETS / 'file.json', _set(
            **{'global': {'execution_config': {'warmup_bar': 1}, 'order_gard': {}}},
            scenarios=[_entry('one', order_guard=None), _entry('two', enabled=False, typo=1)]))

        messages = [conflict.message for conflict in _row(tree, f'{_SETS}/file.json').config_conflicts]

        assert [message.split(' — ')[0] for message in messages] == [
            'Unknown keys in global: order_gard',
            'Unknown keys in global.execution_config: warmup_bar',
            'scenario[one].order_guard is not an object']

    def test_a_profile_is_held_to_the_keys_its_loader_knows(self, tree):
        _write(tree / 'configs/autotrader_profiles/bot.json', {
            'profile_name': 'bot', 'symbol': 'BTCUSD', 'broker_type': 'kraken_spot', 'strategy_config': {},
            'safty': {}, 'execution': {'performance_tracking': {'no_such': True}},
            'scenario_settings': None})

        messages = [conflict.message.split(' — ')[0] for conflict in
                    _row(tree, 'configs/autotrader_profiles/bot.json').config_conflicts]

        assert messages == ['Unknown keys in profile (top level): safty',
                            'Unknown keys in execution.performance_tracking: no_such']

    @pytest.mark.parametrize('block, location', [
        ({'stress_test_config': {'reject_open_order': {'probabilty': 0.5}}},
         'scenario[one].stress_test_config.reject_open_order: probabilty'),
        ({'stress_test_config': {'stale_data_stress': {'events': [{}, {'labl': 'x'}]}}},
         'scenario[one].stress_test_config.stale_data_stress.events[1]: labl'),
        ({'execution_config': {'performance_tracking': {'no_such': True}}},
         'scenario[one].execution_config.performance_tracking: no_such'),
        ({'trade_simulator_config': {'seeds': {'no_such': 1}}},
         'scenario[one].trade_simulator_config.seeds: no_such'),
    ])
    def test_a_key_inside_a_blocks_own_section_is_named_with_its_place(self, tree, block, location):
        """The stress test's were read by nobody and refused by nobody: it ran on its defaults."""
        path = _write(tree / _SETS / 'file.json', _set(scenarios=[_entry('one', **block)]))

        message = _row(tree, f'{_SETS}/file.json').config_conflicts[0].message

        assert message.startswith(f'Unknown keys in {location} — ')
        with pytest.raises(ValueError, match='Unknown keys in'):
            ScenarioConfigLoader().load_config(str(path))

    @pytest.mark.parametrize('declared', ['stop_loss', None, ['no_such_feature']])
    def test_features_beyond_the_venue_are_held_to_their_names(self, tree, declared):
        path = _write(tree / _SETS / 'file.json', _set(features_beyond_venue=declared))

        assert _conflicts(tree, f'{_SETS}/file.json') == [ConfigConflictId.MALFORMED_SECTION]
        with pytest.raises(ValueError, match='features_beyond_venue'):
            ScenarioConfigLoader().load_config(str(path))

    def test_a_description_that_is_no_text_costs_its_own_row_only(self, tree):
        """It used to fail the whole list."""
        _write(tree / _SETS / 'file.json', _set(description=5))

        assert _row(tree, f'{_SETS}/file.json').read_status is ConfigReadStatus.UNREADABLE
        assert _row(tree, f'{_SETS}/base.json').read_status is ConfigReadStatus.READABLE


class TestOneFileNeverFailsTheList:

    @pytest.mark.parametrize('base', ['a\0b.json', 'x' * 300 + '.json', '/' + 'x' * 300, '', 5, None])
    def test_a_base_no_file_can_have(self, tree, base):
        path = _write(tree / _SETS / 'file.json', _variant(base))

        assert len(_conflicts(tree, f'{_SETS}/file.json')) >= 1
        assert _row(tree, f'{_SETS}/base.json').read_status is ConfigReadStatus.READABLE
        with pytest.raises(ValueError):
            ScenarioConfigLoader().load_config(str(path), freeze_base=False)

    @pytest.mark.parametrize('text', ['{"a": ' + '9' * 5000 + '}', '[' * 200_000, '\udcff',
                                      r'{"scenarios": [], "description": "a\uD800"}'])
    def test_a_text_no_parser_takes(self, tree, text):
        (tree / _SETS / 'file.json').write_bytes(text.encode('utf-8', 'surrogateescape'))

        assert _row(tree, f'{_SETS}/file.json').read_status is ConfigReadStatus.UNREADABLE

    def test_a_character_written_as_its_pair_is_a_text(self, tree):
        (tree / _SETS / 'file.json').write_text(json.dumps(_set(description='\U0001f4c8')))

        assert _row(tree, f'{_SETS}/file.json').read_status is ConfigReadStatus.READABLE

    def test_scenarios_written_as_null(self, tree):
        _write(tree / _SETS / 'file.json', _set(scenarios=None))

        assert _row(tree, f'{_SETS}/file.json').reason == '`scenarios` is not a list of objects'


class TestAStressVariantIsARow:

    def test_it_says_what_it_is_and_declares_what_its_base_does(self, tree):
        _write(tree / _SETS / 'file.json', _variant(description='half the orders'))

        row = _row(tree, f'{_SETS}/file.json')

        assert (row.kind, row.variant_kind) == (ConfigKind.SCENARIO_SET, VariantKind.STRESS_VARIANT)
        assert row.base_configuration_name == f'{_SETS}/base.json'
        assert (row.name, row.config_description) == ('file', 'half the orders')
        assert (row.scenarios_declared, row.scenarios_enabled) == (2, 1)
        assert (row.symbols, row.decision_logics, row.workers) == (
            ['EURUSD'], ['CORE/aggressive_trend'], ['CORE/rsi'])
        assert row.run_purpose is RunPurpose.FIXTURE

    def test_its_detail_holds_its_bases_scenarios(self, tree):
        _write(tree / _SETS / 'file.json', _variant())

        detail = ConfigDirectory(ConfigTreeRoots(tree)).detail(f'{_SETS}/file.json')

        assert [scenario.name for scenario in detail.scenarios] == ['one', 'two']

    def test_a_variant_whose_base_is_gone_has_no_scenarios_and_no_base(self, tree):
        _write(tree / _SETS / 'file.json', _variant('nowhere.json'))
        directory = ConfigDirectory(ConfigTreeRoots(tree))

        detail = directory.detail(f'{_SETS}/file.json')

        assert (detail.scenarios, detail.row.base_configuration_name) == ([], None)
        assert directory.declared_purposes()[f'{_SETS}/file.json'] is None

    def test_a_file_naming_a_base_is_a_variant_whatever_else_it_holds(self, tree):
        """The loader asks for the base first too, so a set that names one runs as a variant."""
        _write(tree / _SETS / 'file.json', {**_set(), 'base_scenario_set': 'base.json'})

        assert _conflicts(tree, f'{_SETS}/file.json') == [ConfigConflictId.VARIANT_KIND_UNKNOWN]

    def test_a_file_that_is_a_set_and_names_a_base_shows_no_scenarios_of_its_own(self, tree):
        _write(tree / _SETS / 'file.json', {**_set(), 'base_scenario_set': 5})

        detail = ConfigDirectory(ConfigTreeRoots(tree)).detail(f'{_SETS}/file.json')

        assert (detail.row.scenarios_declared, detail.scenarios) == (0, [])

    @pytest.mark.parametrize('kind, said', [(None, 'declares no variant_kind'),
                                            ('sweep', 'declares "variant_kind": "sweep"')])
    def test_a_kind_that_cannot_run_is_told_what_the_file_says(self, tree, kind, said):
        _write(tree / _SETS / 'file.json', _variant(variant_kind=kind))

        assert said in _row(tree, f'{_SETS}/file.json').config_conflicts[0].message

    def test_a_sweep_named_as_a_base_is_refused_for_what_it_is(self, tree):
        _write(tree / 'user_algos/grid.json', {'base_scenario_set': 'base.json', 'grid': {}})
        _write(tree / _SETS / 'one.json', _variant('grid.json'))
        # A shipped one, whose folder the walk leaves out
        _write(tree / _SETS / 'two.json', _variant('trend_channel_reference_grid.json'))

        assert _conflicts(tree, f'{_SETS}/one.json') == [ConfigConflictId.BASE_IS_A_VARIANT]
        assert _conflicts(tree, f'{_SETS}/two.json') == [ConfigConflictId.BASE_IS_A_VARIANT]

    def test_a_sweep_spec_is_no_row(self, tree):
        _write(tree / 'user_algos/grid.json', {'base_scenario_set': 'base.json', 'grid': {}})

        rows = ConfigDirectory(ConfigTreeRoots(tree)).list_configs(refresh=True).rows

        assert [row.configuration_name for row in rows] == [f'{_SETS}/base.json']


class TestABaseIsReadAtEveryRefresh:
    """The variant's own file does not move in any of these, and its row does."""

    def test_an_edited_base(self, tree):
        _write(tree / _SETS / 'file.json', _variant())
        assert _conflicts(tree, f'{_SETS}/file.json') == []

        _write(tree / _SETS / 'base.json', _set(scenarios=[_entry('one', symbol='GBPUSD')], typo=1))

        assert _row(tree, f'{_SETS}/file.json').symbols == ['GBPUSD']
        assert _conflicts(tree, f'{_SETS}/file.json') == [ConfigConflictId.BASE_REFUSED]

    def test_a_deleted_base(self, tree):
        _write(tree / _SETS / 'file.json', _variant())
        assert _conflicts(tree, f'{_SETS}/file.json') == []

        (tree / _SETS / 'base.json').unlink()

        assert _conflicts(tree, f'{_SETS}/file.json') == [ConfigConflictId.BASE_NOT_FOUND]

    def test_a_second_file_of_the_bases_name(self, tree):
        """No stamp of either file shows it, and the resolver's own memory would not either."""
        _write(tree / _SETS / 'file.json', _variant())
        assert _conflicts(tree, f'{_SETS}/file.json') == []

        _write(tree / 'user_algos/my_algo/base.json', _set())

        assert _conflicts(tree, f'{_SETS}/file.json') == [ConfigConflictId.BASE_NAME_AMBIGUOUS]

    def test_a_base_outside_every_folder_of_the_walk(self, tree):
        """A path is taken as written, by a run and by the directory."""
        _write(tree / 'elsewhere/base.json', _set())
        _write(tree / _SETS / 'file.json', _variant('elsewhere/base.json'))

        row = _row(tree, f'{_SETS}/file.json')

        assert (row.base_configuration_name, row.symbols) == ('elsewhere/base.json', ['EURUSD'])
        assert row.config_conflicts == []


class TestNoPathOfTheMachineIsServed:

    def test_a_base_written_as_an_absolute_path(self, tree):
        _write(tree / _SETS / 'gone.json', _variant(str(tree / _SETS / 'nowhere.json')))
        _write(tree / _SETS / 'there.json', _variant(str(tree / _SETS / 'base.json')))

        rows = ConfigDirectory(ConfigTreeRoots(tree)).list_configs(refresh=True)

        assert _row(tree, f'{_SETS}/there.json').base_configuration_name == f'{_SETS}/base.json'
        assert str(tree) not in rows.model_dump_json()

    def test_a_name_several_files_outside_the_project_have(self, tree, tmp_path_factory, monkeypatch):
        outside = tmp_path_factory.mktemp('outside')
        _write(outside / 'a/twice.json', _set())
        _write(outside / 'b/twice.json', _set())
        _write(tree / _SETS / 'file.json', _variant('twice.json'))
        monkeypatch.setattr(ConfigTreeRoots, 'get_user_algo_dirs', lambda self: [str(outside)])

        rows = ConfigDirectory(ConfigTreeRoots(tree)).list_configs(refresh=True)

        assert _conflicts(tree, f'{_SETS}/file.json') == [ConfigConflictId.BASE_NAME_AMBIGUOUS]
        assert str(outside) not in rows.model_dump_json()


class TestLookingAtAVariantWritesNoRecord:

    @pytest.fixture
    def opened(self, monkeypatch):
        """Every run-config store opened."""
        stores = []
        original = RunConfigStore.__init__

        def _counted(self, *args, **kwargs):
            stores.append(args)
            original(self, *args, **kwargs)
        monkeypatch.setattr(RunConfigStore, '__init__', _counted)
        return stores

    def test_its_layers_are_listed_without_freezing_its_base(self, tree, opened):
        path = _write(tree / _SETS / 'file.json', _variant(f'{_SETS}/base.json'))

        listing = config_layer_listing(ConfigDirectory(ConfigTreeRoots(tree)), path.name)

        layers = {row.layer for row in listing.rows if 'stress_test_config' in row.path}
        assert ConfigLayer.VARIANT in layers
        assert opened == []

    def test_validating_one_freezes_no_base(self, tree, opened, monkeypatch):
        _write(tree / _SETS / 'file.json', _variant(f'{_SETS}/base.json'))
        monkeypatch.setattr(config_directory_validation, 'ConfigDirectory',
                            lambda: ConfigDirectory(ConfigTreeRoots(tree)))

        results = config_directory_validation.validate_scenario_sets(['file.json'])

        assert [(result.ok, result.scenarios) for result in results] == [(True, 1)]
        assert opened == []

    def test_the_base_is_named_by_the_same_ids_either_way(self, tree):
        path = _write(tree / _SETS / 'file.json', _variant(f'{_SETS}/base.json'))

        looked_at = ScenarioConfigLoader().load_config(str(path), freeze_base=False).variant
        run = ScenarioConfigLoader().load_config(str(path)).variant

        assert looked_at.base_config_id and looked_at.base_rendered_config_id
        assert (looked_at.base_config_id, looked_at.base_rendered_config_id) == (
            run.base_config_id, run.base_rendered_config_id)
