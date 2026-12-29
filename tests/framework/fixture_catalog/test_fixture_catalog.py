"""
The fixture catalog (#576) — the runs a consumer pins, produced by one command and checked.

This suite pins that the catalog is complete and every entry starts from a configuration that
declares itself a fixture; that the production record derives the current fixture and never lets a
failed production replace a good one; that a session sequence runs every declared session with its
own changes and its own carry-over; that a session to be killed is killed at its moment, at a
limit, or not at all, and says which; and that one real production — the report-coverage backtest —
still carries every property its consumers assert.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

import pytest

from python.framework.fixture_catalog.fixture_catalog import (
    DECLARED_RUN_COUNT,
    FIXTURE_CATALOG,
    FIXTURE_CATALOG_BY_ID,
)
from python.framework.fixture_catalog.fixture_producer import (
    FixtureProducer,
    failed_properties,
    run_until_killed,
    session_profile,
)
from python.framework.fixture_catalog.fixture_production_store import (
    PRODUCTION_RECORD_FILE,
    FixtureProductionStore,
)
from python.framework.reporting.store.report_store import ReportStore
from python.framework.reporting.store.run_index import RunIndex
from python.framework.types.api.recorded_stream_types import (
    RecordedStreamExtent,
    UnitRecordedStreams,
)
from python.framework.types.api.recording_state_types import RecordingState
from python.framework.types.api.report_types import (
    DeploymentSummary,
    OpenPositionRow,
    OrderHistoryReport,
    RunHeader,
    RunInfo,
    WarningsErrorsOutcome,
)
from python.framework.types.api.state_frame_types import (
    FirstFrameRow,
    LatestStateFramesResponse,
    LatestStateFrameUnit,
    StateFrame,
    StateFrameCause,
)
from python.framework.types.fixture_catalog_types import (
    FixtureEntry,
    FixtureEvidence,
    FixtureProducerKind,
    FixtureProduction,
)
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.run_stream_types import RecordedStreamKind
from python.scenario.scenario_config_loader import ScenarioConfigLoader

_ROOT = Path(__file__).resolve().parents[3]


def _declared_purpose_of(entry: FixtureEntry) -> str:
    """
    What the configuration an entry's runs start from declares — a sweep's is its base set,
    resolved the way the sweep resolves it.

    Args:
        entry: The catalog entry

    Returns:
        The declared run purpose
    """
    source = json.loads((_ROOT / entry.source).read_text(encoding='utf-8'))
    if entry.producer == FixtureProducerKind.SWEEP:
        return ScenarioConfigLoader().load_config(source['base_scenario_set']).run_purpose.value
    if entry.producer == FixtureProducerKind.SCENARIO_SET:
        return ScenarioConfigLoader().load_config(str(_ROOT / entry.source)).run_purpose.value
    return source.get('run_purpose', RunPurpose.REGULAR.value)


def _check(entry_id: str, property_id: str) -> Callable[[FixtureEvidence], bool]:
    """
    One property's check, by id.

    Args:
        entry_id: The entry
        property_id: The property

    Returns:
        The check function
    """
    entry = FIXTURE_CATALOG_BY_ID[entry_id]
    return next(prop.check for prop in entry.properties if prop.property_id == property_id)


def _state_frame_evidence(recording: Optional[RecordingState], outcome: bool = True,
                          first_frame: bool = True, position: bool = False) -> FixtureEvidence:
    """
    One run's latest state frames as the check-in route would answer them.

    Args:
        recording: The verdict on its recording
        outcome: Whether its end classification comes beside the frame
        first_frame: Whether its first frame comes beside it
        position: Whether the frame holds an open position

    Returns:
        The evidence for that one run
    """
    now = datetime(2026, 11, 1, 8, tzinfo=timezone.utc)
    positions = [OpenPositionRow(position_id='my_position', direction='long', lots=0.01,
                                 entry_price=2412.5, entry_time='2026-11-01T06:12:00Z')]
    frame = StateFrame(frame_time=now, written_at=now, written_for=StateFrameCause.SHUTDOWN,
                       ticks_processed=10, symbol='ETHUSD', account_currency='USD', balance=248.10,
                       open_positions=positions if position else [])
    unit = LatestStateFrameUnit(
        unit_name='my_unit', cadence_timeframe='M1', cadence_s=60.0, written_at=now, age_s=5.0,
        recording=recording,
        first_frame=FirstFrameRow(written_at=now) if first_frame else None,
        outcome=WarningsErrorsOutcome() if outcome else None, frame=frame)
    return FixtureEvidence(
        runs=[RunInfo(run_id='r1', group='autotrader', name='my_profile',
                      start_time=datetime(2026, 11, 1, tzinfo=timezone.utc))],
        latest_state_frames={'r1': LatestStateFramesResponse(served_at=now, units=[unit])})


def _timeline_evidence(series_bars: Dict[str, int]) -> FixtureEvidence:
    """
    One run's unit timeline as the timeline route would answer it.

    Args:
        series_bars: Worker instance → how many bars its indicator series holds

    Returns:
        The evidence for that one run
    """
    streams = [RecordedStreamExtent(stream_kind=RecordedStreamKind.INDICATOR_SERIES,
                                    stream_name=worker, record_time_field='bar_time',
                                    record_count=count)
               for worker, count in series_bars.items()]
    return FixtureEvidence(
        runs=[RunInfo(run_id='r1', group='autotrader', name='my_profile',
                      start_time=datetime(2026, 11, 1, tzinfo=timezone.utc))],
        recorded_streams={'r1': UnitRecordedStreams(
            run_id='r1', unit_name='my_profile', served_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
            streams=streams)})


def _production(entry_id: str, produced_at: str, verified: bool) -> FixtureProduction:
    return FixtureProduction(entry_id=entry_id, produced_at=produced_at,
                             run_ids=[f'run_{produced_at}'], verified=verified,
                             report_contract=24)


class TestTheCatalogIsComplete:

    def test_every_entry_is_named_once(self):
        ids = [entry.entry_id for entry in FIXTURE_CATALOG]
        assert ids and len(ids) == len(set(ids))

    def test_every_entry_asserts_something_and_names_it_once(self):
        for entry in FIXTURE_CATALOG:
            ids = [prop.property_id for prop in entry.properties]
            assert ids, f'{entry.entry_id} asserts nothing'
            assert len(ids) == len(set(ids)), f'{entry.entry_id} names a property twice'
            assert all(prop.sentence for prop in entry.properties)
            assert entry.consumers, f'{entry.entry_id} names no consumer'

    def test_every_source_exists(self):
        missing = [entry.source for entry in FIXTURE_CATALOG if not (_ROOT / entry.source).exists()]
        assert not missing

    def test_every_entry_starts_from_a_configuration_that_declares_itself_a_fixture(self):
        """A catalog run is a fixture by its own header — a certificate is never produced here."""
        undeclared = [entry.entry_id for entry in FIXTURE_CATALOG
                      if _declared_purpose_of(entry) != RunPurpose.FIXTURE.value]
        assert not undeclared

    def test_only_a_session_sequence_declares_sessions_and_a_bot(self):
        for entry in FIXTURE_CATALOG:
            sequence = entry.producer == FixtureProducerKind.SESSION_SEQUENCE
            declared = (bool(entry.sessions), bool(entry.session_profile_name),
                        bool(entry.session_bot_id), entry.session_max_ticks > 0)
            assert declared == (sequence,) * 4, entry.entry_id


class TestTheRecordDerivesTheCurrentFixture:

    def test_a_production_reads_back_as_it_was_recorded(self, tmp_path):
        store = FixtureProductionStore(tmp_path / 'record.jsonl')
        production = _production('report_coverage', '2026-10-08T10:00:00+00:00', True)
        store.append(production)
        assert store.read() == [production]

    def test_the_newest_verified_production_is_current(self, tmp_path):
        store = FixtureProductionStore(tmp_path / 'record.jsonl')
        store.append(_production('report_coverage', '2026-10-08T10:00:00+00:00', True))
        store.append(_production('report_coverage', '2026-10-08T11:00:00+00:00', True))
        assert store.current()['report_coverage'].produced_at == '2026-10-08T11:00:00+00:00'

    def test_a_failed_production_never_replaces_a_good_one(self, tmp_path):
        """It stays in the record as what happened — and the consumer's pin stays valid."""
        store = FixtureProductionStore(tmp_path / 'record.jsonl')
        store.append(_production('report_coverage', '2026-10-08T10:00:00+00:00', True))
        store.append(_production('report_coverage', '2026-10-08T11:00:00+00:00', False))
        assert store.current()['report_coverage'].produced_at == '2026-10-08T10:00:00+00:00'
        assert len(store.read()) == 2

    def test_a_cut_off_last_line_does_not_hide_the_ones_before_it(self, tmp_path):
        path = tmp_path / 'record.jsonl'
        store = FixtureProductionStore(path)
        store.append(_production('report_coverage', '2026-10-08T10:00:00+00:00', True))
        with path.open('a', encoding='utf-8') as stream:
            stream.write('{"entry_id": "report_cov')
        assert [p.produced_at for p in store.read()] == ['2026-10-08T10:00:00+00:00']

    def test_a_missing_record_holds_nothing(self, tmp_path):
        assert FixtureProductionStore(tmp_path / 'absent.jsonl').current() == {}

    def test_an_entry_the_catalog_no_longer_declares_is_current_no_more(self, tmp_path):
        """Renamed or removed — nobody can produce it again, so nothing may pin it for ever."""
        store = FixtureProductionStore(tmp_path / 'record.jsonl',
                                       declared_entries={'report_coverage'})
        retired = _production('retired_entry', '2026-10-08T10:00:00+00:00', True)
        store.append(retired)
        store.append(_production('report_coverage', '2026-10-08T11:00:00+00:00', True))

        assert set(store.current()) == {'report_coverage'}
        assert all(store.fixture_superseded_by_run()[run_id] for run_id in retired.run_ids)


