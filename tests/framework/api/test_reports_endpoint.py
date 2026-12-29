"""
Reports API Endpoint Tests (#391).

Drives the trade-history endpoint through the FastAPI TestClient against a fixture
run artifact in a temporary logs tree (the inline ReportStore is patched to that
root). Covers the happy path, parameter filtering, the not-found and invalid-input
contracts — no simulation or live run required.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from python.api.api_app import create_app
from python.framework.constants.run_layout_constants import (
    IO_SUBDIR,
    ORDER_EVENTS_FILE,
    RUN_TYPE_AUTOTRADER,
    RUN_TYPE_SIMULATION,
)
from python.framework.logging.global_logger import GlobalLogger
from python.framework.reporting.builders.venue_api_performance_report_builder import (
    build_venue_api_performance_report,
)
from python.framework.reporting.io.artifact_specs import (
    AGGREGATED_PORTFOLIO_ARTIFACT,
    BOOKING_PERIODS_ARTIFACT,
    BROKER_ARTIFACT,
    EXECUTION_STATS_ARTIFACT,
    FEED_STABILITY_ARTIFACT,
    ORDER_HISTORY_ARTIFACT,
    PENDING_ORDERS_ARTIFACT,
    PORTFOLIO_ARTIFACT,
    RUN_SUMMARY_ARTIFACT,
    SCENARIO_DETAILS_ARTIFACT,
    SIGNAL_ARTIFACT,
    TRADE_HISTORY_ARTIFACT,
    VENUE_ACCOUNT_ARTIFACT,
    VENUE_API_PERFORMANCE_ARTIFACT,
    WARNINGS_ERRORS_ARTIFACT,
)
from python.framework.reporting.io.order_event_stream_io import write_order_event_stream
from python.framework.reporting.io.report_artifact_io import write_artifact
from python.framework.reporting.store.report_store import ReportStore
from python.framework.reporting.store.run_index import RunIndex
from python.framework.types.api.report_types import (
    ActiveOrderRow,
    AggregatedPortfolioCurrency,
    AggregatedPortfolioReport,
    AggregatedPortfolioRow,
    BookingPeriodRow,
    BookingPeriodsReport,
    BrokerInfoRow,
    BrokerReport,
    BrokerSymbolRow,
    DataWindow,
    ExecutionStatsReport,
    ExecutionStatsRow,
    ExecutionStatsTotals,
    FeedStabilityEpisodeRow,
    FeedStabilityReport,
    FeedStabilitySourceRow,
    FeeSourceFills,
    OrderHistoryReport,
    OrderHistoryRow,
    PendingOrdersReport,
    PendingOrdersUnitRow,
    PortfolioAggregateRow,
    PortfolioReport,
    PortfolioUnitRow,
    ReconcileDivergenceRow,
    RunHeader,
    RunReporting,
    RunSummary,
    RunSummaryCurrency,
    ScenarioDetailsReport,
    ScenarioDetailsRow,
    SignalReport,
    SignalSourceRow,
    SignalUsageRow,
    TradeAnalytics,
    TradeHistoryReport,
    TradeHistoryRow,
    UnitErrorRow,
    VenueAccountReport,
    VenueAccountRow,
    VenueSnapshotRow,
    WarningRow,
    WarningsErrorsOutcome,
    WarningsErrorsReport,
)
from python.framework.types.config_types.file_logging_config_types import RunLogPaths
from python.framework.types.live_types.api_perf_types import ApiEndpointStats, ApiPerfSnapshot
from python.framework.types.live_types.broker_truth_types import (
    BrokerTruthPart,
    BrokerTruthReadReason,
    BrokerTruthRecord,
    BrokerTruthSnapshot,
)
from python.framework.types.live_types.reconciliation_types import ReconcileState
from python.framework.types.run_kind_types import OrdersTo, TicksFrom
from python.framework.types.trading_env_types.broker_types import FeeSource
from python.framework.types.trading_env_types.order_event_types import (
    OrderEvent,
    OrderEventType,
    OrderOperation,
)
from tests.shared.order_event_test_stream import open_test_order_event_writer

# Every report artifact names its run (#475); the value is opaque to these tests.
_RUN_ID = '20260830_120000_a1b2c3d4'

_ZERO_ANALYTICS = TradeAnalytics(
    expectancy=0.0, avg_win_r=0.0, avg_loss_r=0.0, r_trade_count=0,
    avg_mae_winners=0.0, avg_mae_losers=0.0, avg_mfe_losers=0.0)

_RUN = '20260615_120000_aaaaaaaa'
_URL = f'/api/v1/reports/runs/{_RUN}/trade-history'
_ORDER_URL = f'/api/v1/reports/runs/{_RUN}/order-history'
_PORTFOLIO_URL = f'/api/v1/reports/runs/{_RUN}/portfolio'
_EXEC_URL = f'/api/v1/reports/runs/{_RUN}/execution-stats'
_PENDING_URL = f'/api/v1/reports/runs/{_RUN}/pending-orders'
_SCENARIO_URL = f'/api/v1/reports/runs/{_RUN}/scenario-details'
_RUNSUMMARY_URL = f'/api/v1/reports/runs/{_RUN}/run-summary'
_BROKER_URL = f'/api/v1/reports/runs/{_RUN}/broker'
_SIGNAL_URL = f'/api/v1/reports/runs/{_RUN}/signal'
_FEED_STABILITY_URL = f'/api/v1/reports/runs/{_RUN}/feed-stability'
_WARNINGS_URL = f'/api/v1/reports/runs/{_RUN}/warnings-errors'
_AGG_URL = f'/api/v1/reports/runs/{_RUN}/aggregated-portfolio'
_BOOKING_URL = f'/api/v1/reports/runs/{_RUN}/booking-periods'


def _report() -> TradeHistoryReport:
    rows = [
        TradeHistoryRow(
            position_id='p1', symbol='EURUSD', direction='long', lots=0.1,
            entry_price=1.10, entry_time='2025-10-13T08:00:00+00:00',
            exit_price=1.11, exit_time='2025-10-13T08:10:00+00:00', duration_s=600.0,
            close_reason='tp_triggered', gross_pnl=1.0, total_fees=0.2, net_pnl=0.8),
        TradeHistoryRow(
            position_id='p2', symbol='GBPUSD', direction='short', lots=0.1,
            entry_price=1.33, entry_time='2025-10-13T09:00:00+00:00',
            exit_price=1.32, exit_time='2025-10-13T09:10:00+00:00', duration_s=600.0,
            close_reason='sl_triggered', gross_pnl=-1.0, total_fees=0.2, net_pnl=-1.2),
    ]
    return TradeHistoryReport(run_id=_RUN_ID, 
        trades=rows, count=2, symbols=['EURUSD', 'GBPUSD'], analytics=[_ZERO_ANALYTICS])


def _order_report() -> OrderHistoryReport:
    rows = [
        OrderHistoryRow(
            order_id='o1', position_id='p1', symbol='EURUSD', direction='long',
            action='open', status='executed', requested_lots=0.1, executed_lots=0.1,
            executed_price=1.10, event_time='2025-10-13T08:00:00+00:00',
            commission=0.2, fee_source='venue'),
        OrderHistoryRow(
            order_id='o2', symbol='GBPUSD', direction='short',
            action='open', status='rejected', requested_lots=0.5,
            event_time='2025-10-13T08:05:00+00:00', commission=0.0,
            rejection_reason='insufficient_margin',
            rejection_message='not enough margin'),
    ]
    return OrderHistoryReport(run_id=_RUN_ID, orders=rows, count=2, symbols=['EURUSD', 'GBPUSD'])


def _fee_split() -> Dict[FeeSource, FeeSourceFills]:
    """
    Twelve fills at the venue's figure, one at our estimate (#508).

    Returns:
        The split, keyed by fee source
    """
    return {FeeSource.VENUE: FeeSourceFills(fill_count=12, fill_fees=0.4532),
            FeeSource.ESTIMATE: FeeSourceFills(fill_count=1, fill_fees=0.0412)}


def _portfolio_report() -> PortfolioReport:
    unit = PortfolioUnitRow(
        name='s1', symbol='EURUSD', currency='USD', total_trades=10, winning_trades=6,
        losing_trades=4, win_rate=0.6, profit_factor=2.5, total_profit=100.0,
        total_loss=40.0, net_profit=60.0, account_max_drawdown=12.0, total_fees=5.0,
        fill_fees_by_source=_fee_split())
    agg = PortfolioAggregateRow(
        currency='USD', unit_count=1, total_trades=10, winning_trades=6, losing_trades=4,
        win_rate=0.6, profit_factor=2.5, total_profit=100.0, total_loss=40.0,
        net_profit=60.0, account_max_drawdown=12.0, total_fees=5.0,
        fill_fees_by_source=_fee_split())
    return PortfolioReport(run_id=_RUN_ID, units=[unit], aggregates=[agg])


def _execution_stats_report() -> ExecutionStatsReport:
    unit = ExecutionStatsRow(
        name='s1', symbol='EURUSD', orders_submitted=5, orders_adopted=0, orders_executed=4,
        orders_denied=0,
        orders_rejected=1, orders_cancelled=0, orders_expired=0, orders_undelivered=0,
        orders_unaccounted=0, sl_tp_triggered=2)
    totals = ExecutionStatsTotals(
        orders_submitted=5, orders_executed=4, orders_rejected=1, sl_tp_triggered=2)
    return ExecutionStatsReport(run_id=_RUN_ID, units=[unit], totals=totals)


def _pending_orders_report() -> PendingOrdersReport:
    unit = PendingOrdersUnitRow(
        name='s1', symbol='EURUSD', total_submitted=3, total_accepted=2, total_expired=1,
        avg_in_flight_ms=42.0, min_in_flight_ms=21.0, max_in_flight_ms=60.0,
        active_limit_orders=[ActiveOrderRow(
            order_id='L1', order_type='limit', direction='long', lots=0.1,
            entry_price=1.10, stop_loss=1.09, take_profit=1.11)])
    return PendingOrdersReport(run_id=_RUN_ID, units=[unit])


def _scenario_details_report() -> ScenarioDetailsReport:
    return ScenarioDetailsReport(run_id=_RUN_ID, units=[
        ScenarioDetailsRow(
            name='s1', symbol='EURUSD', data_broker_type='mt5', status='success',
            ticks_processed=15000, buy_signals=296, worker_count=2),
        ScenarioDetailsRow(
            name='bad', symbol='BTCUSD', status='failed', error_type='ValidationError'),
    ])


def _run_summary() -> RunSummary:
    return RunSummary(run_id=_RUN_ID, 
        currencies=[RunSummaryCurrency(
            currency='USD', net_pnl=60.0, profit_factor=2.5, win_rate=0.6, account_max_drawdown=12.0,
            total_fees=5.0, total_trades=10, winning_trades=6, losing_trades=4,
            expectancy=0.5, avg_win_r=2.0, avg_loss_r=-1.0, r_trade_count=4)],
        orders_submitted=5, orders_executed=4, orders_rejected=1, sl_tp_triggered=2, unit_count=1)


def _broker_report() -> BrokerReport:
    return BrokerReport(run_id=_RUN_ID, units=[BrokerInfoRow(
        broker_type='kraken_spot', market_type='crypto', company='Kraken',
        config_hash='abcd1234', scenarios=['btc_run'],
        symbols=[BrokerSymbolRow(symbol='BTCUSD', base_currency='BTC', quote_currency='USD')])])


def _signal_report() -> SignalReport:
    return SignalReport(run_id=_RUN_ID, units=[SignalSourceRow(
        source='crypto_sentiment_mock', data_nature='synthetic',
        config_fingerprint='mock-1e9e9fc4', cadence_seconds=597.0, snapshot_count=1091,
        trigger_reasons={'scheduled': 1008, 'breaking': 83},
        usages=[SignalUsageRow(
            scenario='btc_run', symbol='BTCUSD', coverage_ratio=1.0,
            fresh_ticks=900, stale_ticks=100, blind_ticks=0, fresh_ratio=0.9)])])


def _feed_stability_report() -> FeedStabilityReport:
    return FeedStabilityReport(run_id=_RUN_ID, 
        units=[FeedStabilitySourceRow(
            source='kraken_spot', domain='tick', stale_seconds=900.0, episode_count=1,
            disturbance_origins=['stress-injected'], fresh_ticks=900, stale_ticks=100,
            episodes=[FeedStabilityEpisodeRow(
                unit='btc_run', symbol='BTCUSD',
                stale_from='2026-04-30T06:15:00+00:00', stale_to='',
                duration_seconds=900.0, disturbance_origin='stress-injected', label='w1')])],
        episode_count=1, stale_seconds=900.0, stress_injected_count=1, source_count=1)


def _booking_periods_report() -> BookingPeriodsReport:
    # Two trading days of one unit, and they DO add up to what the run reports by its own
    # path — which is the line the table exists for.
    rows = [
        BookingPeriodRow(
            unit_name='btc_run', period_no=1, opened_at='2026-06-15T00:00:00+00:00',
            closed_at='2026-06-16T00:00:00+00:00', reason='day_boundary', currency='USD',
            trade_count=3, net_pnl=12.0, total_fees=0.6, win_rate=0.667, profit_factor=2.0,
            final_equity=10012.0, min_equity=9995.0, max_equity=10015.0, period_max_drawdown=20.0),
        BookingPeriodRow(
            unit_name='btc_run', period_no=2, opened_at='2026-06-16T00:00:00+00:00',
            closed_at='2026-06-16T09:30:00+00:00', reason='run_end', currency='USD',
            trade_count=2, net_pnl=-4.0, total_fees=0.4, win_rate=0.5, profit_factor=0.8,
            final_equity=10008.0, min_equity=10004.0, max_equity=10013.0, period_max_drawdown=9.0),
    ]
    return BookingPeriodsReport(
        run_id=_RUN_ID, periods=rows, currency='USD',
        total_net_pnl=8.0, total_fees=1.0, total_trades=5,
        run_net_pnl=8.0, run_total_trades=5, reconciles=True,
        deepest_period_drawdown=20.0, final_equity=10008.0)


def _warnings_errors_report() -> WarningsErrorsReport:
    return WarningsErrorsReport(run_id=_RUN_ID, 
        warnings=[WarningRow(tier='major', scope='run', message='DEBUG MODE')],
        errors=[UnitErrorRow(name='bad', symbol='BTCUSD', error_type='ValidationError')],
        outcome=WarningsErrorsOutcome(failed_count=1, total_units=2))


def _aggregated_portfolio_report() -> AggregatedPortfolioReport:
    headline = PortfolioAggregateRow(
        currency='USD', unit_count=1, total_trades=10, winning_trades=6, losing_trades=4,
        win_rate=0.6, profit_factor=2.5, total_profit=100.0, total_loss=40.0, net_profit=60.0,
        account_max_drawdown=12.0, total_fees=5.0,
        fill_fees_by_source={FeeSource.ESTIMATE: FeeSourceFills(fill_count=20, fill_fees=5.0)})
    return AggregatedPortfolioReport(run_id=_RUN_ID, currencies=[AggregatedPortfolioCurrency(
        currency='USD', scenario_count=1, scenario_names=['s1'],
        combined=AggregatedPortfolioRow(headline=headline, initial_balance=1000.0))])



def _run_logs(root: Path) -> RunLogPaths:
    """The two run-type roots under a tmp logs tree."""
    return RunLogPaths(simulation=root / 'simulation', autotrader=root / 'autotrader')


def _index_path(root: Path) -> Path:
    """The tmp tree's OWN index. The store resolves through it, so it has to be the tmp one."""
    return root / 'index.parquet'


