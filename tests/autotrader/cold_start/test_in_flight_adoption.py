"""
Following an Order of Ours Still in Flight at the Start (#652-D)

A session killed between a market submit and its fill can leave the order still working at the venue
when the next session starts. Its fill may come yet, so #652-A holds the session's entries over it —
until a person lifted the hold, even when the order filled a second later. The start now adopts a market
buy of ours with nothing executed: the session's ordinary poll books its fill at the venue's price and
fee, the balance moves as for any fill, and where the hold stands over such orders alone, it lifts by
itself once each has ended with an outcome the venue reported. Nothing is ever sent again.

What stays held, for the operator: a sell, a part already executed, another instrument, a buy beside a
sell of ours that executed anything or a restored short (it may be a close), an id the book already
holds, a read that did not complete, another fill the book does not hold, and an ending that says we
stopped asking — which says so out of band. A sell of ours still open with nothing executed does not
stop the buy from being followed.

The venue is the mock adapter, which works the order the stopped process sent.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

import pytest

from python.framework.autotrader.cold_start.cold_start_adopter import ColdStartAdopter
from python.framework.autotrader.safety.in_flight_order_lifter import (
    OBSERVED_ENDING,
    InFlightOrderLifter,
)
from python.framework.autotrader.safety.unbooked_fill_hold import hold_entries_over_unbooked_fills
from python.framework.persistence.cold_start_state_store import ColdStartStateStore
from python.framework.testing.mock_broker_adapter import MockExecutionMode
from python.framework.testing.mock_order_execution import MockOrderExecution
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.types.autotrader_types.cold_start_types import BootFill, BootFillClass, BootRead
from python.framework.types.autotrader_types.operator_alert_types import (
    OperatorAlertKind,
    OperatorAlertLevel,
)
from python.framework.types.config_types.autotrader_defaults_config_types import ColdStartDefaults
from python.framework.types.live_types.live_execution_types import BrokerOrderStatus
from python.framework.types.live_types.reconciliation_types import BrokerOrder
from python.framework.types.persistence_types import PositionCarryOver
from python.framework.types.trading_env_types.entry_hold_types import EntryHoldLift, EntryHoldReason
from python.framework.types.trading_env_types.order_event_types import (
    ENDING_EVENT_TYPES,
    OrderEvent,
    OrderEventType,
)
from python.framework.types.trading_env_types.order_types import OrderDirection, OrderType
from python.framework.utils.run_id_utils import build_client_order_id
from tests.autotrader.cold_start.conftest import PREVIOUS_SESSION_KEY

_WRITTEN_AGO = timedelta(minutes=10)
_PRICE = 61000.0


class _Alerts:
    """Records what would have gone out of band."""

    def __init__(self):
        self.sent: List[tuple] = []

    def send(self, kind, level, title, detail='') -> None:
        self.sent.append((kind, level, title))


def _key(counter: int) -> str:
    """The wire key the stopped session sent an order under."""
    return build_client_order_id(PREVIOUS_SESSION_KEY, f'pos_btcusd_{counter}')


def _in_flight(ref: str, counter: int, direction=OrderDirection.LONG, filled: float = 0.0,
               symbol: str = 'BTCUSD') -> BrokerOrder:
    """A market order of ours the venue lists open at the start."""
    return BrokerOrder(
        broker_ref=ref, symbol=symbol, direction=direction, order_type=OrderType.MARKET,
        lots=0.001, status=BrokerOrderStatus.PENDING, filled_lots=filled,
        client_order_id=_key(counter))


def _note(position_id: str = 'pos_btcusd_7', direction: str = 'long') -> PositionCarryOver:
    """A remembered spot position, as the stopped session wrote it down."""
    return PositionCarryOver(
        position_id=position_id, symbol='BTCUSD', direction=direction, lots=0.001,
        original_lots=0.001, entry_price=60000.0, entry_time='2026-11-24T02:00:00+00:00',
        entry_type='market', contract_size=1)


def _remember(store: ColdStartStateStore, tmp_path: Path,
              notes: Optional[List[PositionCarryOver]] = None) -> datetime:
    """Write the carry-over as the stopped session left it, dated back; return its write instant."""
    store.save(session_key=PREVIOUS_SESSION_KEY, highest_position_counter=7,
               open_positions=list(notes or []))
    written_at = datetime.now(timezone.utc) - _WRITTEN_AGO
    for document in (tmp_path / 'cold_start_state').glob('*.json'):
        envelope = json.loads(document.read_text())
        envelope['saved_at_utc'] = written_at.isoformat()
        document.write_text(json.dumps(envelope))
    return written_at


def _venue(mode: MockExecutionMode = MockExecutionMode.DELAYED_FILL,
           ) -> Tuple[MockOrderExecution, LiveTradeExecutor]:
    """A spot session's mock venue and executor, flat in BTC."""
    mock = MockOrderExecution(mode=mode, spot_mode=True, initial_balances={'USD': 1000.0, 'BTC': 0.0})
    executor = mock.create_executor()
    executor.broker.adapter.set_broker_balances({'ZUSD': 1000.0, 'XXBT': 0.0})
    return mock, executor


