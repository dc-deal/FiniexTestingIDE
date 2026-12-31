"""
Reports API router (#391) — read-only access to persisted run reports.

The first consumer of the unified reporting model: serves a run's trade-history
report (the same canonical model the console + CSV render), with parameter
filtering pre-applied so the frontend renders, not derives.
"""

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Query, Request

from python.api.api_error_catalog import (
    ARTIFACT_NOT_PRODUCED,
    CONFIG_SNAPSHOT_MISSING,
    INVALID_LIMIT,
    INVALID_RANGE,
    RENDERED_CONFIG_MISSING,
    REPORTS_NOT_COMMISSIONED,
    RUN_HEADER_MISSING,
    RUN_NOT_COMPLETED,
    RUN_NOT_FOUND,
    STATE_FRAME_NOT_WRITTEN_YET,
    STATE_FRAMES_NOT_RECORDED,
    STREAMS_NOT_RECORDED,
    UNIT_NOT_FOUND,
    api_error,
)
from python.api.api_query_params import parse_iso_query
from python.api.api_route_documents import describes
from python.api.served_recorded_streams import (
    describe_recorded_streams_window,
    describe_unit_recorded_streams,
)
from python.api.served_state_frames import describe_latest_state_frames, recording_of
from python.framework.constants.recorded_stream_constants import (
    UNIT_RECORDED_STREAMS_ROUTE,
    UNIT_RECORDED_STREAMS_WINDOW_ROUTE,
)
from python.framework.constants.run_layout_constants import RUN_TYPE_SIMULATION
from python.framework.exceptions.api_errors import ApiException
from python.framework.exceptions.report_artifact_errors import (
    RenderedConfigMissingError,
    ReportArtifactUnreadableError,
)
from python.framework.reporting.io.artifact_specs import (
    AGGREGATED_PORTFOLIO_ARTIFACT,
    BOOKING_PERIODS_ARTIFACT,
    BROKER_ARTIFACT,
    EXECUTION_STATS_ARTIFACT,
    FEED_STABILITY_ARTIFACT,
    PENDING_ORDERS_ARTIFACT,
    PORTFOLIO_ARTIFACT,
    PROFILING_ARTIFACT,
    RUN_SUMMARY_ARTIFACT,
    SCENARIO_DETAILS_ARTIFACT,
    SIGNAL_ARTIFACT,
    VENUE_ACCOUNT_ARTIFACT,
    VENUE_API_PERFORMANCE_ARTIFACT,
    WARNINGS_ERRORS_ARTIFACT,
    WORKER_DECISION_ARTIFACT,
)
from python.framework.reporting.store.report_store import ReportStore
from python.framework.store.entry_members.run_entry_members import run_member_file_name
from python.framework.types.api.recorded_stream_types import (
    RecordedStreamsWindow,
    UnitRecordedStreams,
)
from python.framework.types.api.recording_state_types import RecordingState
from python.framework.types.api.report_types import (
    AggregatedPortfolioReport,
    BookingPeriodsReport,
    BrokerReport,
    ExecutionStatsReport,
    FeedStabilityReport,
    OrderEventsReport,
    OrderHistoryReport,
    PendingOrdersReport,
    PortfolioReport,
    ProfilingReport,
    RunConfigSnapshot,
    RunHeader,
    RunInfo,
    RunListResponse,
    RunRenderedConfig,
    RunReporting,
    RunSummary,
    ScenarioDetailsReport,
    SignalReport,
    TradeHistoryReport,
    VenueAccountReport,
    VenueApiPerformanceReport,
    WarningsErrorsReport,
    WorkerDecisionReport,
)
from python.framework.types.api.state_frame_types import LatestStateFramesResponse, StateFrameCause
from python.framework.types.chart_types.indicator_series_entry_types import (
    IndicatorSeriesStreamHeader,
)
from python.framework.types.run_stream_types import StreamTimeWindow
from python.framework.types.store_member_types import RunEntryMemberId
from python.framework.utils.time_utils import ensure_utc_aware

router = APIRouter()

# The name the run list's `stream_files` gives the state-frame stream: its file name, as the run
# store declares it
_STATE_FRAMES_NAME = run_member_file_name(RunEntryMemberId.STATE_FRAMES)

