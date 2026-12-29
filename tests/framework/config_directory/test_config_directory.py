"""
The config directory (#554) — every file that can start a run, read without running it.

The listing it replaces had four properties a directory must not have, and each one is pinned
here from the side it failed on: it WROTE a record store on every read, a file that did not parse
vanished without a word, AutoTrader profiles were not in it at all, and its answer cost a full
loader pass per file. Every test builds its own tree under tmp and points the directory at it
through the same getters the real one reads, so nothing here touches the operator's files.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from python.configuration.data_home import DATA_HOME_ENV
from python.framework.config_directory import config_directory as config_directory_module
from python.framework.config_directory import config_directory_validation
from python.framework.config_directory.config_directory import (
    ConfigDirectory,
    clear_config_directory_memo,
)
from python.framework.config_directory.config_directory_index import ConfigDirectoryIndex
from python.framework.constants.run_layout_constants import RUN_TYPE_AUTOTRADER, RUN_TYPE_SIMULATION
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError
from python.framework.reporting.store.run_index import RunIndex
from python.framework.reporting.store.run_results_ledger import RunResultsLedger
from python.framework.types.api.report_types import RunHeader, RunSummary, RunSummaryCurrency
from python.framework.types.config_directory_types import (
    ConfigKind,
    ConfigOrigin,
    ConfigReadStatus,
)
from python.framework.types.run_outcome_types import RunOutcome
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.run_results_types import RunProvenance
from tests.shared.config_tree_roots import ConfigTreeRoots


def _set(name: str, scenarios: list, strategy: dict = None) -> dict:
    """A scenario set as a file declares it."""
    return {'scenario_set_name': name,
            'global': {'strategy_config': strategy or {
                'decision_logic_type': 'CORE/aggressive_trend',
                'worker_instances': {'rsi_fast': 'CORE/rsi'}}},
            'scenarios': scenarios}


def _scenario(name: str, symbol: str = 'BTCUSD', broker: str = 'kraken_spot', **extra) -> dict:
    """One scenario as a file declares it."""
    return {'scenario_name': name, 'symbol': symbol, 'data_broker_type': broker,
            'start_date': '2026-01-01T00:00:00+00:00', 'end_date': '2026-01-02T00:00:00+00:00',
            **extra}


def _profile(**extra) -> dict:
    """An AutoTrader profile as a file declares it."""
    return {'profile_name': 'btc_mock', 'bot_id': 'mybot01', 'symbol': 'BTCUSD',
            'broker_type': 'kraken_spot',
            'strategy_config': {'decision_logic_type': 'CORE/simple_consensus',
                                'worker_instances': {'obv': 'CORE/obv'}}, **extra}


def _write(path: Path, content) -> Path:
    """Write JSON — or raw text — to a file, creating its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content),
                    encoding='utf-8')
    return path


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """An empty configuration tree standing for the project, the directory's memo cleared around it."""
    monkeypatch.setenv(DATA_HOME_ENV, str(tmp_path))
    clear_config_directory_memo()
    yield tmp_path
    clear_config_directory_memo()


def _directory(tree: Path) -> ConfigDirectory:
    """A directory over the tmp tree."""
    return ConfigDirectory(ConfigTreeRoots(tree))


def _rows(tree: Path) -> dict:
    """Every served row by its file name alone, walked now — for a tree where none repeats."""
    rows = {Path(name).name: row for name, row in _rows_by_name(tree).items()}
    assert len(rows) == len(_rows_by_name(tree))
    return rows


def _rows_by_name(tree: Path) -> dict:
    """Every served row by its configuration name, walked now."""
    return {row.configuration_name: row
            for row in _directory(tree).list_configs(refresh=True).rows}