def _start(executor: LiveTradeExecutor, store, logger, open_orders: List[BrokerOrder],
           closed: Optional[List[BrokerOrder]] = None) -> BootRead:
    """
    Run the boot step with these orders open at the venue, each worked by it; return the boot read.
    """
    adapter = executor.broker.adapter
    adapter.set_broker_orders(open_orders)
    adapter.set_closed_broker_orders(list(closed or []))
    for order in open_orders:
        adapter.work_order(order.broker_ref, order.symbol, order.direction, order.lots, _PRICE)
    adopter = ColdStartAdopter(
        executor=executor, store=store, config=ColdStartDefaults(adoption_mode='auto'),
        symbol='BTCUSD', logger=logger, dry_run=False, interactive=False)
    assert adopter.run() is True
    boot_read = adopter.get_boot_read()
    assert boot_read is not None
    return boot_read


def _hold(boot_read: BootRead, executor: LiveTradeExecutor, logger,
          alerts: _Alerts) -> Optional[InFlightOrderLifter]:
    """Hold the entries as the session does after its cold start, and watch the adopted orders."""
    assert hold_entries_over_unbooked_fills(boot_read, executor, attended=False,
                                            operator_alerts=alerts, logger=logger) is True
    if not boot_read.holds_only_adopted_orders():
        return None
    return InFlightOrderLifter(boot_read, executor, alerts, logger)


