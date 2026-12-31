"""
Trend Channel Reference — its own exits and its entries, driven tick by tick (#625).

The logic keeps its stop and target itself and trails the stop toward the market. The backtest
windows of this suite show the trail only where a trailed stop was the exit, and in them the
trailed positions ran on into their targets. So the trail is driven here directly: levels and
initial risk handed in through the logic's own restore hook, three ticks through its execution
pass, the stop read back through its snapshot — the public surface a restart uses.

The same pass tracks the one entry it allows at a time. An entry that ended without leaving a
position — refused, cancelled, or filled and closed before the pass saw it — has to let go of
that slot, or the logic never trades again; one that is still on its way must not.
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import List, Optional
from unittest.mock import MagicMock

import pytest

from python.framework.decision_logic.core.trend_channel_reference import TrendChannelReference
from python.framework.factory.decision_logic_factory import DecisionLogicFactory
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.types.decision_logic_types import Decision, DecisionLogicAction
from python.framework.types.market_types.market_data_types import TickData
from python.framework.types.portfolio_types.portfolio_trade_record_types import CloseReason
from python.framework.types.portfolio_types.portfolio_types import Position
from python.framework.types.trading_env_types.order_types import (
    ModificationResult,
    OrderAction,
    OrderDirection,
    OrderResult,
    OrderStatus,
    OrderType,
)
from python.framework.types.trading_env_types.own_exit_types import OwnExit

_T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)


class _FakeTradingApi:
    """What the execution pass asks while it manages positions and places one entry."""

    def __init__(self, positions: List[Position]):
        self.positions = positions
        self.closes: List[tuple] = []
        self.sent: List[OrderType] = []
        self.pipeline_busy = False
        self.active_order_ids: List[str] = []
        self.modify_accepted = True
        self.modifies: List[float] = []

    def get_current_time(self) -> datetime:
        return _T0

    def has_pipeline_orders(self) -> bool:
        return self.pipeline_busy

    def is_spot_mode(self) -> bool:
        return False

    def get_free_entry_capital(self, symbol: str, direction: OrderDirection) -> float:
        return 1e9

    def send_order(self, order_type: OrderType, **kwargs) -> OrderResult:
        self.sent.append(order_type)
        return OrderResult(order_id=f'ord_{len(self.sent)}', status=OrderStatus.PENDING,
                           action=OrderAction.OPEN)

    def cancel_limit_order(self, order_id: str) -> bool:
        return False

    def get_open_positions(self, symbol: Optional[str] = None) -> List[Position]:
        return list(self.positions)

    def get_position(self, position_id: str) -> Optional[Position]:
        return None

    def get_active_orders(self) -> list:
        return [SimpleNamespace(pending_order_id=oid) for oid in self.active_order_ids]

    def modify_limit_order(self, order_id: str, price: float) -> ModificationResult:
        self.modifies.append(price)
        return ModificationResult(success=self.modify_accepted)

    def is_pending_close(self, position_id: str) -> bool:
        return any(closed == position_id for closed, _ in self.closes)

    def has_in_flight_operation(self, order_id: str) -> bool:
        return False

    def close_position(self, position_id: str, lots=None, exit=None) -> OrderResult:
        self.closes.append((position_id, exit))
        return OrderResult(order_id=position_id, status=OrderStatus.PENDING,
                           action=OrderAction.CLOSE)


def _logic(tmp_path) -> TrendChannelReference:
    """
    The logic at its defaults, with a trail of one initial risk behind the price.

    Args:
        tmp_path: Where its log goes

    Returns:
        The logic
    """
    logger = ScenarioLogger('trend_channel_own_exits', 'trend_channel_own_exits', _T0,
                            'run_trend_channel_own_exits', log_root_override=tmp_path)
    # Through the factory, which fills the schema's defaults in
    return DecisionLogicFactory(logger).create_logic(
        logic_type='CORE/trend_channel_reference', logger=logger,
        logic_config={'trail_mult': 1.0})


def _flat(price: float) -> Decision:
    return Decision(action=DecisionLogicAction.FLAT, outputs={'reason': 'manage', 'price': price})


def _tick(bid: float) -> TickData:
    return TickData(timestamp=_T0, symbol='EURUSD', bid=bid, ask=bid + 0.1)


def _buy() -> Decision:
    return Decision(action=DecisionLogicAction.BUY, outputs={
        'reason': 'armed', 'gate': 'up', 'entry_price': 101.0, 'stop_loss': 99.0,
        'take_profit': 105.0, 'band_width': 4.0})


def test_the_trail_moves_the_own_stop_past_the_entry_and_the_stop_closes(tmp_path):
    logic = _logic(tmp_path)
    position = Position(position_id='pos_1', symbol='EURUSD', direction=OrderDirection.LONG,
                        lots=0.1, original_lots=0.1, entry_price=100.0, entry_time=_T0)
    api = _FakeTradingApi([position])
    logic.set_trading_api(api)
    logic.restore_state({
        'own_exit_levels': {'pos_1': {'stop': 95.0, 'target': 120.0}},
        'initial_risk': {'pos_1': 5.0},
        'partial_done': ['pos_1'],      # keeps the partial-close rung out of the way
    })

    # Price 108: the stop trails to one initial risk behind it, past the entry
    logic.execute_decision(_flat(108.0), _tick(108.0))
    stop = logic.get_state_snapshot()['own_exit_levels']['pos_1']['stop']
    assert stop == 103.0

    # Price 104: a trail that only tightens stays at 103
    logic.execute_decision(_flat(104.0), _tick(104.0))
    assert logic.get_state_snapshot()['own_exit_levels']['pos_1']['stop'] == 103.0
    assert api.closes == []

    # Price 102.9: the bid reached the trailed stop — the logic closes, naming it
    logic.execute_decision(_flat(102.9), _tick(102.9))
    assert api.closes == [('pos_1', OwnExit(CloseReason.SL_TRIGGERED, 103.0))]


def test_a_restore_takes_back_only_the_positions_the_framework_restored(tmp_path):
    logic = _logic(tmp_path)
    position = Position(position_id='pos_1', symbol='EURUSD', direction=OrderDirection.LONG,
                        lots=0.1, original_lots=0.1, entry_price=100.0, entry_time=_T0)
    logic.set_trading_api(_FakeTradingApi([position]))

    logic.restore_state({
        'own_exit_levels': {'pos_1': {'stop': 99.0, 'target': None},
                            'pos_9': {'stop': 50.0, 'target': None}},
        'initial_risk': {'pos_1': 1.0, 'pos_9': 2.0},
        'partial_done': ['pos_1', 'pos_9'],
    })

    snapshot = logic.get_state_snapshot()
    assert set(snapshot['own_exit_levels']) == {'pos_1'}
    assert snapshot['initial_risk'] == {'pos_1': 1.0}
    assert snapshot['partial_done'] == ['pos_1']


def test_an_entry_that_ended_without_a_position_frees_the_slot(tmp_path):
    """Neither a position nor resting nor on its way — the entry is over, and a new one may go.
    Kept tracked, it blocked every later entry: a backtest stopped trading for its last four
    and a half days after a stop fired on the entry's own fill tick."""
    logic = _logic(tmp_path)
    api = _FakeTradingApi([])
    logic.set_trading_api(api)

    logic.execute_decision(_buy(), _tick(100.0))
    assert api.sent == [OrderType.LIMIT]

    # The entry is gone from every place an order can be — the next armed setup goes out
    logic.execute_decision(_buy(), _tick(100.0))
    assert api.sent == [OrderType.LIMIT, OrderType.LIMIT]


