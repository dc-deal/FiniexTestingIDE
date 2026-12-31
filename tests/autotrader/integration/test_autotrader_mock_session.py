"""
FiniexTestingIDE - AutoTrader Mock Session Integration Test
End-to-end test: Config → Pipeline → Event Loop → Shutdown → Result.

Uses mock_session_test.json profile with parquet replay data.
Deterministic: same data + same config = same results.
"""

import dataclasses
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.composite_definition_manager import CompositeDefinitionManager
from python.framework.autotrader.autotrader_main import AutotraderMain
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
)
from python.framework.constants.run_layout_constants import (
    IO_SUBDIR,
    ORDER_EVENTS_FILE,
    RUN_HEADER_ARTIFACT,
)
from python.framework.reporting.io.artifact_specs import (
    BOOKING_PERIODS_ARTIFACT,
    BROKER_ARTIFACT,
    SAFETY_ARTIFACT,
    VENUE_ACCOUNT_ARTIFACT,
)
from python.framework.reporting.io.order_event_stream_io import order_events_of
from python.framework.reporting.io.report_artifact_io import read_artifact
from python.framework.reporting.io.run_header_io import read_run_header
from python.framework.reporting.store.report_store import ReportStore
from python.framework.store.entry_members.run_dir_reader import RunDirReader
from python.framework.store.run_config_index import FROZEN_SUBDIR
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.api.report_types import RunHeader
from python.framework.types.autotrader_types.autotrader_result_types import AutoTraderResult
from python.framework.types.composite_types import CompositeDocument, TwinPairingState
from python.framework.types.live_types.broker_truth_types import BrokerTruthReadReason
from python.framework.types.log_level import LogLevel
from python.framework.types.log_record_types import LogRecord
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_outcome_types import RunOutcome
from python.framework.types.store_member_types import RunEntryMemberId
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from tests.shared.fixture_helpers import logged_messages, remove_run_dir

MOCK_PROFILE = 'configs/autotrader_profiles/mock/mock_session_test.json'


@pytest.fixture(scope='module')
def mock_session(tmp_path_factory):
    """
    Run one full mock session shared across all tests in this module.
    Avoids running 63412 ticks twice. Its profile names a backtest that runs its own strategy, so
    the start pairs it with a twin.
    """
    config = load_autotrader_config(MOCK_PROFILE)
    tested_by = _twin_set_file(tmp_path_factory.mktemp('twin'), config)
    config = dataclasses.replace(config, deployment=dataclasses.replace(
        config.deployment, tested_by=str(tested_by)))
    trader = AutotraderMain(config)
    result = trader.run()
    yield result, trader.get_run_dir()
    remove_run_dir(trader.get_run_dir())


def _twin_set_file(directory: Path, config) -> Path:
    """
    Write a scenario set that runs the session's strategy on the session's market.

    Args:
        directory: Where to write it
        config: The session's loaded profile

    Returns:
        The set file
    """
    set_file = directory / 'my_confirmation_set.json'
    set_file.write_text(json.dumps({
        'scenario_set_name': 'my_confirmation_set', 'run_purpose': 'fixture',
        'global': {'strategy_config': config.strategy_config,
                   'trade_simulator_config': {'balances': {'USD': 10000.0}}},
        'scenarios': [{'scenario_name': 'window_1', 'symbol': config.symbol,
                       'data_broker_type': config.broker_type,
                       'start_date': '2026-01-05T00:00:00+00:00',
                       'end_date': '2026-01-06T00:00:00+00:00'}]}))
    return set_file


def _assert_every_value_has_a_layer(values, layers, path) -> None:
    """
    Walk a rendered document and its layers together: a layer holds for everything below it.

    Args:
        values: The document's node
        layers: The layers' node at the same path
        path: The path of both
    """
    if isinstance(layers, str):
        return
    assert isinstance(values, dict) and isinstance(layers, dict), path
    for key, value in values.items():
        if value != {} or key in layers:
            assert key in layers, path + (key,)
            _assert_every_value_has_a_layer(value, layers[key], path + (key,))
    assert set(layers) <= set(values), path