class TestWhatAFileDeclares:

    def test_a_scenario_set_counts_its_disabled_scenarios_as_declared(self, tree):
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [
            _scenario('a'), _scenario('b', symbol='ETHUSD'),
            _scenario('off', symbol='SOLUSD', enabled=False)]))

        row = _rows(tree)['my_set.json']

        assert row.kind == ConfigKind.SCENARIO_SET and row.read_status == ConfigReadStatus.READABLE
        assert (row.scenarios_declared, row.scenarios_enabled) == (3, 2)
        assert row.symbols == ['BTCUSD', 'ETHUSD'], 'a disabled scenario does not run'
        assert (row.data_broker_types, row.market_types) == (['kraken_spot'], ['crypto'])

    def test_the_strategy_is_the_one_the_cascade_resolves(self, tree):
        """A scenario overriding the decision logic shows both — the loader's own merge."""
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [
            _scenario('a'),
            _scenario('b', strategy_config={'decision_logic_type': 'CORE/cautious_macd',
                                            'worker_instances': {'macd': 'CORE/macd'}})]))

        row = _rows(tree)['my_set.json']

        assert row.decision_logics == ['CORE/aggressive_trend', 'CORE/cautious_macd']
        assert row.workers == ['CORE/macd', 'CORE/rsi']

    def test_a_profile_is_one_unit_with_its_live_facts(self, tree):
        _write(tree / 'configs/autotrader_profiles/production/btc_live.json',
               _profile(adapter_type='live', dry_run=False))
        _write(tree / 'configs/autotrader_profiles/mock/btc_mock.json', _profile())

        rows = _rows(tree)
        live, mock = rows['btc_live.json'], rows['btc_mock.json']

        assert live.kind == ConfigKind.AUTOTRADER_PROFILE
        assert live.configuration_name == 'configs/autotrader_profiles/production/btc_live.json'
        assert (live.bot_id, live.adapter_type, live.dry_run_declared) == ('mybot01', 'live', False)
        assert (mock.adapter_type, mock.dry_run_declared) == ('mock', None), (
            "the loader's default adapter, and no declaration means the broker decides")
        assert (live.scenarios_declared, live.decision_logics) == (1, ['CORE/simple_consensus'])

    def test_a_mock_profile_names_the_broker_whose_archive_it_replays(self, tree):
        # A mock session may replay another broker's archive than the one it trades against; the
        # row follows the same rule the loaded config resolves (`get_data_broker_type`).
        _write(tree / 'configs/autotrader_profiles/mock/btc_mock.json',
               _profile(scenario_settings={'data_broker_type': 'mt5'}))
        _write(tree / 'configs/autotrader_profiles/mock/eth_mock.json',
               _profile(profile_name='eth_mock', bot_id='mybot02'))

        rows = _rows(tree)

        assert (rows['btc_mock.json'].data_broker_types, rows['btc_mock.json'].market_types) == (
            ['mt5'], ['forex'])
        assert rows['eth_mock.json'].data_broker_types == ['kraken_spot'], (
            'no declaration means the broker it trades against')

    def test_a_broker_the_market_config_does_not_know_is_unknown_not_a_crash(self, tree):
        _write(tree / 'configs/scenario_sets/odd.json',
               _set('odd', [_scenario('a', broker='no_such_broker')]))

        assert _rows(tree)['odd.json'].market_types == ['unknown']

    def test_a_file_says_what_its_runs_are_for_and_why_it_exists(self, tree):
        """#576: both kinds serve their declaration; a file that declares nothing is regular."""
        _write(tree / 'configs/scenario_sets/declared.json',
               {**_set('declared', [_scenario('a')]), 'run_purpose': 'fixture',
                'description': 'Every report state in **one** run.'})
        _write(tree / 'configs/scenario_sets/silent.json', _set('silent', [_scenario('a')]))
        _write(tree / 'configs/autotrader_profiles/field_study/study.json',
               _profile(run_purpose='certificate'))

        rows = _rows(tree)

        assert (rows['declared.json'].run_purpose, rows['declared.json'].config_description) == (
            RunPurpose.FIXTURE, 'Every report state in **one** run.')
        assert (rows['silent.json'].run_purpose, rows['silent.json'].config_description) == (
            RunPurpose.REGULAR, None)
        assert rows['study.json'].run_purpose is RunPurpose.CERTIFICATE

    def test_a_purpose_declared_in_a_users_own_file_is_an_unreadable_row(self, tree):
        """A file outside `configs/` always runs as regular, so declaring one there is refused."""
        _write(tree / 'user_algos/my_bot/declared.json',
               {**_set('declared', [_scenario('a')]), 'run_purpose': 'regular'})
        _write(tree / 'user_algos/my_bot/silent.json', _set('silent', [_scenario('a')]))

        rows = _rows(tree)

        assert rows['declared.json'].read_status == ConfigReadStatus.UNREADABLE
        assert rows['declared.json'].run_purpose is None
        assert 'does not belong in a user algo directory' in rows['declared.json'].reason
        assert rows['silent.json'].run_purpose is RunPurpose.REGULAR

    def test_an_unknown_purpose_is_an_unreadable_row(self, tree):
        """The refusal a run would meet at its start, shown before anyone starts one."""
        _write(tree / 'configs/scenario_sets/typo.json',
               {**_set('typo', [_scenario('a')]), 'run_purpose': 'fixtures'})

        row = _rows(tree)['typo.json']

        assert row.read_status == ConfigReadStatus.UNREADABLE and row.run_purpose is None
        assert 'regular, fixture, certificate' in row.reason

    def test_the_declared_purposes_hold_an_unreadable_file_without_one(self, tree):
        """
        What a run-index rebuild hands its older headers. A file that cannot be read is there, and
        its purpose is unknown — left out, another file of its name would answer for it.
        """
        _write(tree / 'configs/scenario_sets/declared.json',
               {**_set('declared', [_scenario('a')]), 'run_purpose': 'fixture'})
        _write(tree / 'configs/scenario_sets/typo.json',
               {**_set('typo', [_scenario('a')]), 'run_purpose': 'fixtures'})

        assert _directory(tree).declared_purposes() == {
            'configs/scenario_sets/declared.json': RunPurpose.FIXTURE,
            'configs/scenario_sets/typo.json': None}

    def test_what_a_file_does_not_say_is_null_and_never_an_empty_text(self, tree):
        """An empty text reads as a name; a bare set, a bare profile and a broken file have the most gaps."""
        _write(tree / 'configs/scenario_sets/bare.json', {'scenario_set_name': '', 'scenarios': [
            {'scenario_name': 'a', 'symbol': '', 'end_date': ''}]})
        _write(tree / 'configs/autotrader_profiles/mock/bare_bot.json', _profile(profile_name='', bot_id=''))
        _write(tree / 'configs/scenario_sets/broken.json', '{')

        directory = _directory(tree)
        rows = directory.list_configs(refresh=True).rows
        details = [directory.detail(row.configuration_name) for row in rows]

        assert len(rows) == 3
        for served in [*rows, *(scenario for detail in details for scenario in detail.scenarios)]:
            assert '' not in served.model_dump().values(), served