# The most records a unit's window serves in one answer — a trading day of state frames at the
# default cadence of a minute, about 3 MB of JSON. Raising it later stays compatible; lowering it
# would not.
MAX_WINDOW_RECORDS = 2_000


def _missing_artifact(run_id: str, section: str) -> ApiException:
    """
    The 404 for a report section a run does not have — naming WHY, never only "not found".

    One absence has four causes, and a consumer renders each differently: the run is unknown; it
    was started without reports; it has produced none YET — still running, or it ended before
    its report phase, which look the same from here (§44); or it produced others but not this
    one, because its pipeline does not write the section or its outcome left nothing to write.
    All four are read from the run's index row, which already records `reporting` and the
    artifacts the run persisted — no directory is walked to answer.

    Args:
        run_id: The run asked for
        section: The report section's route name

    Returns:
        The 404 to raise, with one error code per cause
    """
    run = next((info for info in ReportStore().list_runs() if info.run_id == run_id), None)
    if run is None:
        return api_error(RUN_NOT_FOUND, run_id=run_id)
    if run.reporting == RunReporting.NONE:
        return api_error(REPORTS_NOT_COMMISSIONED, run_id=run_id)
    if not run.artifacts:
        return api_error(RUN_NOT_COMPLETED, run_id=run_id)
    return api_error(ARTIFACT_NOT_PRODUCED, run_id=run_id,
                     artifact_count=len(run.artifacts), section=section)


@router.get('/reports/runs', response_model=RunListResponse,
            openapi_extra=describes('runs'))
def list_runs(request: Request) -> RunListResponse:
    """
    Every indexed run, newest first, each with what the run-results ledger recorded it did.

    Every run is here, whether or not it produced a report: a run with no artifacts exists as
    logs only, and `artifacts` being empty beside `reporting` is what separates a run that died
    before its report phase from one that was never commissioned to write any. A run that records
    state frames also says whether it still records (#611) — the only thing that tells a running
    session from one that died, since neither has reached the ledger.

    Args:
        request: The request, for the thresholds and the runs already read as ended

    Returns:
        The RunListResponse (empty list when nothing has been indexed yet)
    """
    store = ReportStore()
    runs: list[RunInfo] = store.list_runs_with_results()
    served_at = datetime.now(timezone.utc)
    runs = [run.model_copy(update={'recording': _recording_of_row(store, run, request, served_at)})
            if _STATE_FRAMES_NAME in run.stream_files else run
            for run in runs]
    return RunListResponse(runs=runs, count=len(runs))


def _recording_of_row(store: ReportStore, run: RunInfo, request: Request,
                      served_at: datetime) -> Optional[RecordingState]:
    """
    Whether a run that records state frames still records, for its row in the run list.

    The verdict comes from the stream alone, never from the ledger: each closed day books its own
    row there as it closes (#476), so a ledger row does not mean the session ended. An ended
    recording cannot change — the stream's last line stays its end frame — so a run read as ended
    is remembered and not read again; a running, a dead and a hanging session are read on every
    call.

    Args:
        store: The report store
        run: The run's row
        request: The request, for the thresholds and the runs already read as ended
        served_at: The moment of the answer, on the wall clock

    Returns:
        The verdict, or None when the stream holds no frame yet or cannot be read
    """
    ended_runs = request.app.state.ended_recordings
    if run.run_id in ended_runs:
        return RecordingState.ENDED
    try:
        ends = store.get_state_frame_ends(run.run_id)
    except ReportArtifactUnreadableError:
        # A damaged stream costs its row the verdict, never the list; the route names the cause
        return None
    recording = recording_of(ends, run, request.app.state.state_frames_thresholds, served_at)
    if recording == RecordingState.ENDED:
        ended_runs.add(run.run_id)
    return recording


@router.get('/reports/runs/{run_id}/trade-history', response_model=TradeHistoryReport,
            openapi_extra=describes('trade-history'))