class TestWhatTheStartAdopts:

    def test_a_market_buy_of_ours_is_adopted_and_still_holds(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        _, executor = _venue()

        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])

        (fill,) = boot_read.fills
        assert (fill.fill_class, fill.adopted_order_id) == (BootFillClass.IN_FLIGHT, 'pos_btcusd_8')
        assert boot_read.holds_entries(), 'its fill may come yet'
        assert boot_read.holds_only_adopted_orders()
        (pending,) = executor.get_request_processor().get_pending_orders()
        assert (pending.pending_order_id, pending.broker_ref, pending.client_order_id) == (
            'pos_btcusd_8', 'OQX3', _key(8))
        assert pending.timing.submitted_at is None, 'this session sent nothing'

    def test_it_is_recorded_as_adopted_and_counted(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        _, executor = _venue()
        events: List[OrderEvent] = []
        executor.add_order_event_listener(events.append)

        _start(executor, store, logger, [_in_flight('OQX3', 8)])

        assert [(e.event_type, e.order_id) for e in events] == [
            (OrderEventType.ADOPTED, 'pos_btcusd_8')]
        assert executor.get_execution_stats().orders_adopted == 1

    def test_the_hold_says_it_lifts_by_itself(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        _, executor = _venue()
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])

        _hold(boot_read, executor, logger, _Alerts())

        assert any('lifts by itself' in error for error in logger.errors)

    def test_the_hold_names_the_size_of_the_order_in_flight(self, store, logger, tmp_path):
        # Not what it executed so far, which would read as a buy of nothing
        _remember(store, tmp_path)
        _, executor = _venue()
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])

        assert 'BUY 0.001 BTCUSD (order OQX3, 0.0 of it executed, no close instant' in (
            boot_read.describe())

    @pytest.mark.parametrize('order, notes', [
        (_in_flight('OQX3', 8, direction=OrderDirection.SHORT), None),
        (_in_flight('OQX3', 8, filled=0.0004), None),
        (_in_flight('OQX3', 8, symbol='ETHUSD'), None),
        (_in_flight('OQX3', 7), [_note('pos_btcusd_7')]),
        (_in_flight('OQX3', 8), [_note('pos_btcusd_5', direction='short')]),
    ], ids=['a sell', 'a part executed', 'another instrument', 'an id the book holds',
            'beside a restored short'])
    def test_what_is_not_adopted_stays_held_for_the_operator(
            self, store, logger, tmp_path, order, notes):
        _remember(store, tmp_path, notes)
        _, executor = _venue()

        boot_read = _start(executor, store, logger, [order])

        assert boot_read.get_adopted_fills() == []
        assert boot_read.holds_entries()
        assert not boot_read.holds_only_adopted_orders(), 'only the operator lifts this hold'
        assert executor.get_request_processor().get_pending_orders() == []

    def test_a_buy_beside_a_resting_sell_of_ours_is_adopted(self, store, logger, tmp_path):
        # The sell executed nothing, so it made no short the buy could close: it is the exit of
        # another position, and the buy holds nothing it could close
        _remember(store, tmp_path)
        _, executor = _venue()
        resting_sell = BrokerOrder(
            broker_ref='ORST', symbol='BTCUSD', direction=OrderDirection.SHORT,
            order_type=OrderType.LIMIT, lots=0.001, status=BrokerOrderStatus.PENDING, price=63000.0,
            client_order_id=_key(6))

        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8), resting_sell])

        assert [fill.adopted_order_id for fill in boot_read.get_adopted_fills()] == ['pos_btcusd_8']
        assert boot_read.holds_only_adopted_orders(), 'it lifts by itself once the buy has ended'

    def test_a_buy_beside_a_sell_of_ours_in_flight_is_followed_and_the_sell_holds(
            self, store, logger, tmp_path):
        # The sell in flight keeps the hold for the operator; the buy is booked as it fills
        _remember(store, tmp_path)
        _, executor = _venue()

        boot_read = _start(executor, store, logger, [
            _in_flight('OQX3', 8), _in_flight('OQX4', 9, direction=OrderDirection.SHORT)])

        assert [fill.adopted_order_id for fill in boot_read.get_adopted_fills()] == ['pos_btcusd_8']
        assert not boot_read.holds_only_adopted_orders(), 'only the operator lifts this hold'

    def test_a_buy_beside_a_sell_of_ours_with_a_part_executed_is_not_adopted(
            self, store, logger, tmp_path):
        # Its key no longer says whether it opens or closes (#487)
        _remember(store, tmp_path)
        _, executor = _venue()

        boot_read = _start(executor, store, logger, [
            _in_flight('OQX3', 8),
            _in_flight('OQX4', 9, direction=OrderDirection.SHORT, filled=0.0004)])

        assert boot_read.get_adopted_fills() == []
        assert executor.get_request_processor().get_pending_orders() == []

    def test_a_buy_beside_a_sell_of_ours_closed_in_the_read_is_not_adopted(
            self, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        _, executor = _venue()
        closed_sell = BrokerOrder(
            broker_ref='OQX2', symbol='BTCUSD', direction=OrderDirection.SHORT,
            order_type=OrderType.MARKET, lots=0.001, status=BrokerOrderStatus.FILLED,
            filled_lots=0.001, client_order_id=_key(9), ts_event=written_at + timedelta(minutes=3),
            average_fill_price=_PRICE, reported_fee=0.16)

        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)], closed=[closed_sell])

        assert boot_read.get_adopted_fills() == []
        assert executor.get_request_processor().get_pending_orders() == []

    def test_a_partly_executed_order_carries_what_executed(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        _, executor = _venue()

        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8, filled=0.0004)])

        (fill,) = boot_read.fills
        assert fill.filled_lots == 0.0004, 'a part executed is a fill the book does not hold'

    def test_a_margin_session_adopts_nothing(self, store, logger, tmp_path):
        # Its positions come back from the venue itself (#209): no boot read, nothing followed
        _remember(store, tmp_path)
        executor = MockOrderExecution(mode=MockExecutionMode.DELAYED_FILL).create_executor()
        executor.broker.adapter.set_broker_orders([_in_flight('OQX3', 8)])
        adopter = ColdStartAdopter(
            executor=executor, store=store, config=ColdStartDefaults(adoption_mode='auto'),
            symbol='BTCUSD', logger=logger, dry_run=False, interactive=False)

        assert adopter.run() is True
        assert adopter.get_boot_read() is None
        assert executor.get_request_processor().get_pending_orders() == []