class TestASessionSequenceRunsEveryDeclaredSession:
    """Run with a session runner that starts nothing — the sessions themselves are not run here."""

    def test_each_session_runs_its_own_profile_with_its_own_flags(self, tmp_path):
        entry = FIXTURE_CATALOG_BY_ID['demo_deployment']
        seen: List[tuple] = []

        arguments_seen: List[str] = []

        def runner(arguments: List[str], kill_when: Optional[Callable[[], bool]]) -> str:
            profile = json.loads(Path(arguments[2]).read_text(encoding='utf-8'))
            arguments_seen.append(arguments[2])
            seen.append((profile, '--new-deployment' in arguments, kill_when is not None))
            return 'not run'

        # Its own workspace: the default one is shared by every process on the machine, and
        # emptying it here deleted a real production's profiles while it ran (2026-11-10)
        production = FixtureProducer(session_runner=runner,
                                     store=FixtureProductionStore(tmp_path / 'record.jsonl'),
                                     progress=lambda line: None,
                                     workspace_root=tmp_path / 'workspaces').produce(entry)

        assert len(seen) == len(entry.sessions)
        for (profile, new_deployment, killed), session in zip(seen, entry.sessions):
            assert profile['profile_name'] == entry.session_profile_name
            assert profile['bot_id'] == entry.session_bot_id
            assert profile['deployment'] == {'continuous': True}
            assert profile['scenario_settings']['start_date'] == session.start_date
            assert profile['scenario_settings']['max_ticks'] == entry.session_max_ticks
            # Its own carry-over, shared by the sequence and by nothing outside it.
            assert profile['cold_start']['path'].startswith(str(Path(arguments_seen[0]).parent))
            assert (new_deployment, killed) == (session.new_deployment,
                                                session.killed_before_close)
        assert not production.verified, 'a production that made no run cannot be current'
        assert production.run_ids == []
        assert production.failed_properties[0] == DECLARED_RUN_COUNT
        # Why each session ended travels into the record, the kill's reason with it.
        assert len(production.session_outcomes) == len(entry.sessions)
        killed = [line for line, session in zip(production.session_outcomes, entry.sessions)
                  if session.killed_before_close]
        assert killed and all('to be killed at its first order' in line for line in killed)

    def test_a_session_s_changes_land_at_their_dotted_paths(self):
        entry = FIXTURE_CATALOG_BY_ID['demo_deployment']
        base = json.loads((_ROOT / entry.source).read_text(encoding='utf-8'))
        changed = session_profile(base, entry, entry.sessions[3])

        assert changed['strategy_config']['decision_logic_config']['rsi_oversold'] == 35
        assert changed['safety']['max_drawdown_pct'] == 12.0
        assert changed['safety']['enabled'] is True
        assert base['profile_name'] != changed['profile_name'], 'the base profile was altered'