def get_trade_history(
    run_id: str,
    symbol: Optional[str] = Query(None, description='Filter by symbol'),
    close_reason: Optional[str] = Query(
        None, description="Filter by close reason ('sl_triggered', 'tp_triggered', ...)"),
    start: Optional[str] = Query(None, description='ISO-8601 UTC; entry_time lower bound'),
    end: Optional[str] = Query(None, description='ISO-8601 UTC; entry_time upper bound'),
) -> TradeHistoryReport:
    """
    Trade-history report for a run, filtered by the query parameters.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index
        symbol / close_reason / start / end: Optional filters

    Returns:
        The filtered TradeHistoryReport (404 if the run has no trade-history artifact)
    """
    report = ReportStore().get_trade_history(
        run_id,
        symbol=symbol,
        close_reason=close_reason,
        start=parse_iso_query(start, 'start'),
        end=parse_iso_query(end, 'end'),
    )
    if report is None:
        raise _missing_artifact(run_id, 'trade-history')
    return report


@router.get('/reports/runs/{run_id}/order-history', response_model=OrderHistoryReport,
            openapi_extra=describes('order-history'))
def get_order_history(
    run_id: str,
    symbol: Optional[str] = Query(None, description='Filter by symbol'),
    status: Optional[str] = Query(
        None, description="Filter by order status ('executed', 'rejected', ...)"),
) -> OrderHistoryReport:
    """
    Order-history report for a run, filtered by the query parameters.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index
        symbol / status: Optional filters

    Returns:
        The filtered OrderHistoryReport (404 if the run has no order-history artifact)
    """
    report = ReportStore().get_order_history(run_id, symbol=symbol, status=status)
    if report is None:
        raise _missing_artifact(run_id, 'order-history')
    return report


@router.get('/reports/runs/{run_id}/order-events', response_model=OrderEventsReport,
            openapi_extra=describes('order-events'))
def get_order_events(
    run_id: str,
    scenario_name: Optional[str] = Query(None, description='Keep only this unit'),
    order_id: Optional[str] = Query(
        None, description="Keep only events with this order id — a position's open and its "
                          'closes share one'),
) -> OrderEventsReport:
    """
    The run's order-event stream — every order transition, optionally narrowed (#362).

    Served while a run is still going: a live session writes its stream from its first order.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index
        scenario_name / order_id: Optional filters

    Returns:
        The OrderEventsReport (404 if the run has no stream, 409 if it cannot be read)
    """
    report = ReportStore().get_order_events(
        run_id, scenario_name=scenario_name, order_id=order_id)
    if report is None:
        raise _missing_artifact(run_id, 'order-events')
    return report


@router.get('/reports/runs/{run_id}/state-frames/latest', response_model=LatestStateFramesResponse,
            openapi_extra=describes('state-frames'))
def get_latest_state_frames(run_id: str, request: Request) -> LatestStateFramesResponse:
    """
    The latest state frame of each unit of a run, its age, and whether the session still records
    (#611) — the check-in on a running session, read from the stream's two ends while it is written.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index
        request: The request, for the thresholds the application read at its start

    Returns:
        The LatestStateFramesResponse (404 naming why there is no frame, 409 if the stream or the
        end classification cannot be read)
    """
    store = ReportStore()
    run = next((info for info in store.list_runs() if info.run_id == run_id), None)
    if run is None:
        raise api_error(RUN_NOT_FOUND, run_id=run_id)
    ends = store.get_state_frame_ends(run_id)
    if ends is None:
        raise api_error(STATE_FRAMES_NOT_RECORDED, run_id=run_id)
    if ends.last is None:
        raise api_error(STATE_FRAME_NOT_WRITTEN_YET, run_id=run_id)
    outcome = None
    if ends.last.written_for == StateFrameCause.SHUTDOWN:
        # The end classification is written by the report phase, seconds after the last frame
        report = store.get(run_id, WARNINGS_ERRORS_ARTIFACT)
        outcome = report.outcome if report is not None else None
    return describe_latest_state_frames(
        ends, run, outcome, request.app.state.state_frames_thresholds, datetime.now(timezone.utc))


@router.get(f'/reports/runs/{{run_id}}/{UNIT_RECORDED_STREAMS_ROUTE}',
            response_model=UnitRecordedStreams, openapi_extra=describes('recorded-streams'))
