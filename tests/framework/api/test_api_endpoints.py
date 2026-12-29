"""
FiniexTestingIDE - API Endpoint Tests

Tests for all HTTP API endpoints: health, brokers, symbols, coverage, gaps, bars,
and the ATR indicator series.
Uses FastAPI TestClient with mocked BarsIndexManager and MarketConfigManager
so no actual parquet data or index files are required.

Happy path + one error case per endpoint as specified in #298.
"""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from python.api.api_app import create_app
from python.api.api_contract import API_CONTRACT_VERSION, CHANGES
from python.configuration.app_config_manager import AppConfigManager
from python.configuration.host_identity_manager import HostIdentityManager
from python.data_management.index.bars_index_manager import BarsIndexManager
from python.framework.discoveries.data_coverage.data_coverage_report import DataCoverageReport
from python.framework.types.api.report_types import (
    ParentKind,
    RunConfigSnapshot,
    RunInfo,
    RunResultRow,
)
from python.framework.types.chart_types.drawing_style_types import DrawingRole
from python.framework.types.chart_types.indicator_series_entry_types import IndicatorSeriesEntry
from python.framework.types.config_types.data_origin_config_types import OriginClass
from python.framework.types.coverage_report_types import Gap, GapCategory
from python.framework.types.data_origin_types import SymbolDataOrigin
from python.framework.types.run_kind_types import OrdersTo
from python.framework.types.run_origin_types import CodeStand, RepositoryStand
from python.framework.validators.validation_check_catalog import VALIDATION_CHECKS_BY_ID

_STARTED = datetime(2026, 6, 15, 12, tzinfo=timezone.utc)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope='module')
def client():
    return TestClient(create_app())


def _mock_index(broker_types=None, symbols=None, stats=None, bar_file=None):
    """Build a preconfigured BarsIndexManager mock."""
    m = MagicMock()
    m.list_broker_types.return_value = broker_types or ['kraken_spot', 'mt5']
    m.list_symbols.return_value = symbols or ['BTCUSD', 'ETHUSD']
    m.get_symbol_stats.return_value = stats or {
        'M30': {
            'start_time': '2026-01-01T00:00:00+00:00',
            'end_time': '2026-01-31T00:00:00+00:00',
            'bar_count': 1440,
            'file_size_mb': 0.2,
        },
        'H1': {
            'start_time': '2026-01-01T00:00:00+00:00',
            'end_time': '2026-01-31T00:00:00+00:00',
            'bar_count': 720,
            'file_size_mb': 0.1,
        },
    }
    m.get_bar_file.return_value = bar_file or Path('/fake/bars.parquet')
    # Whose data the bars were rendered from (#647): none stamped and no seam, unless a test says so
    m.get_symbol_origin.return_value = SymbolDataOrigin(origin_classes=[], collected_since=None)
    # The nested index the router reads the stamped price basis from. A MagicMock would
    # answer every lookup with another mock, which is not a header value — and would hide
    # that the basis now comes from the FILE rather than from a constant.
    m.index = {
        'kraken_spot': {
            'BTCUSD': {'M30': {'price_basis': 'order_driven'},
                       'H1': {'price_basis': 'order_driven'}},
            'ETHUSD': {'M30': {'price_basis': 'order_driven'},
                       'H1': {'price_basis': 'order_driven'}},
        },
        'mt5': {
            'BTCUSD': {'M30': {'price_basis': 'quote_driven'},
                       'H1': {'price_basis': 'quote_driven'}},
            'ETHUSD': {'M30': {'price_basis': 'quote_driven'},
                       'H1': {'price_basis': 'quote_driven'}},
        },
    }
    # The REAL accessor over that data, not a canned return value: the lookup and its
    # 'unknown' fallback are the behaviour under test, and a mocked answer would pass just as
    # happily if the router stopped consulting the index at all.
    m.get_price_basis.side_effect = (
        lambda broker, symbol, timeframe: BarsIndexManager.get_price_basis(
            m, broker, symbol, timeframe))
    return m


def _mock_market_config(market_type_value='crypto'):
    m = MagicMock()
    market_type = MagicMock()
    market_type.value = market_type_value
    m.get_market_type.return_value = market_type
    return m


def _sample_bars_df() -> pd.DataFrame:
    """Minimal bar DataFrame matching the real parquet schema."""
    ts = [
        datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 1, 1, 0, 30, tzinfo=timezone.utc),
    ]
    return pd.DataFrame({
        'timestamp': pd.to_datetime(ts, utc=True),
        'symbol': ['BTCUSD', 'BTCUSD'],
        'timeframe': ['M30', 'M30'],
        'open': [40000.0, 40100.0],
        'high': [40200.0, 40300.0],
        'low': [39900.0, 39950.0],
        'close': [40100.0, 40200.0],
        'volume': [1.5, 2.0],
        'tick_count': [100, 120],
    })


# ---------------------------------------------------------------------------
# Timeframes
# ---------------------------------------------------------------------------

class TestTimeframes:

    def test_the_validation_checks_are_the_catalog(self, client):
        body = client.get('/api/v1/validation-checks').json()
        assert body['key'] == ['check']
        served = {row['check']: row for row in body['checks']}
        assert set(served) == set(VALIDATION_CHECKS_BY_ID)
        assert served['warmup_quality']['title'] == VALIDATION_CHECKS_BY_ID['warmup_quality'].title

    def test_the_drawing_types_are_the_entry_schema(self, client):
        """The served schema is the indicator series entry's own, its style vocabulary inside (#379)."""
        schema = client.get('/api/v1/drawing-types').json()['indicator_series']
        assert schema == IndicatorSeriesEntry.model_json_schema(mode='serialization')
        assert {'times', 'data', 'plots', 'layer', 'pane'} <= set(schema['properties'])
        assert set(schema['$defs']['DrawingRole']['enum']) == {role.value for role in DrawingRole}

    def test_list_timeframes_structure(self, client):
        r = client.get('/api/v1/timeframes')
        assert r.status_code == 200
        data = r.json()
        assert 'timeframes' in data
        tfs = data['timeframes']
        assert len(tfs) > 0
        assert all('name' in tf and 'minutes' in tf for tf in tfs)

    def test_list_timeframes_contains_known_entries(self, client):
        r = client.get('/api/v1/timeframes')
        tfs = r.json()['timeframes']
        by_name = {tf['name']: tf['minutes'] for tf in tfs}
        assert by_name.get('M1') == 1
        assert by_name.get('H1') == 60
        assert by_name.get('D1') == 1440

    def test_timeframes_sorted_ascending_by_minutes(self, client):
        r = client.get('/api/v1/timeframes')
        tfs = r.json()['timeframes']
        minutes = [tf['minutes'] for tf in tfs]
        assert minutes == sorted(minutes)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