def _plant_run(root: Path, run_id: str = _RUN) -> Path:
    """
    Register a run the way a real one registers itself: header first, index row with it.

    Returns:
        The run's io/ directory, created
    """
    run_dir = _run_logs(root).simulation / 'my_set' / run_id
    (run_dir / IO_SUBDIR).mkdir(parents=True)
    RunIndex(_index_path(root)).register_run(
        RunHeader(run_id=run_id, start_time=datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc),
                  run_type=RUN_TYPE_SIMULATION, run_name='my_set'), run_dir)
    return run_dir / IO_SUBDIR

@pytest.fixture
def client(tmp_path: Path):
    # Artifacts live in the run's io/ subfolder (#396 housekeeping)
    io_dir = _plant_run(tmp_path)
    write_artifact(_report(), io_dir, TRADE_HISTORY_ARTIFACT)
    write_artifact(_order_report(), io_dir, ORDER_HISTORY_ARTIFACT)
    write_artifact(_portfolio_report(), io_dir, PORTFOLIO_ARTIFACT)
    write_artifact(_execution_stats_report(), io_dir, EXECUTION_STATS_ARTIFACT)
    write_artifact(_pending_orders_report(), io_dir, PENDING_ORDERS_ARTIFACT)
    write_artifact(_scenario_details_report(), io_dir, SCENARIO_DETAILS_ARTIFACT)
    write_artifact(_run_summary(), io_dir, RUN_SUMMARY_ARTIFACT)
    write_artifact(_broker_report(), io_dir, BROKER_ARTIFACT)
    write_artifact(_signal_report(), io_dir, SIGNAL_ARTIFACT)
    write_artifact(_feed_stability_report(), io_dir, FEED_STABILITY_ARTIFACT)
    write_artifact(_warnings_errors_report(), io_dir, WARNINGS_ERRORS_ARTIFACT)
    write_artifact(_aggregated_portfolio_report(), io_dir, AGGREGATED_PORTFOLIO_ARTIFACT)
    write_artifact(_booking_periods_report(), io_dir, BOOKING_PERIODS_ARTIFACT)
    # The endpoint constructs ReportStore() inline → point it at the fixture logs root
    with patch('python.api.endpoints.reports_router.ReportStore', lambda: ReportStore(_index_path(tmp_path))):
        yield TestClient(create_app())