def get_unit_recorded_streams(run_id: str, unit_name: str,
                              request: Request) -> UnitRecordedStreams:
    """
    A unit's timeline (#580): every stream it records, with its record count and the time of its
    first and latest record, and whether the session still records — made to be asked every second
    or two while a session runs. A unit is a session, or one scenario of a backtest (#579).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index
        unit_name: The unit, as the run records it
        request: The request, for the thresholds the application read at its start

    Returns:
        The UnitRecordedStreams (404 naming why there is none, 409 if a stream cannot be read)
    """
    store = ReportStore()
    run = next((info for info in store.list_runs() if info.run_id == run_id), None)
    if run is None:
        raise api_error(RUN_NOT_FOUND, run_id=run_id)
    scenario = _recorded_scenario(store, run, unit_name)
    frames = store.get_state_frame_overview(run_id, scenario)
    series = [(worker, store.get_indicator_series_overview(run_id, worker, scenario))
              for worker in store.get_indicator_series_workers(run_id, scenario)]
    series = [(worker, overview) for worker, overview in series if overview is not None]
    if frames is None and not series:
        raise api_error(STREAMS_NOT_RECORDED, run_id=run_id)
    _require_unit(run_id, unit_name, _recorded_unit(
        frames.ends.unit_name if frames is not None else None,
        [overview.header for _, overview in series]))
    return describe_unit_recorded_streams(
        frames, series, unit_name, run, request.app.state.state_frames_thresholds,
        datetime.now(timezone.utc))


@router.get(f'/reports/runs/{{run_id}}/{UNIT_RECORDED_STREAMS_WINDOW_ROUTE}',
            response_model=RecordedStreamsWindow, openapi_extra=describes('recorded-streams'))
def get_unit_recorded_streams_window(
    run_id: str,
    unit_name: str,
    window_from: Optional[str] = Query(None, alias='from'),
    window_to: Optional[str] = Query(None, alias='to'),
    limit: int = Query(MAX_WINDOW_RECORDS),
) -> RecordedStreamsWindow:
    """
    A unit's records within a time window [from, to) on each record's own time, oldest first, at
    most `limit` of them unless one millisecond holds more (#580). `from` left out starts with the
    stream, `to` left out ends after its newest record; a page never ends inside a millisecond, and
    `next_from` says where the rest begins when the page left some out.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index
        unit_name: The unit, as the run records it
        window_from: The window's first instant (ISO-8601, UTC when no offset is written)
        window_to: Its first instant no longer read
        limit: The most records served, from 1 to the ceiling — refused outside it, never clamped

    Returns:
        The RecordedStreamsWindow (400 for a refused parameter, 404 naming why there is none, 409
        if a stream cannot be read)
    """
    if limit < 1 or limit > MAX_WINDOW_RECORDS:
        raise api_error(INVALID_LIMIT, maximum=MAX_WINDOW_RECORDS, limit=limit)
    since_at = parse_iso_query(window_from, 'from')
    until_at = parse_iso_query(window_to, 'to')
    since = ensure_utc_aware(since_at) if since_at is not None else None
    until = ensure_utc_aware(until_at) if until_at is not None else None
    if since is not None and until is not None and since >= until:
        raise api_error(INVALID_RANGE)
    store = ReportStore()
    run = next((info for info in store.list_runs() if info.run_id == run_id), None)
    if run is None:
        raise api_error(RUN_NOT_FOUND, run_id=run_id)
    scenario = _recorded_scenario(store, run, unit_name)
    window = StreamTimeWindow(since=since, until=until)
    frames = store.get_state_frame_page(run_id, window, limit, scenario)
    series = [(worker, store.get_indicator_series_page(run_id, worker, window, limit, scenario))
              for worker in store.get_indicator_series_workers(run_id, scenario)]
    series = [(worker, page) for worker, page in series if page is not None]
    if frames is None and not series:
        raise api_error(STREAMS_NOT_RECORDED, run_id=run_id)
    _require_unit(run_id, unit_name, _recorded_unit(
        frames.unit_name if frames is not None else None, [page.header for _, page in series]))
    return describe_recorded_streams_window(
        frames, series, run_id, unit_name, since, until, limit, datetime.now(timezone.utc))