class TestHealth:

    def test_health_ok(self, client):
        r = client.get('/api/v1/health')
        assert r.status_code == 200
        body = r.json()
        assert set(body) == {'status', 'version', 'started_at', 'uptime_s', 'host_id', 'host_name'}
        assert body['status'] == 'ok'
        assert body['version'] == AppConfigManager().get_version()

    def test_it_says_which_installation_answers(self, client):
        """The identity a run's rows state, under isolation the declared test identity."""
        body = client.get('/api/v1/health').json()
        assert body['host_id'] == HostIdentityManager().get_host_id()
        assert body['host_name'] is None

    def test_a_configured_name_is_served(self):
        with patch.object(AppConfigManager, 'get_api_host_name', return_value='my server'):
            server = TestClient(create_app())
        assert server.get('/api/v1/health').json()['host_name'] == 'my server'

    def test_it_keeps_answering_where_the_identity_cannot_be_read(self, client):
        with patch.object(HostIdentityManager, 'read_host_id', return_value=None):
            r = client.get('/api/v1/health')
        assert r.status_code == 200
        assert r.json()['host_id'] is None

    def test_it_says_when_the_server_started_in_utc(self, client):
        started = datetime.fromisoformat(client.get('/api/v1/health').json()['started_at'])
        assert started.utcoffset() == timedelta(0)
        assert started <= datetime.now(timezone.utc)

    def test_the_uptime_runs_forward_and_a_restart_starts_again(self):
        """The uptime never goes back within one server; a second server process is a new start."""
        first_server = TestClient(create_app())
        before = first_server.get('/api/v1/health').json()
        after = first_server.get('/api/v1/health').json()
        assert 0 <= before['uptime_s'] <= after['uptime_s']
        assert after['started_at'] == before['started_at']
        restarted = TestClient(create_app()).get('/api/v1/health').json()
        assert datetime.fromisoformat(restarted['started_at']) >= datetime.fromisoformat(
            before['started_at'])


# ---------------------------------------------------------------------------
# Brokers
# ---------------------------------------------------------------------------

class TestBrokers:

    def test_list_brokers(self, client):
        with patch('python.api.endpoints.broker_router.BarsIndexManager', return_value=_mock_index()):
            r = client.get('/api/v1/brokers')
        assert r.status_code == 200
        assert set(r.json()['brokers']) == {'kraken_spot', 'mt5'}


# ---------------------------------------------------------------------------
# Symbols
# ---------------------------------------------------------------------------

class TestSymbols:

    def test_list_symbols(self, client):
        # The broker configuration knows one of the two symbols the bar index holds (contract 35)
        def specification(symbol):
            if symbol == 'BTCUSD':
                return SimpleNamespace(tick_size=0.1)
            raise ValueError(f'Symbol {symbol} not found in broker configuration')

        broker_config = MagicMock()
        broker_config.get_symbol_specification.side_effect = specification
        with (
            patch('python.api.endpoints.broker_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.broker_router.MarketConfigManager', return_value=_mock_market_config()),
            patch('python.api.endpoints.broker_router.BrokerConfigFactory.build_broker_config',
                  return_value=broker_config),
        ):
            r = client.get('/api/v1/brokers/kraken_spot/symbols')
        assert r.status_code == 200
        data = r.json()
        assert all(s['market_type'] == 'crypto' for s in data['symbols'])
        assert {s['symbol']: s['tick_size'] for s in data['symbols']} == {
            'BTCUSD': 0.1, 'ETHUSD': None}

    def test_list_symbols_when_the_broker_configuration_cannot_be_read(self, client):
        # The list comes from the bar index; only the price steps need the configuration
        with (
            patch('python.api.endpoints.broker_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.broker_router.MarketConfigManager', return_value=_mock_market_config()),
            patch('python.api.endpoints.broker_router.BrokerConfigFactory.build_broker_config',
                  side_effect=FileNotFoundError('no such file')),
        ):
            r = client.get('/api/v1/brokers/kraken_spot/symbols')
        assert r.status_code == 200
        assert {s['symbol']: s['tick_size'] for s in r.json()['symbols']} == {
            'BTCUSD': None, 'ETHUSD': None}

    def test_unknown_broker_returns_404(self, client):
        with patch('python.api.endpoints.broker_router.BarsIndexManager', return_value=_mock_index()):
            r = client.get('/api/v1/brokers/nonexistent/symbols')
        assert r.status_code == 404
        assert r.json()['error'] == 'broker_not_found'


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------

class TestCoverage:

    def test_coverage_ok(self, client):
        with patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()):
            r = client.get('/api/v1/brokers/kraken_spot/symbols/BTCUSD/coverage')
        assert r.status_code == 200
        data = r.json()
        assert 'start' in data
        assert 'end' in data
        assert set(data['timeframes']) == {'M30', 'H1'}
        assert data['data_origin_classes'] == ''
        assert data['collected_since'] is None

    def test_coverage_says_whose_data_and_where_our_collection_takes_over(self, client):
        """#647: the symbol's origin classes and the seam, as the bar index derives them."""
        index = _mock_index()
        index.get_symbol_origin.return_value = SymbolDataOrigin(
            origin_classes=[OriginClass.PRODUCTION, OriginClass.EXTERNAL],
            collected_since=datetime(2026, 1, 24, 14, 20, 20, tzinfo=timezone.utc))
        with patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=index):
            r = client.get('/api/v1/brokers/kraken_spot/symbols/BTCUSD/coverage')
        assert r.status_code == 200
        data = r.json()
        # Comma-joined, sorted — the shape of every other served data_origin_classes
        assert data['data_origin_classes'] == 'external,production'
        assert data['collected_since'] == '2026-01-24T14:20:20+00:00'

    def test_unknown_symbol_returns_404(self, client):
        index = _mock_index()
        index.list_symbols.return_value = []
        with patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=index):
            r = client.get('/api/v1/brokers/kraken_spot/symbols/UNKNOWN/coverage')
        assert r.status_code == 404
        assert r.json()['error'] == 'symbol_not_found'


# ---------------------------------------------------------------------------
# Bars
# ---------------------------------------------------------------------------