def test_returns_full_report(client):
    response = client.get(_URL)
    assert response.status_code == 200
    body = response.json()
    assert body['count'] == 2
    assert body['symbols'] == ['EURUSD', 'GBPUSD']


def test_filter_by_symbol(client):
    response = client.get(_URL, params={'symbol': 'GBPUSD'})
    assert response.status_code == 200
    assert response.json()['count'] == 1
    assert response.json()['trades'][0]['position_id'] == 'p2'


def test_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/trade-history')
    assert response.status_code == 404
    assert response.json()['error'] == 'run_not_found'


class TestAMissingSectionSaysWhy:
    """
    A 404 on a report route used to read `run_not_found` for every cause, although the run was
    usually right there. A consumer rendering an absent section cannot tell "this run never got
    that far" from "this run does not make that section" unless the answer says which — so it
    names one of four causes, read from the run's index row.
    """

    @staticmethod
    def _register(root: Path, run_id: str, reporting: RunReporting) -> Path:
        """
        Register one more run in the fixture's tree.

        Args:
            root: The fixture's tmp tree
            run_id: The run's identity
            reporting: Whether it was commissioned to report

        Returns:
            The run's directory
        """
        run_dir = _run_logs(root).simulation / 'my_set' / run_id
        (run_dir / IO_SUBDIR).mkdir(parents=True)
        RunIndex(_index_path(root)).register_run(
            RunHeader(run_id=run_id, start_time=datetime(2026, 6, 15, 13, 0, tzinfo=timezone.utc),
                      run_type=RUN_TYPE_SIMULATION, run_name='my_set', reporting=reporting),
            run_dir)
        return run_dir

    def test_a_run_started_without_reports_says_so(self, client, tmp_path):
        self._register(tmp_path, '20260615_130000_bbbbbbbb', RunReporting.NONE)

        response = client.get('/api/v1/reports/runs/20260615_130000_bbbbbbbb/portfolio')

        assert response.status_code == 404
        assert response.json()['error'] == 'reports_not_commissioned'

    def test_a_run_with_no_artifact_yet_is_not_completed_rather_than_unknown(
            self, client, tmp_path):
        """Still running, or it died before its report phase — the two look the same here."""
        self._register(tmp_path, '20260615_130000_cccccccc', RunReporting.EXPECTED)

        response = client.get('/api/v1/reports/runs/20260615_130000_cccccccc/run-summary')

        assert response.status_code == 404
        assert response.json()['error'] == 'run_not_completed'

    def test_a_section_the_run_did_not_produce_is_named_as_such(self, client, tmp_path):
        run_id = '20260615_130000_dddddddd'
        run_dir = self._register(tmp_path, run_id, RunReporting.EXPECTED)
        write_artifact(_portfolio_report(), run_dir / IO_SUBDIR, PORTFOLIO_ARTIFACT)
        RunIndex(_index_path(tmp_path)).record_artifacts(run_id, run_dir)

        response = client.get(f'/api/v1/reports/runs/{run_id}/scenario-details')

        assert response.status_code == 404
        body = response.json()
        assert body['error'] == 'artifact_not_produced'
        assert 'scenario-details' in body['detail']