class TestAFileBeingEditedIsARowNotAnError:

    def test_broken_json_is_an_unreadable_row_with_its_line(self, tree):
        _write(tree / 'user_configs/scenario_sets/my_wip.json',
               '{"scenario_set_name": "x",\n  oops')

        row = _rows(tree)['my_wip.json']

        assert row.read_status == ConfigReadStatus.UNREADABLE and row.kind is None
        assert row.reason.startswith('line 2')
        assert row.config_origin == ConfigOrigin.USER_CONFIGS

    def test_a_marker_with_the_wrong_shape_is_unreadable(self, tree):
        _write(tree / 'configs/scenario_sets/bad.json',
               {'scenario_set_name': 'bad', 'scenarios': 'not a list'})

        row = _rows(tree)['bad.json']

        assert row.read_status == ConfigReadStatus.UNREADABLE
        assert '`scenarios`' in row.reason

    def test_json_that_is_no_configuration_is_not_served(self, tree):
        """An analysis result beside a strategy is JSON, and it is not a run configuration."""
        _write(tree / 'user_algos/my_algo/analysis/result.json', {'rows': [1, 2, 3]})

        assert 'result.json' not in _rows(tree)


class TestEveryFileIsItsOwnRow:
    """
    A configuration is named by its path in the project (#674), so files of one name are told apart:
    none hides another, and none makes another unreadable.
    """

    def test_three_files_of_one_name_are_three_rows(self, tree):
        _write(tree / 'configs/scenario_sets/my_set.json', _set('shipped', [_scenario('a')]))
        _write(tree / 'user_algos/my_algo/my_set.json', _set('algo', [_scenario('a')]))
        _write(tree / 'user_configs/scenario_sets/my_set.json', _set('mine', [_scenario('a')]))

        rows = _rows_by_name(tree)

        assert {name: (row.config_origin, row.name) for name, row in rows.items()} == {
            'configs/scenario_sets/my_set.json': (ConfigOrigin.CONFIGS, 'shipped'),
            'user_algos/my_algo/my_set.json': (ConfigOrigin.USER_ALGOS, 'algo'),
            'user_configs/scenario_sets/my_set.json': (ConfigOrigin.USER_CONFIGS, 'mine')}

    def test_a_set_and_a_profile_of_one_name_are_both_readable(self, tree):
        """Refused at run start until #674, because a run recorded the file name alone."""
        _write(tree / 'configs/scenario_sets/same_name.json', _set('a set', [_scenario('a')]))
        _write(tree / 'user_configs/autotrader_profiles/same_name.json', _profile())

        rows = _rows_by_name(tree)

        assert {row.kind for row in rows.values()} == set(ConfigKind)
        assert all(row.read_status == ConfigReadStatus.READABLE for row in rows.values())

    def test_files_outside_the_project_sharing_a_name_are_one_unreadable_row(
            self, tree, tmp_path_factory, monkeypatch):
        """Their name holds no folder, so a run of one could not be told from a run of the other."""
        outside = tmp_path_factory.mktemp('outside')
        _write(outside / 'one/my_set.json', _set('one', [_scenario('a')]))
        _write(outside / 'two/my_set.json', _set('two', [_scenario('a')]))
        _write(outside / 'two/alone.json', _set('alone', [_scenario('a')]))
        monkeypatch.setattr(ConfigTreeRoots, 'get_user_algo_dirs', lambda self: [str(outside)])

        rows = _rows_by_name(tree)

        assert set(rows) == {'my_set.json', 'alone.json'}
        shared = rows['my_set.json']
        assert (shared.read_status, shared.kind) == (ConfigReadStatus.UNREADABLE, None)
        assert "2 files go by the name 'my_set.json'" in shared.reason
        assert str(outside) not in shared.model_dump_json()
        assert rows['alone.json'].read_status == ConfigReadStatus.READABLE

    def test_no_row_carries_an_absolute_path(self, tree):
        _write(tree / 'user_algos/my_algo/my_set.json', _set('algo', [_scenario('a')]))
        _write(tree / 'user_algos/my_algo/broken.json', '{"scenario_set_name": ')

        listing = _directory(tree).list_configs(refresh=True)

        assert listing.count == 2 and str(tree) not in listing.model_dump_json()

        with patch.object(Path, 'read_text',
                          side_effect=PermissionError(13, 'Permission denied', str(tree / 'x'))):
            clear_config_directory_memo()
            _write(tree / 'user_algos/my_algo/locked.json', _set('locked', [_scenario('a')]))
            listing = _directory(tree).list_configs(refresh=True)

        locked = {row.configuration_name: row for row in listing.rows}[
            'user_algos/my_algo/locked.json']
        assert locked.reason == 'Permission denied'
        assert str(tree) not in listing.model_dump_json()