class TestBars:

    @pytest.mark.parametrize('stamp', ['2026', '1760000000'])
    def test_a_bare_number_is_refused_rather_than_read_as_unix_seconds(self, client, stamp):
        # Contract 35: a `datetime` parameter read `2026` as 1970-01-01T00:33:46Z
        r = client.get('/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                       params={'timeframe': 'M30', 'from': stamp, 'to': '2026-02-01T00:00:00Z'})
        assert r.status_code == 400
        assert r.json()['error'] == 'invalid_timestamp'

    def test_bars_ok(self, client):
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.pd.read_parquet', return_value=_sample_bars_df()),
        ):
            r = client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-01-01T00:00:00Z',
                    'to': '2026-02-01T00:00:00Z',
                },
            )
        assert r.status_code == 200
        bars = r.json()
        assert len(bars) == 2
        assert all(k in bars[0] for k in ('t', 'o', 'h', 'l', 'c', 'v'))
        assert bars[0]['o'] == 40000.0

    def test_bars_carry_the_tick_count(self, client):
        """Forex feeds report volume 0.0, so the tick count is their only activity measure."""
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.pd.read_parquet', return_value=_sample_bars_df()),
        ):
            r = client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-01-01T00:00:00Z',
                    'to': '2026-02-01T00:00:00Z',
                },
            )
        assert r.status_code == 200
        assert [bar['tc'] for bar in r.json()] == [100, 120]

    def test_a_cut_response_says_that_it_was_cut(self, client):
        """The defect this replaces: head() returned the first rows and nothing said so."""
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.pd.read_parquet', return_value=_sample_bars_df()),
        ):
            r = client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-01-01T00:00:00Z',
                    'to': '2026-02-01T00:00:00Z',
                    'limit': 1,
                },
            )
        assert r.status_code == 200
        assert len(r.json()) == 1
        assert r.headers['X-Bar-Truncated'] == 'true'
        assert r.headers['X-Bar-Count'] == '1'
        assert r.headers['X-Bar-Limit'] == '1'
        # The total is what makes the rest reachable — head() is exactly what discards it.
        assert r.headers['X-Bar-Total'] == '2'

    def test_a_complete_response_says_it_was_not_cut(self, client):
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.pd.read_parquet', return_value=_sample_bars_df()),
        ):
            r = client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-01-01T00:00:00Z',
                    'to': '2026-02-01T00:00:00Z',
                },
            )
        assert r.headers['X-Bar-Truncated'] == 'false'
        assert r.headers['X-Bar-Count'] == r.headers['X-Bar-Total'] == '2'

    def test_every_response_states_its_own_semantics(self, client):
        """Open-vs-close, timezone and mid-vs-traded each cost a reader a wrong answer."""
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.pd.read_parquet', return_value=_sample_bars_df()),
        ):
            r = client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-01-01T00:00:00Z',
                    'to': '2026-02-01T00:00:00Z',
                },
            )
        assert r.headers['X-Bar-Time-Basis'] == 'open'
        assert r.headers['X-Bar-Timezone'] == 'UTC'
        # Read from the FILE's stamp, not from a constant and not from config: during a
        # re-render half the archive still carries the previous basis, and a header taken
        # from configuration would be wrong for exactly those files.
        assert r.headers['X-Bar-Price-Basis'] == 'order_driven'

    def test_a_limit_above_the_cap_is_refused_rather_than_clamped(self, client):
        r = client.get(
            '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
            params={
                'timeframe': 'M30',
                'from': '2026-01-01T00:00:00Z',
                'to': '2026-02-01T00:00:00Z',
                'limit': 10_001,
            },
        )
        assert r.status_code == 400
        assert r.json()['error'] == 'invalid_limit'

    def test_a_limit_below_one_is_refused(self, client):
        r = client.get(
            '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
            params={
                'timeframe': 'M30',
                'from': '2026-01-01T00:00:00Z',
                'to': '2026-02-01T00:00:00Z',
                'limit': 0,
            },
        )
        assert r.status_code == 400
        assert r.json()['error'] == 'invalid_limit'

    def test_invalid_timeframe_returns_400(self, client):
        r = client.get(
            '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
            params={
                'timeframe': 'X99',
                'from': '2026-01-01T00:00:00Z',
                'to': '2026-02-01T00:00:00Z',
            },
        )
        assert r.status_code == 400
        assert r.json()['error'] == 'invalid_timeframe'

    def test_from_after_to_returns_400(self, client):
        with patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()):
            r = client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-02-01T00:00:00Z',
                    'to': '2026-01-01T00:00:00Z',
                },
            )
        assert r.status_code == 400
        assert r.json()['error'] == 'invalid_range'

    def test_unknown_broker_returns_404(self, client):
        with patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()):
            r = client.get(
                '/api/v1/brokers/nonexistent/symbols/BTCUSD/bars',
                params={
                    'timeframe': 'M30',
                    'from': '2026-01-01T00:00:00Z',
                    'to': '2026-02-01T00:00:00Z',
                },
            )
        assert r.status_code == 404
        assert r.json()['error'] == 'broker_not_found'


# ---------------------------------------------------------------------------
# Report runs (run index)
# ---------------------------------------------------------------------------

class TestReportRuns:

    def test_list_runs(self, client):
        store = MagicMock()
        store.list_runs_with_results.return_value = [
            RunInfo(run_id='20260615_130000', group='autotrader', name='my_profile', start_time=_STARTED),
            RunInfo(run_id='20260615_120000', group='simulation', name='my_set', start_time=_STARTED),
        ]
        with patch('python.api.endpoints.reports_router.ReportStore', return_value=store):
            r = client.get('/api/v1/reports/runs')
        assert r.status_code == 200
        data = r.json()
        assert data['count'] == 2
        assert [run['run_id'] for run in data['runs']] == [
            '20260615_130000', '20260615_120000']
        assert data['runs'][0]['group'] == 'autotrader'
        assert data['runs'][0]['name'] == 'my_profile'

    def test_a_row_says_how_many_of_its_units_succeeded(self, client):
        """The run list serves the unit counts and what did not fail (#666), null where unknown."""
        store = MagicMock()
        store.list_runs_with_results.return_value = [
            RunInfo(run_id='20260615_130000', group='simulation', name='my_set', total_units=3,
                    failed_count=1, start_time=_STARTED),
            RunInfo(run_id='20260615_120000', group='autotrader', name='my_profile', start_time=_STARTED),
        ]
        with patch('python.api.endpoints.reports_router.ReportStore', return_value=store):
            runs = client.get('/api/v1/reports/runs').json()['runs']
        assert [(run['total_units'], run['failed_count'], run['succeeded_count'])
                for run in runs] == [(3, 1, 2), (None, None, None)]

    def test_no_persisted_run_is_not_an_error(self, client):
        """An empty store is a legitimate empty index, never a 404."""
        store = MagicMock()
        store.list_runs_with_results.return_value = []
        with patch('python.api.endpoints.reports_router.ReportStore', return_value=store):
            r = client.get('/api/v1/reports/runs')
        assert r.status_code == 200
        assert r.json() == {'key': ['run_id'], 'results_key': ['currency'], 'runs': [], 'count': 0}