class TestAutotraderMockSession:
    """
    End-to-end integration test for a mock AutoTrader session.

    Runs a full session with mock_session_test.json (parquet replay, ~30K ticks).
    Validates that the complete pipeline produces correct, deterministic results.
    """

    def test_full_mock_session(self, mock_session):
        """
        Run complete mock session and validate result.

        Covers: config loading, pipeline creation, tick processing,
        decision logic, order execution, shutdown, and reporting.
        """
        result, _ = mock_session

        # === Session completed normally ===
        assert result.shutdown_mode == 'normal', (
            f"Expected normal shutdown, got '{result.shutdown_mode}'"
        )

        # A normal shutdown must report success to whoever started the process (#372)
        assert result.get_exit_code() == 0, (
            f'Normal shutdown must exit 0, got {result.get_exit_code()}'
        )

        # === All ticks processed ===
        # The replayed window 2026-01-25 02:19:46 → 2026-01-26 02:14:00 holds exactly this many
        # ticks — it starts twelve hours into the archive so its warmup bars exist.
        assert result.ticks_processed == 63412, (
            f'Expected 63412 ticks, got {result.ticks_processed}'
        )

        # Clipping is not asserted here: a tick counts as clipped when its wall-clock processing
        # outlasts the recorded spacing to the previous one, so the count measures the machine —
        # 7,434 of these ticks under a parallel load of 30 on 16 cores (2026-10-27). The monitor's
        # rule is tested in test_live_clipping_monitor.py; whether a replay keeps up is the
        # benchmark's question, on a quiet machine.

        # === Clean session — no unexpected warnings or errors ===
        # A position left open at the end is a POLICY outcome now, not a warning (#492):
        # the old 'positions remain open — direct-closing' line is gone with the
        # force-close it announced, so nothing has to be filtered out of this list.
        unexpected_warnings = list(logged_messages(result, LogLevel.WARNING))
        assert len(unexpected_warnings) == 0, (
            f'Unexpected warnings: {unexpected_warnings[:5]}'
        )
        assert len(logged_messages(result, LogLevel.ERROR)) == 0, (
            f'Unexpected errors: {logged_messages(result, LogLevel.ERROR)[:5]}'
        )

        # === Decision logic acted ===
        # Closed trades OR a position still open — this profile's algo does not exit
        # within its tick budget, so until #492 the only "trade" it ever produced was the
        # end-of-session force-close.
        assert len(result.trade_history) + len(result.open_positions) > 0, (
            'The session neither closed nor opened a position')
        assert len(result.order_history) > 0, 'No orders recorded'

        # === Portfolio stats collected ===
        assert result.portfolio_stats is not None, 'Missing portfolio stats'
        assert result.execution_stats is not None, 'Missing execution stats'

        # === Clipping monitor reported ===
        assert result.clipping_summary.total_ticks == 63412

    def test_the_report_knows_how_many_ticks_reached_the_algo(self, mock_session):
        """
        What the loop counted and what the REPORT says must be the same number.

        They were not: the orchestrator counted every tick in both pipelines, and only the
        simulation ever collected the result — so an AutoTrader session reported 0 ticks beside its
        real decision count, and the #420 per-worker compute ratio derived from that count
        read 0.0 % instead of reading as absent. Measured across six sessions before the fix.
        """
        result, _ = mock_session

        assert result.coordination_statistics is not None, (
            'the session collected no coordination statistics — the report will say 0 ticks')
        assert result.coordination_statistics.ticks_processed == result.ticks_processed, (
            f'the report says {result.coordination_statistics.ticks_processed} ticks, '
            f'the loop counted {result.ticks_processed}')

    def test_log_files_created(self, mock_session):
        """Verify that all expected log files are created."""
        _, run_dir = mock_session

        assert run_dir.exists(), f'Run directory not created: {run_dir}'
        assert (run_dir / 'autotrader_global.log').exists()
        assert (run_dir / 'autotrader_summary.log').exists()
        assert (run_dir / 'session_logs').is_dir()
        assert (run_dir / 'events.csv').exists()

        # Session logs in subdirectory (tick-date based, not wall clock)
        session_logs = list((run_dir / 'session_logs').glob('autotrader_session_*.log'))
        assert len(session_logs) >= 1, 'No session log files created'

    def test_broker_report_written(self, mock_session):
        """Broker report is persisted (unified model) + rendered in the summary (#391 live)."""
        _, run_dir = mock_session

        broker_artifact = run_dir / IO_SUBDIR / 'broker.json'
        assert broker_artifact.exists(), 'broker.json not written for a mock session'

        report = read_artifact(broker_artifact, BROKER_ARTIFACT)
        assert len(report.units) == 1
        assert report.units[0].symbols[0].symbol == 'BTCUSD'

        # The broker configuration section appears in the post-session summary (#403 Phase 2:
        # the live console renders the shared broker table, like sim).
        summary = (run_dir / 'autotrader_summary.log').read_text()
        assert 'BROKER CONFIGURATION' in summary
        assert 'Company: Kraken' in summary

    def test_safety_report_written(self, mock_session):
        """
        The safety record reaches DISK, which is the one thing the unit tests cannot show.

        Each link of the chain is pinned on its own — the loop's running maxima, the
        builder's derivations, the store's round trip — and a chain of proven links is still
        not a proven chain. This is the end-to-end: a real session ran, and what it measured
        against its baseline is readable afterwards (#356 Phase C).
        """
        _, run_dir = mock_session

        safety_artifact = run_dir / IO_SUBDIR / 'safety.json'
        assert safety_artifact.exists(), 'safety.json not written for a mock session'

        report = read_artifact(safety_artifact, SAFETY_ARTIFACT)
        assert report.baseline is not None, (
            'the report was written without the record it exists to name')
        assert report.baseline_value > 0
        assert report.baseline_value == report.baseline.value
        # The session ran through one trading day of replayed ticks, so there is a day row and
        # it names the day rather than only carrying a number.
        assert report.days, 'no day row — a daily limit would have nothing to measure against'
        assert report.days[0].day
        # Nothing was armed in this profile, so "how close it came" must say NO LIMIT rather
        # than "used none of it" — the two are different statements and 0.0 conflates them.
        assert report.soft_limit_used_pct is None
        assert report.worst_drawdown_abs >= 0.0