def _recorded_scenario(store: ReportStore, run: RunInfo, unit_name: str) -> Optional[str]:
    """
    The scenario a backtest's unit is, once it is known to have recorded a stream (#579). The name
    is held against the names the run's own files carry before any path is built from it.

    A scenario the run declared and that recorded nothing is a unit without a stream — for good
    where it asked for none, for the moment where its turn has not come yet. A run from before the
    windows were recorded declares no unit; where it recorded no stream either, nothing speaks
    against the name.

    Args:
        store: The report store
        run: The run's row in the run list
        unit_name: The unit asked for

    Returns:
        The scenario, or None for a session, whose streams name their unit themselves
    """
    if run.group != RUN_TYPE_SIMULATION:
        return None
    recorded = store.get_recorded_scenarios(run.run_id)
    if unit_name in recorded:
        return unit_name
    declared = [window.unit_name for window in run.data_windows or []]
    if unit_name in declared or not (declared or recorded):
        raise api_error(STREAMS_NOT_RECORDED, run_id=run.run_id)
    raise api_error(UNIT_NOT_FOUND, run_id=run.run_id, unit_name=unit_name)


def _recorded_unit(frames_unit: Optional[str],
                   series_headers: List[Optional[IndicatorSeriesStreamHeader]]) -> Optional[str]:
    """
    The unit a run's streams name — its state frames' first, else an indicator series'.

    Args:
        frames_unit: The unit the state frames name, None when there are none or no header yet
        series_headers: The indicator series streams' headers, None where not yet written

    Returns:
        The unit, or None when no stream has written its header yet
    """
    if frames_unit is not None:
        return frames_unit
    return next((header.unit_name for header in series_headers if header is not None), None)


def _require_unit(run_id: str, unit_name: str, recorded_unit: Optional[str]) -> None:
    """
    Refuse a unit the run does not record.

    Args:
        run_id: The run
        unit_name: The unit asked for
        recorded_unit: The unit the run's stream names, None before its header was written

    Returns:
        Nothing; raises the 404 that names why
    """
    if recorded_unit is None:
        raise api_error(STATE_FRAME_NOT_WRITTEN_YET, run_id=run_id)
    if recorded_unit != unit_name:
        raise api_error(UNIT_NOT_FOUND, run_id=run_id, unit_name=unit_name)


@router.get('/reports/runs/{run_id}/portfolio', response_model=PortfolioReport,
            openapi_extra=describes('portfolio'))
def get_portfolio(run_id: str) -> PortfolioReport:
    """
    Portfolio headline report for a run (per-unit rows + per-currency aggregates).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The PortfolioReport (404 if the run has no portfolio artifact)
    """
    report = ReportStore().get(run_id, PORTFOLIO_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'portfolio')
    return report


@router.get('/reports/runs/{run_id}/execution-stats', response_model=ExecutionStatsReport,
            openapi_extra=describes('execution-stats'))
def get_execution_stats(run_id: str) -> ExecutionStatsReport:
    """
    Execution-stats report for a run (per-unit order counts + summed totals).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The ExecutionStatsReport (404 if the run has no execution-stats artifact)
    """
    report = ReportStore().get(run_id, EXECUTION_STATS_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'execution-stats')
    return report


@router.get('/reports/runs/{run_id}/pending-orders', response_model=PendingOrdersReport,
            openapi_extra=describes('pending-orders'))
def get_pending_orders(run_id: str) -> PendingOrdersReport:
    """
    Pending-orders report for a run (per-unit lifecycle + latency + active orders).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The PendingOrdersReport (404 if the run has no pending-orders artifact)
    """
    report = ReportStore().get(run_id, PENDING_ORDERS_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'pending-orders')
    return report


@router.get('/reports/runs/{run_id}/scenario-details', response_model=ScenarioDetailsReport,
            openapi_extra=describes('scenario-details'))
def get_scenario_details(run_id: str) -> ScenarioDetailsReport:
    """
    Scenario-details report for a run (per-scenario execution + signal metadata, sim-only).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The ScenarioDetailsReport (404 if the run has no scenario-details artifact)
    """
    report = ReportStore().get(run_id, SCENARIO_DETAILS_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'scenario-details')
    return report


@router.get('/reports/runs/{run_id}/run-summary', response_model=RunSummary,
            openapi_extra=describes('run-summary'))
def get_run_summary(run_id: str) -> RunSummary:
    """
    Cross-section KPI summary for a run (per-currency KPIs + global order counts).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The RunSummary (404 if the run has no run-summary artifact)
    """
    report = ReportStore().get(run_id, RUN_SUMMARY_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'run-summary')
    return report


@router.get('/reports/runs/{run_id}/worker-decision', response_model=WorkerDecisionReport,
            openapi_extra=describes('worker-decision'))
