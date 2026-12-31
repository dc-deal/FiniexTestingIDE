"""
FiniexTestingIDE - AutoTrader Result Types
Result data structures for live AutoTrader sessions.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, FrozenSet, List, Optional

from python.framework.types.autotrader_types.clipping_monitor_types import ClippingSessionSummary
from python.framework.types.autotrader_types.cold_start_types import (
    ColdStartSituation,
    ColdStartVerdict,
)
from python.framework.types.autotrader_types.safety_session_types import SafetySessionRecord
from python.framework.types.autotrader_types.shutdown_status_types import StopWaitOutcome
from python.framework.types.disturbance_episode_types import DisturbanceEpisode, MarketDataTickStats
from python.framework.types.live_types.api_perf_types import ApiPerfSnapshot
from python.framework.types.live_types.broker_truth_types import BrokerTruthRecord
from python.framework.types.live_types.reconciliation_types import ReconcileTotals
from python.framework.types.log_level import LogLevel
from python.framework.types.log_record_types import LogRecord
from python.framework.types.loop_types.live_intake_stats_types import LiveIntakeStats
from python.framework.types.performance_types.performance_stats_types import (
    DecisionLogicStats,
    WorkerCoordinatorPerformanceStats,
    WorkerPerformanceStats,
)
from python.framework.types.portfolio_types.portfolio_aggregation_types import PortfolioStats
from python.framework.types.portfolio_types.portfolio_trade_record_types import TradeRecord
from python.framework.types.portfolio_types.portfolio_types import Position
from python.framework.types.run_outcome_types import (
    TRANSIENT_START_EXIT_CODE,
    RunOutcome,
    ShutdownMode,
)
from python.framework.types.run_results_types import BookingPeriod
from python.framework.types.signal_data_types import SignalResolutionStats
from python.framework.types.store_member_types import RunEntryMemberId
from python.framework.types.trading_env_types.active_orders_snapshot_types import (
    ActiveOrdersSnapshot,
)
from python.framework.types.trading_env_types.entry_hold_types import EntryHold
from python.framework.types.trading_env_types.order_event_types import OrderEvent
from python.framework.types.trading_env_types.order_types import OrderResult
from python.framework.types.trading_env_types.trading_env_stats_types import ExecutionStats
from python.framework.types.validation_types import ValidationResult


@dataclass
class SessionReach:
    """
    How far a session got before it ended. A refused or aborted start still closes with a
    footprint, and a file the session never got to is not a file it failed to write (#621).

    Args:
        order_record_opened: The order-event stream was opened
        capture_opened: An acceptance study's capture was opened
        tick_source_started: The tick source was built and started
        event_loop_entered: The state frames were opened and the event loop was built
        day_log_opened: A pass of the event loop opened the trading day's session log
        algo_state_found: The start found a saved algo state, so it recorded what it found (#476)
        indicator_series_opened: The indicator series streams were opened — the profile records
            them and a worker draws (#379)
        sealed_day_records: The day records a seal was due for — the members of every stream
            that was open when a trading day ended (#476)
    """
    order_record_opened: bool = False
    capture_opened: bool = False
    tick_source_started: bool = False
    event_loop_entered: bool = False
    day_log_opened: bool = False
    algo_state_found: bool = False
    indicator_series_opened: bool = False
    sealed_day_records: FrozenSet[RunEntryMemberId] = frozenset()


@dataclass
class AutoTraderResult:
    """
    Complete result of an AutoTrader session.

    Collected after shutdown (normal or emergency).

    Args:
        session_duration_s: Total session duration in seconds
        ticks_processed: Total ticks processed
        ticks_clipped: Total ticks that experienced clipping
        first_tick_time / last_tick_time: The first and the last tick the session processed —
            its *tick timespan*; None when no tick arrived
        portfolio_stats: Portfolio performance statistics
        execution_stats: Order execution statistics
        trade_history: Completed trade records
        open_positions: Positions still OPEN when the session ended (#492). Not a failure:
            the policy may leave them standing, and the report shows them as open and
            valued instead of claiming an exit that never reached the venue
        order_history: All order results
        order_events: Every order transition, read back from the stream the session wrote
            (#362) — what the pending-order counters are derived from. Empty when the session
            opened no stream
        broker_truth: What the venue reported when the session asked it, read back from the
            same stream (#362) — what the venue-account section is derived from. Empty for a
            dry run and a session that opened no stream
        active_orders: What was still resting or on its way when the orders were finished
        clipping_summary: Clipping monitor session summary
        intake_stats: What the session's timeline counted (#461); None when the loop never ran
        decision_statistics: Decision logic execution stats
        worker_statistics: Per-worker performance stats
        coordination_statistics: How many ticks reached the algo path, and what parallel
            execution saved. The simulation has carried this since the beginning; live never
            collected it, so every session reported zero ticks in its performance section
        signal_statistics: Per-SIGNAL-worker resolution counters (#433)
        disturbance_episodes: Observed outage spans of both staleness domains (#451)
        market_data_tick_stats: Market-data resolution counters (#451 Part 4)
        shutdown_mode: How the session ended
        operator_interrupted: Whether the operator requested the stop (SIGINT)
        session_logger_buffer: The session logger's records (level, times, scope, message).
            Mirrors ProcessResult.scenario_logger_buffer, so both pipelines hand the reporting
            stage the same shape and the level filter lives at DERIVE, not here
        emergency_reason: Fatal cause of an emergency shutdown (None otherwise)
        emergency_error_type: The class of the exception that caused it, None when no
            exception did — the cause as a code, beside the sentence
        refused_at_first_tick: The session stopped at its first tick, before that tick's workers
            and decision ran, because the venue's warmup history could not be completed there
            (#588). A refusal rather than a crash, and shown as one; still graded FAILED, and its
            cause is passing, so the process exits 75 and a supervisor relaunches it (#598). A
            heartbeat pass before that tick may have run the decision, so an order may have been
            sent
        start_failure_transient: The start failed for a passing cause — an external system that
            did not answer within its budget, or the refusal at the first tick — so the process
            exits 75, which a supervisor restarts after its pause, instead of 2 (#598)
        cold_start_situation: What the boot step found at the venue (#355 / #493). None for
            a simulation, a dry run and a Field Study — the three cases with nothing to find.
            Captured raw; the report model is derived from it
        cold_start_verdict: What the decision logic answered about that situation
        safety_session: What the circuit breaker measured against the session's risk
            denominators (#356 / #314) — running maxima rather than the value at the end,
            so a session that recovered from a deep excursion is not read as a quiet one.
            None when the session never built an event loop. Captured raw; the report model
            is derived from it
        entry_holds: Every time the session held its entries (#499), lifted ones included —
            empty for a simulation and a session nothing held. Captured raw from the executor
        session_validation_result: Post-run advisory findings (Tier 1) — the live counterpart
            of BatchExecutionSummary.batch_validation_result
        session_reach: How far the session got — what its footprint judges the files that open
            at a later step of the start by
        reconcile_enabled: Whether the session's configuration switched its reconciliation on
            (#631)
        reconcile_totals: What its reconciliation did over the session — None when no
            reconciler was built, and in a dry run, whose cycles asked no venue
        venue_api_performance: The venue REST API's performance as the session's monitor
            measured it — None when no monitor ran
        venue_fee_expected: Whether the session's fills should carry the venue's own fee, as its
            executor answers — None when no executor was built
        protective_fill_levels: The level each stop-loss or take-profit close fired at, by the
            seq of its fill event (#631) — empty when none fired or no executor was built
        stop_wait: What the stop's wait for the orders on their way came to (#630) — None when
            nothing waited
    """
    session_duration_s: float = 0.0
    ticks_processed: int = 0
    ticks_clipped: int = 0
    first_tick_time: Optional[datetime] = None
    last_tick_time: Optional[datetime] = None
    portfolio_stats: Optional[PortfolioStats] = None
    execution_stats: Optional[ExecutionStats] = None
    trade_history: List[TradeRecord] = field(default_factory=list)
    open_positions: List[Position] = field(default_factory=list)
    # 'orders/positions' — the policy this session actually ran under (#492). An operator
    # reading a summary must be able to tell a position left standing by decision from one
    # that went missing, and '' says the session never got as far as resolving it.
    session_end_policy: str = ''
    order_history: List[OrderResult] = field(default_factory=list)
    order_events: List[OrderEvent] = field(default_factory=list)
    broker_truth: List[BrokerTruthRecord] = field(default_factory=list)
    active_orders: Optional[ActiveOrdersSnapshot] = None
    clipping_summary: ClippingSessionSummary = field(default_factory=ClippingSessionSummary)
    intake_stats: Optional[LiveIntakeStats] = None
    decision_statistics: Optional[DecisionLogicStats] = None
    worker_statistics: List[WorkerPerformanceStats] = field(default_factory=list)
    coordination_statistics: Optional[WorkerCoordinatorPerformanceStats] = None
    signal_statistics: List[SignalResolutionStats] = field(default_factory=list)
    disturbance_episodes: List[DisturbanceEpisode] = field(default_factory=list)
    market_data_tick_stats: Optional[MarketDataTickStats] = None
    shutdown_mode: ShutdownMode = ShutdownMode.NORMAL
    operator_interrupted: bool = False
    emergency_reason: Optional[str] = None
    emergency_error_type: Optional[str] = None
    refused_at_first_tick: bool = False
    start_failure_transient: bool = False
    session_logger_buffer: List[LogRecord] = field(default_factory=list)
    cold_start_situation: Optional[ColdStartSituation] = None
    cold_start_verdict: Optional[ColdStartVerdict] = None
    safety_session: Optional[SafetySessionRecord] = None
    entry_holds: List[EntryHold] = field(default_factory=list)
    # The session's LEDGER entries (#537) — one per closed booking period. Collected in the
    # loop and written by the report coordinator, so the parquet write stays off the measured
    # path and the simulation's subprocess can carry the same shape back over its bridge.
    booking_periods: List[BookingPeriod] = field(default_factory=list)
    session_validation_result: List[ValidationResult] = field(default_factory=list)
    session_reach: SessionReach = field(default_factory=SessionReach)
    # #631 — what the session's own observers measured, for every session's record
    reconcile_enabled: Optional[bool] = None
    reconcile_totals: Optional[ReconcileTotals] = None
    venue_api_performance: Optional[ApiPerfSnapshot] = None
    venue_fee_expected: Optional[bool] = None
    protective_fill_levels: Dict[int, float] = field(default_factory=dict)
    stop_wait: Optional[StopWaitOutcome] = None

    def add_session_validation_result(self, result: ValidationResult) -> None:
        """
        Append a post-run validation result to the session's validation channel.

        Args:
            result: The validation result to record
        """
        self.session_validation_result.append(result)

    def get_outcome(self) -> RunOutcome:
        """
        Grade this session (#372).

        An emergency the operator did not initiate is a failed run — a startup abort, a
        event-loop crash, or a safety escalation (#348). An operator Ctrl+C is not: it also
        arrives as 'emergency', and emergency_reason does not separate the two, which is
        why operator_interrupted is explicit. Logged errors re-grade an otherwise clean
        session, closing the §35 asymmetry.

        Returns:
            The classified session outcome
        """
        if self.shutdown_mode == ShutdownMode.EMERGENCY and not self.operator_interrupted:
            return RunOutcome.FAILED

        if self.count_logged(LogLevel.ERROR):
            return RunOutcome.FINISHED_WITH_ERRORS

        return RunOutcome.SUCCESS

    def count_logged(self, level: LogLevel) -> int:
        """
        How many session-logger records of one level the run produced.

        A query on the result, so the renderers that show the count do not each filter the
        buffer themselves (§391 — PRESENT renders, it does not compute).

        Args:
            level: The level to count

        Returns:
            The number of matching records
        """
        return sum(1 for record in self.session_logger_buffer if record.level == level)

    def get_exit_code(self) -> int:
        """
        Process exit code for this session outcome.

        A failed start for a passing cause is still graded FAILED — the run did not happen — but
        exits 75 rather than 2, so a supervisor starts it again instead of leaving it down.

        Returns:
            The outcome's exit code, so a supervisor reads the run result
        """
        outcome = self.get_outcome()
        if outcome is RunOutcome.FAILED and self.start_failure_transient:
            return TRANSIENT_START_EXIT_CODE
        return outcome.get_exit_code()