def test_invalid_timestamp(client):
    response = client.get(_URL, params={'start': 'not-a-date'})
    assert response.status_code == 400


def test_order_history_returns_full(client):
    response = client.get(_ORDER_URL)
    assert response.status_code == 200
    assert response.json()['count'] == 2


def test_order_history_filter_by_status(client):
    response = client.get(_ORDER_URL, params={'status': 'rejected'})
    assert response.status_code == 200
    assert response.json()['count'] == 1
    assert response.json()['orders'][0]['order_id'] == 'o2'


def test_order_history_serves_where_each_commission_came_from(client):
    orders = client.get(_ORDER_URL).json()['orders']
    assert orders[0]['fee_source'] == 'venue'
    assert orders[1]['fee_source'] is None      # rejected: nothing executed


def test_order_history_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/order-history')
    assert response.status_code == 404


def test_portfolio_returns(client):
    response = client.get(_PORTFOLIO_URL)
    assert response.status_code == 200
    body = response.json()
    assert len(body['units']) == 1
    assert body['units'][0]['net_profit'] == 60.0
    assert body['aggregates'][0]['currency'] == 'USD'


def test_portfolio_serves_the_fills_by_fee_source(client):
    # Keyed by the source's name, unit and per-currency row alike (#508, contract 28)
    body = client.get(_PORTFOLIO_URL).json()
    split = {'venue': {'fill_count': 12, 'fill_fees': 0.4532},
             'estimate': {'fill_count': 1, 'fill_fees': 0.0412}}
    assert body['units'][0]['fill_fees_by_source'] == split
    assert body['aggregates'][0]['fill_fees_by_source'] == split