class TestTheSessionRecordsWhatItRan:
    """
    The run names what it RAN with, not only what it was given (#547), and the names resolve.

    The unit suites pin the renderer, the store and the broker freeze one by one; this is the
    chain: a real session started, and both documents are readable from what the run left behind.
    """

    def test_the_header_names_a_rendered_profile_the_store_holds(self, mock_session):
        _, run_dir = mock_session
        header = read_run_header(run_dir / RUN_HEADER_ARTIFACT)
        assert header.rendered_config_id and header.rendered_config_id != header.config_id

        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        rendered = json.loads(store.frozen_path_of(header.rendered_config_id).read_text())
        assert generate_config_fingerprint(rendered) == header.rendered_config_id
        # The session ran its profile with the backtest it names declared, written into tmp
        tested_by = rendered['blocks']['deployment']['tested_by']
        assert Path(tested_by).name == 'my_confirmation_set.json'
        config = load_autotrader_config(MOCK_PROFILE)
        expected = render_autotrader_profile(dataclasses.replace(
            config, deployment=dataclasses.replace(config.deployment, tested_by=tested_by)))
        assert rendered == expected

    def test_the_header_names_the_layers_of_its_rendered_profile(self, mock_session):
        _, run_dir = mock_session
        header = read_run_header(run_dir / RUN_HEADER_ARTIFACT)

        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        layers = store.read_frozen(header.rendered_config_layers_id, RunConfigKind.RENDERED_CONFIG_LAYERS)
        assert layers['describes'] == header.rendered_config_id
        assert layers['layers']['strategy_config']['decision_logic_type'] == 'profile'
        # The same paths as the rendered profile it describes
        rendered = store.read_frozen(header.rendered_config_id, RunConfigKind.AUTOTRADER_RENDERED)
        assert set(layers['layers']) == {'blocks', 'strategy_config', 'market_entry'}
        assert set(layers['layers']['blocks']) <= set(rendered['blocks'])

    def test_the_rendered_profile_is_read_back_without_the_machines_paths(self, mock_session):
        _, run_dir = mock_session

        served = ReportStore().get_rendered_config(read_run_header(run_dir / RUN_HEADER_ARTIFACT).run_id)

        assert served.rendered_config['kind'] == RunConfigKind.AUTOTRADER_RENDERED.value
        # The profile names its backtest by an absolute path in tmp, which lies in no repository
        assert served.rendered_config['blocks']['deployment']['tested_by'] == 'my_confirmation_set.json'
        assert served.rendered_config_layers['blocks']['deployment']['tested_by'] == 'code_default'
        assert served.rendered_config_layers['strategy_config']['decision_logic_type'] == 'profile'
        _assert_every_value_has_a_layer(
            {key: value for key, value in served.rendered_config.items() if key != 'kind'},
            served.rendered_config_layers, ())

    def test_the_header_names_the_frozen_composite_definition(self, mock_session):
        _, run_dir = mock_session
        header = read_run_header(run_dir / RUN_HEADER_ARTIFACT)

        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        frozen = json.loads(store.frozen_path_of(header.composite_definition_id).read_text())
        manager = CompositeDefinitionManager()
        assert frozen == manager.get_definition().model_dump(mode='json')
        assert header.composite_definition_fingerprint == (
            manager.get_fingerprint(CompositeDocument.SESSION))
        assert header.composite_key_version

    def test_the_header_records_the_twin_pairing(self, mock_session):
        # The profile names a set running its own strategy: the header records the pair by the
        # set's file name, with both frozen copies, and the session holds no twin finding
        result, run_dir = mock_session
        pairing = read_run_header(run_dir / RUN_HEADER_ARTIFACT).twin_pairing

        assert pairing is not None
        assert pairing.state is TwinPairingState.SAME
        assert pairing.tested_by == 'my_confirmation_set.json'
        assert pairing.set_composite_strategy == pairing.session_composite_strategy
        assert pairing.reason is None and pairing.left_out == [] and pairing.strategy_changes == []
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        for frozen_id, kind in [(pairing.set_config_id, RunConfigKind.SCENARIO_SET),
                                (pairing.set_rendered_config_id,
                                 RunConfigKind.SCENARIO_SET_RENDERED)]:
            assert store.frozen_path_of(frozen_id).parent.name == FROZEN_SUBDIR[kind]
        checks = [finding.check for validation in result.session_validation_result
                  for finding in validation.findings]
        assert not [check for check in checks if check.startswith('twin_pairing')]

    def test_a_header_recorded_before_the_pairing_reads_it_as_null(self, mock_session):
        _, run_dir = mock_session
        raw = json.loads((run_dir / RUN_HEADER_ARTIFACT).read_text(encoding='utf-8'))
        raw.pop('twin_pairing')

        assert RunHeader.model_validate(raw).twin_pairing is None

    def test_the_broker_section_names_the_frozen_broker_configuration(self, mock_session):
        _, run_dir = mock_session
        unit = read_artifact(run_dir / IO_SUBDIR / 'broker.json', BROKER_ARTIFACT).units[0]
        assert unit.broker_config_id

        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        frozen = json.loads(store.frozen_path_of(unit.broker_config_id).read_text())
        # The frozen content carries the very digest the section reports — the same
        # `_config_meta` `BrokerConfig.config_hash` reads, so the two cannot name different things.
        meta = frozen['_config_meta']
        assert (meta.get('config_hash') or meta.get('symbols_hash')) == unit.config_hash
        assert (store.frozen_path_of(unit.broker_config_id).parent.name
                == FROZEN_SUBDIR[RunConfigKind.BROKER_CONFIG])

    def test_the_session_log_names_it_too(self, mock_session):
        # The broker section is written at the END; the log line is what a killed session keeps.
        _, run_dir = mock_session
        unit = read_artifact(run_dir / IO_SUBDIR / 'broker.json', BROKER_ARTIFACT).units[0]
        session_log = (run_dir / 'autotrader_session.log').read_text()
        assert f'frozen as broker_config {unit.broker_config_id[:12]}' in session_log

    def test_the_session_log_shows_what_the_profile_sets_over_the_app_defaults(self, mock_session):
        # The display at the start (#674): the profile's own display switch over the shipped default,
        # and its tick source repeating it
        _, run_dir = mock_session
        session_log = (run_dir / 'autotrader_session.log').read_text()
        assert '🔀 Profile mock_session_test.json' in session_log
        assert 'overrides app_config.json as shipped (true)' in session_log
        assert 'repeats app_config.json as shipped' in session_log


