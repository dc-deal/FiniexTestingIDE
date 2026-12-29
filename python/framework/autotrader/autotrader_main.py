"""
FiniexTestingIDE - AutotraderMain
AutoTrader runner: Ticks → Workers → DecisionLogic → LiveTradeExecutor.

Threading model 8.a: sync algo loop in main thread,
tick source in separate thread, queue.Queue communication.
"""

import os
import queue
import signal
import sys
import time
import traceback
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.data_home import describe_data_home
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.acceptance_studies.abstract_acceptance_study import AbstractAcceptanceStudy
from python.framework.acceptance_studies.acceptance_study_setup import (
    close_acceptance_study,
    open_acceptance_study,
)
from python.framework.activities.activity_registry import ActivityRegistry
from python.framework.autotrader.event_loop.autotrader_event_loop import AutotraderEventLoop
from python.framework.autotrader.cold_start.carried_readings import (
    carried_readings_verdict,
    describe_readings_verdict,
    may_write_readings,
)
from python.framework.autotrader.cold_start.cold_start_setup import (
    ColdStartSetup,
    describe_carry_over_read,
    read_carry_over,
    setup_cold_start,
)
from python.framework.autotrader.deployment_resolver import resolve_deployment
from python.framework.autotrader.dry_run_resolver import resolve_dry_run, session_orders_to
from python.framework.autotrader.live_clipping_monitor import LiveClippingMonitor
from python.framework.autotrader.operator_alerts.operator_alert_messages import (
    session_ended_text,
    session_started_text,
)
from python.framework.autotrader.operator_alerts.operator_alerts import OperatorAlerts
from python.framework.autotrader.operator_alerts.operator_alerts_setup import (
    build_operator_alerts,
    disabled_operator_alerts,
)
from python.framework.autotrader.run_record.autotrader_report_coordinator import (
    AutotraderReportCoordinator,
)
from python.framework.autotrader.run_record.indicator_series_stream_opener import (
    open_indicator_series_streams,
)
from python.framework.autotrader.run_record.money_record_streams import MoneyRecordStreams
from python.framework.autotrader.run_record.order_event_stream_setup import (
    open_order_event_stream,
    read_back_order_event_stream,
)
from python.framework.autotrader.run_record.rendered_profile_builder import (
    assert_rendered_parameters_match,
    render_autotrader_profile,
    render_profile_layers,
)
from python.framework.autotrader.run_record.sealed_period_booker import SealedPeriodBooker
from python.framework.autotrader.run_record.session_records import (
    open_trade_stream,
    record_restored_algo_state,
    stream_diagnostics_rows,
)
from python.framework.autotrader.run_record.state_frame_stream_opener import open_state_frame_stream
from python.framework.autotrader.safety.boot_entry_hold import hold_entries_at_boot
from python.framework.autotrader.safety.unbooked_fill_hold import hold_entries_over_unbooked_fills
from python.framework.autotrader.safety.boot_premise_lifter import BootPremiseLifter
from python.framework.autotrader.safety.in_flight_order_lifter import InFlightOrderLifter
from python.framework.autotrader.safety.risk_baseline_tracker import RiskBaselineTracker
from python.framework.autotrader.shutdown_status_holder import ShutdownStatusHolder
from python.framework.autotrader.startup.autotrader_data_preparer import prepare_mock_session_data
from python.framework.autotrader.startup.autotrader_startup import (
    create_autotrader_loggers,
    session_run_axes,
    setup_pipeline,
)
from python.framework.autotrader.startup.bot_instance_lock import record_holder_run, take_bot_lock
from python.framework.autotrader.startup.start_failure_classifier import is_passing_start_failure
from python.framework.autotrader.stop_budget import StopBudget
from python.framework.autotrader.tick_sources.abstract_tick_source import AbstractTickSource
from python.framework.autotrader.tick_sources.tick_source_setup import setup_tick_source
from python.framework.bars.bar_rendering_controller import BarRenderingController
from python.framework.config_directory.config_directory_discovery import profile_homes
from python.framework.constants.run_layout_constants import RUN_TYPE_AUTOTRADER
from python.framework.decision_logic.abstract_decision_logic import AbstractDecisionLogic
from python.framework.discoveries.signal_coverage.signal_scenario_info import SignalScenarioInfo
from python.framework.exceptions.code_identity_errors import CodeIdentityCaptureError
from python.framework.exceptions.live_execution_errors import StartupRefusedError
from python.framework.exceptions.persistence_errors import CarriedLevelError, SessionStorageError
from python.framework.exceptions.swap_errors import SwapModeNotImplementedError
from python.framework.exceptions.warmup_history_errors import WarmupHistoryRefusedError
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.persistence.algo_state_store import AlgoStateStore
from python.framework.process.indicator_series_recorder import IndicatorSeriesRecorder
from python.framework.process.state_frame_recorder import StateFrameRecorder
from python.framework.reporting.acceptance_study_recorder import AcceptanceStudyRecorder
from python.framework.reporting.api_perf_monitor import ApiPerfMonitor
from python.framework.reporting.console.config_layer_display import profile_override_lines
from python.framework.reporting.io.order_event_stream_writer import OrderEventStreamWriter
from python.framework.reporting.io.run_stream_appender import RunStreamAppender
from python.framework.reporting.io.run_stream_sealer import RunStreamSealer
from python.framework.reporting.store.run_results_ledger import RunResultsLedger
from python.framework.signal_data.signal_observed_accumulator import SignalObservedAccumulator
from python.framework.signal_data.transport.abstract_signal_transport import (
    AbstractSignalTransport,
)
from python.framework.signal_data.transport.signal_inbox import SignalInbox
from python.framework.signal_data.transport.signal_transport_setup import setup_signal_transport
from python.framework.store.entry_members.run_entry_writer import RunEntryWriter
from python.framework.store.session_store_roots import session_store_roots
from python.framework.stress_test.stale_data_stress_driver import StaleDataStressDriver
from python.framework.trading_env.abstract_trade_executor import AbstractTradeExecutor
from python.framework.trading_env.decision_event_dispatcher import DecisionEventDispatcher
from python.framework.trading_env.live.drift_auditor import DriftAuditor
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.trading_env.live.reconciler import Reconciler
from python.framework.types.activity_registry_types import ActivityKind
from python.framework.types.api.report_types import RunSummary
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.autotrader_types.autotrader_result_types import (
    AutoTraderResult,
    SessionReach,
)
from python.framework.types.autotrader_types.cold_start_types import CurrentConfiguration
from python.framework.types.autotrader_types.display_label_cache import DisplayLabelCache
from python.framework.types.autotrader_types.operator_alert_types import (
    OperatorAlertKind,
    OperatorAlertLevel,
)
from python.framework.types.autotrader_types.shutdown_status_types import (
    ShutdownStep,
    StopWaitOutcome,
)
from python.framework.types.composite_types import TwinPairing
from python.framework.types.config_types.autotrader_defaults_config_types import (
    BaselineMode,
    SessionEndDefaults,
)
from python.framework.types.config_types.config_layer_types import ValueLayers
from python.framework.types.decision_event_types import SessionEndSeverity
from python.framework.types.live_types.broker_truth_types import BrokerTruthReadReason
from python.framework.types.persistence_types import (
    AcceptedForeignOrders,
    AccountDrawdownCarryOver,
    BaselineKind,
    BootReadHoldCarryOver,
    CarryOverLoad,
    ColdStartPayload,
    ConfigurationCarryOver,
    ReadingsVerdict,
    RiskBaseline,
)
from python.framework.types.process_data_types import ProcessDataPackage
from python.framework.types.run_kind_types import OrdersTo
from python.framework.types.run_origin_types import CodeIdentity, RunChannel
from python.framework.types.run_outcome_types import RunOutcome, ShutdownMode
from python.framework.types.scenario_types.scenario_set_types import SingleScenario
from python.framework.types.signal_data_types import (
    SignalObservedSeries,
)
from python.framework.types.trading_env_types.entry_hold_types import EntryHoldReason
from python.framework.types.trading_env_types.order_types import OrderResult
from python.framework.types.twin_pairing_types import TwinPairingRecord
from python.framework.types.validation_types import ValidationFinding, ValidationResult
from python.framework.utils.code_identity_builder import verify_component_digests
from python.framework.utils.file_lock import FileLock
from python.framework.utils.machine_resources_reader import MachineResourcesReader
from python.framework.utils.run_origin_builder import build_run_origin, capture_code_identity
from python.framework.utils.trading_math.price_trigger import mid_price
from python.framework.validators.algo_clock_validator import validate_algo_clock
from python.framework.validators.algo_state_preflight import validate_state_snapshot_serializable
from python.framework.validators.carry_over_continuity_validator import (
    validate_carry_over_continuity,
)
from python.framework.validators.carry_over_identity_validator import (
    validate_bot_id,
    validate_carry_over_identity_unique,
)
from python.framework.validators.component_metadata_advisory import check_market_fit
from python.framework.validators.session_end_validator import resolve_session_end_policy
from python.framework.validators.session_post_run_validator import SessionPostRunValidator
from python.framework.validators.session_storage_validator import check_session_storage
from python.framework.validators.stop_budget_validator import check_stop_budget
from python.framework.validators.twin_pairing_validator import pair_with_twin, report_twin_pairing
from python.framework.validators.uncommitted_code_validator import (
    describe_uncommitted_code,
    validate_code_unchanged_since_capture,
    validate_committed_code,
)
from python.framework.workers.worker_orchestrator import WorkerOrchestrator
from python.system.ui.autotrader_live_display import AutoTraderLiveDisplay