def test_portfolio_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/portfolio')
    assert response.status_code == 404


def test_execution_stats_returns(client):
    response = client.get(_EXEC_URL)
    assert response.status_code == 200
    body = response.json()
    assert len(body['units']) == 1
    assert body['units'][0]['sl_tp_triggered'] == 2
    assert body['totals']['orders_executed'] == 4


def test_execution_stats_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/execution-stats')
    assert response.status_code == 404


def test_pending_orders_returns(client):
    response = client.get(_PENDING_URL)
    assert response.status_code == 200
    body = response.json()
    assert len(body['units']) == 1
    assert body['units'][0]['total_submitted'] == 3
    assert body['units'][0]['active_limit_orders'][0]['order_id'] == 'L1'


def test_pending_orders_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/pending-orders')
    assert response.status_code == 404


def test_scenario_details_returns(client):
    response = client.get(_SCENARIO_URL)
    assert response.status_code == 200
    body = response.json()
    assert [u['status'] for u in body['units']] == ['success', 'failed']
    assert body['units'][0]['buy_signals'] == 296


def test_scenario_details_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/scenario-details')
    assert response.status_code == 404


def test_run_summary_returns(client):
    response = client.get(_RUNSUMMARY_URL)
    assert response.status_code == 200
    body = response.json()
    assert body['currencies'][0]['currency'] == 'USD'
    assert body['currencies'][0]['expectancy'] == 0.5
    assert body['orders_executed'] == 4 and body['unit_count'] == 1


def test_run_summary_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/run-summary')
    assert response.status_code == 404


def test_broker_returns(client):
    response = client.get(_BROKER_URL)
    assert response.status_code == 200
    body = response.json()
    assert body['units'][0]['broker_type'] == 'kraken_spot'
    assert body['units'][0]['symbols'][0]['symbol'] == 'BTCUSD'


def test_broker_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/broker')
    assert response.status_code == 404


def test_signal_returns(client):
    response = client.get(_SIGNAL_URL)
    assert response.status_code == 200
    body = response.json()
    assert body['units'][0]['source'] == 'crypto_sentiment_mock'
    assert body['units'][0]['usages'][0]['stale_ticks'] == 100


def test_signal_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/signal')
    assert response.status_code == 404


def test_feed_stability_returns(client):
    response = client.get(_FEED_STABILITY_URL)
    assert response.status_code == 200
    body = response.json()
    assert body['units'][0]['source'] == 'kraken_spot'
    assert body['units'][0]['episodes'][0]['disturbance_origin'] == 'stress-injected'
    assert body['episode_count'] == 1