def get_worker_decision(run_id: str) -> WorkerDecisionReport:
    """
    Worker/decision report for a run (per-unit worker + decision performance, unified).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The WorkerDecisionReport (404 if the run has no worker-decision artifact)
    """
    report = ReportStore().get(run_id, WORKER_DECISION_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'worker-decision')
    return report


@router.get('/reports/runs/{run_id}/profiling', response_model=ProfilingReport,
            openapi_extra=describes('profiling'))
def get_profiling(run_id: str) -> ProfilingReport:
    """
    Profiling report for a run (per-scenario operation timing + inter-tick + clipping + warmup, sim-only).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The ProfilingReport (404 if the run has no profiling artifact)
    """
    report = ReportStore().get(run_id, PROFILING_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'profiling')
    return report


@router.get('/reports/runs/{run_id}/aggregated-portfolio', response_model=AggregatedPortfolioReport,
            openapi_extra=describes('aggregated-portfolio'))
def get_aggregated_portfolio(run_id: str) -> AggregatedPortfolioReport:
    """
    Aggregated per-currency portfolio report for a run (the rich detail view, sim).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The AggregatedPortfolioReport (404 if the run has no aggregated-portfolio artifact)
    """
    report = ReportStore().get(run_id, AGGREGATED_PORTFOLIO_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'aggregated-portfolio')
    return report


@router.get('/reports/runs/{run_id}/warnings-errors', response_model=WarningsErrorsReport,
            openapi_extra=describes('warnings-errors'))
def get_warnings_errors(run_id: str) -> WarningsErrorsReport:
    """
    Warnings & errors report for a run (tiered warnings + per-unit errors + outcome, both pipelines).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The WarningsErrorsReport (404 if the run has no warnings-errors artifact)
    """
    report = ReportStore().get(run_id, WARNINGS_ERRORS_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'warnings-errors')
    return report


@router.get('/reports/runs/{run_id}/broker', response_model=BrokerReport,
            openapi_extra=describes('broker'))
def get_broker(run_id: str) -> BrokerReport:
    """
    Broker-configuration report for a run (per-broker spec + scenarios + symbols, sim-only).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The BrokerReport (404 if the run has no broker artifact)
    """
    report = ReportStore().get(run_id, BROKER_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'broker')
    return report


@router.get('/reports/runs/{run_id}/signal', response_model=SignalReport,
            openapi_extra=describes('signal'))
def get_signal(run_id: str) -> SignalReport:
    """
    Signal-configuration report for a run (#433): per-source provenance + the run's
    decision basis (fresh / stale / blind ticks per scenario).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The SignalReport (404 if the run has no signal artifact)
    """
    report = ReportStore().get(run_id, SIGNAL_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'signal')
    return report


@router.get('/reports/runs/{run_id}/feed-stability', response_model=FeedStabilityReport,
            openapi_extra=describes('feed-stability'))
def get_feed_stability(run_id: str) -> FeedStabilityReport:
    """
    Feed-stability report for a run (#451): the observed disturbance episodes per source
    across both staleness domains (tick stream + signal sources).

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The FeedStabilityReport (404 if the run has no feed-stability artifact)
    """
    report = ReportStore().get(run_id, FEED_STABILITY_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'feed-stability')
    return report


@router.get('/reports/runs/{run_id}/booking-periods', response_model=BookingPeriodsReport,
            openapi_extra=describes('booking-periods'))
def get_booking_periods(run_id: str) -> BookingPeriodsReport:
    """
    The run's ledger entries (#537): one summary per booking period, and whether they add up.

    Served from the stored artifact rather than rebuilt from the ledger, and the reconciliation
    is the reason. It compares the periods against the figure the run reports by its own
    independent path, and that second figure exists only while the run does — recomputed from
    the ledger the check would be `sum(rows) - sum(rows)`, i.e. a control total that holds by
    construction and can never fail.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The BookingPeriodsReport (404 if the run has no booking-periods artifact — every run
        from before the artifact existed, which is the same semantics as any other section)
    """
    report = ReportStore().get(run_id, BOOKING_PERIODS_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'booking-periods')
    return report


@router.get('/reports/runs/{run_id}/venue-account', response_model=VenueAccountReport,
            openapi_extra=describes('venue-account'))