class TestWhatACommandLineMayWrite:

    def test_a_whole_name_or_a_file_name_only_one_file_has(self, tree):
        _write(tree / 'configs/scenario_sets/my_set.json', _set('shipped', [_scenario('a')]))
        directory = _directory(tree)
        name = 'configs/scenario_sets/my_set.json'

        assert directory.name_of(name) == name
        assert directory.name_of('my_set.json') == name
        assert directory.name_of('nope.json') is None

    def test_a_file_name_two_files_have_is_refused_naming_both(self, tree):
        _write(tree / 'configs/scenario_sets/twice.json', _set('shipped', [_scenario('a')]))
        _write(tree / 'user_configs/scenario_sets/twice.json', _set('mine', [_scenario('a')]))

        with pytest.raises(AmbiguousConfigNameError, match='configs/scenario_sets/twice.json, '
                                                           'user_configs/scenario_sets/twice.json'):
            _directory(tree).name_of('twice.json')

    def test_a_file_outside_the_project_does_not_win_its_name(
            self, tree, tmp_path_factory, monkeypatch):
        """Its file name is its whole name, and a run by that name is refused as ambiguous too."""
        outside = tmp_path_factory.mktemp('outside')
        _write(outside / 'my_set.json', _set('outside', [_scenario('a')]))
        _write(outside / 'alone.json', _set('alone', [_scenario('a')]))
        _write(tree / 'configs/scenario_sets/my_set.json', _set('shipped', [_scenario('a')]))
        monkeypatch.setattr(ConfigTreeRoots, 'get_user_algo_dirs', lambda self: [str(outside)])
        directory = _directory(tree)

        with pytest.raises(AmbiguousConfigNameError):
            directory.name_of('my_set.json')
        assert directory.name_of('alone.json') == 'alone.json'

    def test_a_name_that_names_no_single_file_is_a_failed_result(self, tree, monkeypatch):
        """One bad argument does not hide what the loader makes of the others."""
        _write(tree / 'configs/scenario_sets/twice.json', _set('shipped', [_scenario('a')]))
        _write(tree / 'user_configs/scenario_sets/twice.json', _set('mine', [_scenario('a')]))
        _write(tree / 'configs/scenario_sets/good.json', _set('good', [_scenario('a')]))
        monkeypatch.setattr(config_directory_validation, 'ConfigDirectory',
                            lambda: _directory(tree))
        monkeypatch.setattr(config_directory_validation, 'ScenarioConfigLoader', lambda: MagicMock(
            load_config=lambda path, freeze_base: SimpleNamespace(scenarios=['a'])))

        results = config_directory_validation.validate_scenario_sets(
            ['twice.json', 'nope.json', 'good.json'])

        assert [(result.configuration_name, result.ok) for result in results] == [
            ('twice.json', False), ('nope.json', False), ('configs/scenario_sets/good.json', True)]
        assert 'user_configs/scenario_sets/twice.json' in results[0].reason