class TestItsFillIsBookedByThePoll:

    def test_the_fill_opens_the_position_and_moves_the_balance(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        mock, executor = _venue()
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])
        _hold(boot_read, executor, logger, _Alerts())

        mock.feed_tick(executor, bid=60999.0, ask=61001.0)

        position = executor.portfolio.get_position('pos_btcusd_8')
        assert position is not None and position.lots == 0.001
        assert position.broker_ref == 'OQX3'
        balances = executor.portfolio.get_balances()
        assert balances['BTC'] == pytest.approx(0.001), (
            'the order was open at the start\'s read, after the seed: its fill is not in the seed')
        assert balances['USD'] < 1000.0

    def test_the_hold_lifts_by_observation(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        mock, executor = _venue()
        alerts = _Alerts()
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])
        _hold(boot_read, executor, logger, alerts)

        mock.feed_tick(executor, bid=60999.0, ask=61001.0)

        holds = executor.get_entry_holds()
        assert not holds.is_held(EntryHoldReason.UNBOOKED_FILL)
        (hold,) = holds.get_all()
        assert hold.lifted_by == EntryHoldLift.OBSERVED
        assert any('Entries lifted' in info and 'pos_btcusd_8 filled' in info for info in logger.infos)
        assert OperatorAlertKind.ENTRIES_LIFTED in [kind for kind, _, _ in alerts.sent]

    def test_nothing_is_sent_again(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        mock, executor = _venue()
        events: List[OrderEvent] = []
        executor.add_order_event_listener(events.append)
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])
        _hold(boot_read, executor, logger, _Alerts())

        mock.feed_tick(executor, bid=60999.0, ask=61001.0)

        assert OrderEventType.SUBMITTED not in [e.event_type for e in events]
        assert [e.event_type for e in events if e.order_id == 'pos_btcusd_8'] == [
            OrderEventType.ADOPTED, OrderEventType.FILLED], 'adopted, then filled: no acceptance'

    def test_a_fill_between_the_two_reads_is_booked_once(self, store, logger, tmp_path):
        # Open at the open-orders read, filled before the closed-orders read: found in both. The start
        # refuses to book the closed one, adopts the open one, and the poll books the fill
        written_at = _remember(store, tmp_path)
        mock, executor = _venue()
        closed = BrokerOrder(
            broker_ref='OQX3', symbol='BTCUSD', direction=OrderDirection.LONG,
            order_type=OrderType.MARKET, lots=0.001, status=BrokerOrderStatus.FILLED,
            filled_lots=0.001, client_order_id=_key(8), ts_event=written_at + timedelta(minutes=9),
            average_fill_price=_PRICE, reported_fee=0.244)
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)], closed=[closed])
        assert boot_read.get_booked_fills() == []
        assert boot_read.holds_only_adopted_orders(), 'the closed entry is the adopted order'
        _hold(boot_read, executor, logger, _Alerts())

        mock.feed_tick(executor, bid=60999.0, ask=61001.0)

        assert [p.position_id for p in executor.portfolio.get_open_positions()] == ['pos_btcusd_8']
        assert executor.portfolio.get_balances()['BTC'] == pytest.approx(0.001)
        assert not executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)


class TestAnOrderTheVenueEndedWithoutAFill:

    def test_it_lifts_the_hold_and_books_nothing(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        mock, executor = _venue(MockExecutionMode.TIMEOUT)
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])
        _hold(boot_read, executor, logger, _Alerts())
        executor.broker.adapter.end_at_venue('OQX3')

        mock.feed_tick(executor, bid=60999.0, ask=61001.0)

        assert executor.portfolio.get_open_positions() == []
        assert executor.portfolio.get_balances() == {'USD': 1000.0, 'BTC': 0.0}
        (hold,) = executor.get_entry_holds().get_all()
        assert hold.lifted_by == EntryHoldLift.OBSERVED

    def test_while_it_still_works_the_hold_stands(self, store, logger, tmp_path):
        _remember(store, tmp_path)
        mock, executor = _venue(MockExecutionMode.TIMEOUT)
        boot_read = _start(executor, store, logger, [_in_flight('OQX3', 8)])
        _hold(boot_read, executor, logger, _Alerts())

        mock.feed_tick(executor, bid=60999.0, ask=61001.0)

        assert executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)


