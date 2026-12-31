"""
Run identity (#475).

A run used to be identified by a second-resolution timestamp directory name. Measured on one
machine: 188 runs, 4 collisions, two of them across categories — and `ReportStore` returned the
FIRST match, so on a collision the API served a different run's artifacts than the index listed
under that id. The directory name was also the only answer to "what was this run".

Three things replaced it, and this suite pins each:

- an id that carries a readable half and a distinct half
- a `header.json` written at the run's START, so a crashed run is still identifiable
- an index DERIVED from those headers — which is only safe to rely on if it can be rebuilt
"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from python.framework.constants.run_layout_constants import (
    IO_SUBDIR,
    RUN_HEADER_ARTIFACT,
    RUN_TYPE_AUTOTRADER,
    RUN_TYPE_SIMULATION,
)
from python.framework.reporting.io.run_header_io import (
    read_run_header,
    write_run_header,
)
from python.framework.reporting.store.run_index import RunIndex
from python.framework.store.entry_members.run_entry_members import (
    RUN_ENTRY_MEMBERS,
    RUN_INDEX_COLUMN_MEMBERS,
)
from python.framework.types.api.report_types import DataWindow, ParentKind, RunHeader
from python.framework.types.config_types.file_logging_config_types import RunLogPaths
from python.framework.types.run_kind_types import OrdersTo, TicksFrom
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.store_member_types import RunIndexColumn
from python.framework.utils.run_id_utils import mint_run_id

_START = datetime(2026, 8, 30, 13, 20, 34, tzinfo=timezone.utc)



def _run_tree(root: Path) -> RunLogPaths:
    """The two run-type roots under a tmp tree."""
    return RunLogPaths(simulation=root / 'simulation', autotrader=root / 'autotrader')

def _header(run_id: str, run_type: str = RUN_TYPE_SIMULATION, parent: str = None,
            parent_kind: ParentKind = None) -> RunHeader:
    return RunHeader(run_id=run_id, start_time=_START, run_type=run_type,
                     run_name='my_set', parent_id=parent, parent_kind=parent_kind,
                     config_snapshot='scenario_config.json',
                     app_version='1.4.0', git_commit='abc1234')


# The project's name of the file `_header` calls `scenario_config.json`
_NAME = 'configs/scenario_sets/scenario_config.json'


class TestTheIdIsDistinctAndStillReadable:
    def test_two_runs_in_the_same_second_get_different_ids(self):
        """The exact case that collided: same second, two runs."""
        assert mint_run_id(_START) != mint_run_id(_START)

    def test_the_readable_half_keeps_byte_order_equal_to_time_order(self):
        """`list_runs` sorts on the id and the sweep ranking tie-breaks on it — both rest on this."""
        earlier = mint_run_id(datetime(2026, 8, 30, 13, 20, 34, tzinfo=timezone.utc))
        later = mint_run_id(datetime(2026, 8, 30, 13, 20, 35, tzinfo=timezone.utc))
        assert earlier < later

    def test_the_id_is_url_safe_by_construction(self):
        """
        A consumer interpolates `run_id` into a URL path without encoding, and asked whether the
        character class is a guarantee or an accident. It is a guarantee — but only as long as
        something holds it, which is what this test is for.

        The id is MINTED, never taken from input: the free-text a user supplies is `run_name`, a
        different field. Nothing outside `mint_run_id` can widen the class.
        """
        allowed = set('0123456789abcdef_')
        for _ in range(200):
            assert set(mint_run_id(_START)) <= allowed

    def test_a_taken_id_is_re_minted(self, tmp_path):
        """The mint site claims; it does not join a directory that already exists."""
        taken = mint_run_id(_START, tmp_path)
        (tmp_path / taken).mkdir()
        assert mint_run_id(_START, tmp_path) != taken

    def test_an_unknown_id_resolves_to_nothing(self, tmp_path):
        """
        What replaced the format check: the index is an exact-match whitelist, so a crafted id
        cannot resolve. It used to be interpolated into a glob, where `'*'` matched the first
        run in the tree — membership is the stronger guard, and it costs legacy ids nothing.
        """
        index = RunIndex(tmp_path / 'index.parquet')
        header = _header('20260830_132034_aaaaaaaa')
        write_run_header(header, tmp_path / 'a_run')
        index.register_run(header, tmp_path / 'a_run')

        for crafted in ('*', '../secret', '20260830_132034', ''):
            assert index.run_dir(crafted) is None


class TestTheHeaderSurvivesTheRunItDescribes:
    def test_it_round_trips(self, tmp_path):
        header = _header('20260830_132034_a3f9c2d1')
        assert read_run_header(write_run_header(header, tmp_path)) == header

    def test_it_is_written_before_anything_else_can_fail(self, tmp_path):
        """
        Written at the START. A run that crashes is exactly the run somebody needs to identify,
        so an artifact produced on the way out is missing whenever it matters most.
        """
        run_dir = tmp_path / 'a_run'
        write_run_header(_header('20260830_132034_a3f9c2d1'), run_dir)
        # Nothing else ran — no io/, no logs. The header still stands on its own.
        assert (run_dir / RUN_HEADER_ARTIFACT).exists()
        assert not (run_dir / 'io').exists()


class TestTheIndexIsDerivedAndRebuildable:
    """
    The property the whole design rests on: the index may be deleted or go stale without anything
    being lost. If a rebuild did not reproduce it, the index would be a second source of truth.
    """

    def test_rebuild_reproduces_what_the_appends_wrote(self, tmp_path):
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet', roots)

        planted = [
            (_header('20260830_132034_aaaaaaaa'),
             roots.simulation / 'my_set' / '20260830_132034_aaaaaaaa'),
            (_header('20260830_132035_bbbbbbbb', RUN_TYPE_AUTOTRADER),
             roots.autotrader / 'my_profile' / '20260830_132035_bbbbbbbb'),
            # A sweep combination is a SIMULATION with a parent — nesting is not a type.
            (_header('20260830_132036_cccccccc', parent='sweep_20260830_132030',
                     parent_kind=ParentKind.SWEEP),
             roots.sweeps / 'sweep_20260830_132030' / 'my_set_c000' / '20260830_132036_cccccccc'),
        ]
        for header, run_dir in planted:
            index.register_run(header, run_dir)
        before = index.list_runs()

        (tmp_path / 'index.parquet').unlink()
        assert index.list_runs() == [], 'a deleted index must read as empty, not stale'

        assert index.rebuild() == len(planted)
        rebuilt = index.list_runs()

        # IDENTITY reproduces exactly — that is the property this test exists for.
        identity = lambda rows: [r.model_dump(exclude={'size_bytes'}) for r in rows]
        assert identity(rebuilt) == identity(before)

        # `size_bytes` deliberately does NOT, and it is the one field that cannot: it is a
        # MEASUREMENT taken when the run finished, where every other column comes from a
        # header written at its start. Registration knows nothing about a directory that has
        # not been filled yet, so it records 0; the rebuild reads what is actually there. A
        # rebuilt index carrying the CURRENT truth is the repair path working, not drift.
        assert all(r.size_bytes == 0 for r in before)
        assert all(r.size_bytes > 0 for r in rebuilt), (
            'the rebuild did not measure what each run occupies')

    def test_an_unreadable_header_is_left_out_and_the_rebuild_goes_on(self, tmp_path):
        """One damaged run used to end the rebuild and leave every other run unindexed."""
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet', roots)
        good = roots.simulation / 'my_set' / '20260830_132034_aaaaaaaa'
        write_run_header(_header('20260830_132034_aaaaaaaa'), good)
        damaged = roots.autotrader / 'my_profile' / '20260830_132035_bbbbbbbb'
        damaged.mkdir(parents=True)
        (damaged / RUN_HEADER_ARTIFACT).write_text('{"run_id": "20260830_13', encoding='utf-8')

        assert index.rebuild() == 1
        assert [run.run_id for run in index.list_runs()] == ['20260830_132034_aaaaaaaa']

    def test_a_run_is_addressable_without_walking_the_tree(self, tmp_path):
        """The sweep combination sits one level deeper — the lookup no longer has to know that."""
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet')
        deep = roots.sweeps / 'sweep_20260830_132030' / 'my_set_c000' / '20260830_132036_cccccccc'
        header = _header('20260830_132036_cccccccc', parent='sweep_20260830_132030')
        index.register_run(header, deep)

        assert index.run_dir('20260830_132036_cccccccc') == deep
        assert index.run_dir('20260830_132036_dddddddd') is None

    def test_reports_are_marked_when_they_are_written(self, tmp_path):
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet')
        run_dir = roots.simulation / 'my_set' / '20260830_132034_aaaaaaaa'
        header = _header('20260830_132034_aaaaaaaa')
        index.register_run(header, run_dir)

        assert index.list_runs()[0].artifacts == []
        assert index.list_runs()[0].has_reports is False

        (run_dir / IO_SUBDIR).mkdir(parents=True)
        for name in ('portfolio.json', 'trade_history.csv'):
            (run_dir / IO_SUBDIR / name).write_text('{}', encoding='utf-8')
        index.record_artifacts('20260830_132034_aaaaaaaa', run_dir)

        # The LIST, not a boolean: the two pipelines produce different sets, so a consumer
        # that only learned "yes, some" would still be guessing which.
        assert index.list_runs()[0].artifacts == ['portfolio.json', 'trade_history.csv']
        assert index.list_runs()[0].has_reports is True


class TestTheIndexListsOnlyWhatTheStoreDeclares:
    """
    `artifacts` and `stream_files` are allow-lists drawn from the run store's declaration. As a
    deny-list, `artifacts` took every file in io/ that was not named as an exception — so the
    temporary file an interrupted atomic write leaves behind made a session that died before its
    report read as reported.
    """

    _RUN_ID = '20260830_132034_aaaaaaaa'

    def _recorded(self, tmp_path: Path, names) -> tuple:
        """A registered run whose io/ holds the given files, recorded as at the report."""
        index = RunIndex(tmp_path / 'index.parquet')
        run_dir = tmp_path / 'simulation' / 'my_set' / self._RUN_ID
        (run_dir / IO_SUBDIR).mkdir(parents=True)
        index.register_run(_header(self._RUN_ID), run_dir)
        for name in names:
            # A scenario's indicator series lies in a folder of its own under io/ (#379)
            (run_dir / IO_SUBDIR / name).parent.mkdir(parents=True, exist_ok=True)
            (run_dir / IO_SUBDIR / name).write_text('{}', encoding='utf-8')
        index.record_artifacts(self._RUN_ID, run_dir)
        return index.list_runs()[0]

    @staticmethod
    def _names(column: RunIndexColumn) -> list:
        """The file names the declaration lists in one column."""
        return sorted(member.example().split('/', 1)[1]
                      for member in RUN_INDEX_COLUMN_MEMBERS[column])

    def test_every_declared_file_in_io_lands_in_its_own_column(self, tmp_path):
        in_io = [member.example().split('/', 1)[1] for member in RUN_ENTRY_MEMBERS
                 if member.example().startswith(f'{IO_SUBDIR}/')]
        run = self._recorded(tmp_path, in_io)

        assert run.artifacts == self._names(RunIndexColumn.ARTIFACTS)
        assert run.stream_files == self._names(RunIndexColumn.STREAM_FILES)
        unlisted = set(in_io) - set(run.artifacts) - set(run.stream_files)
        assert unlisted, 'the records a session writes as it runs are listed nowhere'

    def test_a_file_nobody_declared_is_listed_nowhere(self, tmp_path):
        run = self._recorded(tmp_path,
                             ['portfolio.json', '.portfolio.json.k3j9x2.tmp', 'notes.txt'])

        assert run.artifacts == ['portfolio.json']
        assert run.stream_files == []

    def test_an_interrupted_write_alone_is_not_a_report(self, tmp_path):
        run = self._recorded(tmp_path, ['.portfolio.json.k3j9x2.tmp'])

        assert run.artifacts == []
        assert run.has_reports is False


class TestTheParentIdSaysWhatKindOfParentItIs:
    """
    `parent_id` holds two different things and they have the same shape (#386).

    A sweep groups the COMBINATIONS of one search; a deployment groups the SESSIONS of one live
    bot across restarts. Both are an identity that groups runs without being one, and both are a
    prefix plus a timestamp — so a consumer holding only the id has nothing to tell them apart
    by, and the pruner's `--keep-last` quota was spent by whichever prefix sorted higher.
    """

    def test_the_kind_survives_the_index(self, tmp_path):
        index = RunIndex(tmp_path / 'index.parquet')
        index.register_run(
            _header('20260830_132036_cccccccc', parent='sweep_20260830_132030',
                    parent_kind=ParentKind.SWEEP),
            tmp_path / 'a')
        index.register_run(
            _header('20260918_091413_dddddddd', RUN_TYPE_AUTOTRADER, parent='deploy_20260918_091413',
                    parent_kind=ParentKind.DEPLOYMENT),
            tmp_path / 'b')

        kinds = {r.run_id: r.parent_kind for r in index.list_runs()}

        assert kinds['20260830_132036_cccccccc'] is ParentKind.SWEEP
        assert kinds['20260918_091413_dddddddd'] is ParentKind.DEPLOYMENT

    def test_a_standalone_run_names_no_kind(self, tmp_path):
        """None here means "no parent", never "a parent of some kind we did not record"."""
        index = RunIndex(tmp_path / 'index.parquet')
        index.register_run(_header('20260830_132034_aaaaaaaa'), tmp_path / 'a')

        row = index.list_runs()[0]

        assert row.parent_id is None and row.parent_kind is None

    def test_a_header_written_before_the_discriminator_still_reads(self, tmp_path):
        """
        The field is ADDITIVE, and it has to be: every header already on disk predates it.

        Such a run keeps its parent and reports an unknown kind — which is the truth. Refusing
        the pair instead would make the index unreadable for its own history.
        """
        run_dir = tmp_path / 'simulation' / 'my_set' / '20260830_132036_cccccccc'
        run_dir.mkdir(parents=True)
        (run_dir / RUN_HEADER_ARTIFACT).write_text(
            '{"run_id": "20260830_132036_cccccccc", "start_time": "2026-08-30T13:20:34+00:00",'
            ' "run_type": "simulation", "run_name": "my_set",'
            ' "parent_id": "sweep_20260830_132030"}', encoding='utf-8')

        header = read_run_header(run_dir / RUN_HEADER_ARTIFACT)

        assert header.parent_id == 'sweep_20260830_132030'
        assert header.parent_kind is None


class TestTheRunSaysWhichKindItIs:
    """
    Contract 12: a run records where its ticks came from, where its orders went and which market
    window each unit covers — so a consumer tells a backtest, a mock session, a dry run and a
    real-money session apart from the run's own record rather than from a profile file that may
    have changed since.
    """

    def test_the_kind_and_the_windows_survive_the_index_and_its_rebuild(self, tmp_path):
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet', roots)
        header = _header('20260830_132035_bbbbbbbb', RUN_TYPE_AUTOTRADER).model_copy(update={
            'ticks_from': TicksFrom.VENUE, 'orders_to': OrdersTo.SIMULATED,
            'data_windows': [DataWindow(unit_name='my_profile',
                                        start_date='2026-08-30T13:20:35+00:00')]})
        index.register_run(header, roots.autotrader / 'my_profile' / header.run_id)

        for rows in (index.list_runs(), (index.rebuild(), index.list_runs())[1]):
            row = rows[0]
            assert (row.ticks_from, row.orders_to) == (TicksFrom.VENUE, OrdersTo.SIMULATED)
            assert row.data_windows == header.data_windows
            assert row.data_windows[0].end_date is None, 'a venue session is open until it ends'

    def test_a_run_recorded_before_the_fields_reads_as_unknown(self, tmp_path):
        """Unknown is None — never a kind guessed from `group`, which cannot tell mock from real."""
        index = RunIndex(tmp_path / 'index.parquet')
        index.register_run(_header('20260830_132034_aaaaaaaa'), tmp_path / 'run')

        row = index.list_runs()[0]
        assert (row.ticks_from, row.orders_to, row.data_windows) == (None, None, None)


class TestTheRunSaysWhatItIsFor:
    """
    #576: a run records what it is FOR and the contract its reports were written under. A run
    recorded before the fields takes its configuration's CURRENT declaration where that
    configuration can still be found — in the index only, never written back into its header.
    """

    def test_the_purpose_and_the_contract_survive_the_index_and_its_rebuild(self, tmp_path):
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet', roots)
        header = _header('20260830_132035_bbbbbbbb').model_copy(update={
            'run_purpose': RunPurpose.FIXTURE, 'report_contract': 24})
        index.register_run(header, roots.simulation / 'my_set' / header.run_id)

        for rows in (index.list_runs(), (index.rebuild(), index.list_runs())[1]):
            assert (rows[0].run_purpose, rows[0].report_contract) == (RunPurpose.FIXTURE, 24)

    def test_an_older_run_takes_its_configuration_s_current_declaration(self, tmp_path):
        roots = _run_tree(tmp_path)
        older = _header('20260830_132034_aaaaaaaa')
        run_dir = roots.simulation / 'my_set' / older.run_id
        write_run_header(older, run_dir)
        index = RunIndex(tmp_path / 'index.parquet', roots,
                         declared_purposes=lambda: {_NAME: RunPurpose.FIXTURE},
                         registered_names=lambda: {
                             (older.config_id, 'scenario_config.json'): _NAME})

        index.rebuild()

        row = index.list_runs()[0]
        assert (row.run_purpose, row.report_contract) == (RunPurpose.FIXTURE, None), \
            'the contract has no source to be derived from and stays unknown'
        assert read_run_header(run_dir / RUN_HEADER_ARTIFACT).run_purpose is None, \
            'the record was rewritten — the derivation belongs to the index alone'

    @pytest.mark.parametrize('declared, expected', [
        ({'configs/moved/scenario_config.json': RunPurpose.FIXTURE}, RunPurpose.FIXTURE),
        ({'configs/a/scenario_config.json': RunPurpose.FIXTURE,
          'configs/b/scenario_config.json': RunPurpose.FIXTURE}, RunPurpose.FIXTURE),
        ({'configs/a/scenario_config.json': RunPurpose.FIXTURE,
          'configs/b/scenario_config.json': RunPurpose.REGULAR}, None),
        ({'scenario_config.json': RunPurpose.REGULAR,
          'configs/b/scenario_config.json': RunPurpose.FIXTURE}, None),
        ({_NAME: None, 'configs/b/scenario_config.json': RunPurpose.FIXTURE}, None),
        ({'configs/a/scenario_config.json': None,
          'configs/b/scenario_config.json': RunPurpose.FIXTURE}, None),
    ], ids=['moved', 'two that agree', 'two that differ', 'one outside the project differs',
            'its own file cannot be read', 'one of them cannot be read'])
    def test_an_older_run_whose_file_moved_takes_what_every_file_of_its_name_says(
            self, tmp_path, declared, expected):
        roots = _run_tree(tmp_path)
        older = _header('20260830_132034_aaaaaaaa')
        write_run_header(older, roots.simulation / 'my_set' / older.run_id)
        index = RunIndex(tmp_path / 'index.parquet', roots, declared_purposes=lambda: declared,
                         registered_names=lambda: {
                             (older.config_id, 'scenario_config.json'): _NAME})

        index.rebuild()

        assert index.list_runs()[0].run_purpose is expected

    def test_an_older_run_whose_configuration_is_gone_reads_as_unknown(self, tmp_path):
        roots = _run_tree(tmp_path)
        older = _header('20260830_132034_aaaaaaaa')
        write_run_header(older, roots.simulation / 'my_set' / older.run_id)
        index = RunIndex(tmp_path / 'index.parquet', roots, declared_purposes=lambda: {})

        index.rebuild()

        assert index.list_runs()[0].run_purpose is None

    def test_a_header_s_own_purpose_is_never_replaced(self, tmp_path):
        """The declaration fills a gap; it never overrides what the run recorded at its start."""
        roots = _run_tree(tmp_path)
        header = _header('20260830_132034_aaaaaaaa').model_copy(
            update={'run_purpose': RunPurpose.REGULAR, 'configuration_name': _NAME})
        write_run_header(header, roots.simulation / 'my_set' / header.run_id)
        index = RunIndex(tmp_path / 'index.parquet', roots,
                         declared_purposes=lambda: {_NAME: RunPurpose.FIXTURE})

        index.rebuild()

        assert index.list_runs()[0].run_purpose is RunPurpose.REGULAR

    def test_an_append_without_a_purpose_reads_as_unknown(self, tmp_path):
        """Only a header built by hand lacks one — every run started since stamps its own."""
        index = RunIndex(tmp_path / 'index.parquet')
        index.register_run(_header('20260830_132034_aaaaaaaa'), tmp_path / 'run')

        row = index.list_runs()[0]
        assert (row.run_purpose, row.report_contract) == (None, None)


class TestTheRunSaysWhichFileItStartedFrom:
    """
    #674: a run names its configuration by its path in the project. A run recorded before the field
    is given its name by the run-config store, which saw the file — in the index only.
    """

    @staticmethod
    def _rebuilt(tmp_path, header: RunHeader, registered: dict):
        """The one row a rebuild writes for a header, given what the run-config store knows."""
        roots = _run_tree(tmp_path)
        write_run_header(header, roots.simulation / 'my_set' / header.run_id)
        index = RunIndex(tmp_path / 'index.parquet', roots, registered_names=lambda: registered)
        index.rebuild()
        return index.list_runs()[0]

    def test_the_name_survives_the_index_and_its_rebuild(self, tmp_path):
        roots = _run_tree(tmp_path)
        index = RunIndex(tmp_path / 'index.parquet', roots)
        header = _header('20260830_132035_bbbbbbbb').model_copy(
            update={'configuration_name': _NAME})
        index.register_run(header, roots.simulation / 'my_set' / header.run_id)

        for rows in (index.list_runs(), (index.rebuild(), index.list_runs())[1]):
            assert rows[0].configuration_name == _NAME

    def test_an_older_run_is_named_by_the_registered_content_and_file_name(self, tmp_path):
        older = _header('20260830_132034_aaaaaaaa').model_copy(update={'config_id': 'c1'})

        row = self._rebuilt(tmp_path, older, {('c1', 'scenario_config.json'): _NAME})

        assert row.configuration_name == _NAME

    def test_a_copy_registered_under_another_file_name_does_not_name_it(self, tmp_path):
        """One content may have been two files; the store names the one registered last."""
        older = _header('20260830_132034_aaaaaaaa').model_copy(update={'config_id': 'c1'})

        row = self._rebuilt(tmp_path, older, {('c1', 'a_copy.json'): 'configs/a_copy.json'})

        assert row.configuration_name is None

    def test_a_recorded_name_is_never_replaced(self, tmp_path):
        header = _header('20260830_132034_aaaaaaaa').model_copy(
            update={'config_id': 'c1', 'configuration_name': _NAME})

        row = self._rebuilt(tmp_path, header, {
            ('c1', 'scenario_config.json'): 'user_configs/scenario_sets/scenario_config.json'})

        assert row.configuration_name == _NAME