def test_feed_stability_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/feed-stability')
    assert response.status_code == 404


def test_warnings_errors_returns(client):
    response = client.get(_WARNINGS_URL)
    assert response.status_code == 200
    body = response.json()
    assert body['warnings'][0]['message'] == 'DEBUG MODE'
    assert body['errors'][0]['name'] == 'bad'
    assert body['outcome']['failed_count'] == 1


def test_warnings_errors_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/warnings-errors')
    assert response.status_code == 404


def test_warnings_errors_from_an_older_schema_is_named_not_a_server_error(tmp_path):
    """
    `logged_errors` used to be a list of bare strings. An artifact written back then no longer
    validates, and a raw ValidationError would escape as an unexplained 500 for every run that
    predates the change. §27 rules out a compatibility layer, so the read path names the
    condition instead — an artifact this old is regenerated by re-running, not repaired.
    """
    io_dir = _plant_run(tmp_path)
    (io_dir / 'warnings_errors.json').write_text(
        '{"warnings": [], "errors": [{"name": "bad", "logged_errors": ["e1"]}], "outcome": {}}',
        encoding='utf-8')

    with patch('python.api.endpoints.reports_router.ReportStore',
               lambda: ReportStore(_index_path(tmp_path))):
        response = TestClient(create_app()).get(_WARNINGS_URL)

    assert response.status_code == 409
    assert response.json()['error'] == 'artifact_unreadable'
    assert 'older schema' in response.json()['detail']


def test_a_route_with_no_guard_of_its_own_answers_409_for_an_unreadable_artifact(tmp_path):
    """The handler stands behind every route that reads a stored artifact: never a 500."""
    io_dir = _plant_run(tmp_path)
    (io_dir / 'order_history.json').write_text('{"orders": "not a list"}', encoding='utf-8')

    with patch('python.api.endpoints.reports_router.ReportStore',
               lambda: ReportStore(_index_path(tmp_path))):
        response = TestClient(create_app()).get(
            _WARNINGS_URL.replace('warnings-errors', 'order-history'))

    assert response.status_code == 409
    assert response.json()['error'] == 'artifact_unreadable'
    assert 'cannot be read' in response.json()['detail']


def test_aggregated_portfolio_returns(client):
    response = client.get(_AGG_URL)
    assert response.status_code == 200
    body = response.json()
    cur = body['currencies'][0]
    assert cur['currency'] == 'USD'
    assert cur['combined']['headline']['total_trades'] == 10
    assert cur['combined']['initial_balance'] == 1000.0
    assert cur['combined']['headline']['fill_fees_by_source'] == {
        'estimate': {'fill_count': 20, 'fill_fees': 5.0}}


def test_aggregated_portfolio_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/aggregated-portfolio')
    assert response.status_code == 404


def test_booking_periods_returns_the_table(client):
    response = client.get(_BOOKING_URL)
    assert response.status_code == 200
    body = response.json()
    assert [row['period_no'] for row in body['periods']] == [1, 2]
    assert body['currency'] == 'USD'
    assert body['total_trades'] == 5


def test_booking_periods_carries_its_reconciliation(client):
    """
    The reason the report is STORED rather than rebuilt from the ledger. The check compares the
    periods against the figure the run derived by its own independent path, and that second
    figure exists only while the run does — recomputed from the ledger it would be
    `sum(rows) - sum(rows)`, a control total that holds by construction and can never fail.
    """
    body = client.get(_BOOKING_URL).json()
    assert body['reconciles'] is True
    assert body['total_net_pnl'] == body['run_net_pnl'] == 8.0
    assert body['total_net_pnl'] == sum(row['net_pnl'] for row in body['periods'])


def test_booking_periods_run_not_found(client):
    response = client.get('/api/v1/reports/runs/nope/booking-periods')
    assert response.status_code == 404


class TestTheRunListSaysWhichKindARunIs:
    """
    Contract 12: the run list carries the kind of run and the windows it covers, as the run
    recorded them — a consumer filters on them without deriving anything from a profile file.
    """

    def test_the_kind_and_the_windows_reach_the_route(self, tmp_path):
        run_dir = _run_logs(tmp_path).autotrader / 'my_profile' / _RUN
        run_dir.mkdir(parents=True)
        RunIndex(_index_path(tmp_path)).register_run(RunHeader(
            run_id=_RUN, start_time=datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc),
            run_type=RUN_TYPE_AUTOTRADER, run_name='my_profile',
            ticks_from=TicksFrom.ARCHIVE, orders_to=OrdersTo.SIMULATED,
            data_windows=[DataWindow(unit_name='my_profile', start_date='2026-08-11T00:00:00+00:00',
                                     end_date='2026-08-14T00:00:00+00:00')]), run_dir)
        with patch('python.api.endpoints.reports_router.ReportStore',
                   lambda: ReportStore(_index_path(tmp_path))):
            body = TestClient(create_app()).get('/api/v1/reports/runs').json()

        run = body['runs'][0]
        assert run['group'] == 'autotrader'
        assert (run['ticks_from'], run['orders_to']) == ('archive', 'simulated'), 'a mock session'
        assert run['data_windows'] == [{'unit_name': 'my_profile',
                                        'start_date': '2026-08-11T00:00:00+00:00',
                                        'end_date': '2026-08-14T00:00:00+00:00'}]