def get_venue_account(run_id: str) -> VenueAccountReport:
    """
    The venue's account per live session (#362): what it held at the start and the end, and
    what the reconciliation recorded in between. AutoTrader only.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The VenueAccountReport (404 if the run has no venue-account artifact — every backtest,
        and every session that asked its venue nothing; 409 if it cannot be read)
    """
    report = ReportStore().get(run_id, VENUE_ACCOUNT_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'venue-account')
    return report


@router.get('/reports/runs/{run_id}/venue-api-performance',
            response_model=VenueApiPerformanceReport,
            openapi_extra=describes('venue-api-performance'))
def get_venue_api_performance(run_id: str) -> VenueApiPerformanceReport:
    """
    How the venue's REST API answered a live session, per endpoint (#631): its calls, latency,
    slow calls and failed calls, with the session's totals. AutoTrader only.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The VenueApiPerformanceReport (404 if the run has none — every backtest, and every session
        that ran no API monitor; 409 if it cannot be read)
    """
    report = ReportStore().get(run_id, VENUE_API_PERFORMANCE_ARTIFACT)
    if report is None:
        raise _missing_artifact(run_id, 'venue-api-performance')
    return report



@router.get('/reports/runs/{run_id}/config', response_model=RunConfigSnapshot,
            openapi_extra=describes('config'))
def get_run_config(run_id: str) -> RunConfigSnapshot:
    """
    The configuration a run was commissioned with.

    The run index already carries two POINTERS — the snapshot's file name and its content id —
    and a reader who sees a change mark between two sessions of a deployment cannot ask what
    changed, because nothing served what they point at. This is that route.

    Two 404s, deliberately distinguished: `run_not_found` when the identity is unknown, and
    `config_snapshot_missing` when the run is known but its configuration cannot be resolved. Both
    pipelines register the configuration BEFORE the header names its id, so the second means a run
    older than the run-config store, or one whose registration failed — never fatal, so that run
    went ahead without a content id. An ordinary state, and reading it as "unknown run" would send
    a consumer looking for the wrong fault.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The snapshot, parsed, with the name and content id the index attributes to this run (409 if
        the frozen copy is damaged)
    """
    snapshot = ReportStore().get_config_snapshot(run_id)
    if snapshot is None:
        known = any(r.run_id == run_id for r in ReportStore().list_runs())
        if not known:
            raise api_error(RUN_NOT_FOUND, run_id=run_id)
        raise api_error(CONFIG_SNAPSHOT_MISSING, run_id=run_id)
    return snapshot


@router.get('/reports/runs/{run_id}/rendered-config', response_model=RunRenderedConfig,
            openapi_extra=describes('rendered-config'))
def get_run_rendered_config(run_id: str) -> RunRenderedConfig:
    """
    The configuration a run ran with, and which configuration layer set each value (#674).

    `/config` serves the file the run was given; this route serves what came of it once every layer
    was merged and every default filled.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The RunRenderedConfig, its layers null where the run recorded none (404 if the run is
        unknown, its header file is missing or it has no rendered configuration on record; 409 if
        its header or a document cannot be read)
    """
    try:
        rendered = ReportStore().get_rendered_config(run_id)
    except FileNotFoundError as e:
        raise api_error(RUN_HEADER_MISSING, run_id=run_id) from e
    except RenderedConfigMissingError as e:
        raise api_error(RENDERED_CONFIG_MISSING, run_id=run_id) from e
    if rendered is None:
        raise api_error(RUN_NOT_FOUND, run_id=run_id)
    return rendered


@router.get('/reports/runs/{run_id}/header', response_model=RunHeader,
            openapi_extra=describes('run-header'))
def get_run_header(run_id: str) -> RunHeader:
    """
    A run's header: what the run is, who started it and which code ran (#582).

    Written once, at the run's start, so it answers before the run has reported anything. Served
    with every path relative to its repository — the record names paths as the machine saw them,
    and a directory layout does not leave the machine.

    Args:
        run_id: The run's id (<timestamp>_<hash>), resolved through the run index

    Returns:
        The RunHeader (404 if the run is unknown or its header file is missing, 409 if the
        header no longer matches its model)
    """
    try:
        header = ReportStore().get_run_header(run_id)
    except FileNotFoundError as e:
        raise api_error(RUN_HEADER_MISSING, run_id=run_id) from e
    if header is None:
        raise api_error(RUN_NOT_FOUND, run_id=run_id)
    return header