def _order_events(run_dir: Path):
    """The session's order-event stream as the run's reader returns it."""
    stream = RunDirReader(run_dir).read_stream(RunEntryMemberId.ORDER_EVENTS)
    return order_events_of(stream, ORDER_EVENTS_FILE, str(run_dir))


class TestTheVenuesHalfOfTheStream:
    """
    The session asks its venue what it holds at its start and at its end, into its own stream
    (#362). A mock session runs no reconciler, so there is nothing in between.
    """

    def test_the_stream_opens_and_closes_with_the_venues_account(self, mock_session):
        """Read as one across the trading days the session sealed out of it (#476)."""
        _, run_dir = mock_session
        events, truths, truncated = _order_events(run_dir)

        assert [truth.read_reason for truth in truths] == [
            BrokerTruthReadReason.SESSION_START, BrokerTruthReadReason.SESSION_END]
        assert events, 'fixture: the session traded'
        assert truths[0].seq < events[0].seq and events[-1].seq < truths[-1].seq
        assert all(truth.unread_parts == [] for truth in truths)
        assert not truncated

    def test_the_venue_account_is_derived_from_those_lines(self, mock_session):
        """
        The section the closing block prints, on disk: its two reads are the stream's own lines,
        read back into the session's result once the stream closed.
        """
        result, run_dir = mock_session
        _, truths, _ = _order_events(run_dir)

        report = read_artifact(run_dir / IO_SUBDIR / VENUE_ACCOUNT_ARTIFACT.filename,
                               VENUE_ACCOUNT_ARTIFACT)

        row = report.units[0]
        assert (row.at_start.seq, row.at_end.seq) == (truths[0].seq, truths[-1].seq)
        assert row.at_end.venue_balances == truths[-1].venue_balances
        assert row.reconcile_lines == 0, 'no reconciler, no line between'
        assert [truth.seq for truth in result.broker_truth] == [truth.seq for truth in truths]