class TestTheCacheReadsOnlyWhatChanged:

    @pytest.fixture
    def reads(self, monkeypatch):
        """Count the files the directory actually opens and parses."""
        opened = []
        real = config_directory_module.read_config_file

        def counting(candidate, market_type_of):
            opened.append(candidate.path.name)
            return real(candidate, market_type_of)

        monkeypatch.setattr(config_directory_module, 'read_config_file', counting)
        return opened

    def test_an_unchanged_file_is_not_read_again(self, tree, reads):
        _write(tree / 'configs/scenario_sets/a.json', _set('a', [_scenario('x')]))
        _write(tree / 'configs/scenario_sets/b.json', _set('b', [_scenario('x')]))
        _rows(tree)
        reads.clear()

        _rows(tree)

        assert reads == [], 'the cache answered for both files'

    def test_a_changed_file_is_read_again_and_a_deleted_one_disappears(self, tree, reads):
        changed = _write(tree / 'configs/scenario_sets/a.json', _set('a', [_scenario('x')]))
        deleted = _write(tree / 'configs/scenario_sets/b.json', _set('b', [_scenario('x')]))
        _rows(tree)
        reads.clear()
        _write(changed, _set('a', [_scenario('x'), _scenario('y')]))
        deleted.unlink()

        rows = _rows(tree)

        assert reads == ['a.json']
        assert rows['a.json'].scenarios_declared == 2 and 'b.json' not in rows

    def test_a_new_logic_version_reads_everything_again(self, tree, reads, monkeypatch):
        _write(tree / 'configs/scenario_sets/a.json', _set('a', [_scenario('x')]))
        _rows(tree)
        reads.clear()
        monkeypatch.setattr(ConfigDirectoryIndex, 'LOGIC_VERSION',
                            ConfigDirectoryIndex.LOGIC_VERSION + 1)

        _rows(tree)

        assert reads == ['a.json']

    def test_within_the_freshness_window_nothing_is_walked(self, tree, monkeypatch):
        _write(tree / 'configs/scenario_sets/a.json', _set('a', [_scenario('x')]))
        directory = _directory(tree)
        directory.list_configs(refresh=True)
        walks = []
        real = config_directory_module.discover_config_files
        monkeypatch.setattr(config_directory_module, 'discover_config_files',
                            lambda app_config: walks.append(1) or real(app_config))

        directory.list_configs()
        assert walks == [], 'served from the memo'
        directory.list_configs(refresh=True)
        assert walks == [1], 'refresh walks at once'

    def test_a_read_writes_nothing_but_its_own_cache(self, tree):
        """The listing it replaces froze every file into the run-config store."""
        _write(tree / 'configs/scenario_sets/a.json', _set('a', [_scenario('x')]))
        before = {path for path in tree.rglob('*') if path.is_file()}

        _rows(tree)

        written = {path for path in tree.rglob('*') if path.is_file()} - before
        assert written and all(path.is_relative_to(tree / 'cache') for path in written)