class TestTheOrderEventStream:
    """
    Every step in an order's life, served from the stream a run writes as it goes (#362) — so a
    run that is still going, or one that died before its report, is readable all the same.
    """

    _URL = f'/api/v1/reports/runs/{_RUN}/order-events'

    @staticmethod
    def _plant_stream(tmp_path: Path, tail: str = '') -> None:
        """
        A two-unit stream in the fixture run's io/ folder.

        Args:
            tmp_path: The fixture's tmp tree
            tail: Text appended after the last complete line — a line cut off mid-write
        """
        io_dir = _run_logs(tmp_path).simulation / 'my_set' / _RUN / IO_SUBDIR
        moment = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
        write_order_event_stream(io_dir / ORDER_EVENTS_FILE, _RUN_ID, [
            ('btc_run', [
                OrderEvent(seq=1, event_type=OrderEventType.SUBMITTED, order_id='pos_btcusd_1',
                           submitted_seq=1, event_time=moment),
                OrderEvent(seq=2, event_type=OrderEventType.ACCEPTED, order_id='pos_btcusd_1',
                           submitted_seq=1, in_flight_ms=40.0, event_time=moment),
            ]),
            ('eth_run', [
                OrderEvent(seq=1, event_type=OrderEventType.DENIED, order_id='pos_ethusd_1',
                           event_time=moment),
            ]),
        ])
        if tail:
            with open(io_dir / ORDER_EVENTS_FILE, 'a', encoding='utf-8') as handle:
                handle.write(tail)

    def test_every_step_is_served_in_stream_order_with_its_key(self, client, tmp_path):
        self._plant_stream(tmp_path)

        body = client.get(self._URL).json()

        assert [(e['scenario_name'], e['seq'], e['event_type']) for e in body['events']] == [
            ('btc_run', 1, 'submitted'), ('btc_run', 2, 'accepted'), ('eth_run', 1, 'denied')]
        assert body['count'] == 3
        assert body['keys'] == {'events': ['scenario_name', 'seq'],
                                'broker_truth': ['scenario_name', 'seq']}
        assert body['broker_truth'] == [], 'a backtest asks no venue'
        assert body['truncated_tail'] is False

    def test_the_served_names_are_the_contract(self, client, tmp_path):
        """
        The names a consumer keys on, as they arrive: each carries the qualifier that tells it
        apart from a served word with another meaning — the strategy and valuation planes, the
        profiling report's `operation`.
        """
        io_dir = _run_logs(tmp_path).simulation / 'my_set' / _RUN / IO_SUBDIR
        write_order_event_stream(io_dir / ORDER_EVENTS_FILE, _RUN_ID, [('btc_run', [
            OrderEvent(seq=1, event_type=OrderEventType.UNRESOLVED, order_id='pos_btcusd_1',
                       submitted_seq=1, lost_request=OrderOperation.MODIFY),
        ])])

        event = client.get(self._URL).json()['events'][0]

        assert (event['record_plane'], event['lost_request']) == ('bot', 'modify')
        assert 'plane' not in event and 'operation' not in event

    def test_a_live_sessions_broker_truth_is_served_beside_its_steps(self, client, tmp_path):
        """
        What the venue reported, in its own list on the same counter — and left out when the
        stream is narrowed to one order, since no such line is a step of one order.
        """
        io_dir = _run_logs(tmp_path).simulation / 'my_set' / _RUN / IO_SUBDIR
        io_dir.mkdir(parents=True, exist_ok=True)
        writer = open_test_order_event_writer(io_dir / ORDER_EVENTS_FILE, _RUN_ID, 'btc_session',
                                              GlobalLogger('ReportsEndpointTest'))
        writer.write_broker_truth(BrokerTruthRecord(
            seq=1, read_reason=BrokerTruthReadReason.SESSION_START,
            snapshot=BrokerTruthSnapshot(venue_orders=[], venue_balances={'USD': 812.4})))
        writer(OrderEvent(seq=2, event_type=OrderEventType.SUBMITTED, order_id='pos_btcusd_1',
                          submitted_seq=2))
        writer.close()

        body = client.get(self._URL).json()
        by_order = client.get(self._URL, params={'order_id': 'pos_btcusd_1'}).json()

        assert [(t['seq'], t['read_reason'], t['venue_balances'], t['record_plane'])
                for t in body['broker_truth']] == [(1, 'session_start', {'USD': 812.4},
                                                    'broker_truth')]
        assert [e['seq'] for e in body['events']] == [2]
        assert by_order['broker_truth'] == [] and [e['seq'] for e in by_order['events']] == [2]

    def test_it_narrows_to_one_unit_or_one_order(self, client, tmp_path):
        self._plant_stream(tmp_path)

        by_unit = client.get(self._URL, params={'scenario_name': 'eth_run'}).json()
        by_order = client.get(self._URL, params={'order_id': 'pos_btcusd_1'}).json()

        assert [e['order_id'] for e in by_unit['events']] == ['pos_ethusd_1']
        assert [e['seq'] for e in by_order['events']] == [1, 2]

    def test_a_line_cut_off_mid_write_is_left_out_and_said(self, client, tmp_path):
        self._plant_stream(tmp_path, tail='{"scenario_name": "btc_run", "seq": 3')

        body = client.get(self._URL).json()

        assert body['count'] == 3
        assert body['truncated_tail'] is True

    def test_a_damaged_stream_is_unreadable_not_a_server_error(self, client, tmp_path):
        self._plant_stream(tmp_path)
        path = _run_logs(tmp_path).simulation / 'my_set' / _RUN / IO_SUBDIR / ORDER_EVENTS_FILE
        lines = path.read_text(encoding='utf-8').splitlines()
        lines.insert(2, '{"broken')
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

        response = client.get(self._URL)

        assert response.status_code == 409
        assert response.json()['error'] == 'artifact_unreadable'

    def test_a_run_without_a_stream_names_why(self, client):
        response = client.get(self._URL)

        assert response.status_code == 404
        assert response.json()['error'] != 'run_not_found', 'the run is right there'