class TestTheSessionBooks:
    """
    The end-to-end proof the unit tests cannot give: a real session seals a real period.

    Every piece of the booking path is unit-tested — the derivation, the ledger row, the table.
    None of them shows that a SESSION reaches the seal at all, and that is the half where a
    wiring mistake hides: the loop collects, the result carries, the coordinator writes, and any
    one of those links could be missing without a single unit test noticing.
    """

    def test_the_replay_crosses_a_boundary_and_seals_there(self, mock_session):
        # This profile's replay runs from 2026-01-24 14:19 to 2026-01-25 14:13 and therefore
        # crosses midnight UTC, which is where a crypto trading day flips. So the session must
        # produce MORE than the closing seal: the anchor one is the half that only fires if the
        # boundary check is wired into the loop at all.
        result, _ = mock_session
        reasons = [period.reason.value for period in result.booking_periods]
        assert len(reasons) >= 2
        assert reasons[:-1] == ['anchor'] * (len(reasons) - 1)

    def test_the_last_period_says_the_books_are_complete(self, mock_session):
        # Only a `session_end` on the final period says nothing was left open. A session that
        # died before its first boundary would otherwise book nothing at all, which is the hole
        # this feature exists to close.
        result, _ = mock_session
        assert result.booking_periods[-1].reason.value == 'session_end'

    def test_the_periods_partition_the_session_s_trades(self, mock_session):
        # The control total: each period's count is what its figures were derived from, so the
        # counts have to add up to the trades the session actually closed — no trade in two
        # periods, none in neither.
        result, _ = mock_session
        booked = sum(period.trade_count for period in result.booking_periods)
        assert booked == len(result.trade_history or [])

    def test_the_numbers_run_without_a_gap(self, mock_session):
        # Consecutive, not starting at 1: this profile has a carry-over on disk from earlier
        # runs, and the count CONTINUES across restarts by design. A hole would mean a seal
        # advanced the counter without filing its period.
        result, _ = mock_session
        numbers = [period.period_no for period in result.booking_periods]
        assert numbers == list(range(numbers[0], numbers[0] + len(numbers)))

    def test_every_period_is_bounded_and_named(self, mock_session):
        result, _ = mock_session
        for period in result.booking_periods:
            assert period.opened_at < period.closed_at
            assert period.unit_name

    def test_the_table_reaches_disk_with_its_reconciliation(self, mock_session):
        # The booking-periods table was the ONE report section that was derived and then thrown
        # away — rendered to the console and the summary log, persisted nowhere — so nothing but
        # a human reading that log could see it (#539). This is the half the console test cannot
        # give: the artifact exists, and it carries the CHECK rather than only the rows.
        result, run_dir = mock_session

        artifact = run_dir / IO_SUBDIR / 'booking_periods.json'
        assert artifact.exists(), 'booking_periods.json not written for a mock session'

        report = read_artifact(artifact, BOOKING_PERIODS_ARTIFACT)
        assert len(report.periods) == len(result.booking_periods)
        assert report.total_trades == sum(s.trade_count for s in result.booking_periods)
        # The reconciliation is why the report is stored rather than rebuilt from the ledger
        # later: it compares the periods against the run's own independently derived figure,
        # and that second figure exists only while the run does.
        assert report.reconciles, (
            f'the session booked {report.total_net_pnl} across its periods while the run '
            f'reports {report.run_net_pnl}')