class TestSweeps:
    """
    A sweep is a family of runs, so it gets its own routes: the run index lists standalone runs,
    these list sweeps and rank their combinations. Served from the ledger, where a sweep's
    identity lives — the logs tree only knows directory names.
    """

    @staticmethod
    def _rows():
        return [
            RunResultRow(run_id='r2', param_hash='h2', run_timestamp='20260615_120100',
                         currency='EUR', sweep_id='sweep_1', sweep_objective='net_pnl',
                         sweep_maximize=True, net_pnl=10.0,
                         scenario_set_name='set__sweep_1_c001', status='ok'),
            RunResultRow(run_id='r1', param_hash='h1', run_timestamp='20260615_120000',
                         currency='EUR', sweep_id='sweep_1', sweep_objective='net_pnl',
                         sweep_maximize=True, net_pnl=30.0,
                         scenario_set_name='set__sweep_1_c000', status='ok'),
        ]

    def test_lists_recorded_sweeps(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            r = client.get('/api/v1/sweeps')
        assert r.status_code == 200
        data = r.json()
        assert data['count'] == 1
        assert data['sweeps'][0]['sweep_id'] == 'sweep_1'
        assert data['sweeps'][0]['run_count'] == 2

    def test_no_sweep_is_not_an_error(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            r = client.get('/api/v1/sweeps')
        assert r.status_code == 200
        assert r.json() == {'key': ['sweep_id'], 'best_combinations_key': ['currency'], 'sweeps': [], 'count': 0}

    def test_combinations_are_ranked_by_the_sweeps_own_objective(self, client):
        """Ranked, not alphabetical — the question a sweep answers is which combination won."""
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            r = client.get('/api/v1/sweeps/sweep_1')
        assert r.status_code == 200
        data = r.json()
        assert data['objective'] == 'net_pnl' and data['maximize'] is True
        assert [c['run_id'] for c in data['combinations']] == ['r1', 'r2']   # 30.0 before 10.0

    def test_each_combination_carries_its_run_id(self, client):
        """The hinge into the report routes — without it a sweep view is a dead end."""
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            data = client.get('/api/v1/sweeps/sweep_1').json()
        assert all(c['run_id'] for c in data['combinations'])

    def test_a_combination_without_a_value_for_the_objective_is_counted_not_ranked(self, client):
        """A shorter ranking has to say so, or it reads as the whole sweep (#476)."""
        rows = [row.model_copy(update={'sweep_objective': 'account_max_drawdown',
                                       'sweep_maximize': False})
                for row in self._rows()]
        rows[0] = rows[0].model_copy(update={'account_max_drawdown': 4.0})
        ledger = MagicMock()
        ledger.read_rows.return_value = rows
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            data = client.get('/api/v1/sweeps/sweep_1').json()
        assert [c['run_id'] for c in data['combinations']] == ['r2']
        assert (data['count'], data['unranked']) == (1, 1)

    def test_a_sweep_ranks_by_what_its_accounts_hold_at_the_end(self, client):
        """#32-E: the run's summed end equity ranks, and each combination serves it with its start."""
        rows = [row.model_copy(update={'sweep_objective': 'total_final_equity',
                                       'total_final_equity': equity,
                                       'total_initial_balance': 20_000.0})
                for row, equity in zip(self._rows(), (20_050.0, 19_960.0))]
        ledger = MagicMock()
        ledger.read_rows.return_value = rows
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            data = client.get('/api/v1/sweeps/sweep_1').json()
        # r1 leads by net_pnl (30 over 10); by the end equity r2 does
        assert [(c['run_id'], c['total_final_equity'], c['total_initial_balance'])
                for c in data['combinations']] == [('r2', 20_050.0, 20_000.0),
                                                   ('r1', 19_960.0, 20_000.0)]

    def test_a_combination_counts_its_units_as_the_run_list_does(self, client):
        """The same three names on both lists (#666)."""
        rows = [row.model_copy(update={'total_units': 3, 'failed_count': 1}) for row in self._rows()]
        ledger = MagicMock()
        ledger.read_rows.return_value = rows
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            data = client.get('/api/v1/sweeps/sweep_1').json()
        assert {(c['total_units'], c['failed_count'], c['succeeded_count'])
                for c in data['combinations']} == {(3, 1, 2)}

    def test_unknown_sweep_is_a_404(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            r = client.get('/api/v1/sweeps/nope')
        assert r.status_code == 404

    @pytest.mark.parametrize('objective', ['no_such_figure', 'scenario_set_name'])
    def test_a_sweep_whose_objective_cannot_rank_is_refused_by_name(self, client, objective):
        """A figure unknown or no number cannot order the combinations: a named 409, not a 500."""
        rows = [row.model_copy(update={'sweep_objective': objective}) for row in self._rows()]
        ledger = MagicMock()
        ledger.read_rows.return_value = rows
        with patch('python.api.endpoints.sweeps_router._ledger', return_value=ledger):
            detail = client.get('/api/v1/sweeps/sweep_1')
            listing = client.get('/api/v1/sweeps')
        assert detail.status_code == 409
        assert detail.json()['error'] == 'sweep_objective_unrankable'
        assert objective in detail.json()['detail']
        # The list stands, and shows the sweep with no best combination
        assert listing.status_code == 200
        assert listing.json()['sweeps'][0]['best_combinations'] == []


class TestTheContractSaysWhatItIs:
    """
    The app version moves every release; the contract moves when a route or a response model
    does. Three models changed shape inside one app version on 2026-09-22 and a consumer could
    see none of it — `/health` reported the same number before and after.

    The header is what makes a saved fixture self-describing: a consumer records our answer as
    a mock, and the number it was captured under travels with it. Their assertion is then
    local, with no connection to us — which is the whole reason this is not only a route.
    """

    def test_every_response_carries_the_contract(self, client):
        for path in ('/api/v1/health', '/api/v1/timeframes', '/api/v1/contract'):
            assert client.get(path).headers['X-Api-Contract']

    def test_a_refusal_carries_it_too(self, client):
        # A 404 is an answer, and a consumer capturing one as a fixture needs its stamp like
        # any other.
        assert client.get('/api/v1/reports/runs/nope/booking-periods').headers['X-Api-Contract']

    def test_the_route_names_both_clocks(self, client):
        body = client.get('/api/v1/contract').json()
        assert isinstance(body['contract'], int)
        assert body['app_version']
        assert body['changes']

    def test_the_header_and_the_route_agree(self, client):
        response = client.get('/api/v1/contract')
        assert response.headers['X-Api-Contract'] == str(response.json()['contract'])

    def test_the_contract_is_open_like_health(self, client):
        # A consumer must be able to ask which contract they face BEFORE they hold a token, or
        # a version mismatch and a credential failure look alike from outside.
        assert client.get('/api/v1/contract').status_code == 200

    def test_head_answers_where_get_does(self, client):
        # HTTP answers HEAD wherever it answers GET (RFC 9110): same status, same headers.
        # FastAPI alone refused it with a 405, and a consumer reading only the contract header
        # asks exactly this way.
        for path in ('/api/v1/contract', '/api/v1/health', '/api/v1/timeframes'):
            head = client.head(path)
            assert head.status_code == client.get(path).status_code == 200
            assert head.headers['X-Api-Contract'] == str(API_CONTRACT_VERSION)

    def test_a_restart_prints_the_contract_and_every_route_it_mounted(self, capsys):
        # The overview a restarted server prints in its console. Its route count is held to the
        # schema, which FastAPI derives from what is really mounted — a router the count missed
        # would show here, not only as a wrong number on a screen.
        app = create_app()
        printed = capsys.readouterr().out
        schema_paths = [path for path in TestClient(app).get('/openapi.json').json()['paths']
                        if path.startswith('/api/v1')]

        assert f'API contract {API_CONTRACT_VERSION} ·' in printed
        assert f'{len(schema_paths)} routes under /api/v1' in printed
        assert printed.count('\n     · ') == len(CHANGES)

    def test_the_log_opens_with_the_version_the_server_serves(self):
        # The server serves only the current version's lines; the log is the ONLY place the
        # older ones survive. A bump that skipped the log would leave a consumer several versions
        # behind with a gap nobody can see — so its newest heading is held to the constant, and
        # the headings must read newest first.
        log = (Path(__file__).resolve().parents[3]
               / 'docs' / 'consumer' / 'contract-log.md').read_text()
        versions = [int(n) for n in re.findall(r'^## Version (\d+)\b', log, re.MULTILINE)]

        assert versions, 'no "## Version N" heading in the contract log'
        assert versions[0] == API_CONTRACT_VERSION
        assert versions == sorted(versions, reverse=True)


class TestEveryListSaysWhatMakesARowUnique:
    """
    An unordered list of objects says nothing about its own identity, and the two cases here
    are both ones where the obvious key is wrong: a deployment row is one per (deployment x
    currency), and `period_no` repeats across the sessions of one deployment (§49).
    """

    def test_the_deployment_list_names_the_currency_in_its_key(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            assert client.get('/api/v1/deployments').json()['key'] == [
                'deployment_id', 'currency']

    def test_the_run_index_declares_one_too(self, client):
        store = MagicMock()
        store.list_runs.return_value = []
        with patch('python.api.endpoints.reports_router.ReportStore', return_value=store):
            assert client.get('/api/v1/reports/runs').json()['key'] == ['run_id']


class TestDeployments:
    """
    A deployment is the life of ONE bot across its restarts, and it is not a run: no header, no
    directory, no artifacts. Which sessions it holds is the run index's answer, and what they
    booked the ledger's (#645): every session registers in the index at its start and books its
    first ledger row only at its first seal.

    Before #539 the ledger's only reader filtered on `sweep_id`, which an AutoTrader session does not
    have, so every one of these rows was written and unreachable (§44).
    """

    @pytest.fixture(autouse=True)
    def _an_index_that_knows_no_run(self):
        """By default the run index knows no run, so a test reads only the ledger it hands over."""
        with self._no_unfinished():
            yield

    @staticmethod
    def _rows():
        # Two sessions of one deployment, and the second raised a safety threshold: same
        # param_hash (it decides the same), different profile_hash (it does something else).
        return [
            RunResultRow(run_id='s1', param_hash='p1', profile_hash='o1',
                         run_timestamp='2026-09-01T06:00:00+00:00',
                         recorded_at_utc='2026-09-01T18:00:00+00:00',
                         currency='USD', deployment_id='deploy_1', bot_id='bot-a',
                         scenario_set_name='dotusd_production', net_pnl=10.0,
                         account_max_drawdown=5.0, account_max_drawdown_pct=1.0, status='ok'),
            RunResultRow(run_id='s2', param_hash='p1', profile_hash='o2',
                         run_timestamp='2026-09-02T06:00:00+00:00',
                         recorded_at_utc='2026-09-02T18:00:00+00:00',
                         currency='USD', deployment_id='deploy_1', bot_id='bot-a',
                         scenario_set_name='dotusd_production', net_pnl=-4.0,
                         account_max_drawdown=9.0, account_max_drawdown_pct=1.8, status='ok'),
        ]

    @staticmethod
    def _no_unfinished():
        """An index that knows no run — so nothing of this deployment is missing from the ledger."""
        index = MagicMock()
        index.list_runs.return_value = []
        return patch('python.api.endpoints.deployments_router.RunIndex', return_value=index)

    def test_lists_recorded_deployments(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            r = client.get('/api/v1/deployments')
        assert r.status_code == 200
        data = r.json()
        assert data['count'] == 1
        assert data['deployments'][0]['deployment_id'] == 'deploy_1'
        assert data['deployments'][0]['sessions'] == 2
        assert data['deployments'][0]['bot'] == 'dotusd_production'

    def test_a_deployments_pnl_sums_and_its_drawdown_does_not(self, client):
        """
        The one arithmetic a deployment view must not get wrong (§48). Each live row carries
        the RUNNING decline against the inherited peak, so the reduction is max() — a sum
        would report 14.0 here, counting one decline once per session that was still inside it.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            summary = client.get('/api/v1/deployments').json()['deployments'][0]
        assert summary['net_pnl'] == 6.0            # 10.0 + (-4.0)
        assert summary['max_drawdown'] == 9.0       # max(5.0, 9.0), never 14.0

    def test_no_deployment_is_not_an_error(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            r = client.get('/api/v1/deployments')
        assert r.status_code == 200
        assert r.json() == {'key': ['deployment_id', 'currency'],
                            'deployments': [], 'count': 0}

    def test_sessions_read_forwards(self, client):
        """A life reads oldest first — the opposite order to the console, deliberately."""
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._no_unfinished():
            data = client.get('/api/v1/deployments/deploy_1').json()
        assert [s['run_id'] for s in data['sessions']] == ['s1', 's2']
        assert data['count'] == 2

    def test_a_configuration_change_is_reported_before_the_table(self, client):
        """
        The advisory answers whether the rows may be read as ONE series, and it has to reach
        the reader before the numbers do — so it rides on the response, not inside a row.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._no_unfinished():
            data = client.get('/api/v1/deployments/deploy_1').json()
        assert data['advisory']['operation_stands'] == 2
        assert data['advisory']['strategy_stands'] == 1     # it kept deciding the same way
        assert data['sessions'][1]['operation_changed'] is True
        assert data['sessions'][1]['strategy_changed'] is False

    @classmethod
    def _rows_on_two_code_stands(cls):
        # The same profile twice, the second session on a newer commit of the strategy's repository.
        def stand(commit: str, **fields) -> CodeStand:
            return CodeStand(repositories=[
                RepositoryStand(repository='framework', commit='a1b2c3d4aaaa', dirty=False),
                RepositoryStand(repository='/srv/home/user_algos/my_strategy', commit=commit,
                                dirty=False, **fields)])

        older, newer = cls._rows()
        return [older.model_copy(update={'code_stand': stand('2f054f5')}),
                newer.model_copy(update={
                    'profile_hash': older.profile_hash,
                    'code_stand': stand('7c1e9a0', subject='Size the order from the equity',
                                        recent_commits=['7c1e9a0', '2f054f5'])})]

    def test_a_code_change_alone_is_changed_with_no_advisory(self, client):
        """The state the contract log names: `changed: true` with `advisory: null`."""
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows_on_two_code_stands()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._no_unfinished():
            listed = client.get('/api/v1/deployments')
            detail = client.get('/api/v1/deployments/deploy_1')

        row = listed.json()['deployments'][0]
        assert (row['changed'], row['configuration_changed']) == (True, False)
        assert row['code_summary']['code_stands'] == 2
        assert row['code_summary']['sessions'] == 2
        assert row['code_summary']['last_change_at'].startswith('2026-09-02T06:00:00')
        assert row['code_summary']['age_days'] >= 0

        data = detail.json()
        assert data['advisory'] is None
        assert data['code_summary'] == row['code_summary']
        assert data['code_changes_key'] == []
        assert data['sessions'][0]['code_changes'] == []
        assert data['sessions'][1]['code_changes'] == [{
            'repository_label': 'strategy', 'old_commit': '2f054f5', 'new_commit': '7c1e9a0',
            'commits_between': 1, 'change_direction': 'forward',
            'subject': 'Size the order from the equity'}]
        # A repository's root is a path of the machine the run ran on, and no route serves one.
        assert '/srv/home' not in listed.text and '/srv/home' not in detail.text

    def test_a_configuration_change_alone_keeps_its_old_answer(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._no_unfinished():
            row = client.get('/api/v1/deployments').json()['deployments'][0]
            data = client.get('/api/v1/deployments/deploy_1').json()
        assert (row['changed'], row['configuration_changed']) == (True, True)
        assert row['code_summary'] is None
        assert data['code_summary'] is None
        assert all(session['code_changes'] == [] for session in data['sessions'])

    def test_a_session_that_never_reached_its_close_is_counted(self, client):
        """
        The ledger's row of a session's close is written last, so a killed run stands in the
        sessions with no end, or with no figures when it sealed no day — and without the count
        a session that died reads like one still running (§44).
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        index = MagicMock()
        index.list_runs.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                patch('python.api.endpoints.deployments_router.RunIndex', return_value=index), \
                patch('python.framework.reporting.builders.deployment_history_builder.'
                      'unfinished_by_group',
                      return_value={'live': [MagicMock(), MagicMock()]}):
            data = client.get('/api/v1/deployments/deploy_1').json()
        assert data['count'] == 2 and data['unfinished'] == 2

    @staticmethod
    def _index_with(*runs: RunInfo):
        """An index that registered these runs at their start."""
        index = MagicMock()
        index.list_runs.return_value = list(runs)
        return patch('python.api.endpoints.deployments_router.RunIndex', return_value=index)

    @staticmethod
    def _started(run_id: str, deployment_id: str = 'deploy_2',
                 start: str = '2026-11-03T09:00:00+00:00',
                 kind: ParentKind = ParentKind.DEPLOYMENT) -> RunInfo:
        """A session the run index registered at its start, naming its deployment."""
        return RunInfo(run_id=run_id, group='autotrader', name='ethusd_rehearsal', start_time=start,
                       parent_id=deployment_id, parent_kind=kind, orders_to=OrdersTo.SIMULATED)

    def test_a_deployment_is_listed_from_its_first_sessions_start(self, client):
        """
        A session books its first ledger row at its first seal. Read from the ledger alone, the
        deployment of a running session stood in no list for up to a day (#645).
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._index_with(self._started('r1')):
            data = client.get('/api/v1/deployments').json()
        assert data['count'] == 1
        row = data['deployments'][0]
        assert row['deployment_id'] == 'deploy_2' and row['sessions'] == 1
        # Nothing was booked, so nothing is claimed: null, never a zero
        assert row['currency'] is None and row['net_pnl'] is None
        assert row['max_drawdown'] is None and row['max_drawdown_pct'] is None
        assert row['bot'] == 'ethusd_rehearsal' and row['orders_to'] == ['simulated']
        assert row['first_started'].startswith('2026-11-03T09:00:00')

    def test_its_detail_answers_with_the_session_that_booked_nothing(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._index_with(self._started('r1')):
            r = client.get('/api/v1/deployments/deploy_2')
        assert r.status_code == 200
        data = r.json()
        assert [s['run_id'] for s in data['sessions']] == ['r1']
        session = data['sessions'][0]
        assert session['currency'] is None and session['net_pnl'] is None
        assert session['ended'] is None and session['max_drawdown'] is None
        # It never reached its close — it may be running right now — and it IS in the list
        assert data['count'] == 1 and data['unfinished'] == 1

    def test_its_booking_periods_are_an_empty_list_and_not_a_404(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._index_with(self._started('r1')):
            r = client.get('/api/v1/deployments/deploy_2/booking-periods')
        assert r.status_code == 200
        data = r.json()
        assert data['periods'] == [] and data['sessions'] == 0
        # The session that has not sealed a day is not lost: it is what keeps the list honest
        assert data['sessions_without_periods'] == 1

    def test_a_new_session_of_a_booked_deployment_is_counted_on_its_row(self, client):
        """
        Before its first seal it has no account currency, so its null P&L is not summed with
        the USD row's — it is counted on that row instead of standing in an empty row of its
        own, which read the same deployment twice.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._index_with(
                    self._started('s1', 'deploy_1', '2026-09-01T06:00:00+00:00'),
                    self._started('s2', 'deploy_1', '2026-09-02T06:00:00+00:00'),
                    self._started('s3', 'deploy_1', '2026-09-03T06:00:00+00:00')):
            rows = client.get('/api/v1/deployments').json()['deployments']
            detail = client.get('/api/v1/deployments/deploy_1').json()
        assert [(r['deployment_id'], r['currency'], r['sessions']) for r in rows] == [
            ('deploy_1', 'USD', 2)]
        assert rows[0]['net_pnl'] == 6.0
        assert (rows[0]['sessions_without_figures'], rows[0]['sessions_failed']) == (1, 0)
        assert [s['run_id'] for s in detail['sessions']] == ['s1', 's2', 's3']
        assert detail['sessions'][2]['currency'] is None

    def test_a_failed_start_serves_no_figure_and_says_why(self, client):
        """
        A run that failed before it measured anything served a P&L of 0.0, which read like a
        session that traded and broke even (#646). It serves no figure and no currency, is
        counted on its deployment's booked row with the sessions not booked yet, and its
        booking state tells them apart in the detail.
        """
        failed = RunResultRow(run_id='s3', param_hash='p1', profile_hash='o2',
                              run_timestamp='2026-09-03T06:00:00+00:00',
                              deployment_id='deploy_1', bot_id='bot-a', scenario_set_name='a_bot',
                              status='error', error='refused at the start', currency='',
                              net_pnl=None, win_rate=None, total_fees=None, total_trades=None,
                              winning_trades=None, losing_trades=None, r_trade_count=None)
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows() + [failed]
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._index_with(self._started('s4', 'deploy_1', '2026-09-04T06:00:00+00:00')):
            rows = client.get('/api/v1/deployments').json()['deployments']
            detail = client.get('/api/v1/deployments/deploy_1').json()
        assert [(r['currency'], r['sessions'], r['net_pnl'], r['sessions_without_figures'],
                 r['sessions_failed']) for r in rows] == [('USD', 2, 6.0, 2, 1)]
        states = {s['run_id']: (s['currency'], s['net_pnl'], s['booking_state'])
                  for s in detail['sessions']}
        assert states['s3'] == (None, None, 'failed')
        assert states['s4'] == (None, None, 'not_booked_yet')
        assert states['s1'][2] == 'booked'

    def test_a_sweep_naming_the_same_id_is_not_a_session(self, client):
        """A parent id is an opaque key, and a sweep's has the same shape: the KIND decides (#386)."""
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._index_with(self._started('r1', kind=ParentKind.SWEEP)):
            listed = client.get('/api/v1/deployments').json()
            detail = client.get('/api/v1/deployments/deploy_2')
        assert listed['deployments'] == []
        assert detail.status_code == 404

    def test_unknown_deployment_is_a_404_and_not_an_empty_history(self, client):
        """An empty list would read as a deployment that ran and did nothing."""
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            r = client.get('/api/v1/deployments/nope')
        assert r.status_code == 404
        assert r.json()['error'] == 'deployment_not_found'
        # The answer names both stores it asked, so a reader knows the session is not just unbooked
        assert 'run index' in r.json()['detail']

    @staticmethod
    def _period_rows():
        """
        Two sessions of one deployment, three booked periods, and one row that books none.

        The last one is what every ledger row written before the booking journal looks like:
        an aggregate per currency with no period at all.
        """
        def row(run_id, no, opened, closed, pnl, trades, reason='anchor'):
            return RunResultRow(
                run_id=run_id, param_hash='p1', run_timestamp=opened, currency='USD',
                deployment_id='deploy_1', scenario_set_name='dotusd_production', status='ok',
                unit_name='dotusd_production', period_no=no, period_opened_at=opened,
                period_closed_at=closed, period_close_reason=reason,
                total_trades=trades, net_pnl=pnl,
                period_min_equity=90.0, period_max_equity=110.0,
                period_max_drawdown=5.0, final_equity=100.0 + pnl)

        return [
            row('s1', 1, '2026-09-01T00:00:00+00:00', '2026-09-02T00:00:00+00:00', 12.0, 3),
            row('s1', 2, '2026-09-02T00:00:00+00:00', '2026-09-02T18:00:00+00:00', -4.0, 2,
                reason='session_end'),
            # A second session, and its counter starts at 1 AGAIN — which it does wherever a
            # session wrote no carry-over floor. Without `run_id` these two would be one row.
            row('s2', 1, '2026-09-03T00:00:00+00:00', '2026-09-03T18:00:00+00:00', 7.0, 1,
                reason='session_end'),
            RunResultRow(run_id='s0', param_hash='p1', currency='USD',
                         run_timestamp='2026-08-01T00:00:00+00:00',
                         deployment_id='deploy_1', scenario_set_name='dotusd_production',
                         status='ok', net_pnl=99.0),
        ]

    def test_the_periods_of_every_session_come_back_in_one_call(self, client):
        """The thirty-day picture without walking the sessions and asking each run in turn."""
        ledger = MagicMock()
        ledger.read_rows.return_value = self._period_rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            r = client.get('/api/v1/deployments/deploy_1/booking-periods')
        assert r.status_code == 200
        data = r.json()
        assert data['count'] == 3
        assert data['currencies'] == ['USD']
        assert [p['net_pnl'] for p in data['periods']] == [12.0, -4.0, 7.0]

    def test_every_period_names_the_session_that_booked_it(self, client):
        """
        `period_no` is a per-BOT counter and restarts wherever a session wrote no carry-over
        floor, so two periods of one deployment can both be #1. `run_id` is then the only
        thing that tells them apart — and it is the hinge into that run's report routes.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._period_rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            periods = client.get('/api/v1/deployments/deploy_1/booking-periods').json()['periods']
        assert [p['run_id'] for p in periods] == ['s1', 's1', 's2']
        assert [p['period_no'] for p in periods] == [1, 2, 1]

    def test_a_row_that_books_no_period_is_skipped_and_counted(self, client):
        """
        Every row written before the booking journal is one of those. Dropping it silently
        would make an incomplete history indistinguishable from a quiet one, so the session
        it belongs to is counted instead.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._period_rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            data = client.get('/api/v1/deployments/deploy_1/booking-periods').json()
        assert data['sessions'] == 2                    # s1 and s2 booked
        assert data['sessions_without_periods'] == 1    # s0 did not
        assert all(p['opened_at'] for p in data['periods'])

    def test_the_periods_carry_their_own_band_not_the_cumulative_one(self, client):
        """
        On this table the question is what EACH period did — the running figure would repeat
        the same number down the column.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._period_rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            first = client.get('/api/v1/deployments/deploy_1/booking-periods').json()['periods'][0]
        assert first['period_max_drawdown'] == 5.0     # the day's own, not account_max_drawdown
        assert (first['min_equity'], first['max_equity']) == (90.0, 110.0)

    def test_there_is_no_reconciliation_and_that_is_deliberate(self, client):
        """
        Across many runs no single run summary exists to sum against, so a check here could
        only compare the rows with themselves — a control total that holds by construction
        and can never fail (§48). Pinned as an ABSENCE so it cannot be added by reflex.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._period_rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            data = client.get('/api/v1/deployments/deploy_1/booking-periods').json()
        assert 'reconciles' not in data
        assert 'total_net_pnl' not in data and 'run_net_pnl' not in data

    def test_periods_of_an_unknown_deployment_are_a_404(self, client):
        ledger = MagicMock()
        ledger.read_rows.return_value = []
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger):
            r = client.get('/api/v1/deployments/nope/booking-periods')
        assert r.status_code == 404
        assert r.json()['error'] == 'deployment_not_found'

    def test_the_detail_route_filters_in_the_store(self, client):
        """
        Not after reading: `deployment_id` is the live counterpart of the sweep filter, and
        pulling the whole ledger to drop most of it is what the filter exists to avoid.
        """
        ledger = MagicMock()
        ledger.read_rows.return_value = self._rows()
        with patch('python.api.endpoints.deployments_router._ledger', return_value=ledger), \
                self._no_unfinished():
            client.get('/api/v1/deployments/deploy_1')
        ledger.read_rows.assert_called_once_with(deployment_id='deploy_1')


# ---------------------------------------------------------------------------
# Gaps
# ---------------------------------------------------------------------------

def _mock_coverage_report():
    """A coverage report with one expected closure and one real outage."""
    report = MagicMock()
    report.start_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    report.end_time = datetime(2026, 1, 31, tzinfo=timezone.utc)
    report.gap_counts = {'weekend': 4, 'large': 1, 'seamless': 0}
    report.gaps = [
        Gap(gap_seconds=172800.0, category=GapCategory.WEEKEND, reason='market closed',
            gap_start=datetime(2026, 1, 3, tzinfo=timezone.utc),
            gap_end=datetime(2026, 1, 5, tzinfo=timezone.utc)),
        Gap(gap_seconds=7200.0, category=GapCategory.LARGE, reason='no ticks received',
            gap_start=datetime(2026, 1, 8, 10, tzinfo=timezone.utc),
            gap_end=datetime(2026, 1, 8, 12, tzinfo=timezone.utc)),
    ]
    return report


class TestGaps:
    """A venue outage and a quiet weekend are different facts; the category is what says so."""

    def test_gaps_ok(self, client):
        cache = MagicMock()
        cache.get_report.return_value = _mock_coverage_report()
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.DataCoverageReportCache', return_value=cache),
        ):
            r = client.get('/api/v1/brokers/kraken_spot/symbols/BTCUSD/gaps')

        assert r.status_code == 200
        body = r.json()
        assert body['symbol'] == 'BTCUSD'
        assert len(body['gaps']) == 2
        assert {g['category'] for g in body['gaps']} == {'weekend', 'large'}

    def test_empty_categories_are_not_reported(self, client):
        """A zero count is noise — the reader wants what DID happen."""
        cache = MagicMock()
        cache.get_report.return_value = _mock_coverage_report()
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.DataCoverageReportCache', return_value=cache),
        ):
            r = client.get('/api/v1/brokers/kraken_spot/symbols/BTCUSD/gaps')

        assert 'seamless' not in r.json()['gap_counts']

    def test_missing_report_is_a_404(self, client):
        cache = MagicMock()
        cache.get_report.return_value = None
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.DataCoverageReportCache', return_value=cache),
        ):
            r = client.get('/api/v1/brokers/kraken_spot/symbols/BTCUSD/gaps')

        assert r.status_code == 404


def _report_with_origins() -> DataCoverageReport:
    """A report whose gaps lie in a venue's history and in our own collection, attributed."""
    report = DataCoverageReport(symbol='BTCUSD', broker_type='kraken_spot')
    report.start_time = datetime(2025, 1, 1, tzinfo=timezone.utc)
    report.end_time = datetime(2026, 10, 1, tzinfo=timezone.utc)

    def gap(start, hours, category, before, after=None):
        return Gap(gap_seconds=hours * 3600, category=category, reason='test',
                   gap_start=start, gap_end=start + timedelta(hours=hours),
                   file_before='A.parquet', file_after='A.parquet',
                   origin_class_before=before, origin_class_after=after or before)

    report.gaps = [
        gap(datetime(2025, 11, 1, 15, tzinfo=timezone.utc), 6.7, GapCategory.LARGE,
            OriginClass.EXTERNAL),
        gap(datetime(2026, 1, 24, 14, tzinfo=timezone.utc), 0.2, GapCategory.SHORT,
            OriginClass.EXTERNAL, OriginClass.PRODUCTION),
        gap(datetime(2026, 9, 20, 19, tzinfo=timezone.utc), 12.8, GapCategory.LARGE,
            OriginClass.PRODUCTION),
    ]
    report.gap_counts = {'short': 1, 'large': 2}
    return report


class TestGapsSayWhoseSilenceTheyAre:
    """A venue's history holds tens of thousands of gaps in which nobody traded; ours, a few."""

    def _get(self, client, query='', status=200):
        cache = MagicMock()
        cache.get_report.return_value = _report_with_origins()
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.DataCoverageReportCache', return_value=cache),
            patch.object(DataCoverageReport, 'attribute_gaps'),
        ):
            r = client.get(f'/api/v1/brokers/kraken_spot/symbols/BTCUSD/gaps{query}')
        assert r.status_code == status, r.text
        return r.json()

    def test_every_gap_carries_its_origin_and_the_seam_its_second(self, client):
        gaps = self._get(client)['gaps']
        assert [(g['data_origin_class'], g['data_origin_class_after']) for g in gaps] == [
            ('external', 'external'), ('external', 'production'), ('production', 'production')]

    def test_the_yearly_summary_counts_per_origin_and_declares_its_key(self, client):
        body = self._get(client)
        rows = {(row['year'], row['data_origin_class']): row for row in body['gaps_by_year']}
        assert rows[(2025, 'external')]['large'] == 1
        assert rows[(2026, 'production')]['large'] == 1
        assert body['keys'] == {'gaps': ['start'], 'gaps_by_year': ['year', 'data_origin_class']}

    def test_origin_class_narrows_the_gaps_and_never_the_overview(self, client):
        whole = self._get(client)
        narrowed = self._get(client, '?data_origin_class=production')
        assert [g['start'] for g in narrowed['gaps']] == ['2026-09-20T19:00:00+00:00']
        assert narrowed['gap_counts'] == whole['gap_counts']
        assert narrowed['gaps_by_year'] == whole['gaps_by_year']

    def test_since_keeps_the_gaps_that_start_at_or_after_it(self, client):
        gaps = self._get(client, '?since=2026-01-24T14:00:00')['gaps']
        assert [g['start'] for g in gaps] == ['2026-01-24T14:00:00+00:00',
                                              '2026-09-20T19:00:00+00:00']

    def test_a_since_that_is_no_iso_timestamp_is_refused(self, client):
        # Read as a datetime parameter, a bare year became Unix seconds in 1970, and the filter
        # silently served every gap
        body = self._get(client, '?since=2026', status=400)
        assert body['error'] == 'invalid_timestamp'

    def test_a_since_in_the_basic_iso_form_reads_as_that_day(self, client):
        gaps = self._get(client, '?since=20260901')['gaps']
        assert [g['start'] for g in gaps] == ['2026-09-20T19:00:00+00:00']


# ---------------------------------------------------------------------------
# Indicators — ATR
# ---------------------------------------------------------------------------

def _long_bars_df(rows: int = 200) -> pd.DataFrame:
    """Enough bars that a 14-period ATR is past its warmup well before the requested range."""
    stamps = pd.date_range('2026-01-01', periods=rows, freq='30min', tz='UTC')
    closes = [40000.0 + i * 5 for i in range(rows)]
    return pd.DataFrame({
        'timestamp': stamps,
        'open': closes,
        'high': [c + 50 for c in closes],
        'low': [c - 50 for c in closes],
        'close': closes,
        'volume': [1.0] * rows,
        'tick_count': [10] * rows,
    })


class TestAtrIndicator:

    def _call(self, client, **params):
        query = {
            'timeframe': 'M30',
            'from': '2026-01-03T00:00:00Z',
            'to': '2026-01-04T00:00:00Z',
        }
        query.update(params)
        with (
            patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=_mock_index()),
            patch('python.api.endpoints.bars_router.pd.read_parquet', return_value=_long_bars_df()),
        ):
            return client.get(
                '/api/v1/brokers/kraken_spot/symbols/BTCUSD/indicators/atr', params=query)

    def test_atr_ok(self, client):
        r = self._call(client)

        assert r.status_code == 200
        points = r.json()
        assert points, 'the range must produce values'
        assert all(set(p) == {'t', 'v'} for p in points)
        # Every bar spans exactly 100 with no gaps, so any average of the true range is 100.
        assert all(p['v'] == pytest.approx(100.0, abs=1.0) for p in points)

    def test_the_response_declares_its_smoothing(self, client):
        """
        "ATR" means Wilder's outside this project, and a caller cannot tell from the rows.
        The default is the standard and the header says so.
        """
        r = self._call(client)

        assert r.headers['X-Indicator-Smoothing'] == 'rma'
        assert r.headers['X-Indicator-Period'] == '14'
        assert r.headers['X-Indicator-Timeframe'] == 'M30'
        assert r.headers['X-Bar-Time-Basis'] == 'open'

    def test_a_named_variant_is_reachable_and_declared(self, client):
        r = self._call(client, smoothing='ema')

        assert r.status_code == 200
        assert r.headers['X-Indicator-Smoothing'] == 'ema'

    def test_an_unknown_smoothing_is_refused(self, client):
        r = self._call(client, smoothing='wilder')

        assert r.status_code == 422

    def test_an_out_of_range_period_is_refused_not_clamped(self, client):
        r = self._call(client, period=9999)

        assert r.status_code == 400
        assert r.json()['error'] == 'invalid_period'

    def test_an_empty_range_is_a_404(self, client):
        r = self._call(client, **{'from': '2030-01-01T00:00:00Z', 'to': '2030-01-02T00:00:00Z'})

        assert r.status_code == 404


class TestRunConfigSnapshot:
    """
    A run serves the configuration it was commissioned with.

    The run index carries two POINTERS — the snapshot's file name and its content id — and
    before this route nothing served what they point at, so a reader who saw a change mark
    between two sessions of a deployment could not ask WHAT changed.

    The two 404s are the point of these cases: an unknown run and a known run whose
    configuration cannot be resolved are different faults, and the second is ordinary rather
    than exceptional — a run older than the run-config store, or one whose registration failed.
    """

    def test_it_serves_the_snapshot_parsed(self, client):
        info = RunInfo(run_id='r1', group='autotrader', name='p', config_snapshot='autotrader_config.json',
                       config_id='abc123', start_time=_STARTED)
        snapshot = RunConfigSnapshot(run_id='r1', config_snapshot='autotrader_config.json',
                                     config_id='abc123', config={'profile_name': 'p', 'symbol': 'BTCUSD'})
        with patch('python.api.endpoints.reports_router.ReportStore') as store:
            store.return_value.get_config_snapshot.return_value = snapshot
            store.return_value.list_runs.return_value = [info]
            response = client.get('/api/v1/reports/runs/r1/config')
        assert response.status_code == 200
        body = response.json()
        assert body['config']['symbol'] == 'BTCUSD'
        assert body['config_id'] == 'abc123'

    def test_an_unknown_run_is_not_a_missing_snapshot(self, client):
        with patch('python.api.endpoints.reports_router.ReportStore') as store:
            store.return_value.get_config_snapshot.return_value = None
            store.return_value.list_runs.return_value = []
            response = client.get('/api/v1/reports/runs/nope/config')
        assert response.status_code == 404
        assert response.json()['error'] == 'run_not_found'

    def test_a_declared_but_unfiled_snapshot_says_so(self, client):
        # The run EXISTS — it died between the header write and the copy, or its file logging
        # was off. Reading that as "unknown run" sends a consumer after the wrong fault.
        info = RunInfo(run_id='r1', group='autotrader', name='p', config_snapshot='autotrader_config.json',
                       start_time=_STARTED)
        with patch('python.api.endpoints.reports_router.ReportStore') as store:
            store.return_value.get_config_snapshot.return_value = None
            store.return_value.list_runs.return_value = [info]
            response = client.get('/api/v1/reports/runs/r1/config')
        assert response.status_code == 404
        assert response.json()['error'] == 'config_snapshot_missing'