class TestAProductionMakesExactlyTheRunsItDeclares:
    """
    A production finds its runs by name, so one more run of that name — started elsewhere while
    it ran — must fail its check rather than become part of the current fixture.
    """

    def test_a_run_more_than_declared_fails_the_check(self):
        profile_entry = next(entry for entry in FIXTURE_CATALOG
                             if entry.producer == FixtureProducerKind.PROFILE)

        failed = failed_properties(profile_entry, ['20261010_000000_aaaaaaaa',
                                                   '20261010_000001_bbbbbbbb'], [], [])

        assert failed[0] == DECLARED_RUN_COUNT

    def test_a_sweep_is_not_counted(self):
        sweep_entry = next(entry for entry in FIXTURE_CATALOG
                           if entry.producer == FixtureProducerKind.SWEEP)

        assert DECLARED_RUN_COUNT not in failed_properties(sweep_entry, [], [], [])


class TestASessionIsKilledAtItsMomentAndSaysWhy:
    """A real process stands in for the session — a sleep, or one that fails on its own."""

    _SLEEPER = [sys.executable, '-c', 'import time; time.sleep(30)']

    def test_killed_the_moment_it_is_due(self):
        asked: List[int] = []

        def due() -> bool:
            asked.append(1)
            return len(asked) >= 3

        outcome = run_until_killed(self._SLEEPER, due, limit_seconds=20, poll_seconds=0.05)

        assert outcome.startswith('killed when due, after ')
        assert len(asked) == 3

    def test_killed_at_the_limit_when_never_due(self):
        outcome = run_until_killed(self._SLEEPER, lambda: False, limit_seconds=1,
                                   poll_seconds=0.05)

        assert outcome == 'never due within 1 s — killed at the limit'

    def test_a_process_that_ends_first_says_so_with_its_error(self):
        failing = [sys.executable, '-c', 'import sys; sys.stderr.write("boom\\n"); sys.exit(3)']

        outcome = run_until_killed(failing, lambda: False, limit_seconds=20, poll_seconds=0.05)

        assert outcome == 'ended on its own before it was due (exit 3) — boom'