class TestProfileLoader:
    """Profile → AutoTraderConfig parse guards (no session run)."""

    def test_tick_source_fields_fully_parsed(self, tmp_path):
        """
        Every tick_source field a profile may set must reach the config —
        a key the allowlist accepts but the loader drops is a silent misconfig.
        """
        profile = json.loads(Path(MOCK_PROFILE).read_text())
        profile['tick_source'] = {
            'type': 'mock',
            'tick_delay_ms': 7,
            'ws_url': 'wss://example/v2',
            'reconnect_initial_delay_s': 2.5,
            'reconnect_max_delay_s': 90.0,
            'backoff_reset_after_s': 12.5,
            'connection_check_interval_s': 15.0,
            'connection_dead_s': 45.0,
            'freeze_after_ticks': 500,
            'freeze_duration_s': 1.5,
        }
        profile_path = tmp_path / 'tick_source_profile.json'
        profile_path.write_text(json.dumps(profile))

        tick_source = load_autotrader_config(str(profile_path)).tick_source
        for key, expected in profile['tick_source'].items():
            assert getattr(tick_source, key) == expected, (
                f'tick_source.{key} not parsed: expected {expected!r}, '
                f'got {getattr(tick_source, key)!r}'
            )

    def test_staleness_contract_fields_parsed(self, tmp_path):
        """
        #436 contract knobs reach the config: the execution threshold
        (per-profile override over the app_config default) and the
        order_guard stale-entry block flag.
        """
        profile = json.loads(Path(MOCK_PROFILE).read_text())
        profile['execution'] = {'market_data_stale_after_s': 42.0}
        profile['order_guard'] = {'block_stale_market_data': False}
        profile_path = tmp_path / 'staleness_profile.json'
        profile_path.write_text(json.dumps(profile))

        config = load_autotrader_config(str(profile_path))
        assert config.execution.market_data_stale_after_s == 42.0
        assert config.order_guard.block_stale_market_data is False

        # JIC defaults (app_config mirror) when the profile stays silent
        default_config = load_autotrader_config(MOCK_PROFILE)
        assert default_config.execution.market_data_stale_after_s == 300.0
        assert default_config.order_guard.block_stale_market_data is True