class TestWhatKeepsTheHold:

    @staticmethod
    def _adopted(ref: str, order_id: str) -> BootFill:
        """An order in flight the start adopted, as the boot read records it."""
        return BootFill(
            client_order_id=_key(8), broker_ref=ref, symbol='BTCUSD', direction=OrderDirection.LONG,
            lots=0.001, filled_lots=0.0, closed_at=None, fill_class=BootFillClass.IN_FLIGHT,
            reason='still working', adopted_order_id=order_id)

    @staticmethod
    def _read(fills: List[BootFill], complete: bool = True) -> BootRead:
        now = datetime.now(timezone.utc)
        return BootRead(written_at=now, read_from=now, read_to=now, complete=complete, fills=fills)

    @staticmethod
    def _ending(event_type: OrderEventType, ref: str) -> OrderEvent:
        return OrderEvent(seq=9, event_type=event_type, order_id='pos_btcusd_8', broker_ref=ref)

    def test_an_incomplete_read(self):
        assert not self._read([self._adopted('OQX3', 'pos_btcusd_8')],
                              complete=False).holds_only_adopted_orders()

    def test_another_fill_the_book_does_not_hold(self):
        unclear = BootFill(
            client_order_id=_key(6), broker_ref='OQX1', symbol='BTCUSD', direction=OrderDirection.LONG,
            lots=0.001, filled_lots=0.0005, closed_at=None, fill_class=BootFillClass.UNCLEAR,
            reason='a partial fill')
        assert not self._read([self._adopted('OQX3', 'pos_btcusd_8'),
                               unclear]).holds_only_adopted_orders()

    @pytest.mark.parametrize('ending', [OrderEventType.UNACCOUNTED, OrderEventType.UNDELIVERED])
    def test_an_ending_that_says_we_do_not_know(self, spot_executor, logger, ending):
        spot_executor.get_entry_holds().hold(EntryHoldReason.UNBOOKED_FILL, None, 'in flight')
        alerts = _Alerts()
        lifter = InFlightOrderLifter(self._read([self._adopted('OQX3', 'pos_btcusd_8')]),
                                     spot_executor, alerts, logger)

        lifter.observe(self._ending(ending, 'OQX3'))
        lifter.observe(self._ending(OrderEventType.FILLED, 'OQX3'))

        assert spot_executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL), (
            'a later answer under the same reference does not undo the first ending')
        assert any('Entries stay held' in warning for warning in logger.warnings)
        # The start's alert said the hold lifts by itself: the operator is told it will not
        assert [(kind, level) for kind, level, _ in alerts.sent] == [
            (OperatorAlertKind.ENTRIES_HELD, OperatorAlertLevel.WARNING)]

    def test_no_word_when_the_hold_no_longer_stands(self, spot_executor, logger):
        alerts = _Alerts()
        lifter = InFlightOrderLifter(self._read([self._adopted('OQX3', 'pos_btcusd_8')]),
                                     spot_executor, alerts, logger)

        lifter.observe(self._ending(OrderEventType.UNACCOUNTED, 'OQX3'))

        assert alerts.sent == []
        assert not any('Entries stay held' in warning for warning in logger.warnings)

    def test_one_of_two_adopted_orders_still_working(self, spot_executor, logger):
        spot_executor.get_entry_holds().hold(EntryHoldReason.UNBOOKED_FILL, None, 'in flight')
        lifter = InFlightOrderLifter(
            self._read([self._adopted('OQX3', 'pos_btcusd_8'), self._adopted('OQX4', 'pos_btcusd_9')]),
            spot_executor, _Alerts(), logger)

        lifter.observe(self._ending(OrderEventType.FILLED, 'OQX3'))
        assert spot_executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)

        lifter.observe(self._ending(OrderEventType.CANCELLED, 'OQX4'))
        assert not spot_executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)

    def test_an_ending_of_another_order_is_not_heard(self, spot_executor, logger):
        spot_executor.get_entry_holds().hold(EntryHoldReason.UNBOOKED_FILL, None, 'in flight')
        lifter = InFlightOrderLifter(self._read([self._adopted('OQX3', 'pos_btcusd_8')]),
                                     spot_executor, _Alerts(), logger)

        lifter.observe(self._ending(OrderEventType.FILLED, 'MOCK-000001'))

        assert spot_executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)


class TestTheEndingsAreJudgedCompletely:

    def test_every_ending_says_whether_it_is_observed(self):
        assert set(OBSERVED_ENDING) == set(ENDING_EVENT_TYPES)