def test_an_entry_still_on_its_way_keeps_the_slot(tmp_path):
    """In the submission pipeline an order is neither resting nor a position yet."""
    logic = _logic(tmp_path)
    api = _FakeTradingApi([])
    logic.set_trading_api(api)

    logic.execute_decision(_buy(), _tick(100.0))
    api.pipeline_busy = True
    logic.execute_decision(_buy(), _tick(100.0))

    assert api.sent == [OrderType.LIMIT]


def _resting_entry_with_a_moved_band(tmp_path) -> tuple:
    """
    A resting LIMIT entry whose band has since moved far enough to re-price it.

    The band reaches the logic the way it always does, through its compute pass, from stand-ins
    for the two workers.

    Args:
        tmp_path: Where the log goes

    Returns:
        (the logic, its trading API)
    """
    logic = _logic(tmp_path)
    api = _FakeTradingApi([])
    logic.set_trading_api(api)
    logic.execute_decision(_buy(), _tick(100.0))
    api.active_order_ids = ['ord_1']
    signals = {'direction': 'up', 'upper': 110.0, 'lower': 90.0, 'position_raw': 0.5}
    stand_in = SimpleNamespace(get_signal=signals.get)
    logic.compute_tick(_tick(100.0), {'h1_trend': stand_in, 'm15_channel': stand_in})
    return logic, api