class TestSessionExitCode:
    """The run outcome reaches the process exit code (#372)."""

    def test_framework_emergency_exits_two(self):
        """An emergency the operator did not initiate is a failed run."""
        result = AutoTraderResult(shutdown_mode='emergency',
                                  emergency_reason='event loop crashed')
        assert result.get_outcome() == RunOutcome.FAILED
        assert result.get_exit_code() == 2

    def test_a_start_that_failed_for_a_passing_cause_exits_seventy_five(self):
        """#598: the venue did not answer within its budget — a supervisor starts it again."""
        result = AutoTraderResult(shutdown_mode='emergency', start_failure_transient=True,
                                  emergency_reason='broker_boot_read is unreachable after 3 attempt(s)')
        assert result.get_outcome() == RunOutcome.FAILED
        assert result.get_exit_code() == 75

    def test_a_passing_cause_never_changes_a_run_that_did_not_fail(self):
        """Only a failed start becomes 75; an operator's stop stays 0."""
        result = AutoTraderResult(shutdown_mode='emergency', operator_interrupted=True,
                                  start_failure_transient=True)
        assert result.get_exit_code() == 0

    def test_normal_shutdown_exits_zero(self):
        """A normal shutdown reports success."""
        assert AutoTraderResult(shutdown_mode='normal').get_exit_code() == 0

    def test_operator_interrupt_exits_zero(self):
        """
        A deliberate Ctrl+C is not a failed run.

        The SIGINT handler sets shutdown_mode='emergency' itself, so operator_interrupted
        is the only thing separating a deliberate stop from a crash.
        """
        result = AutoTraderResult(shutdown_mode='emergency', operator_interrupted=True)
        assert result.get_outcome() == RunOutcome.SUCCESS
        assert result.get_exit_code() == 0

    def test_safety_escalation_without_a_reason_still_fails(self):
        """
        A #348 EMERGENCY session-end escalation raises an emergency with no reason.

        Inferring 'the operator did it' from a missing reason would let the safety layer
        fire and still report success — the exact blindness this issue removes.
        """
        result = AutoTraderResult(shutdown_mode='emergency')
        assert result.get_outcome() == RunOutcome.FAILED
        assert result.get_exit_code() == 2

    def test_logged_errors_regrade_a_normal_run(self):
        """
        The §35 asymmetry, closed: a session that logged errors is not a clean run.

        This replaces the pinned assertion that held the old behaviour in place.
        """
        def _rec(level, message):
            return LogRecord(level=level, timestamp=datetime.now(timezone.utc),
                             scope='s', message=message)

        result = AutoTraderResult(shutdown_mode='normal',
                                  session_logger_buffer=[_rec(LogLevel.ERROR,
                                                              'something went wrong')])
        assert result.get_outcome() == RunOutcome.FINISHED_WITH_ERRORS
        assert result.get_exit_code() == 3

        # The other half of the contract: the grading reads the ERROR level, not the mere
        # presence of records. A chatty but clean session stays SUCCESS.
        clean = AutoTraderResult(shutdown_mode='normal',
                                 session_logger_buffer=[_rec(LogLevel.WARNING, 'noisy'),
                                                        _rec(LogLevel.INFO, 'chatter')])
        assert clean.get_outcome() == RunOutcome.SUCCESS
        assert clean.get_exit_code() == 0