class TestTheRunsAreJoinedFromTheRunIndex:

    @staticmethod
    def _run(tree: Path, run_id: str, run_type: str, name: str, hour: int) -> None:
        """Register one run of the configuration of that name, the way a real one registers itself."""
        run_dir = tree / 'runs' / run_type / 'x' / run_id
        run_dir.mkdir(parents=True)
        RunIndex(tree / 'runs' / 'runs_index.parquet').register_run(RunHeader(
            run_id=run_id, start_time=datetime(2026, 9, 25, hour, tzinfo=timezone.utc),
            run_type=run_type, run_name='x', config_snapshot=Path(name).name,
            configuration_name=name), run_dir)

    def test_each_file_counts_the_runs_of_its_own_pipeline(self, tree):
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [_scenario('a')]))
        _write(tree / 'configs/autotrader_profiles/mock/my_bot.json', _profile())
        _write(tree / 'configs/scenario_sets/never_ran.json', _set('never', [_scenario('a')]))
        self._run(tree, '20260925_080000_aaaaaaaa', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/my_set.json', 8)
        self._run(tree, '20260925_090000_bbbbbbbb', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/my_set.json', 9)
        self._run(tree, '20260925_100000_cccccccc', RUN_TYPE_AUTOTRADER,
                  'configs/autotrader_profiles/mock/my_bot.json', 10)
        # A live run naming a scenario set's file is not a run OF that set.
        self._run(tree, '20260925_110000_dddddddd', RUN_TYPE_AUTOTRADER,
                  'configs/scenario_sets/my_set.json', 11)

        rows = _rows(tree)

        assert (rows['my_set.json'].run_count, rows['my_set.json'].last_run_id) == (
            2, '20260925_090000_bbbbbbbb')
        assert rows['my_bot.json'].run_count == 1
        assert (rows['never_ran.json'].run_count, rows['never_ran.json'].last_run_at) == (0, None)

    def test_the_detail_lists_its_scenarios_and_its_runs_newest_first(self, tree):
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [
            _scenario('a'), _scenario('b', max_ticks=5000, end_date=None, enabled=False)]))
        self._run(tree, '20260925_080000_aaaaaaaa', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/my_set.json', 8)
        self._run(tree, '20260925_090000_bbbbbbbb', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/my_set.json', 9)

        detail = _directory(tree).detail('configs/scenario_sets/my_set.json')

        assert [s.name for s in detail.scenarios] == ['a', 'b']
        assert (detail.scenarios[1].max_ticks, detail.scenarios[1].enabled) == (5000, False)
        assert detail.scenarios[0].decision_logic == 'CORE/aggressive_trend'
        assert detail.runs == ['20260925_090000_bbbbbbbb', '20260925_080000_aaaaaaaa']

    def test_files_of_one_name_count_their_own_runs(self, tree):
        for folder in ('production', 'mock'):
            _write(tree / f'configs/autotrader_profiles/{folder}/my_bot.json', _profile())
        for minute, folder in enumerate(('production', 'mock', 'mock')):
            self._run(tree, f'20260925_08000{minute}_aaaaaaaa', RUN_TYPE_AUTOTRADER,
                      f'configs/autotrader_profiles/{folder}/my_bot.json', 8 + minute)

        assert {name: row.run_count for name, row in _rows_by_name(tree).items()} == {
            'configs/autotrader_profiles/production/my_bot.json': 1,
            'configs/autotrader_profiles/mock/my_bot.json': 2}

    def test_a_run_index_not_rebuilt_yet_counts_no_run_instead_of_guessing(self, tree):
        """Before #674 a row held the file name alone, which several files may have."""
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [_scenario('a')]))
        self._run(tree, '20260925_080000_aaaaaaaa', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/my_set.json', 8)
        index = tree / 'runs' / 'runs_index.parquet'
        pd.read_parquet(index).drop(columns='configuration_name').to_parquet(index)

        assert _rows(tree)['my_set.json'].run_count == 0

    def test_the_detail_takes_the_exact_name_only(self, tree):
        """The API serves one configuration, never the one a file name happens to fit."""
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [_scenario('a')]))

        assert _directory(tree).detail('my_set.json') is None
        assert _directory(tree).detail('configs/scenario_sets/nope.json') is None

    def test_the_newest_run_says_what_it_did(self, tree):
        """The run list's own ledger join, for the newest run of each file."""
        _write(tree / 'configs/scenario_sets/my_set.json', _set('my_set', [_scenario('a')]))
        _write(tree / 'configs/scenario_sets/unbooked.json', _set('unbooked', [_scenario('a')]))
        self._run(tree, '20260925_080000_aaaaaaaa', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/my_set.json', 8)
        self._run(tree, '20260925_090000_bbbbbbbb', RUN_TYPE_SIMULATION,
                  'configs/scenario_sets/unbooked.json', 9)
        RunResultsLedger(tree / 'runs' / 'ledger').append(
            RunSummary(run_id='20260925_080000_aaaaaaaa', currencies=[RunSummaryCurrency(
                currency='USD', net_pnl=12.5, profit_factor=0.0, win_rate=0.0,
                account_max_drawdown=0.0, total_fees=0.0, gross_profit=0.0, gross_loss=0.0,
                total_trades=4, winning_trades=0, losing_trades=0, expectancy=0.0,
                avg_win_r=0.0, avg_loss_r=0.0, r_trade_count=0)],
                orders_submitted=0, orders_executed=0, orders_rejected=0, sl_tp_triggered=0,
                unit_count=1),
            RunProvenance(
                param_hash='h', status='ok', error=None, run_id='20260925_080000_aaaaaaaa',
                run_timestamp=datetime(2026, 9, 25, 8, tzinfo=timezone.utc),
                scenario_set_name='my_set', app_version='1.4.0', git_commit='abc', git_branch='dev',
                git_dirty=False, decision_logic_type='CORE/aggressive_trend', decision_version='1',
                worker_versions={}, strategy_config_json='{}', symbols=['BTCUSD'],
                data_broker_type='kraken_spot', run_outcome=RunOutcome.SUCCESS, error_count=0,
                warning_count=1, log_warning_count=3))

        rows = _rows(tree)

        figures = rows['my_set.json'].last_run_figures
        assert [(r.currency, r.net_pnl, r.total_trades) for r in figures.results] == [
            ('USD', 12.5, 4)]
        assert (figures.run_outcome, figures.warning_count) == (RunOutcome.SUCCESS, 1)
        # A run the ledger does not know says nothing, rather than a clean zero.
        assert rows['unbooked.json'].last_run_figures is None