def test_a_refused_re_price_leaves_the_levels_and_is_not_sent_again(tmp_path):
    """The order stays where it was, so its levels do; nothing else bounds the call, so the
    refused price must not go out again on every pass."""
    logic, api = _resting_entry_with_a_moved_band(tmp_path)
    api.modify_accepted = False
    levels_before = logic.get_state_snapshot()['own_exit_levels']['ord_1']

    logic.execute_decision(_flat(100.0), _tick(100.0))
    logic.execute_decision(_flat(100.0), _tick(100.0))

    assert api.modifies == [90.0]
    assert logic.get_state_snapshot()['own_exit_levels']['ord_1'] == levels_before


def test_an_accepted_re_price_moves_the_levels_with_the_order(tmp_path):
    logic, api = _resting_entry_with_a_moved_band(tmp_path)
    levels_before = logic.get_state_snapshot()['own_exit_levels']['ord_1']

    logic.execute_decision(_flat(100.0), _tick(100.0))

    assert api.modifies == [90.0]
    assert logic.get_state_snapshot()['own_exit_levels']['ord_1'] != levels_before


class _LotGridApi(_FakeTradingApi):
    """A venue's lot grid, an account model, and the size each close is sent with."""

    def __init__(self, positions: List[Position], spot: bool, volume_min: float,
                 volume_step: float):
        super().__init__(positions)
        self.spot = spot
        self.spec = SimpleNamespace(volume_min=volume_min, volume_step=volume_step)
        self.closed_lots: List[Optional[float]] = []

    def is_spot_mode(self) -> bool:
        return self.spot

    def get_symbol_spec(self, symbol: str) -> SimpleNamespace:
        return self.spec

    def close_position(self, position_id: str, lots=None, exit=None) -> OrderResult:
        self.closed_lots.append(lots)
        return super().close_position(position_id, lots=lots, exit=exit)


@pytest.mark.parametrize('spot_mode', [False, True])
@pytest.mark.parametrize('entry_lots, volume_min, volume_step, expected', [
    (0.004, 0.002, 1e-08, 0.002),   # Kraken ETHUSD at its smallest: two decimals made this 0.0
    (0.03, 0.002, 1e-08, 0.015),    # two decimals made this 0.01
    (0.03, 0.01, 0.01, 0.01),       # MT5's grid: unchanged
])
def test_the_partial_close_is_sized_on_the_symbol_s_lot_grid(
        tmp_path, spot_mode, entry_lots, volume_min, volume_step, expected):
    """Half the original lots, rounded down onto the symbol's grid — not onto two decimals."""
    logic = _logic(tmp_path)
    position = Position(position_id='pos_1', symbol='ETHUSD', direction=OrderDirection.LONG,
                        lots=entry_lots, original_lots=entry_lots, entry_price=2700.0,
                        entry_time=_T0)
    api = _LotGridApi([position], spot_mode, volume_min, volume_step)
    logic.set_trading_api(api)
    logic.restore_state({
        'own_exit_levels': {'pos_1': {'stop': 2690.0, 'target': 2800.0}},
        'initial_risk': {'pos_1': 10.0},
        'partial_done': [],
    })

    # 2711 is 1.1 R: past the rung at 1.0 R, short of the target and the trailed stop
    tick = TickData(timestamp=_T0, symbol='ETHUSD', bid=2711.0, ask=2711.1)
    logic.execute_decision(_flat(2711.0), tick)

    assert api.closed_lots == [expected]
    assert logic.get_state_snapshot()['partial_done'] == ['pos_1']


def test_a_hold_below_the_capital_floor_is_logged_once_and_its_end_once(tmp_path):
    """Below min_entry_capital no entry goes out, and the log says why — once, not per tick."""
    logic = _logic(tmp_path)
    logic.min_entry_capital = 20.0
    api = _FakeTradingApi([])
    logic.set_trading_api(api)
    logic.logger = MagicMock()
    capital = {'free': 14.2}
    api.get_free_entry_capital = lambda symbol, direction: capital['free']

    logic.execute_decision(_buy(), _tick(100.0))
    logic.execute_decision(_buy(), _tick(100.0))
    assert api.sent == []
    held = [c.args[0] for c in logic.logger.info.call_args_list if 'Entries held' in c.args[0]]
    assert held == ['Entries held: free entry capital 14.20 is below min_entry_capital 20.00; '
                    'no entry opens until it is back']

    capital['free'] = 25.0
    logic.execute_decision(_buy(), _tick(100.0))
    assert api.sent == [OrderType.LIMIT]
    resumed = [c.args[0] for c in logic.logger.info.call_args_list if 'Entries resume' in c.args[0]]
    assert resumed == ['Entries resume: free entry capital 25.00 is back at min_entry_capital 20.00']