class AutotraderMain:
    """
    AutoTrader runner for FiniexTestingIDE.

    Mirrors the backtesting process_event_loop but for live execution:
    - Tick source runs in a separate thread (Threading model 8.a)
    - Main thread processes ticks synchronously: on_tick → bars → workers → decision
    - Workers and DecisionLogic are the same classes as in backtesting

    Logging architecture:
    - global_logger: Startup phases, shutdown, errors → autotrader_global.log + console
    - session_logger: Per-tick processing → session_logs/autotrader_session_YYYYMMDD.log
    - summary_logger: Post-session summary → autotrader_summary.log + console

    Shutdown modes — one shutdown for both; the mode is what the record and the grade say:
    - Normal: tick source exhausted, a requested session end, or SIGTERM
    - Emergency: SIGINT/Ctrl+C, an EMERGENCY session-end request (#348), or an abort
    Either way the session finishes its orders per the session-end policy and leaves open
    positions where they are (#492), then collects stats.

    Args:
        config: AutoTraderConfig instance
    """

    def __init__(
        self,
        config: AutoTraderConfig,
        attended: bool = False,
        one_off: bool = False,
        new_deployment: bool = False,
        channel: RunChannel = RunChannel.DIRECT,
        allow_dirty: bool = False,
        first_start: bool = False,
        accept_composite_change: Optional[str] = None,
        book_closed_externally: Optional[List[str]] = None,
    ):
        self._config = config
        # #355: a human DECLARED that they are watching this start (CLI --attended). Cold-start
        # adoption may ask only then. Inferring presence from a TTY does not work — this
        # project's own container sets `tty: true`, so isatty() is True with nobody reading,
        # and the prompt would block forever in exactly the unattended case it guards against.
        self._attended = attended
        # Both narrow the profile's declaration and neither can widen it (#497). `_one_off`
        # detaches this one start from its deployment; `_new_deployment` begins a fresh one
        # instead of inheriting. A profile that declares nothing is unaffected by either.
        self._one_off = one_off
        self._new_deployment = new_deployment
        # #551: how this session was started, DECLARED by the entry point (the CLI says `cli`;
        # code constructing a session without saying keeps `direct`), and whether the operator
        # allowed real orders from uncommitted code (`--allow-dirty`). Both land in the header's
        # origin, so an override is visible afterwards.
        self._channel = channel
        self._allow_dirty = allow_dirty
        # #598: the operator declared this the bot's first start (`--first-start`) — the one way
        # a session trading real money starts without a carry-over. Lands in the header's origin.
        self._first_start = first_start
        # #626: the composite the operator lets THIS start continue what the venue still holds
        # under (`--accept-composite-change <key>`, the key a refusal printed). It names one
        # composite, so a flag left behind can never accept a later change; lands in the header's
        # origin as typed.
        self._accept_composite_change = accept_composite_change
        # #627: the position notes the operator declares closed outside the bot for THIS start
        # (`--book-closed-externally <id>`). Position ids never come back, so a flag left behind
        # can close no later note; lands in the header's origin as typed.
        self._book_closed_externally = list(book_closed_externally or [])
        # #598: this bot's lock, held from before the first carry-over read until after the
        # last write; and whether a failed start had a passing cause (exit 75)
        self._bot_lock: Optional[FileLock] = None
        self._start_failure_transient = False
        # Which code this session runs — captured at the start of run(), before the header, and
        # kept because the startup guard reads it (#551).
        self._code_identity: Optional[CodeIdentity] = None
        # What the session runs with, rendered before the header (#547); None until then, and when
        # it could not be rendered.
        self._rendered_profile: Optional[Dict[str, Any]] = None
        # Which configuration layer set each of its values (#674); None when it could not be rendered
        self._rendered_profile_layers: Optional[ValueLayers] = None
        # The start's comparison with the backtest its profile names (#628), made before the header
        self._twin_pairing: Optional[TwinPairing] = None
        # The startup guard's verdict: True once `--allow-dirty` has let real orders through from
        # uncommitted code. Read by the post-run validation, which reports it as a Tier-1 warning.
        self._uncommitted_code_allowed = False
        self._shutdown_mode = ShutdownMode.NORMAL
        self._event_loop_started = False
        # #492: resolved at startup by the session-end validator, read by the shutdown.
        self._session_end: Optional[SessionEndDefaults] = None
        self._emergency_reason: Optional[str] = None
        self._emergency_error_type: Optional[str] = None
        self._refused_at_first_tick = False
        # #235: the out-of-band channels to the operator, off until the startup builds them —
        # so an abort before that point is printed and logged, and simply not sent.
        self._operator_alerts: OperatorAlerts = disabled_operator_alerts()
        # Set once an abort was reported out of band; the closing alert then stays silent,
        # because one failure is one message to the operator, not two.
        self._abort_alerted = False
        self._session_start: Optional[float] = None
        self._run_timestamp: Optional[datetime] = None
        # Minted with the loggers. None until then, never '': an empty id would send orders without
        # a client order id instead of failing.
        self._run_id: Optional[str] = None
        # Read once at boot, before the header that carries the deployment identity.
        self._carried: ColdStartPayload = ColdStartPayload()
        # What that read found — the startup's continuity checks decide on it (#358)
        self._carried_load: Optional[CarryOverLoad] = None
        self._deployment_id: str = ''
        # #626: what this session does with the carried drawdown curve and risk baseline, decided
        # where they are restored. Until then it writes none of its own, and nothing is stamped.
        self._readings_verdict: Optional[ReadingsVerdict] = None
        self._readings_note = ''
        self._may_write_readings = False
        self._readings_stamp: Optional[OrdersTo] = None
        self._replace_readings_pending = False
        # #626: what this session runs with, frozen at the header (#547), and the configuration
        # its claims about the venue are made under — None until the account is resolved
        self._rendered_config_id = ''
        self._venue_claims_configuration: Optional[ConfigurationCarryOver] = None

        # Tick communication (Threading model 8.a)
        self._tick_queue: queue.Queue = queue.Queue()
        self._tick_source: Optional[AbstractTickSource] = None
        self._data_package: Optional[ProcessDataPackage] = None
        # (signal source, symbol) → coverage + window, from the same shared preparation
        # the sim batch uses — the 📡 report section reads it (#433).
        self._signal_scenario_map: Dict[Tuple[str, str], SignalScenarioInfo] = {}
        # The replayed scenario of a mock session, after the mount filled what it read; None for
        # a live-adapter session, which reads a socket and no archive.
        self._replayed_scenario: Optional[SingleScenario] = None
        # Live counterpart of the prepared map: a live-adapter session has no archive to read its
        # signal facts out of, so the transport accumulates them as envelopes pass through.
        self._signal_observed: Optional[SignalObservedAccumulator] = None
        # #141 Part 2a: the live signal transport and its hand-off buffer. Both stay None
        # in a mock session, which mounts its series from the archive instead — then every
        # inbox drain in the loop is a no-op and the session behaves exactly as before.
        self._signal_inbox: Optional[SignalInbox] = None
        self._signal_transport: Optional[AbstractSignalTransport] = None
        self._tick_thread = None
        self._event_loop: Optional[AutotraderEventLoop] = None

        # Pipeline components (created during run())
        self._executor: Optional[AbstractTradeExecutor] = None
        self._bar_controller: Optional[BarRenderingController] = None
        self._worker_orchestrator: Optional[WorkerOrchestrator] = None
        self._decision_logic: Optional[AbstractDecisionLogic] = None
        self._clipping_monitor: Optional[LiveClippingMonitor] = None
        self._display_label_cache: Optional[DisplayLabelCache] = None
        # #444 — planned tick-plane stale windows (mock profiles only; None for live)
        self._stale_stress_driver: Optional[StaleDataStressDriver] = None

        # #327 — Drift audit (live-only, gated by config.drift_audit.enabled)
        self._drift_auditor: Optional[DriftAuditor] = None

        # #151 — Reconciler (live-only, gated by config.reconciliation.enabled)
        self._reconciler: Optional[Reconciler] = None

        # #351 — API performance monitor (live-only, gated by config.api_monitor.enabled)
        self._api_monitor: Optional[ApiPerfMonitor] = None

        # #354 — Algo state store (live-only, gated by config + algo opt-in)
        self._state_store: Optional[AlgoStateStore] = None
        # Whether a saved algo state was found at the start (#476) — the report judges its record
        self._algo_state_found = False

        # #355 — what the cold-start boot step left behind: the carry-over, whether this
        # session may write it, and the keys the venue is holding. An empty setup means the
        # step did not run (disabled, Field Study, or a simulation executor).
        self._cold_start: ColdStartSetup = ColdStartSetup()
        # #499 — what an attended start accepted when it lifted the entry hold, for the boot's
        # carry-over write; and what lifts the hold once its orders are gone
        self._accepted_foreign_orders: Optional[AcceptedForeignOrders] = None
        # #652 — the boot read's finding that holds the entries, for every carry-over write while the
        # hold stands; None when the start holds nothing over a fill
        self._boot_read_hold: Optional[BootReadHoldCarryOver] = None
        # When this session's start found the declared exclusivity false — its start, ISO-8601 UTC —
        # for the risk baseline and the ledger rows; None when it found nothing
        self._exclusivity_violated_at: Optional[str] = None
        self._boot_premise_lifter: Optional[BootPremiseLifter] = None
        # #652-D — what lifts the hold over the orders in flight at the start once they have ended
        self._in_flight_order_lifter: Optional[InFlightOrderLifter] = None
        # #356 — built only once the cold start has decided the session may proceed, because
        # it reads the predecessor's record through that store. Every abort BEFORE that point
        # still reaches _shutdown, which persists the carry-over, so None is a state the
        # write path has to handle rather than an impossible one.
        self._risk_baseline: Optional[RiskBaselineTracker] = None

        # #348 — Decision event channel (None when the decision logic subscribes to no events)
        self._decision_event_dispatcher: Optional[DecisionEventDispatcher] = None

        # Advisory findings decided BEFORE the run (market fit) and held until the result
        # exists to carry them. Defaults to empty so a startup abort still reports cleanly.
        self._startup_findings: List[ValidationFinding] = []

        # #332 / #358 — the acceptance study's capture (set when the decision logic is one)
        self._study_recorder: Optional[AcceptanceStudyRecorder] = None
        self._study_label = ''

        # #362 — the session's order-event stream, written as the steps happen. None until
        # the pipeline exists, so an abort before that point has nothing to close.
        self._order_event_stream: Optional[OrderEventStreamWriter] = None
        # #579 part A — what the session holds and decides, moment by moment
        self._state_frames: Optional[StateFrameRecorder] = None
        self._indicator_series: Optional[IndicatorSeriesRecorder] = None
        # #476 — every trade the session closes and every diagnostics row, written as they happen
        self._trade_stream: Optional[RunStreamAppender] = None
        # The money record's streams and the entry hold over them (#632)
        self._money_record: Optional[MoneyRecordStreams] = None
        self._diagnostics_streams: List[RunStreamAppender] = []

        # Loggers (created during run())
        self._global_logger: Optional[ScenarioLogger] = None
        self._session_logger: Optional[ScenarioLogger] = None
        self._summary_logger: Optional[ScenarioLogger] = None
        self._run_dir: Optional[Path] = None
        # The session's run writer and the stream sealer it carries (#476): every stream the
        # session opens through it is sealed into day records at each trading day's boundary
        self._stream_sealer: Optional[RunStreamSealer] = None
        self._run_writer: Optional[RunEntryWriter] = None

        # Display (#228)
        self._display: Optional[AutoTraderLiveDisplay] = None
        self._display_queue: Optional[queue.Queue] = None

        # Signal handling state
        self._first_interrupt_time: float = 0.0
        # #630: when the first signal asked for the stop, and what the stop may still spend
        self._stop_asked_monotonic_s: Optional[float] = None
        self._stop_budget: Optional[StopBudget] = None
        # What the stop is doing, for every surface that shows it; here because a signal can
        # arrive before anything else of the session exists
        self._shutdown_status = ShutdownStatusHolder(self._config.shutdown.supervisor_kill_after_s)
        # Why a signal asked the session to end, '' while none has (#348). Kept here because a
        # signal can arrive before the executor that records the request exists.
        self._signal_end_reason: str = ''
        # The session's entry in the list of what runs on this machine (#603): opened once the
        # run id exists, closed when run() returns or raises.
        self._activity = ExitStack()

    def run(self) -> AutoTraderResult:
        """
        Execute the complete AutoTrader session, holding this bot's lock from before the first
        carry-over read until after the last write (#598).

        Returns:
            AutoTraderResult with session statistics
        """
        # One bot runs once: a second start is refused here, before anything is read or sent —
        # BotAlreadyRunningError, which the CLI ends with exit 2
        self._bot_lock = take_bot_lock(self._config)
        try:
            return self._run()
        finally:
            self._bot_lock.release()

    def get_run_dir(self) -> Optional[Path]:
        """
        The session's run directory, where its logs and records are written.

        Returns:
            The directory, or None before `run()` created it
        """
        return self._run_dir

    def _run(self) -> AutoTraderResult:
        """
        The session itself, run while this bot's lock is held.

        Flow:
        1. Setup: create loggers, print startup banner, create pipeline objects
        2. Start tick source thread
        3. Event loop: queue.get → on_tick → bars → workers → decision
        4. Shutdown: finish orders per the session-end policy, collect statistics

        Returns:
            AutoTraderResult with session statistics
        """
        self._session_start = time.monotonic()
        run_timestamp = datetime.now(timezone.utc)
        self._run_timestamp = run_timestamp

        # === CARRY-OVER, read ONCE and read EARLY ===
        # Before the loggers, because the run HEADER carries the deployment identity and the
        # header is written in there — at the run's start, with no update path by design. The
        # payload is kept, so the two readers further down (#356's baseline, #497's curve) do
        # not open the same document again: this tree charges 110x for a file read (§42), and
        # two reads could straddle a write and describe two different predecessors. The
        # cold-start adopter opens it once more for its own step, and only that read's
        # warnings reach the session log — this one comes before the session logger exists.
        carried = read_carry_over(self._config)
        self._carried = carried.payload
        self._carried_load = carried.load
        deployment_id = resolve_deployment(
            self._config, self._carried, self._one_off, self._new_deployment, run_timestamp)

        # === ORIGIN + CODE IDENTITY (#551) ===
        # The origin FIRST: a host identity file nobody can trust refuses here — before any git
        # work, before a patch is stored, and before the header, which must not state that
        # identity. The HostIdentityError travels to the CLI, which reports it as a refusal.
        origin = build_run_origin(self._channel, allow_dirty=self._allow_dirty,
                                  first_start=self._first_start,
                                  accept_composite_change=self._accept_composite_change,
                                  book_closed_externally=self._book_closed_externally)
        # Then the code identity: before the loggers, because the header written in there records
        # it, and held here, because the startup guard asks it — which must not depend on a header
        # having been written. A capture that FAILS is held too, and refused inside the startup
        # handling below, once the header exists to record the session.
        capture_failure = self._capture_code_identity(with_commit_history=bool(deployment_id))

        # === RENDERED CONFIGURATION (#547) ===
        # What this session RUNS with, not only what it was given: the app_config layer merged
        # in, every schema default filled. Before the loggers for the same reason as the code
        # identity — the header names it and has no update path. A failure is held, never
        # raised: the session can still trade, and its log says the record is incomplete.
        render_failure = self._render_profile()
        # Which layer set each value labels a carry-over refusal and decides nothing (#674), so a
        # failure to record it is held apart: it must not cost the record above it.
        layer_failure = self._trace_profile_layers()

        # === THE BACKTEST THAT TESTED IT (#628) ===
        # Before the loggers, because the header records the result and has no update path. It
        # needs nothing but the rendered profile, and it is held: it informs, never refuses.
        self._twin_pairing = pair_with_twin(self._config, self._rendered_profile)

        # === LOGGERS ===
        loggers = create_autotrader_loggers(
            self._config, run_timestamp,
            origin=origin,
            code_identity=self._code_identity,
            deployment_id=deployment_id,
            rendered_profile=self._rendered_profile,
            rendered_profile_layers=self._rendered_profile_layers,
            twin_pairing=TwinPairingRecord.of(self._twin_pairing))
        self._deployment_id = deployment_id
        self._global_logger = loggers.global_logger
        self._session_logger = loggers.session_logger
        self._summary_logger = loggers.summary_logger
        self._shutdown_status.connect_journal(self._session_logger, self._count_orders_to_cancel)
        self._run_dir = loggers.run_dir
        self._run_id = loggers.run_id
        self._rendered_config_id = loggers.rendered_config_id
        # Which values one file layer sets over another (#674), at the start and into the session's log
        for line in profile_override_lines(self._config):
            self._session_logger.info(line)
        self._stream_sealer = RunStreamSealer(self._session_logger)
        self._run_writer = RunEntryWriter(
            self._run_dir, RUN_TYPE_AUTOTRADER, streams=self._stream_sealer)
        if self._bot_lock is not None:
            record_holder_run(self._bot_lock, self._run_id)

        self._print_startup_banner()
        self._global_logger.info(
            f'🚀 AutotraderMain starting: {self._config.symbol} '
            f'({self._config.broker_type}, adapter={self._config.adapter_type})'
        )
        # What this start RESOLVED to, in the channel a 03:00 restart leaves behind — the one
        # a person reads the next morning. Always said, both ways: an absent line reads as
        # "not checked", and a profile declaring continuous under `--one-off` must say
        # ONE-OFF here or the declaration and the behaviour part company unnoticed (#497).
        # The SESSION channel, not the global one (§35/§36): this is per-phase awareness a
        # person reads, and `autotrader_global.log` is the framework's low-level last resort.
        if self._deployment_id:
            carried = self._carried.deployment_id == self._deployment_id
            self._session_logger.info(
                f'🔗 {"Continuing" if carried else "Starting"} deployment {self._deployment_id} — '
                "this session's ledger row joins that history")
        else:
            self._session_logger.info(
                '🔗 One-off session — its ledger row names no deployment. '
                'Declare `deployment.continuous` in the profile to group a bot\'s restarts.')

        # #598: which data home this session uses, and which carry-over it continued — before
        # the first order, in the channel a person reads after a deploy
        self._session_logger.info(f'🏠 {describe_data_home()}')
        self._session_logger.info(
            f'📦 {describe_carry_over_read(self._carried_load, self._first_start)}')

        if render_failure is not None:
            self._session_logger.warning(
                f'⚠️  The configuration this session runs with could not be rendered '
                f'({type(render_failure).__name__}: {render_failure}) — the run header names '
                f'its profile but not what it ran with (#547).')
        if layer_failure is not None:
            self._session_logger.warning(
                f'⚠️  Which file set each value of this session could not be recorded '
                f'({type(layer_failure).__name__}: {layer_failure}) — the session runs and records '
                f'what it runs with, but a carry-over refusal names each changed value with '
                f'"origin unknown" (#674).')

        # What the twin pairing found, as soon as the session log exists; its verdict is held as a
        # finding until the result can record it, like the market-fit advisory below
        self._startup_findings.extend(report_twin_pairing(
            self._twin_pairing, self._config.run_purpose, self._session_logger))

        try:
            # Listed as running for as long as it runs (#603). Every end the session handles itself
            # reaches the shutdown below, which ends the entry; a stop that ends the process
            # before the signal handlers stand takes the lock with it
            self._activity.enter_context(ActivityRegistry().running(
                ActivityKind.AUTOTRADER_SESSION, self._config.get_unit_name(),
                run_id=self._run_id, origin=origin, logger=self._session_logger))

            # === OPERATOR ALERTS (#235) ===
            # First, so every later refusal reaches the operator out of band. An enabled channel
            # that cannot work — a missing credential, a refused token — refuses the start here.
            self._operator_alerts = build_operator_alerts(self._config, self._session_logger)
            self._print_startup_phase(f'Operator alerts: {self._operator_alerts.describe()}')

            # === CODE IDENTITY NOT CAPTURED (#551) ===
            # Refused for EVERY session, not only a real-money one: the header now records a run
            # whose code nobody can name, and the cause is an environment or storage fault the
            # operator has to see. Raised here so it ends as STARTUP FAILED with a ledger row,
            # never as a stack trace before the session has a record.
            if capture_failure is not None:
                self._global_logger.error(
                    '❌ Code identity capture failed:\n'
                    + ''.join(traceback.format_exception(capture_failure)))
                raise CodeIdentityCaptureError(
                    f'The code identity of this session could not be captured '
                    f'({type(capture_failure).__name__}: {capture_failure}) — the run header '
                    f'records no code identity, and no session starts without one. The stack '
                    f'trace is in autotrader_global.log; fix the cause, then start again.'
                ) from capture_failure

            # === A STORED LEVEL (#625) ===
            # Nobody would enforce it. Read with the carry-over, refused here for the same reason as
            # the code identity above: it ends as STARTUP FAILED with a ledger row and an alert, and
            # exits 2, which a supervisor does not restart. A refused boot leaves the book as it is.
            if self._carried_load is not None and self._carried_load.level_refusal:
                raise CarriedLevelError(self._carried_load.level_refusal)

            # === THE STORES CAN BE WRITTEN (#632) ===
            # Before the first order: a session that cannot record would trade without a record.
            # Refused like the two above — STARTUP FAILED, an alert, exit 2. The run directory and
            # its header are written by now, so the run store's own refusal ends earlier and louder.
            storage_refusal = check_session_storage(
                session_store_roots(self._config.cold_start.path,
                                    self._config.state_persistence.path),
                self._config.storage.min_free_gb_to_start, MachineResourcesReader())
            if storage_refusal is not None:
                raise SessionStorageError(
                    f'This session cannot record its trading: {storage_refusal}. Free the disk or '
                    f'fix the store, then start again.')

            self._setup_signal_handlers()

            # === DATA PACKAGE (mock replay, #438) ===
            # A mock session replays scenario base data: prepare it through the shared MountPreparer
            # (index-resolved ticks + signal series), the same stack the backtesting batch uses. A
            # config/data error aborts here at startup (§35), never at the first tick. Live has no
            # scenario_settings → no package (data streams from the broker).
            if self._config.scenario_settings is not None:
                self._print_startup_phase('Preparing scenario data...')
                prepared = prepare_mock_session_data(
                    self._config, self._session_logger)
                self._data_package = prepared.package
                self._signal_scenario_map = prepared.signal_scenario_map
                self._replayed_scenario = prepared.scenario

            # === PIPELINE ===
            # Pipeline objects get session_logger — they produce per-tick output.
            # Startup phases are logged to console via _print_startup_phase().
            self._print_startup_phase('Creating pipeline objects...')
            pipeline = setup_pipeline(
                self._config, self._session_logger, self._run_id, self._data_package,
                run_dir=self._run_dir)
            self._executor = pipeline.executor
            self._bar_controller = pipeline.bar_controller
            self._worker_orchestrator = pipeline.worker_orchestrator
            self._decision_logic = pipeline.decision_logic
            # The record must say what the components were BUILT with, not what was planned
            # (#547): a defect between the two refuses the session here, at STARTUP.
            if self._rendered_profile is not None:
                assert_rendered_parameters_match(
                    self._rendered_profile, self._decision_logic,
                    self._worker_orchestrator.workers)
            self._clipping_monitor = pipeline.clipping_monitor
            self._trading_model = pipeline.trading_model
            self._display_label_cache = pipeline.display_label_cache
            self._stale_stress_driver = pipeline.stale_stress_driver
            self._print_startup_phase('Pipeline created successfully')

            self._validate_startup()

            self._wire_observability()

            # === ORDER-EVENT STREAM (#362) ===
            # Before the cold start: an order the boot takes over is the first step a session
            # records. It and the trade stream are the money record (#632): a write that fails
            # keeps its lines and holds the entries until they are on the disk.
            self._money_record = MoneyRecordStreams(
                self._executor, self._operator_alerts, self._session_logger,
                self._config.storage.stream_sync_interval_s)
            self._order_event_stream = open_order_event_stream(
                self._executor, self._run_writer, self._run_id, self._config.get_unit_name(),
                self._money_record)

            self._restore_algo_state()

            # === SESSION-END POLICY (#492) ===
            # Resolved and validated BEFORE the cold-start step, because the two are a
            # pair: leaving orders behind only helps if the next boot may adopt them, and
            # a refusal has to arrive before any state is touched. The broker's posture is
            # read here rather than inside the validator for the same reason the dry-run
            # resolution is — one place resolves what a profile may and may not loosen.
            # BOTH halves of "attended": a human said they are here, and there is a terminal to
            # say it into. The declaration is the load-bearing one — a TTY proves nothing.
            attended = self._attended and sys.stdin.isatty()
            self._session_end = resolve_session_end_policy(
                config=self._config,
                broker_posture=MarketConfigManager().get_session_end_orders(
                    self._config.broker_type),
                decision_logic=self._decision_logic,
                attended=attended,
            )
            self._session_logger.info(
                f'🧾 Session-end policy: orders={self._session_end.orders} · '
                f'positions={self._session_end.positions}')

            # === THE STOP'S SETTINGS (#630) ===
            # Here because the check needs `attended`, resolved above.
            self._check_stop_budget(attended)

            # === WHAT THIS SESSION RUNS UNDER (#626) ===
            # Its kind of run and the configuration its claims about the venue are made under,
            # now that the account is resolved — the carry-over records it beside those claims.
            run_axes = session_run_axes(self._config)
            self._venue_claims_configuration = ConfigurationCarryOver(
                run_id=self._run_id,
                profile_name=self._config.get_unit_name(),
                account_currency=self._executor.portfolio.account_currency,
                ticks_from=run_axes.ticks_from,
                orders_to=session_orders_to(self._config),
                rendered_config_id=self._rendered_config_id)

            # === COLD-START ADOPTION (#355) ===
            self._cold_start = setup_cold_start(
                config=self._config,
                executor=self._executor,
                decision_logic=self._decision_logic,
                logger=self._session_logger,
                run_id=self._run_id,
                attended=attended,
                adoption_skipped_by=self._study_skipping_adoption(),
                # RESOLVED here, not re-derived there: the profile field alone would miss the
                # broker's standing posture, which is the near miss #304 exists for.
                dry_run=self._is_dry_run(),
                # The adoption prompt tells the operator what will happen to these very
                # orders at session end (#492) — resolved above, never assumed there.
                session_end_orders=self._session_end.orders,
                # #626: what this session runs with, held against what the claims it takes over
                # were made under — and whether this one start accepts a change
                current_configuration=CurrentConfiguration(
                    profile_name=self._config.get_unit_name(),
                    carry_over_from=self._config.carry_over_from,
                    deployment_id=self._deployment_id,
                    rendered_profile=self._rendered_profile,
                    account_currency=self._executor.portfolio.account_currency,
                    run_axes=run_axes,
                    value_layers=self._rendered_profile_layers,
                    twin_pairing=self._twin_pairing),
                accept_composite_change=self._accept_composite_change,
                book_closed_externally=self._book_closed_externally,
            )
            if self._cold_start.configuration_finding is not None:
                # Held like the market-fit advisory: the record's channel lives on the result
                self._startup_findings.append(self._cold_start.configuration_finding)
            if self._cold_start.closed_externally_finding is not None:
                # #627: on the record, and before the first order for the person at the terminal
                self._startup_findings.append(self._cold_start.closed_externally_finding)
                print(f'  ⚠️  {self._cold_start.closed_externally_finding.message}')
            if self._cold_start.acceptance_notice:
                # The person at the terminal sees it before the first order, as with --allow-dirty
                print(f'  {self._cold_start.acceptance_notice}')
            if not self._cold_start.proceed:
                # The loud banner is already in the session log, and therefore the pot. Raised
                # rather than returned, so the one guarded shutdown below runs it.
                raise StartupRefusedError(
                    self._cold_start.refusal or 'The cold start refused the boot.')

            # === ENTRY HOLD AT THE START (#499) ===
            # Orders of another owner on this bot's instrument while the account is declared
            # exclusive: the session starts and holds its entries. Before the first carry-over write
            # below, which records what an attended start accepted.
            self._hold_entries_at_boot(attended)
            # #652 — a fill of ours the book does not hold: the session holds its entries rather
            # than buy it a second time. Before the first carry-over write, which records the hold
            self._hold_entries_over_unbooked_fills(attended)

            # === RISK BASELINE (#356) ===
            # Built BEFORE the first carry-over write below, which now carries the record.
            # The predecessor's baseline is read here rather than at the first tick: by then
            # the account has already moved, and taking it there is precisely the drift.
            # ONE read for BOTH records. They sit one line apart and used to open the same
            # document twice, which this tree charges 110x for (§42) — and the two answers
            # have to come from the same document anyway, or a write between them would leave
            # the denominator and the curve describing different predecessors.
            carried = self._load_carry_over_records(session_orders_to(self._config))
            self._risk_baseline = self._build_risk_baseline_tracker(carried.risk_baseline)

            # === REPORTED DRAWDOWN CONTINUITY (#497) ===
            # The sibling of the baseline above, at the other reader. Restored HERE for the
            # same reason and under the same switch: by the first tick the account has already
            # moved, and a curve that starts there reports a month's drawdown as an
            # afternoon's. LIVE only — nothing in the simulation constructs this store.
            self._restore_reported_drawdown(carried.account_drawdown)

            # Record the key NOW, before a single order goes out — not only at shutdown. A
            # hard kill (SIGKILL, OOM, power) is precisely the case this carry-over exists
            # for, and a shutdown-only write loses it exactly then: the successor would find
            # its own predecessor's orders and, unable to recognise the key, report them as a
            # stranger's. Writing early can at worst record a key that placed nothing, which
            # costs a fruitless lookup; writing late can lose real orders.
            self._persist_cold_start_carry_over()

            # === DECISION EVENT CHANNEL (#348) ===
            # Built only when the active decision logic subscribes to events.
            self._decision_event_dispatcher = DecisionEventDispatcher.create_if_subscribed(
                decision_logic=self._decision_logic,
                executor=self._executor,
                logger=self._session_logger,
            )

            # === ACCEPTANCE STUDY CAPTURE + FLAT-PREFLIGHT (#332, #358) ===
            # When the active decision logic is an acceptance study, open its capture — the
            # recorder for its phases, the projection that copies this session's order-event
            # stream into it (#566) — and assert the account holds no resting order before any
            # phase runs.
            if isinstance(self._decision_logic, AbstractAcceptanceStudy):
                study = open_acceptance_study(
                    decision_logic=self._decision_logic,
                    executor=self._executor,
                    reconciler=self._reconciler,
                    trading_model=self._trading_model,
                    run_dir=self._run_dir,
                    unit_name=self._config.get_unit_name(),
                    symbol=self._config.symbol,
                    logger=self._session_logger,
                )
                self._study_recorder = study.recorder
                self._study_label = self._decision_logic.STUDY_LABEL
                if not study.proceed:
                    # A refused account or account model — the banner is already printed.
                    raise StartupRefusedError(
                        study.refusal
                        or f'The {self._decision_logic.STUDY_LABEL} refused the account.')

            # === SIGNAL TRANSPORT (#141 Part 2a) ===
            self._setup_signal_transport()

            # === BROKER TRUTH AT START (#362) ===
            # What the venue holds once the cold start is resolved, before the first tick —
            # the venue's half of the order-event stream begins here.
            self._executor.record_session_truth(BrokerTruthReadReason.SESSION_START)

            # === TICK SOURCE ===
            self._print_startup_phase('Starting tick source...')
            _symbol_spec = self._executor.broker.adapter.get_symbol_specification(
                self._config.symbol
            )
            self._tick_source, self._tick_thread = setup_tick_source(
                self._config,
                self._tick_queue,
                _symbol_spec.base_currency,
                _symbol_spec.quote_currency,
                self._global_logger,
                self._data_package,
                # The live source writes what the operator must read into the session log, and
                # its outages into the run's io/ folder (#609).
                session_logger=self._session_logger,
                run_writer=self._run_writer,
                run_id=self._run_id,
            )
            self._print_startup_phase('Tick source running')

            # Read by BOTH the display and the event loop, so it is resolved here rather
            # than inside either of them.
            dry_run = self._is_dry_run()
            self._start_display(dry_run)

            # === EVENT LOOP ===
            self._global_logger.info('🔄 Entering event loop...')
            self._print_startup_phase('Entering event loop')

            # A Ctrl+C or SIGTERM during the start is a stop the loop honours before its first
            # pass — the executor that records it may not have existed when the signal came
            self._request_signal_end()
            # === TRADES AND DIAGNOSTICS (#476) — written as they happen, so a killed session
            # keeps them
            self._trade_stream = open_trade_stream(
                self._run_writer, self._run_id, self._config.get_unit_name(),
                self._executor.portfolio, self._session_logger, self._money_record)
            self._diagnostics_streams = stream_diagnostics_rows(
                self._run_writer, self._run_id, self._decision_logic, self._session_logger)
            # === STATE FRAMES (#579 part A) ===
            # Opened with the loop that writes them, display or not
            self._state_frames = open_state_frame_stream(
                self._config, self._run_writer, self._run_id, self._executor,
                self._worker_orchestrator, self._bar_controller, self._trading_model,
                self._reconciler, self._session_logger)
            # === INDICATOR SERIES (#379) === one per drawing worker, when the profile asks
            self._indicator_series = open_indicator_series_streams(
                self._config, self._run_writer, self._run_id, self._worker_orchestrator,
                self._bar_controller, self._session_logger)
            self._event_loop = self._build_event_loop(run_timestamp, dry_run)
            self._event_loop_started = True
            self._operator_alerts.start_liveness()
            title, detail = session_started_text(
                self._config, dry_run, self._run_id,
                self._code_identity.labelled_commits() if self._code_identity else [])
            self._operator_alerts.send(
                OperatorAlertKind.SESSION_STARTED, OperatorAlertLevel.INFO, title, detail)
            ticks_processed, ticks_clipped = self._event_loop.run()

            # #348: an EMERGENCY session-end request escalates the shutdown mode.
            if (self._executor.is_session_end_requested()
                    and self._executor.get_session_end_severity() == SessionEndSeverity.EMERGENCY):
                self._shutdown_mode = ShutdownMode.EMERGENCY

        except StartupRefusedError as refusal:
            self._report_refusal(refusal)
            ticks_processed = 0
            ticks_clipped = 0
        except Exception as e:
            self._report_abort(e)
            # What the loop counted before it fell: the counts live on the loop, so the exception
            # that ended it does not take them along (#636). A loop that was never built counted
            # nothing, and a refusal above happens before it is.
            ticks_processed, ticks_clipped = (
                self._event_loop.get_tick_counts() if self._event_loop is not None else (0, 0))

        # #235: the loop is over — from here a pass that no longer comes is the shutdown, not a
        # stall, and the liveness watch must not report one
        self._operator_alerts.loop_ended()

        # === SHUTDOWN ===
        try:
            return self._shutdown(ticks_processed, ticks_clipped)
        except Exception as error:
            # #235: a crash while shutting down or reporting would otherwise leave no word out
            # of band, and the supervisor's restart would resume the pings before the monitor
            # noticed anything
            self._alert_shutdown_crash(error)
            raise
        finally:
            self._activity.close()

    def _report_abort(self, error: Exception) -> None:
        """
        Record and show why the session ended early: a refusal at its first tick, a crash
        inside the event loop, or a startup failure.

        Args:
            error: The exception that ended the session

        Returns:
            None
        """
        self._emergency_reason = str(error)
        self._emergency_error_type = type(error).__name__
        if self._event_loop_started and isinstance(error, WarmupHistoryRefusedError):
            # #588: the warmup seam could not be closed at the first tick. That is a refusal
            # rather than a crash, and the console, the session log and the summary say so.
            # The seam closes where the tick's bars are rendered, after any heartbeat pass before
            # it, which can run the decision. So the block says what did not run on the tick and
            # names what the session had sent by then.
            self._refused_at_first_tick = True
            # #598: a restart a few seconds later closes it, so the supervisor may try again
            self._start_failure_transient = True
            stats = self._executor.get_execution_stats()
            sent = self._describe_orders_before_refusal(stats.orders_submitted)
            self._session_logger.error(f'⛔ Refused at the first tick: {error}')
            if stats.orders_submitted:
                self._session_logger.warning(sent)
            else:
                self._session_logger.info(sent)
            self._print_first_tick_refusal(str(error), sent)
            self._alert_abort(OperatorAlertKind.REFUSED_AT_FIRST_TICK,
                              'REFUSED AT THE FIRST TICK', f'{error}\n{sent}')
        elif self._event_loop_started:
            # Runtime error inside the event loop — NOT a startup failure.
            self._global_logger.error(f'❌ AutoTrader runtime error in event loop: {error}')
            self._print_runtime_error(str(error))
            # How far it got: the abort is the session's one message, so it carries the count
            # the closing message would have (#636)
            ticks_processed = (self._event_loop.get_tick_counts()[0]
                               if self._event_loop is not None else 0)
            self._alert_abort(OperatorAlertKind.RUNTIME_ERROR,
                              'RUNTIME ERROR — session aborted',
                              f'{error}\nTicks: {ticks_processed:,}')
        else:
            # #598: a passing cause — the venue did not answer within its budget — leaves with
            # exit 75, which a supervisor restarts after its pause; anything else stays down
            self._start_failure_transient = is_passing_start_failure(error)
            detail = str(error)
            if self._start_failure_transient:
                detail += ('\nA passing cause: the supervisor starts the session again '
                           '(exit 75).')
            self._global_logger.error(f'❌ AutoTrader startup error: {error}')
            self._print_startup_error(detail)
            self._alert_abort(OperatorAlertKind.STARTUP_FAILED, 'STARTUP FAILED', detail)
        self._shutdown_mode = ShutdownMode.EMERGENCY

    def _report_refusal(self, refusal: StartupRefusedError) -> None:
        """
        Tell the operator out of band that a boot step refused to start the session, and why.

        Not an abort: the step has already said why in the session log, and the session shuts
        down as an ordinary end, graded by what it logged. Only the alert is sent here — at once,
        before the shutdown, which may itself fail — and it is the session's one message.

        Args:
            refusal: The refusal, carrying the line the session log shows

        Returns:
            None
        """
        self._alert_abort(OperatorAlertKind.STARTUP_REFUSED, 'STARTUP REFUSED', str(refusal))

    def _alert_abort(self, kind: OperatorAlertKind, title: str, detail: str) -> None:
        """
        Report an abort out of band, at once — before the shutdown, which may itself fail.

        Args:
            kind: Which abort
            title: The notification's title
            detail: The reason, as the console shows it

        Returns:
            None
        """
        self._operator_alerts.send(kind, OperatorAlertLevel.CRITICAL, title, detail)
        self._abort_alerted = True

    def _validate_startup(self) -> None:
        """
        Startup validations that must abort the session before the first tick (§35).

        Each raises rather than returning a verdict — the caller's try/except turns that into
        the emergency path. The market-fit advisory is the exception: it is a FINDING, held on
        self until the result exists to carry it.
        """
        # === ALGO CLOCK VALIDATION (#359) ===
        # §9: decision logic & workers must never read wall-clock — the
        # canonical clock is get_current_time(). Scans the loaded algo
        # sources (CORE + USER; the only path that sees gitignored
        # user_algos/). A violation aborts the session at startup (§35),
        # before any tick is processed.
        validate_algo_clock(
            [type(self._decision_logic)]
            + [type(worker) for worker in self._worker_orchestrator.workers.values()]
        )

        # === CARRY-OVER IDENTITY (#355 / #354) ===
        # Both carry-over stores file one document per BOT, keyed by `<name>_<symbol>` — two
        # free-text halves. Two live profiles agreeing on that pair would share one position
        # book, one position counter and one set of session keys, and neither store can see it:
        # each asks whether a document belongs to THIS bot, which in a collision it does, for
        # both. Checked HERE because it must land before anything reads or writes either store
        # — `_restore_algo_state` is the next call, and cold start follows it.
        # An identity a profile does not DECLARE is one that moves when the profile is renamed
        # — and the rename does not fail, it silently points the next session at an empty
        # document (#538). Required of EVERY profile since 2026-09-24, one-off included: the
        # route into a collision is copying a profile and keeping its name, and the copy is
        # exactly what the older continuous-only rule exempted.
        validate_bot_id(
            self._config.get_unit_name(),
            self._config.symbol,
            self._config.bot_id)

        validate_carry_over_identity_unique(
            self._config.config_path,
            self._config.get_unit_name(),
            self._config.symbol,
            self._config.bot_id,
            profile_homes=profile_homes(AppConfigManager()),
            carry_over_from=self._config.carry_over_from)

        # === CARRY-OVER CONTINUITY (#358) ===
        # What the boot's read FOUND, held against what the profile declares — here, before the
        # cold-start step writes the document back: whatever the read ignored, that write
        # replaces. A declared continuation must find what it continues, from a run that
        # completed; another profile's document that still speaks for the venue is never
        # replaced.
        validate_carry_over_continuity(
            self._config.get_unit_name(),
            self._config.carry_over_from,
            self._config.cold_start.enabled,
            self._study_skipping_adoption(),
            self._carried_load,
            RunResultsLedger(Path(AppConfigManager().get_run_ledger_path())),
            real_money=not self._is_dry_run(),
            first_start=self._first_start)

        # === UNCOMMITTED CODE (#551) ===
        # Real orders must run code a commit describes: the parity backtest afterwards compares
        # against that code, and a dirty tree can be tied to it only through its stored patch.
        # Refused here, before any order can go out; `--allow-dirty` lets a deliberate test
        # through, recorded in the header and reported as a Tier-1 warning. Here and not earlier
        # also because setup_pipeline has LOADED the code by now, so the captured identity can be
        # held against what was loaded.
        self._guard_uncommitted_code()

        # === SWAP-MODE VALIDATION (#407) ===
        # The swap engine models only POINTS (NONE = no swap). A symbol whose broker
        # config declares any other mode — or an unparseable string mapped to UNKNOWN —
        # would silently accrue wrong/zero overnight financing → fail fast at startup
        # (§35). Single session: abort (nothing to exclude, unlike the sim batch which
        # marks the one offending scenario invalid).
        _swap_spec = self._executor.broker.adapter.get_symbol_specification(
            self._config.symbol)
        if not _swap_spec.swap_mode.is_implemented:
            raise SwapModeNotImplementedError(
                self._config.symbol, _swap_spec.swap_mode)

        # === MARKET-FIT ADVISORY (#118 Stage 0) ===
        # The version line is logged by setup_pipeline, where the logic is built. The
        # VERDICT is decided here — a live operator must see it BEFORE the first trade,
        # not after the session — but it is HELD until _collect_results, because the
        # validation channel lives on the result and the result does not exist yet.
        market_fit_findings = check_market_fit(
            self._decision_logic.get_metadata(), self._decision_logic.name,
            self._config.broker_type, self._config.symbol,
            self._config.get_unit_name())
        # Added to what the start already holds — the twin pairing's finding comes before it
        self._startup_findings.extend(market_fit_findings)
        for finding in market_fit_findings:
            # INFO, deliberately not WARNING: the VERDICT travels as a Tier-1 finding.
            # A WARNING would also enter the log pot, and the same advisory would appear
            # twice in the report — once adjudicated, once as an unadjudicated pot line.
            self._session_logger.info(f'⚠️  {finding.message}')

    def _guard_uncommitted_code(self) -> None:
        """
        Refuse real orders from uncommitted code, and say so loudly when `--allow-dirty` lets
        them through (#551) — then refuse them from code that changed since it was captured.

        The EFFECTIVE dry_run decides — the merged value `_is_dry_run()` resolves, never the
        profile field — so a mock or dry-run session is never refused. The verdict is kept for
        the post-run validation, which reports an override as a Tier-1 warning.
        """
        real_orders = not self._is_dry_run()
        self._uncommitted_code_allowed = validate_committed_code(
            self._code_identity,
            real_orders=real_orders,
            allow_dirty=self._allow_dirty,
            profile_path=self._config.config_path)
        if self._uncommitted_code_allowed:
            notice = (f'REAL ORDERS FROM UNCOMMITTED CODE (--allow-dirty): '
                      f'{describe_uncommitted_code(self._code_identity)}')
            # INFO, deliberately not WARNING, for the market-fit advisory's reason: the VERDICT
            # travels as a Tier-1 finding, and a WARNING would put it in the report twice. The
            # SESSION channel (§35) and the console, because the person at the terminal has to
            # see it before the first order, not in the report after the last one.
            self._session_logger.info(f'⚠️  {notice}')
            print(f'  ⚠️  {notice}')

        # === CODE CHANGED SINCE THE CAPTURE ===
        # The identity was captured before setup_pipeline; the pipeline then loaded the
        # components' files from disk again. Only now can the two be compared — a fresh read of
        # every path component's package. Real orders refuse, `--allow-dirty` included (its patch
        # would describe the wrong code); any other session keeps running with a WARNING, which
        # enters the error pot (§35) so the run's own report says its header is wrong.
        moved = (verify_component_digests(self._code_identity)
                 if self._code_identity is not None else [])
        warning = validate_code_unchanged_since_capture(moved, real_orders=real_orders)
        if warning is not None:
            self._session_logger.warning(f'⚠️  {warning}')
            print(f'  ⚠️  {warning}')

    def _hold_entries_at_boot(self, attended: bool) -> None:
        """
        Hold the session's entries over what the cold start found against the account's exclusivity
        (#499), and record that the premise was false.

        Args:
            attended: Whether a human declared they are watching this start, with a terminal
        """
        violation = self._cold_start.boot_premise_violation
        if violation is None and not self._cold_start.accepted_foreign_refs:
            return
        # The premise is false either way — the orders are held over, or an operator accepted
        # them — so every account-level figure measures a denominator that is not this bot's alone
        self._exclusivity_violated_at = self._run_timestamp.isoformat() if self._run_timestamp else None
        if violation is None or not isinstance(self._executor, LiveTradeExecutor):
            return
        self._accepted_foreign_orders = hold_entries_at_boot(
            violation, self._executor, attended, reconciled=self._reconciler is not None,
            operator_alerts=self._operator_alerts, logger=self._session_logger)
        if (self._reconciler is not None
                and self._executor.get_entry_holds().is_held(EntryHoldReason.BOOT_PREMISE)):
            self._boot_premise_lifter = BootPremiseLifter(
                violation, self._executor, self._operator_alerts, self._session_logger)

    def _hold_entries_over_unbooked_fills(self, attended: bool) -> None:
        """
        Hold the session's entries over a fill the start found that the book does not hold (#652).

        Args:
            attended: Whether a human declared they are watching this start, with a terminal
        """
        boot_read = self._cold_start.boot_read
        if (boot_read is None or not boot_read.holds_entries()
                or not isinstance(self._executor, LiveTradeExecutor)):
            return
        held = hold_entries_over_unbooked_fills(
            boot_read, self._executor, attended,
            operator_alerts=self._operator_alerts, logger=self._session_logger)
        self._boot_read_hold = BootReadHoldCarryOver(
            written_at_utc=boot_read.written_at.isoformat(),
            read_from_utc=boot_read.read_from.isoformat(),
            client_order_ids=[fill.client_order_id for fill in boot_read.get_holding_fills()],
        ) if held else None
        # #652-D — held over orders this start adopted in flight and nothing else: it lifts by itself
        # once each has ended with an outcome the venue reported
        if held and boot_read.holds_only_adopted_orders():
            self._in_flight_order_lifter = InFlightOrderLifter(
                boot_read, self._executor, self._operator_alerts, self._session_logger)

    def _standing_boot_read_hold(self) -> Optional[BootReadHoldCarryOver]:
        """
        The boot read's hold for a carry-over write, while it stands (#652).

        Returns:
            The hold; None when the start held nothing over a fill, or the hold was lifted since
        """
        if (self._boot_read_hold is None
                or not self._executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)):
            return None
        return self._boot_read_hold

    def _check_stop_budget(self, attended: bool) -> None:
        """
        Say at the start where this session's stop cannot keep what its settings promise (#630).

        Advisory, and held like the market-fit finding, because the record's channel lives on the
        result. The session log and the console as well: the person starting a session has to
        see it now, not in the report after the stop it is about.

        Args:
            attended: Whether a human declared they are watching this start

        Returns:
            None
        """
        findings = check_stop_budget(
            self._config.shutdown,
            MarketConfigManager().get_broker_entry(
                self._config.broker_type).broker_transport.poll_interval_ms,
            live_session=self._config.adapter_type == 'live',
            attended=attended,
            scope=self._config.get_unit_name())
        self._startup_findings.extend(findings)
        for finding in findings:
            # INFO, deliberately not WARNING, for the market-fit advisory's reason: the VERDICT
            # travels as a Tier-1 finding, and a WARNING would put it in the report twice.
            self._session_logger.info(f'⚠️  {finding.message}')
            try:
                print(f'  ⚠️  {finding.message}', flush=True)
            except OSError:
                # A console gone at the start must not turn an advisory into an aborted start
                pass

    def _render_profile(self) -> Optional[Exception]:
        """
        Render what this session runs with, and hold a failure instead of raising it (#547).

        Runs before the loggers, like the code identity capture, so a raise here would escape
        `run()` with no header at all. A profile that cannot be rendered most likely names a
        component that cannot be resolved, and the pipeline build refuses that a moment later
        with its own message.

        Returns:
            None when the document was rendered; otherwise the exception, logged once the
            session log exists
        """
        try:
            self._rendered_profile = render_autotrader_profile(self._config)
        except Exception as error:
            self._rendered_profile = None
            return error
        return None

    def _trace_profile_layers(self) -> Optional[Exception]:
        """
        Record which layer set each value of the rendered profile, and hold a failure apart (#674).

        The map only labels where a changed value comes from in a carry-over refusal. Built in a
        guard of its own, a failure costs the labels and never the rendered profile, the twin
        pairing or the carry-over comparison that read it.

        Returns:
            None when the map was built, or there is no rendered profile to map; otherwise the
            exception, logged once the session log exists
        """
        if self._rendered_profile is None:
            return None
        try:
            self._rendered_profile_layers = render_profile_layers(self._config, self._rendered_profile)
        except Exception as error:
            self._rendered_profile_layers = None
            return error
        return None

    def _capture_code_identity(self, with_commit_history: bool) -> Optional[Exception]:
        """
        Capture which code this session runs, and hold a failure instead of raising it (#551).

        The capture runs before the loggers, so a failure raised here would escape `run()` as a
        stack trace with no header, no STARTUP FAILED and no ledger row. The component resolution
        degrades by itself; what can still fail is the storage and filesystem around it.

        Args:
            with_commit_history: Whether this session has a deployment, whose view compares the
                code of its sessions; a session standing alone does not pay for the reads

        Returns:
            None when the identity was captured; otherwise the exception, which `run()` refuses
            once the header exists (it keeps its traceback for the global log)
        """
        try:
            self._code_identity = capture_code_identity(
                [self._config.strategy_config], with_commit_history=with_commit_history)
        except Exception as error:
            self._code_identity = None
            return error
        return None

    def _wire_observability(self) -> None:
        """
        Build and wire the three observation subsystems, each gated by config and live-only.

        None of them can end the session; all three are read by the event loop.
        """
        # === DRIFT AUDIT (#327) ===
        # Gated by config; live-only by design — DRYRUN orders auto-skipped
        # inside the auditor. MOCK orders are audited (useful for tests).
        if self._config.drift_audit.enabled and isinstance(self._executor, LiveTradeExecutor):
            self._drift_auditor = DriftAuditor(
                executor=self._executor,
                config=self._config.drift_audit,
                logger=self._session_logger,
            )

        # === RECONCILIATION (#151, ALERT_ONLY) ===
        # Gated by config; live-only. Polled on a hybrid cadence by the event loop.
        if self._config.reconciliation.enabled and isinstance(self._executor, LiveTradeExecutor):
            self._reconciler = Reconciler(
                executor=self._executor,
                config=self._config.reconciliation,
                logger=self._session_logger,
                trading_model=self._trading_model,
                symbol=self._config.symbol,
            )

        # === API PERFORMANCE MONITOR (#351) ===
        # Per-endpoint REST latency/error telemetry; injected into the adapter
        # so its transport layer records to it. Live-only.
        if self._config.api_monitor.enabled and isinstance(self._executor, LiveTradeExecutor):
            self._api_monitor = ApiPerfMonitor(
                config=self._config.api_monitor,
                logger=self._session_logger,
            )
            self._executor.broker.adapter.set_api_monitor(self._api_monitor)

    def _restore_algo_state(self) -> None:
        """
        Restore the algo's own carry-over state, if it opted in and a snapshot survives.

        Runs after warmup (which happened in setup_pipeline) and before the first decision.
        """
        # === ALGO STATE PERSISTENCE (#354) ===
        # Gated by config + live executor + algo opt-in. Restore-after-warmup,
        # before the first decision (warmup already ran in setup_pipeline).
        if (self._config.state_persistence.enabled
                and isinstance(self._executor, LiveTradeExecutor)
                and self._decision_logic.uses_state_persistence()):
            # Boot pre-flight: a non-serializable snapshot must fail loudly NOW
            # (startup), not hours into the session.
            validate_state_snapshot_serializable(self._decision_logic)
            weekend_aware = MarketConfigManager().has_weekend_closure(self._config.broker_type)
            self._state_store = AlgoStateStore(
                config=self._config.state_persistence,
                profile=self._config.get_unit_name(),
                symbol=self._config.symbol,
                weekend_aware=weekend_aware,
                logger=self._session_logger,
                run_id=self._run_id,
                bot_id=self._config.bot_id,
                carry_over_from=self._config.carry_over_from,
            )
            loaded = self._state_store.load()
            if loaded is not None:
                snapshot, restore_ctx = loaded
                accepted = self._decision_logic.accepts_restored_state(snapshot, restore_ctx)
                self._algo_state_found = True
                # #476: what the session started from, kept in its run — the store is
                # overwritten while it runs
                record_restored_algo_state(self._run_dir, self._run_id, snapshot, restore_ctx,
                                           accepted, self._session_logger)
                if accepted:
                    self._decision_logic.restore_state(snapshot)
                    self._session_logger.info(
                        f'💾 Algo state restored '
                        f'({restore_ctx.trading_days} trading day(s) old)')
                else:
                    self._session_logger.info(
                        '💾 Algo rejected restored state — starting fresh')

    def _start_display(self, dry_run: bool) -> None:
        """
        Start the live display when the profile asks for one.

        Args:
            dry_run: Whether this session places no real orders — shown in the display header
        """
        # === DISPLAY (#228) ===
        if self._config.display.enabled:
            self._display_queue = queue.Queue(maxsize=10)
            self._display = AutoTraderLiveDisplay(
                display_queue=self._display_queue,
                tick_source=self._tick_source,
                config=self._config,
                dry_run=dry_run,
                # The header names the deployment before the first snapshot does, and in a
                # failure frame (#586) — without it, both read ONE-OFF
                deployment_id=self._deployment_id,
                display_label_cache=self._display_label_cache,
                # A panel that fails is an error of this session, graded as one (#586)
                on_render_error=(self._session_logger.error
                                 if self._session_logger is not None else None),
                shutdown_status=self._shutdown_status,
            )
            self._display.start()
            # A display is on by default, and with no terminal it shows only its last frame: a
            # supervised session would say nothing about its stop until then
            self._shutdown_status.set_lines_on_console(not self._display.holds_a_terminal())
            self._global_logger.info('📺 Live display started')

    def _stop_display(self) -> None:
        """
        Stop the live display, if one runs, and give the console to the stop's lines. Safe to call
        twice.
        """
        if self._display:
            if not self._display.stop() and self._session_logger is not None:
                self._session_logger.warning(
                    f'⚠️ Stop: the live display did not finish its last frame within '
                    f'{self._config.shutdown.display_join_s:g} s (display_join_s) — the stop goes on '
                    f'without it.')
            self._global_logger.info('📺 Live display stopped')
        self._shutdown_status.set_lines_on_console(True)

    def _build_event_loop(self, run_timestamp: datetime, dry_run: bool) -> AutotraderEventLoop:
        """
        Assemble the event loop from everything the boot has built.

        Args:
            run_timestamp: This session's start, used as the loop's session start
            dry_run: Whether this session places no real orders

        Returns:
            The event loop, wired but not yet running
        """
        return AutotraderEventLoop(
            config=self._config,
            tick_queue=self._tick_queue,
            tick_source=self._tick_source,
            executor=self._executor,
            bar_controller=self._bar_controller,
            worker_orchestrator=self._worker_orchestrator,
            decision_logic=self._decision_logic,
            clipping_monitor=self._clipping_monitor,
            logger=self._session_logger,
            trading_model=self._trading_model,
            run_dir=self._run_dir,
            display_queue=self._display_queue,
            session_start=run_timestamp,
            dry_run=dry_run,
            deployment_id=self._deployment_id,
            signal_inbox=self._signal_inbox,
            signal_transport=self._signal_transport,
            # #444: the planned tick-plane stale windows a mock profile declared. None on
            # every live-adapter session, so the loop runs exactly as it did before.
            stale_stress_driver=self._stale_stress_driver,
            operator_alerts=self._operator_alerts,
            money_record=self._money_record,
            display_label_cache=self._display_label_cache,
            drift_auditor=self._drift_auditor,
            decision_event_dispatcher=self._decision_event_dispatcher,
            reconciler=self._reconciler,
            api_monitor=self._api_monitor,
            state_store=self._state_store,
            risk_baseline=self._risk_baseline,
            # The FLOOR this session's booking periods continue from (#537). Read from the
            # carry-over the boot already opened, so a restarted deployment's ledger has one
            # unbroken sequence instead of a second period 1.
            carried_period_no=self._carried.highest_period_no,
            # Wired wherever a write can actually happen: a dry run and a refused boot
            # must not persist, which `persist` already answers on its own.
            # It used to be gated on SPOT as well, because a margin session has no book
            # to write (those positions come from the venue, #209). Since #356 the same
            # document also carries the risk BASELINE, and a margin session has exactly
            # the same restart drift — it was in fact the model whose breaker could see
            # the loss least. Left spot-only, the baseline would reach the disk for the
            # first time at SHUTDOWN, which is the one moment a hard kill does not reach.
            # The in-session writes leave the index alone (§42): it is rebuilt by the
            # boot and shutdown writes, which are not on the hot path.
            persist_carry_over=(
                (lambda: self._persist_cold_start_carry_over(refresh_index=False))
                if self._cold_start.persist else None),
            # #499 — the start's entry hold lifts on the reconcile cycle that shows its orders gone
            on_reconciled=(self._boot_premise_lifter.observe
                           if self._boot_premise_lifter is not None else None),
            state_frames=self._state_frames,
            indicator_series=self._indicator_series,
            # #476: each sealed trading day reaches the ledger when it seals, so a session that
            # dies on day 29 leaves the 28 days behind it
            book_sealed_periods=SealedPeriodBooker(
                self._config, self._run_id, run_timestamp, self._deployment_id, self._run_dir,
                self._session_logger, self._replayed_scenario,
                broker_config_id=self._executor.broker.get_frozen_config_id(),
                exclusivity_violated_at=self._exclusivity_violated_at).book,
            # #476: and its streams' day moves into their day records at the same boundary
            seal_streams=self._stream_sealer.seal,
            open_stop_budget=self._open_stop_budget,
            shutdown_status=self._shutdown_status,
        )

    # =========================================================================
    # STARTUP CONSOLE OUTPUT
    # =========================================================================

    def _print_startup_banner(self) -> None:
        """Print startup banner directly to console."""
        session_name = self._config.get_unit_name()
        print(f"\n{'=' * 60}")
        print(f'  🚀 FiniexAutoTrader — {session_name}')
        print(f'  Symbol: {self._config.symbol} | Broker: {self._config.broker_type}')
        print(f'  Adapter: {self._config.adapter_type}')
        if self._run_dir:
            print(f'  Log dir: {self._run_dir}')
        print(f"{'=' * 60}")

    def _print_startup_phase(self, message: str) -> None:
        """Print startup phase message directly to console."""
        print(f'  ▸ {message}')

    def _print_startup_error(self, message: str) -> None:
        """Print startup error to console. Startup errors abort the session."""
        print(f"\n{'=' * 60}")
        print('  ❌ STARTUP FAILED')
        print(f'  {message}')
        print(f"{'=' * 60}\n")

    def _print_first_tick_refusal(self, message: str, sent: str) -> None:
        """
        Print a refusal at the first tick to console — the tick's workers and decision did not run.

        Args:
            message: The refusal's reason
            sent: What the session had sent to the venue by then

        Returns:
            None
        """
        print(f"\n{'=' * 60}")
        print('  ⛔ REFUSED AT THE FIRST TICK — its workers and decision did not run')
        print(f'  {message}')
        print(f'  {sent}')
        print(f"{'=' * 60}\n")

    @staticmethod
    def _describe_orders_before_refusal(orders_submitted: int) -> str:
        """
        Say what a session refused at its first tick had sent to the venue by then.

        Args:
            orders_submitted: Orders this session submitted, a close among them — adopted ones
                are not counted

        Returns:
            One sentence: nothing sent, or what was sent and what to check before a restart
        """
        if not orders_submitted:
            return 'No order was submitted in this session.'
        return (f'⚠️ Before the refusal: {orders_submitted} order(s) submitted in this session — '
                f'check what the venue holds before a restart.')

    def _print_runtime_error(self, message: str) -> None:
        """Print an event-loop runtime error to console. Aborts via emergency shutdown."""
        print(f"\n{'=' * 60}")
        print('  ❌ RUNTIME ERROR — SESSION ABORTED (emergency shutdown)')
        print(f'  {message}')
        print(f"{'=' * 60}\n")

    # =========================================================================
    # SHUTDOWN
    # =========================================================================

    def _shutdown(self, ticks_processed: int, ticks_clipped: int) -> AutoTraderResult:
        """
        Execute shutdown sequence and collect results.

        Args:
            ticks_processed: Total ticks processed in event loop
            ticks_clipped: Total ticks that experienced clipping

        Returns:
            AutoTraderResult with session statistics
        """
        # #630: a loop that waited for its orders has opened it already
        self._open_stop_budget()
        status = self._shutdown_status.get()
        # Said here and not in a signal handler, which may interrupt this very logger's write
        self._global_logger.info(
            f'🛑 Shutdown initiated: mode={self._shutdown_mode}, asked by '
            f'{status.asked_by if status is not None else "nothing named"}'
        )
        self._shutdown_status.say('🛑 Stop: stopping the feeds')

        # Stop the signal transport before the tick source: it is the only other thread
        # that can still deposit work for a loop that is no longer draining.
        if self._signal_transport:
            self._signal_transport.stop(self._config.shutdown.signal_transport_join_s)

        # Stop tick source
        self._shutdown_status.note_tick_source_stopped()
        if self._tick_source:
            self._tick_source.stop()
        if self._tick_thread and self._tick_thread.is_alive():
            self._tick_thread.join(timeout=self._config.shutdown.tick_thread_join_s)
            if self._tick_thread.is_alive():
                self._session_logger.warning(
                    f'⚠️ Stop: the tick source thread did not finish within '
                    f'{self._config.shutdown.tick_thread_join_s:g} s (tick_thread_join_s) — the stop '
                    f'goes on without it, and it ends with the process.')

        self._shutdown_status.enter_step(ShutdownStep.CARRY_OVER)
        # #355 + #492: the note describes what the VENUE holds, and it is written before the
        # cleanup because that is the state it describes. This used to be a workaround — the
        # cleanup closed open positions in our book only, so a note written afterwards would
        # have claimed "this bot holds nothing" while the asset sat at the broker. The
        # cleanup no longer touches positions at all (#492), so the ordering is now simply
        # the honest one rather than a defence against a defect.
        self._persist_cold_start_carry_over()

        # Finish the session's orders. Positions are governed by the policy, not by this
        # call — `expect_flat` tells the check whether a survivor is an anomaly or a
        # decision. A session that never resolved its policy (an abort during startup) is
        # read as the strict case: nobody decided to leave anything behind.
        self._shutdown_status.enter_step(ShutdownStep.ORDER_CLEANUP)
        if self._executor:
            try:
                leave_positions = (
                    self._session_end is not None
                    and self._session_end.positions == 'leave')
                self._executor.finish_remaining_orders(
                    cancel_orders=self._session_end_cancels_orders())
                self._executor.check_clean_shutdown(expect_flat=not leave_positions)
            except Exception as e:
                self._session_logger.error(f'Error during order cleanup: {e}')

        # #630: and once more, because a fill the cleanup found (a refused cancel, a cancel's read)
        # moved the book after the first write, and the next session would start from a flat note
        # beside a coin. Margin writes no book into it (2026-10-31, #209): such a fill reaches the
        # report and not the next session, which reads its positions from the venue.
        self._persist_cold_start_carry_over()

        # #362 — what the venue holds once the session's orders are handled, written before
        # the stream closes. Its own try: a read that fails must never keep the stream open.
        self._shutdown_status.enter_step(ShutdownStep.VENUE_READ)
        if self._executor and self._order_event_stream:
            try:
                self._executor.record_session_truth(BrokerTruthReadReason.SESSION_END)
            except Exception as e:
                self._session_logger.error(f'Broker truth at session end not recorded: {e}')

        # #630: the display stays on through every wait of the stop, the operator's one view of
        # it, and stops here because the reports print to the console from now on. Its last frame
        # shows the book as the cleanup and the venue's read left it, which the report describes.
        if self._event_loop is not None:
            try:
                self._event_loop.push_last_display_frame(ticks_processed)
            except Exception as e:
                self._session_logger.error(f"The display's last frame could not be built: {e}")
        self._stop_display()
        self._shutdown_status.enter_step(ShutdownStep.REPORTS)

        # #362 — the stream ends after the order cleanup, whose cancels are steps of their
        # own. Its own try: a stream that cannot close must not keep the report from being
        # written.
        if self._order_event_stream:
            try:
                self._order_event_stream.close()
            except Exception as e:
                self._session_logger.error(f'Error closing the order-event stream: {e}')

        # #476 — the trade stream ends after the order cleanup too, whose closes are trades
        if self._trade_stream:
            self._trade_stream.close()
        for stream in self._diagnostics_streams:
            stream.close()

        # #579 part A — the session's last state frame, at the state its report describes: the
        # orders are finished and the venue was asked once more, and the results are collected
        # next, at the same price. Its own try, like the order-event stream's.
        if self._state_frames:
            try:
                if self._event_loop is not None:
                    self._event_loop.write_final_state_frame(ticks_processed)
                else:
                    self._state_frames.close()
            except Exception as e:
                self._session_logger.error(f'Error writing the last state frame: {e}')
        if self._indicator_series:
            self._indicator_series.close()

        # #327 — Drift auditor cleanup (surfaces unfinished audits + final summary)
        if self._drift_auditor:
            try:
                self._drift_auditor.shutdown()
            except Exception as e:
                self._session_logger.error(f'Error during drift auditor shutdown: {e}')

        # #151 — Reconciler cleanup (final summary)
        if self._reconciler:
            try:
                self._reconciler.shutdown()
            except Exception as e:
                self._session_logger.error(f'Error during reconciler shutdown: {e}')

        # #351 — API monitor cleanup (final per-endpoint summary)
        if self._api_monitor:
            try:
                self._api_monitor.shutdown()
            except Exception as e:
                self._session_logger.error(f'Error during API monitor shutdown: {e}')

        # #354 — Algo state: final snapshot on clean exit, then summary. Algo memory
        # is position-independent, so saving after the order cleanup above is fine.
        if self._state_store and self._decision_logic:
            try:
                self._state_store.save(self._decision_logic.get_state_snapshot())
                self._state_store.shutdown()
            except Exception as e:
                self._session_logger.error(f'Error during algo state shutdown: {e}')

        # #332 — an acceptance study's capture ends after the session-end read above, which its
        # projection has already copied in (#566): the REST telemetry, then the marker. A
        # failure here must never keep the file open — close_acceptance_study closes it
        # regardless.
        if self._study_recorder:
            try:
                close_acceptance_study(
                    self._study_recorder, self._api_monitor, self._reconciler)
            except Exception as e:
                self._session_logger.error(f'Error closing the {self._study_label} recorder: {e}')

        # Collect → grade → report, the same order the sim batch runs (batch_orchestrator:
        # PostRunValidator, then BatchReportCoordinator over a finished result).
        result = self._collect_results(ticks_processed, ticks_clipped)
        SessionPostRunValidator(
            result, self._config,
            uncommitted_code_allowed=self._uncommitted_code_allowed,
            code_identity=self._code_identity,
            readings_note=self._readings_note,
            replayed_scenario=self._replayed_scenario).validate()
        self._generate_reports(result)
        return result

    def _collect_results(self, ticks_processed: int, ticks_clipped: int) -> AutoTraderResult:
        """
        Collect all statistics into AutoTraderResult.

        Args:
            ticks_processed: Total ticks processed
            ticks_clipped: Total clipped ticks

        Returns:
            AutoTraderResult
        """
        session_duration = time.monotonic() - self._session_start

        result = AutoTraderResult(
            cold_start_situation=self._cold_start.situation,
            cold_start_verdict=self._cold_start.verdict,
            # #499 — read from the executor whether or not a loop ran: a start that held its
            # entries and then failed still held them
            entry_holds=(list(self._executor.get_entry_holds().get_all())
                         if isinstance(self._executor, LiveTradeExecutor) else []),
            session_duration_s=session_duration,
            ticks_processed=ticks_processed,
            ticks_clipped=ticks_clipped,
            shutdown_mode=self._shutdown_mode,
            operator_interrupted=self._interrupted_by_the_operator(),
            emergency_reason=self._emergency_reason,
            emergency_error_type=self._emergency_error_type,
            refused_at_first_tick=self._refused_at_first_tick,
            start_failure_transient=self._start_failure_transient,
            session_end_policy=(
                f'{self._session_end.orders}/{self._session_end.positions}'
                if self._session_end is not None else ''),
            session_reach=SessionReach(
                order_record_opened=self._order_event_stream is not None,
                capture_opened=self._study_recorder is not None,
                tick_source_started=self._tick_source is not None,
                event_loop_entered=self._event_loop_started,
                day_log_opened=self._event_loop is not None and self._event_loop.has_opened_day_log(),
                algo_state_found=self._algo_state_found,
                indicator_series_opened=self._indicator_series is not None,
                sealed_day_records=(self._stream_sealer.get_due_day_members()
                                    if self._stream_sealer is not None else frozenset())),
        )

        # A collection failure goes to the SESSION logger (§35): the global one only reaches
        # global.log and bypasses the summary. The buffers are therefore read AFTER this block
        # — read before it, the right logger would still be too late to reach the report.
        if self._executor:
            try:
                portfolio = self._executor.portfolio
                # #492: one equity sample at the end. The series behind the drawdown is
                # otherwise written only when a position CLOSES, and the run end no longer
                # closes anything — so a session holding a position would report the
                # drawdown it had at its last close and nothing after it.
                portfolio.sample_equity()
                result.open_positions = self._executor.get_open_positions()
                result.portfolio_stats = portfolio.get_portfolio_statistics()
                # The four valuation facts the sim has always stamped and live never did:
                # without last_price the spot estimate returns early, so the live report
                # showed no portfolio value and no currency split at all.
                stats = result.portfolio_stats
                stats.symbol = self._config.symbol
                spec = self._executor.broker.get_symbol_specification(self._config.symbol)
                stats.base_currency = spec.base_currency
                stats.quote_currency = spec.quote_currency
                # #489 — what unfilled orders still claim. Stamped here because the claim
                # lives on the executor's order book and these stats come from the
                # portfolio; this is where the two meet.
                stats.committed_funds = {
                    spec.quote_currency: self._executor.get_committed_funds(
                        spec.quote_currency),
                    spec.base_currency: self._executor.get_committed_funds(
                        spec.base_currency),
                }
                try:
                    bid, ask = self._executor.get_current_price(self._config.symbol)
                    stats.last_price = mid_price(bid, ask)
                except ValueError:
                    # No tick ever arrived (a boot that aborted before the first one).
                    # last_price stays 0.0, which is how the report says "not valued" —
                    # and this must not take the rest of the collection down with it, or
                    # the trade and order history would be lost to a missing price.
                    self._session_logger.info(
                        '📌 No tick arrived — open positions are reported unvalued')
                # First the executor's own answers, which read nothing that can fail (#631)
                result.venue_fee_expected = self._executor.expects_venue_fee_in_fill_answer()
                result.protective_fill_levels = self._executor.get_protective_fill_levels()
                result.execution_stats = self._executor.get_execution_stats()
                result.trade_history = self._executor.get_trade_history()
                result.order_history = self._executor.get_order_history()
                result.active_orders = self._executor.get_active_orders_snapshot()
                result.stop_wait = self._derive_stop_wait(result.order_history)
            except Exception as e:
                self._session_logger.error(f'Error collecting executor stats: {e}')

        # #631 — what the session's own observers measured, read while both still hold it, so
        # every session's record says whether it reconciled and how its venue's API answered
        result.reconcile_enabled = self._config.reconciliation.enabled
        if self._reconciler is not None:
            result.reconcile_totals = self._reconciler.get_totals()
        if self._api_monitor is not None:
            result.venue_api_performance = self._api_monitor.get_snapshot()

        # #362 — the stream is closed by now; read back once, for the pending-order counters,
        # the check that it holds every submission, and the venue-account section
        if self._run_dir is not None:
            result.order_events, result.broker_truth = read_back_order_event_stream(
                self._run_dir, self._session_logger)

        if self._decision_logic:
            try:
                result.decision_statistics = self._decision_logic.get_statistics()
            except Exception as e:
                self._session_logger.error(f'Error collecting decision stats: {e}')

        if self._worker_orchestrator:
            try:
                result.worker_statistics = self._worker_orchestrator.get_worker_statistics()
                # The orchestrator has been counting ticks all along — the live side simply
                # never asked. Without it the report says 0 ticks beside 3,000 decisions, and
                # the per-worker compute ratio derived from it reads 0.0 % rather than absent.
                result.coordination_statistics = (
                    self._worker_orchestrator.get_coordination_statistics())
                result.signal_statistics = self._worker_orchestrator.get_signal_statistics()
            except Exception as e:
                self._session_logger.error(f'Error collecting worker stats: {e}')

        if self._clipping_monitor:
            result.clipping_summary = self._clipping_monitor.get_session_summary()

        # #451: the tick-domain episodes + counters; the signal domain is collected
        # from the orchestrator, so both staleness domains travel as ONE list.
        if self._event_loop:
            result.intake_stats = self._event_loop.get_intake_stats()
            result.disturbance_episodes = self._event_loop.get_disturbance_episodes()
            result.market_data_tick_stats = self._event_loop.get_market_data_tick_stats()
            result.first_tick_time, result.last_tick_time = self._event_loop.get_tick_span()
            # #356 — the risk denominator and how far the account moved against it. Read
            # from the loop rather than re-derived, because the running maxima only exist
            # there: the portfolio knows what the account is worth NOW, not what the
            # deepest excursion was thirty days ago.
            result.safety_session = self._event_loop.get_safety_session()
            # Seals the period that was still running, so the final and necessarily
            # incomplete one is filed like every other (#537).
            result.booking_periods = self._event_loop.get_booking_periods()
            # Directly after the seal, and inside this block for the reason the next comment
            # gives: the floor can only be final once the last period is sealed, and a failed
            # write has to reach the error pot that is taken a few lines below.
            self._carry_over_final_figures()
        if self._worker_orchestrator:
            result.disturbance_episodes += self._worker_orchestrator.get_signal_episodes()

        # Collect the session logger's records before closing — after the collection block
        # above, so a failure in it still reaches the report (and re-grades the outcome to
        # FINISHED_WITH_ERRORS, §35). The records travel whole: the level filter belongs to
        # DERIVE, which is also where the sim side applies it.
        result.session_logger_buffer = self._session_logger.get_records()

        # Startup advisories held since before the run (market fit) — the channel lives on the
        # result, so this is the first moment they can be recorded.
        for finding in self._startup_findings:
            result.add_session_validation_result(
                ValidationResult(finding.scope, [finding]))

        return result

    def _derive_stop_wait(self, order_history: List[OrderResult]) -> Optional[StopWaitOutcome]:
        """
        What the stop's wait for the orders on their way came to (#630).

        Args:
            order_history: The session's order records

        Returns:
            The outcome; None when nothing waited
        """
        status = self._shutdown_status.get()
        if status is None or status.order_wait_ran_s is None:
            return None
        return StopWaitOutcome.over_records(
            status.order_wait_ran_s, status.orders_waited_for, order_history)

    def _generate_reports(self, result: AutoTraderResult) -> None:
        """
        Write all session artifacts, print the post-session summary, close the loggers.

        Args:
            result: The finished (and already graded) session result to report
        """
        # === REPORTS === all run artifacts + post-session summary, delegated to
        # the live report coordinator (mirrors the sim BatchReportCoordinator —
        # consumes the finished result).
        run_summary = AutotraderReportCoordinator(
            result=result,
            run_dir=self._run_dir,
            run_id=self._run_id,
            run_timestamp=self._run_timestamp,
            config=self._config,
            decision_logic=self._decision_logic,
            summary_logger=self._summary_logger,
            global_logger=self._global_logger,
            broker_config=self._executor.broker if self._executor else None,
            signal_scenario_map=self._signal_scenario_map,
            replayed_scenario=self._replayed_scenario,
            observed_feed=self._collect_observed_feed(),
            deployment_id=self._deployment_id,
            exclusivity_violated_at=self._exclusivity_violated_at,
        ).generate_and_log()

        self._shutdown_status.enter_step(ShutdownStep.ALERTS)
        self._send_closing_alert(result, run_summary)

        # The list entry ends while the session log can still take a warning from ending it; the
        # `finally` in run() closes it again, which does nothing the second time
        self._activity.close()

        # Close all loggers
        self._global_logger.info('🏁 Session complete — loggers closing')
        self._session_logger.close()
        self._summary_logger.close()
        self._global_logger.close()

    def _send_closing_alert(self, result: AutoTraderResult, run_summary: RunSummary) -> None:
        """
        The operator's last message for the session, then the final liveness word (#235).

        One failure is one message: a session that aborted or was refused was reported at once
        by `_alert_abort`, so the closing message goes out only for an end that was not. The
        last word to the monitor goes out either way — the fail URL when the session FAILED, so
        the monitor alarms at once rather than after its grace period; otherwise an ordinary
        ping, but only for a loop that passed: a session that never reached it vouches for
        nothing, and its silence raises the alarm after the grace period.

        Args:
            result: The graded session result
            run_summary: The run's figures as the report built them

        Returns:
            None
        """
        if not self._abort_alerted:
            end_reason = (self._executor.get_session_end_reason()
                          if self._executor is not None
                          and self._executor.is_session_end_requested() else '')
            level, title, detail = session_ended_text(result, run_summary, end_reason)
            self._operator_alerts.send(OperatorAlertKind.SESSION_ENDED, level, title, detail)
        self._operator_alerts.finish(
            emergency=result.get_outcome() is RunOutcome.FAILED,
            flush_timeout_s=self._config.shutdown.alert_flush_s)

    def _alert_shutdown_crash(self, error: Exception) -> None:
        """
        Report a crash during the shutdown or the reports, then the fail ping and the flush.

        Args:
            error: What the shutdown raised

        Returns:
            None
        """
        # A crash before the planned stop of the display must not leave it holding the terminal
        self._stop_display()
        self._operator_alerts.send(
            OperatorAlertKind.SHUTDOWN_CRASHED, OperatorAlertLevel.CRITICAL,
            'SESSION CRASHED while shutting down',
            f'{type(error).__name__}: {error} — the report may be incomplete; check the account '
            f'and the run directory.')
        self._operator_alerts.finish(
            emergency=True, flush_timeout_s=self._config.shutdown.alert_flush_s)

    # =========================================================================
    # SIGNAL HANDLING
    # =========================================================================

    def _setup_signal_transport(self) -> None:
        """
        Start the live signal transport, when this session runs one (#141 Part 2a, #468).

        Opt-in and silent by default: a session whose SIGNAL workers read the mounted
        archive (simulation parity, mock replay) configures no transport, so nothing is
        started and the loop's drains stay empty.

        The transport feeds the SignalDataProvider through the inbox — it never touches a
        worker. That is what lets the same worker read a mounted series and a live one
        without knowing which it got. How it is assembled lives in
        `signal_data/transport/signal_transport_setup.py`; what this session owns is the lifecycle.
        """
        setup = setup_signal_transport(
            symbol=self._config.symbol,
            signal_source=self._worker_orchestrator.get_signal_source(),
            signal_boot=self._worker_orchestrator.get_signal_boot(),
            logger=self._session_logger,
        )
        if setup is None:
            return

        self._signal_inbox = setup.inbox
        self._signal_transport = setup.transport
        self._signal_observed = setup.observed
        self._signal_transport.start()
        self._print_startup_phase('Signal transport running')

    def _setup_signal_handlers(self) -> None:
        """
        Register signal handlers for graceful shutdown.

        First Ctrl+C → emergency shutdown (orders finished per the session-end policy).
        Second Ctrl+C within 3s → force exit.
        SIGTERM → normal shutdown.
        """
        signal.signal(signal.SIGINT, self._handle_interrupt)
        signal.signal(signal.SIGTERM, self._handle_terminate)

    def _handle_interrupt(self, signum: int, frame: Any) -> None:
        """
        Handle SIGINT (Ctrl+C).

        First interrupt: emergency shutdown.
        Second interrupt within 3s: force exit.
        """
        self._note_stop_asked('Ctrl+C', signalled=True)
        now = time.monotonic()
        if self._first_interrupt_time > 0 and (now - self._first_interrupt_time) < 3.0:
            # Second Ctrl+C within 3s → force exit
            _write_from_signal_handler('\n⚡ Force exit — second interrupt received\n')
            sys.exit(1)

        self._first_interrupt_time = now
        self._shutdown_mode = ShutdownMode.EMERGENCY
        self._signal_end_reason = self._signal_end_reason or 'operator interrupt (Ctrl+C)'
        self._request_signal_end()
        # No longer "closing positions": the session end finishes ORDERS per policy and
        # leaves open positions where they are (#492).
        _write_from_signal_handler(
            '\n⚠️  Shutdown initiated — finishing orders (Ctrl+C again within 3s to force)\n')
        # Stop event loop if running
        if self._event_loop:
            self._event_loop.stop()
        # No log line here: a handler interrupts the main thread, which may be inside the same
        # logger's write. The stop's first step says what asked for it.

    def _handle_terminate(self, signum: int, frame: Any) -> None:
        """Handle SIGTERM — a normal shutdown, unless the session already ends in an emergency."""
        self._note_stop_asked('SIGTERM', signalled=True)
        # A supervisor's stop during the shutdown of a crash or a hard stop must not turn the
        # emergency into an ordinary end — the grade, the closing alert and the fail ping read it
        if self._shutdown_mode != ShutdownMode.EMERGENCY:
            self._shutdown_mode = ShutdownMode.NORMAL
        self._signal_end_reason = self._signal_end_reason or 'termination signal (SIGTERM)'
        self._request_signal_end()
        # Stop event loop if running
        if self._event_loop:
            self._event_loop.stop()
        # No log line here, for the reason _handle_interrupt gives

    def _note_stop_asked(self, asked_by: str, signalled: bool = False) -> None:
        """
        Keep what first asked for the stop and when, which the supervisor's kill counts from
        (#630). Plain assignments: a handler interrupts the main thread, and a lock it may already
        hold there would never be released.

        Args:
            asked_by: What asked, in a word or two
            signalled: Whether a signal asked, so that a supervisor's kill is coming
        """
        if self._stop_asked_monotonic_s is None:
            self._stop_asked_monotonic_s = time.monotonic()
        self._shutdown_status.note_asked(
            asked_by, datetime.now(timezone.utc), self._stop_asked_monotonic_s, signalled)

    def _what_asked_for_the_stop(self) -> str:
        """
        What asked for a stop no signal asked for.

        Returns:
            A word or two, as the status names it
        """
        if self._emergency_reason:
            return 'abort'
        if self._executor is not None and self._executor.is_session_end_requested():
            if self._executor.get_session_end_severity() is SessionEndSeverity.EMERGENCY:
                return 'hard stop'
            return "strategy's request"
        return 'end of input' if self._event_loop_started else 'refused start'

    def _session_end_cancels_orders(self) -> bool:
        """
        Whether the session's end cancels its resting orders. A session that never resolved its
        policy, an abort during startup, is read as the strict case.

        Returns:
            True when it cancels them
        """
        return self._session_end is None or self._session_end.orders == 'cancel'

    def _count_orders_to_cancel(self) -> Optional[int]:
        """
        How many resting orders the cleanup will cancel, for the status of the stop (#630).

        Returns:
            The count; None before an executor exists
        """
        if self._executor is None:
            return None
        if not self._session_end_cancels_orders():
            return 0
        snapshot = self._executor.get_active_orders_snapshot()
        return len(snapshot.active_limit_orders) + len(snapshot.active_stop_orders)

    def _open_stop_budget(self) -> StopBudget:
        """
        What the session's stop may still spend, opened once and handed to the executor (#630).

        From the instant a signal asked for the stop; a stop nobody signalled, a strategy's own
        end or a crash, counts from here, the moment its first step asks.

        Returns:
            The stop's budget
        """
        if self._stop_budget is None:
            settings = self._config.shutdown
            self._note_stop_asked(self._what_asked_for_the_stop())
            self._stop_budget = StopBudget(
                settings.supervisor_kill_after_s, settings.reserve_for_records_s,
                self._stop_asked_monotonic_s)
            if isinstance(self._executor, LiveTradeExecutor):
                self._executor.set_stop_budget(self._stop_budget)
        return self._stop_budget

    def _interrupted_by_the_operator(self) -> bool:
        """
        Whether an operator's Ctrl+C is what ended the session, and nothing graver did.

        A Ctrl+C sets the emergency shutdown mode, and the grade forgives that one emergency. It
        must not forgive another: a crash or a hard stop that came first is a failed session,
        whatever the operator pressed while it shut down.

        Returns:
            True when the session was interrupted and neither an abort nor an EMERGENCY
            session-end request stands beside the interrupt
        """
        if self._first_interrupt_time <= 0 or self._emergency_reason:
            return False
        return not (self._executor is not None
                    and self._executor.is_session_end_requested()
                    and self._executor.get_session_end_severity() == SessionEndSeverity.EMERGENCY)

    def _request_signal_end(self) -> None:
        """
        Hand a signal's reason to the executor as a session-end request, once one exists.

        Without it the decision logic heard "tick source exhausted" on an operator's Ctrl+C and
        a supervisor's SIGTERM alike, and so did the closing message. A request already made
        is kept — a hard stop's EMERGENCY, a strategy's own end: its reason is the truer one,
        and its severity decides the shutdown mode. Called again right before the event loop
        starts, for a signal that arrived before the executor existed.
        """
        if (not self._signal_end_reason or self._executor is None
                or self._executor.is_session_end_requested()):
            return
        self._executor.request_session_end(self._signal_end_reason, SessionEndSeverity.NORMAL)

    # =========================================================================
    # HELPERS
    # =========================================================================

    def _load_carry_over_records(self, orders_to: OrdersTo) -> ColdStartPayload:
        """
        The records the predecessor left, for both readers that continue them.

        Already read at boot — this applies the SWITCH and the run kind (#626) and hands the
        payload on. Doing it in one place is what keeps "does risk history survive a restart"
        answered once for the denominator (#356) and the reported drawdown curve (#497) alike;
        an empty payload is the honest answer for a first boot, for a profile that asked for a
        fresh reference, and for readings another kind of run wrote. It also decides what the
        session's own writes may do to them, and says in the session log why it starts fresh.

        Args:
            orders_to: Where this session's orders go

        Returns:
            The stored payload, or an empty one when nothing may be carried
        """
        new_deployment = self._new_deployment and bool(self._deployment_id)
        verdict = carried_readings_verdict(
            self._carried, orders_to, new_deployment, self._config.safety.persist_baseline)
        self._readings_verdict = verdict
        self._may_write_readings = may_write_readings(self._carried, orders_to, new_deployment)
        self._readings_stamp = orders_to
        # A session that starts its own readings replaces the carried ones at its first write:
        # until its own exist, the document would pair another session's with this one's stamp
        self._replace_readings_pending = (
            self._may_write_readings and verdict is not ReadingsVerdict.CONTINUED)
        reason = describe_readings_verdict(verdict, self._carried, orders_to)
        if reason:
            self._session_logger.info(f'📉 {reason}')
        if verdict in (ReadingsVerdict.RUN_KIND_CHANGED, ReadingsVerdict.NOT_RECORDED):
            self._readings_note = reason
        if verdict is not ReadingsVerdict.CONTINUED:
            return ColdStartPayload()
        return self._carried

    def _build_risk_baseline_tracker(
        self,
        restored: Optional[RiskBaseline],
    ) -> RiskBaselineTracker:
        """
        Build the tracker, adopting the predecessor's baseline where one was carried.

        Two switches, and they answer different questions. `safety.enabled` decides whether
        anything is CHECKED; `persist_baseline` decides whether the denominator survives a
        restart — applied by the caller, which reads both carried records at once. A session
        with safety off still tracks its baseline, so that a later session can switch the
        checks on against a reference that was taken honestly rather than re-anchored at
        whatever the account happened to be worth that morning.

        Args:
            restored: The predecessor's record, or None for a first run or a fresh start

        Returns:
            The tracker this session measures against
        """
        safety = self._config.safety
        return RiskBaselineTracker(
            mode=(BaselineKind.HIGH_WATER_MARK
                  if safety.baseline_mode is BaselineMode.HIGH_WATER_MARK
                  else BaselineKind.SESSION_FIXED),
            restored=restored,
            spot_mode=self._executor.portfolio.is_spot_mode(),
            exclusive_account=self._config.capital.exclusive_account,
            # #499 — what this session's start found against that declaration, stamped beside it
            exclusivity_violated_at_utc=self._exclusivity_violated_at,
            # Answers None before the first event, which is what makes the boot-balances
            # stamp honest provenance rather than an invented canonical time (§9).
            clock_fn=self._executor.get_current_time_if_set,
            logger=self._session_logger,
        )

    def _restore_reported_drawdown(self, carried: Optional[AccountDrawdownCarryOver]) -> None:
        """
        Let the REPORT's equity curve continue from the predecessor's, where the profile
        allows it (#497).

        The same restart drift the risk baseline above was built against, at the other
        reader. Left alone, a session resuming at a drawn-down value treats that value as its
        own high and reports no loss at all — so a thirty-day run with rehearsed restarts
        (#476) reports the drawdown of its last segment and says nothing about the rest.

        Governed by `persist_baseline`, deliberately the same switch rather than a second one:
        both records answer whether the account's risk HISTORY survives a restart, both live
        in the same document, and a session where one survives and the other does not produces
        a report whose two drawdown figures silently describe different periods. The switch is
        applied by the caller, which reads both records from one document.

        Args:
            carried: The predecessor's curve, or None for a first run or a fresh start

        Returns:
            None — seeds the portfolio's curve, or leaves it at this session's own start
        """
        if carried is None:
            return
        self._executor.portfolio.restore_drawdown_state(carried)
        self._session_logger.info(
            f'📉 Reported drawdown continues from the previous session: peak '
            f'{carried.max_equity:.2f}, deepest {carried.max_drawdown:.2f} '
            f'({carried.max_drawdown_pct:.2f} %), carried {carried.taken_at_utc} — '
            f'carried across {carried.restarts + 1} restart(s)')

    def _persist_cold_start_carry_over(self, refresh_index: bool = True) -> bool:
        """
        Write the framework carry-over: this session's key, its counter high-water mark and
        the open book.

        Called at boot right after adoption, at shutdown, and whenever the open book changes.
        The boot write is the one that matters for a hard kill (SIGKILL, OOM, power): a
        shutdown-only write loses the key exactly in the case the carry-over exists for, and
        the successor would then report its own predecessor's resting orders as a stranger's.
        The shutdown write adds the counter the session actually reached. The change-driven
        writes exist for the same reason one level down: a position opened at 09:00 and killed
        at 11:00 must not be a position the successor never hears about.

        `persist` is False for a boot that was refused, which must not let a restart loop consume
        its own key window. A dry run writes too, but only its own records: it sent no order to any
        venue, so `persist_venue_claims` keeps its key and its book out — recording the key as one
        this bot "sent orders under" would be an untruth.

        A failure is logged to the session channel and swallowed — a carry-over problem must
        never end an AutoTrader session. It is REPORTED, though: the caller that watches the
        open book only advances its state on a write that went through, so a failed write is
        retried on the next pass instead of being forgotten.

        Args:
            refresh_index: Whether the store rebuilds its index afterwards. The default is for
                the writes that BOUND a session; the in-session writes pass False, because the
                rebuild reads every bot's document and has no business in an event loop (§42)

        Returns:
            True when the carry-over is on disk, False when there was nothing to write or the
            write failed. A write the store declines because another profile's document still
            holds venue claims returns True as well: the store logs that refusal to the session
            as an error, and the bot lock (#598) takes the same key as the document, so the
            second session that could leave such a document behind cannot run beside this one
        """
        if not (self._cold_start.persist
                and self._cold_start.store
                and isinstance(self._executor, LiveTradeExecutor)):
            return False
        try:
            portfolio = self._executor.portfolio
            # Two halves, and a dry run may only write one of them (#355/#497). What follows
            # here makes a CLAIM ABOUT THE VENUE — this key sent orders, this book is open —
            # and a dry run sent nothing, so its successor must not inherit either. Everything
            # below `risk_baseline` is OUR OWN record and is written regardless.
            venue = self._cold_start.persist_venue_claims
            # #626 — the readings below follow the run kind: a rehearsal over real money's writes
            # none, and a session that starts its own replaces the carried ones at its first write.
            readings = self._may_write_readings
            self._cold_start.store.save(
                session_key=self._executor.get_session_key() if venue else '',
                highest_position_counter=(
                    portfolio.get_position_counter() if venue else 0),
                # OUR OWN record, not a claim about the venue — so it is written regardless of
                # the dry-run split above. A dry run still books periods, and its successor
                # must continue their numbering rather than start a second period 1 (#537).
                # 0 before the loop exists — the carry-over is written at BOOT too, and the
                # store treats the value as a FLOOR, so a zero leaves the stored count alone
                # rather than resetting a deployment's period numbering to the start.
                highest_period_no=(
                    self._event_loop.get_highest_period_no() if self._event_loop else 0),
                keys_in_use=self._cold_start.keys_in_use if venue else None,
                # SPOT only. A spot holding is a balance the venue cannot describe as a
                # position, so it only survives a restart if WE write it down; a margin
                # position sits at the venue and comes back from there (#209). Passing None
                # rather than an empty list in margin mode leaves any stored book untouched
                # instead of erasing it.
                open_positions=(
                    portfolio.get_position_book()
                    if venue and portfolio.is_spot_mode() else None),
                # #356 — the denominator every risk limit measures against. Both account
                # models write it, unlike the book above: a margin session has no book to
                # carry but the same restart drift, and it was the model whose breaker could
                # see the loss LEAST. None while no baseline has been taken yet, which the
                # store reads as "not supplied" and therefore leaves the stored one alone.
                risk_baseline=(self._risk_baseline.get_baseline()
                               if readings and self._risk_baseline is not None else None),
                # #497 — the REPORT's peak and deepest decline. Rides these existing write
                # points rather than a cadence of its own: one write plus its index rebuild
                # costs tens of milliseconds on this tree (§42) and has no business in a tick
                # loop. A crash between two of them loses the deepening since the last, which
                # is the report plane's crash-safety and therefore #476's subject. Written
                # whatever `safety.persist_baseline` says, like the denominator above and the
                # final figures: the switch decides at the READ whether a successor continues
                # the curve (`_load_carry_over_records`), once for both records.
                account_drawdown=(
                    portfolio.get_account_drawdown_carry_over() if readings else None),
                readings_orders_to=self._readings_stamp if readings else None,
                replace_readings=self._replace_readings_pending,
                # #626 — what the claims above were made under, so the next start that takes them
                # over can tell whether it runs the same composite. A claim about the venue, so a
                # dry run leaves it alone.
                venue_claims_configuration=(
                    self._venue_claims_configuration if venue else None),
                # The join key, written on every one of these points rather than once at boot:
                # a session that dies before its first structural write must still leave its
                # membership behind, or its ledger row is an orphan nobody can attach. None
                # for a one-off, and the store's convention then LEAVES an existing identity
                # alone — a debugging start of a deployed profile must not end the deployment
                # it was asked to stay out of.
                deployment_id=self._deployment_id or None,
                # #499 — the orders of another owner an attended start accepted, so the next start
                # holds nothing over them. None leaves what an earlier start accepted
                accepted_foreign_orders=self._accepted_foreign_orders,
                # #652 — the orders open at this write, so the next start reads back to the oldest
                # of them; and while a hold over a fill stands, the write it was measured against.
                # Claims about the venue, spot only, like the book
                open_orders_at_write=(
                    self._executor.get_open_orders_at_write()
                    if venue and portfolio.is_spot_mode() else None),
                write_boot_read_hold=venue,
                boot_read_hold=self._standing_boot_read_hold(),
                refresh_index=refresh_index,
            )
            self._replace_readings_pending = False
            return True
        except Exception as e:
            # The consequence, not only the fault: a failed write while positions are open
            # means the successor boots blind to them. This is already an ERROR and grades
            # the session non-zero (§35) — no Tier-1 warning is needed on top, but the
            # message has to say what is at stake or nobody can act on it.
            held = len(self._executor.portfolio.get_open_positions())
            stake = (f' — {held} open position(s) would NOT be known to the next session'
                     if held else '')
            self._session_logger.error(
                f'Cold-start carry-over save failed: {e}{stake}')
            return False

    def _carry_over_final_figures(self) -> None:
        """
        Carry over the figures that were not final when the carry-over was written.

        The write above happens BEFORE the position cleanup, because the venue claims it
        carries describe the state at that instant (#355/#492). The period floor cannot ride
        along: the session's last booking period is not sealed until the results are collected,
        so at that moment the counter is still one short — and a session that books exactly ONE
        period, the normal case for a session shorter than a trading day, never advanced it at
        all. Which is why this is called from the collection block and not from `_shutdown`:
        after the seal, and before the error pot is taken.

        The account DRAWDOWN has the same shape and no floor to blunt it — the store overwrites
        it outright. `sample_equity()` above is the run-end sample #492 added precisely because
        the run end no longer closes anything, and it can raise the peak and deepen the decline;
        a fill resolving on a HEARTBEAT is the reachable case, because that pass changes balances
        and never samples. Without this the session REPORTS the deeper figure while its successor
        inherits the shallower one and continues a thirty-day curve from it — the restart drift
        #497 removed, reintroduced at the one write that bounds the session.
        Measured 2026-09-23 on the demo deployment: five consecutive sessions each booked a
        period numbered 6, which is precisely the "number already in the books" the store's own
        floor comment warns against.

        The open book is the third of the same shape (#542). It IS a claim about the venue, and
        it was written before the cleanup for that reason — but each position in it carries its
        excursion extrema, and `get_portfolio_statistics()` above marks the positions once more
        and can deepen them. So the book is projected again here, under the same gate as the first
        write: a dry run holds nothing at any venue, and a margin book comes back from the venue
        (#209). A session that is flat writes the empty list, as the write after the cleanup does.

        A partial write is what the store is built for, so this second write cannot contradict
        the first: a FLOOR for the counters, and "leave alone" for everything the venue owns.
        A failure is logged and swallowed for the same reason as the write above — a carry-over
        problem must never end an AutoTrader session.
        """
        if not (self._cold_start.persist
                and self._cold_start.store
                and isinstance(self._executor, LiveTradeExecutor)
                and self._event_loop):
            return
        try:
            readings = self._may_write_readings
            replace = self._replace_readings_pending
            portfolio = self._executor.portfolio
            self._cold_start.store.save(
                # What the venue owns stays untouched but the book: '' appends no key, 0 is a
                # floor that cannot lower the stored counter, and the omitted arguments default
                # to None, which the store reads as "not supplied" for the baseline, the drawdown
                # curve and the deployment identity.
                session_key='',
                highest_position_counter=0,
                highest_period_no=self._event_loop.get_highest_period_no(),
                # #542 — the book once more, with the extrema the session reported. Gated as the
                # first write is: a claim about the venue, and spot only.
                open_positions=(
                    portfolio.get_position_book()
                    if self._cold_start.persist_venue_claims and portfolio.is_spot_mode()
                    else None),
                # A replacement still pending — no earlier write went through — carries the
                # baseline as well, or replacing the readings would erase it (#626)
                risk_baseline=(self._risk_baseline.get_baseline()
                               if replace and self._risk_baseline is not None else None),
                # OUR OWN record, like the floor above — never a claim about the venue — so it
                # rides this write without the dry-run split the first one needs. Only the run
                # kind decides it: a rehearsal over real money's readings writes none (#626).
                account_drawdown=(portfolio.get_account_drawdown_carry_over()
                                  if readings else None),
                readings_orders_to=self._readings_stamp if readings else None,
                replace_readings=replace,
                # #652 — the orders still open at the end, gated as the book above is
                open_orders_at_write=(
                    self._executor.get_open_orders_at_write()
                    if self._cold_start.persist_venue_claims and portfolio.is_spot_mode()
                    else None),
            )
            self._replace_readings_pending = False
        except Exception as e:
            # The consequence, not only the fault: the successor would open its first period
            # under a number this session already used, so two periods of one deployment
            # would share an identity.
            self._session_logger.error(
                f'Final carry-over figures not written: {e} — the next session would reuse '
                f'a period number already in the books, continue a shallower drawdown and '
                f'inherit excursion extrema one mark older than this session reported')

    def _collect_observed_feed(self) -> Optional[SignalObservedSeries]:
        """
        The live feed's observed plane for the run report, cadence included.

        The cadence is the producer's OWN reported interval, which only the health probe
        knows — a session that received four envelopes has no sample to measure a median
        from. Read here rather than pushed on arrival: the probe answers on its own
        schedule, and the report needs the last answer, not the first.

        Returns:
            The accumulated series, or None when this session consumed no live feed
        """
        if self._signal_observed is None:
            return None
        if self._signal_transport is not None:
            cadence = self._signal_transport.get_transport_stats().health.producer_cadence_s
            if cadence:
                self._signal_observed.set_cadence_seconds(cadence)
        return self._signal_observed.get_observed_series()

    def _study_skipping_adoption(self) -> Optional[str]:
        """
        The acceptance study that asserts its own flat book and so takes no cold-start adoption.

        Returns:
            Its name ('Field Study'), or None when this session runs no such study
        """
        study = self._decision_logic
        if isinstance(study, AbstractAcceptanceStudy) and not study.takes_cold_start_adoption():
            return study.STUDY_LABEL
        return None

    def _is_dry_run(self) -> bool:
        """
        Whether this session simulates order execution instead of placing real orders.

        One rule for the whole session, shared with the broker setup that arms the adapter
        (`dry_run_resolver.resolve_dry_run`).

        Returns:
            True if dry-run mode
        """
        return resolve_dry_run(self._config)


def _write_from_signal_handler(text: str) -> None:
    """
    Write one line to stderr from inside a signal handler.

    A handler runs between two bytecodes of the main thread, which may be inside a `print` to
    the same buffered stream: a second `print` then raises a reentrant-call error inside the
    handler. Writing to the file descriptor bypasses that buffer. A failed write is dropped,
    because a handler must not raise.

    Args:
        text: The line, with its own line breaks
    """
    try:
        os.write(sys.__stderr__.fileno(), text.encode('utf-8', 'replace'))
    except (OSError, ValueError, AttributeError):
        pass