class TestAPropertyReadsWhatIsServed:

    def test_two_histories_of_one_bot(self):
        def history(deployment_id: str, bot_id: str) -> DeploymentSummary:
            return DeploymentSummary(deployment_id=deployment_id, sessions=1,
                                     sessions_without_figures=0, sessions_failed=0, first_started=None,
                                     last_started=None, net_pnl=0.0, max_drawdown=0.0,
                                     max_drawdown_pct=0.0, currency='USD',
                                     bot='demo_btcusd_bot', bot_id=bot_id, changed=False,
                                     orders_to=[])
        check = _check('demo_deployment', 'two_histories')
        assert check(FixtureEvidence(deployment_rows=[history('d1', 'demo-btc'),
                                                      history('d2', 'demo-btc')]))
        assert not check(FixtureEvidence(deployment_rows=[history('d1', 'demo-btc'),
                                                          history('d2', 'other')]))

    def test_a_session_whose_latest_frame_is_its_end_frame_recorded_to_its_end(self):
        check = _check('state_frames_session', 'state_frames_ended')
        ended = _state_frame_evidence(RecordingState.ENDED)
        assert check(ended)
        assert not check(_state_frame_evidence(None)), 'a replay before its end is not ended'
        assert not check(FixtureEvidence(runs=ended.runs)), 'no frame served, nothing recorded'

    def test_an_end_frame_without_its_classification_or_first_frame_is_not_enough(self):
        check = _check('state_frames_session', 'state_frames_ended')
        assert not check(_state_frame_evidence(RecordingState.ENDED, outcome=False))
        assert not check(_state_frame_evidence(RecordingState.ENDED, first_frame=False))

    def test_a_position_open_in_the_last_frame(self):
        check = _check('state_frames_session', 'position_in_last_frame')
        assert check(_state_frame_evidence(RecordingState.ENDED, position=True))
        assert not check(_state_frame_evidence(RecordingState.ENDED))

    def test_every_drawing_worker_has_a_series_with_bars(self):
        check = _check('indicator_series_session', 'every_series_recorded')
        workers = ('rsi_fast', 'bollinger_main', 'obv_volume', 'macd_main', 'tide_wave',
                   'trend_ema')
        assert check(_timeline_evidence({worker: 3 for worker in workers}))
        assert not check(_timeline_evidence({worker: 3 for worker in workers[1:]})), (
            'a drawing worker without a series')
        assert not check(_timeline_evidence({**{worker: 3 for worker in workers}, 'macd_main': 0})), (
            'a series without a bar')
        assert not check(FixtureEvidence(
            runs=[RunInfo(run_id='r1', group='autotrader', name='my_profile',
                      start_time=datetime(2026, 11, 1, tzinfo=timezone.utc))])), (
            'no timeline served, nothing recorded')

    def test_an_order_sent(self):
        check = _check('state_frames_session', 'an_order')
        assert not check(FixtureEvidence(
            order_history={'r1': OrderHistoryReport(run_id='r1', orders=[], count=0,
                                                      symbols=[])}))