class TestTheVenueAccount:
    """
    The venue's account per live session (#362), served from its artifact — and a backtest,
    whose venue is its own book, answers with the cause rather than a bare not-found.
    """

    _URL = f'/api/v1/reports/runs/{_RUN}/venue-account'

    def test_it_serves_each_session_row_with_its_key(self, client, tmp_path):
        io_dir = _run_logs(tmp_path).simulation / 'my_set' / _RUN / IO_SUBDIR
        write_artifact(VenueAccountReport(run_id=_RUN_ID, units=[VenueAccountRow(
            name='btc_session',
            at_start=VenueSnapshotRow(seq=1, venue_order_count=0, venue_balances={'USD': 812.4}),
            at_end=VenueSnapshotRow(seq=9, venue_order_count=0,
                                    unread_parts=[BrokerTruthPart.VENUE_BALANCES]),
            reconcile_lines=2, divergent_lines=1, last_reconcile_state=ReconcileState.CLEAN,
            last_divergence=ReconcileDivergenceRow(ghost_orders=['OQ3V2K-ABCDE-FGHIJK']))]),
            io_dir, VENUE_ACCOUNT_ARTIFACT)

        body = client.get(self._URL).json()

        assert body['key'] == ['name']
        row = body['units'][0]
        assert (row['at_end']['venue_balances'], row['at_end']['unread_parts']) == (
            None, ['venue_balances']), 'unread, not empty'
        assert (row['last_reconcile_state'], row['last_divergence']['ghost_orders']) == (
            'clean', ['OQ3V2K-ABCDE-FGHIJK'])

    def test_a_backtest_has_none_and_says_why(self, client, tmp_path):
        RunIndex(_index_path(tmp_path)).record_artifacts(
            _RUN, _run_logs(tmp_path).simulation / 'my_set' / _RUN)

        response = client.get(self._URL)

        assert response.status_code == 404
        assert response.json()['error'] == 'artifact_not_produced'


class TestTheVenueApiPerformance:
    """
    How the venue's API answered one session, endpoint by endpoint (#631), served from its
    artifact — and a backtest, which calls no venue API, answers with the cause.
    """

    _URL = f'/api/v1/reports/runs/{_RUN}/venue-api-performance'

    def test_it_serves_each_endpoint_with_its_slow_calls_and_the_threshold(self, client, tmp_path):
        io_dir = _run_logs(tmp_path).simulation / 'my_set' / _RUN / IO_SUBDIR
        snapshot = ApiPerfSnapshot(
            endpoints=[
                ApiEndpointStats(endpoint='/0/private/QueryOrders', count=3, min_ms=88.0,
                                 max_ms=3810.0, total_ms=4110.0, error_count=1, slow_count=1),
                ApiEndpointStats(endpoint='/0/private/Balance', count=1, min_ms=91.0,
                                 max_ms=91.0, total_ms=91.0)],
            slow_count=1, total_errors=1, slow_call_threshold_ms=3000.0)
        write_artifact(build_venue_api_performance_report(_RUN_ID, snapshot), io_dir,
                       VENUE_API_PERFORMANCE_ARTIFACT)

        body = client.get(self._URL).json()

        assert body['key'] == ['venue_endpoint']
        assert (body['slow_call_threshold_ms'], body['slow_calls'], body['failed_calls']) == (
            3000.0, 1, 1)
        assert body['endpoints'][0] == {
            'venue_endpoint': '/0/private/QueryOrders', 'calls': 3, 'avg_ms': 1370.0,
            'min_ms': 88.0, 'max_ms': 3810.0, 'slow_calls': 1, 'failed_calls': 1}

    def test_a_backtest_has_none_and_says_why(self, client, tmp_path):
        RunIndex(_index_path(tmp_path)).record_artifacts(
            _RUN, _run_logs(tmp_path).simulation / 'my_set' / _RUN)

        response = client.get(self._URL)

        assert response.status_code == 404
        assert response.json()['error'] == 'artifact_not_produced'