class TestTheRunListSaysWhichFixtureIsCurrent:
    """Derived each time the list is served, from the record beside the index — never stored."""

    def test_each_run_reads_current_superseded_or_neither(self, tmp_path):
        index_path = tmp_path / 'runs_index.parquet'
        for run_id in ('20261008_100000_aaaaaaaa', '20261008_110000_bbbbbbbb',
                       '20261008_120000_cccccccc'):
            RunIndex(index_path).register_run(
                RunHeader(run_id=run_id, start_time=datetime.now(timezone.utc),
                          run_type='simulation', run_name='report_coverage_reference'),
                tmp_path / run_id)
        record = FixtureProductionStore(tmp_path / PRODUCTION_RECORD_FILE)
        record.append(FixtureProduction(entry_id='report_coverage',
                                        produced_at='2026-10-08T10:00:00+00:00',
                                        run_ids=['20261008_100000_aaaaaaaa'], verified=True,
                                        report_contract=24))
        record.append(FixtureProduction(entry_id='report_coverage',
                                        produced_at='2026-10-08T11:00:00+00:00',
                                        run_ids=['20261008_110000_bbbbbbbb'], verified=True,
                                        report_contract=24))

        runs = {run.run_id: run.fixture_superseded for run in
                ReportStore(index_path, tmp_path / 'ledger').list_runs_with_results()}

        assert runs == {'20261008_100000_aaaaaaaa': True, '20261008_110000_bbbbbbbb': False,
                        '20261008_120000_cccccccc': None}

class TestTheReportCoverageEntryCarriesEveryProperty:
    """
    One real production, under the session's isolated stores: if the coverage set stops producing
    a state its consumers assert, this fails here rather than in their capture.
    """

    @pytest.fixture(scope='class')
    @classmethod
    def production(cls, tmp_path_factory) -> FixtureProduction:
        store = FixtureProductionStore(tmp_path_factory.mktemp('fixture_record') / 'record.jsonl')
        return FixtureProducer(store=store, progress=lambda line: None).produce(
            FIXTURE_CATALOG_BY_ID['report_coverage'])

    def test_it_makes_exactly_one_run(self, production):
        assert len(production.run_ids) == 1

    def test_every_property_holds(self, production):
        assert production.failed_properties == []
        assert production.verified
