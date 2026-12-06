"""
Booking a Buy the Boot Read Proved (#652-B)

A resting limit buy of ours that filled while the bot was down used to hold the next session's entries
until the operator reconciled the account by hand. The closed-order record already names everything a
live fill is booked from — our key, the executed volume, the average price, the fee, the close instant —
so the start now books it as the position the stopped session would have written down.

Every case that leaves a doubt keeps the fill held, with the reason on the fill: a sell, an order the
venue still lists open, a sell of ours still open beside it, a fill without its price or fee, an account
that moved between the two balance reads of the start, an incomplete read, an earlier hold of this kind,
a smaller short in the book or a sell in the same read. A partial fill never reaches the booking: the
read files it unclear (the boot-read tests).

The venue is the mock adapter. The session's seed is the account AFTER the fill, as a real start reads
it before the cold start: 0.001 BTC bought for 61 000 USD and a fee of 0.244 USD.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import pytest

from python.framework.autotrader.cold_start.boot_entry_booker import BootEntryBooker
from python.framework.autotrader.cold_start.cold_start_adopter import ColdStartAdopter
from python.framework.persistence.cold_start_state_store import ColdStartStateStore
from python.framework.testing.mock_broker_adapter import MockExecutionMode
from python.framework.testing.mock_order_execution import MockOrderExecution
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.types.autotrader_types.cold_start_types import BootFill, BootFillClass, BootRead
from python.framework.types.config_types.autotrader_defaults_config_types import ColdStartDefaults
from python.framework.types.live_types.live_execution_types import BrokerOrderStatus
from python.framework.types.live_types.reconciliation_types import BrokerOrder
from python.framework.types.persistence_types import BootReadHoldCarryOver, PositionCarryOver
from python.framework.types.portfolio_types.portfolio_trade_record_types import EntryType
from python.framework.types.trading_env_types.order_types import OrderDirection, OrderType
from python.framework.utils.run_id_utils import build_client_order_id
from tests.autotrader.cold_start.conftest import PREVIOUS_SESSION_KEY

_WRITTEN_AGO = timedelta(minutes=10)

# The account after the fill, as the session's seed and the start's own read both see it
_SEED = {'USD': 938.756, 'BTC': 0.001}
_VENUE = {'ZUSD': 938.756, 'XXBT': 0.001}


@pytest.fixture
def held_executor() -> LiveTradeExecutor:
    """A spot executor seeded with the account as it stands after the stopped session's fill."""
    executor = MockOrderExecution(
        mode=MockExecutionMode.TIMEOUT, spot_mode=True, initial_balances=dict(_SEED)).create_executor()
    executor.broker.adapter.set_broker_balances(dict(_VENUE))
    return executor


def _key(counter: int) -> str:
    """The wire key the stopped session sent an order under."""
    return build_client_order_id(PREVIOUS_SESSION_KEY, f'pos_btcusd_{counter}')


def _filled(ref: str, counter: int, closed_at: datetime, direction=OrderDirection.LONG,
            order_type=OrderType.LIMIT, lots: float = 0.001, filled: Optional[float] = None,
            price: Optional[float] = 61000.0, fee: Optional[float] = 0.244) -> BrokerOrder:
    """An order the venue reports closed with its execution, as the boot read receives it."""
    return BrokerOrder(
        broker_ref=ref, symbol='BTCUSD', direction=direction, order_type=order_type,
        lots=lots, status=BrokerOrderStatus.FILLED, price=60990.0,
        filled_lots=lots if filled is None else filled,
        client_order_id=_key(counter), ts_event=closed_at,
        average_fill_price=price, reported_fee=fee)


def _remember(store: ColdStartStateStore, tmp_path: Path,
              notes: Optional[List[PositionCarryOver]] = None,
              hold: Optional[BootReadHoldCarryOver] = None) -> datetime:
    """Write the carry-over as the stopped session left it, dated back; return its write instant."""
    store.save(session_key=PREVIOUS_SESSION_KEY, highest_position_counter=7,
               open_positions=list(notes or []), write_boot_read_hold=hold is not None,
               boot_read_hold=hold)
    written_at = datetime.now(timezone.utc) - _WRITTEN_AGO
    for document in (tmp_path / 'cold_start_state').glob('*.json'):
        envelope = json.loads(document.read_text())
        envelope['saved_at_utc'] = written_at.isoformat()
        document.write_text(json.dumps(envelope))
    return written_at


def _adopter(executor, store, logger) -> ColdStartAdopter:
    """The boot step under test, adopting without asking."""
    return ColdStartAdopter(
        executor=executor, store=store, config=ColdStartDefaults(adoption_mode='auto'),
        symbol='BTCUSD', logger=logger, dry_run=False, interactive=False)


def _start(executor, store, logger) -> BootRead:
    """Run the boot step and hand back its boot read."""
    adopter = _adopter(executor, store, logger)
    assert adopter.run() is True
    boot_read = adopter.get_boot_read()
    assert boot_read is not None
    return boot_read


class TestAFilledLimitBuy:

    def test_it_is_booked_as_the_position_the_stopped_session_would_have_written(
            self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        closed_at = written_at + timedelta(minutes=3)
        held_executor.broker.adapter.set_closed_broker_orders([_filled('OQX8', 8, closed_at)])

        boot_read = _start(held_executor, store, logger)

        (fill,) = boot_read.fills
        assert fill.fill_class == BootFillClass.UNBOOKED_ENTRY, 'the class says what the read found'
        assert fill.booked_position_id == 'pos_btcusd_8', 'the id the stopped session minted'
        position = held_executor.portfolio.get_position('pos_btcusd_8')
        assert position is not None
        assert position.direction == OrderDirection.LONG
        assert position.lots == 0.001
        assert position.entry_price == 61000.0, 'the venue\'s average price, not the limit price'
        assert position.entry_time == closed_at
        assert position.entry_type == EntryType.LIMIT
        assert position.broker_ref == 'OQX8'
        assert [fee.cost for fee in position.fees] == [0.244], 'the venue\'s fee, as a live fill books it'
        assert any('booked from the venue' in w and 'pos_btcusd_8' in w for w in logger.warnings)

    def test_it_holds_no_entries(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3))])

        boot_read = _start(held_executor, store, logger)

        assert not boot_read.holds_entries(), 'a start whose every fill was booked holds nothing'
        assert boot_read.get_holding_fills() == []
        assert [fill.booked_position_id for fill in boot_read.get_booked_fills()] == ['pos_btcusd_8']

    def test_no_balance_moves_and_the_fee_stays_out_of_this_run(
            self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3))])

        _start(held_executor, store, logger)

        assert held_executor.portfolio.get_balances() == _SEED, (
            'the seed already holds the fill; moving it again would take the coins twice')
        assert held_executor.portfolio.get_portfolio_statistics().total_fees == 0.0, (
            'the run\'s account was seeded after the fee was paid')

    def test_a_later_id_is_never_the_booked_one(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 48, written_at + timedelta(minutes=3))])

        _start(held_executor, store, logger)

        assert held_executor.portfolio.get_next_position_id('BTCUSD') != 'pos_btcusd_48'
        assert int(held_executor.portfolio.get_next_position_id('BTCUSD').rsplit('_', 1)[-1]) > 48

    def test_a_market_buy_is_booked_as_a_market_entry(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3), order_type=OrderType.MARKET)])

        _start(held_executor, store, logger)

        position = held_executor.portfolio.get_position('pos_btcusd_8')
        assert position is not None and position.entry_type == EntryType.MARKET


class TestWhatStaysHeld:

    def _held_reason(self, boot_read: BootRead) -> str:
        """The one fill the start left held, and the reason it carries."""
        (fill,) = boot_read.get_holding_fills()
        assert fill.booked_position_id is None
        assert boot_read.holds_entries()
        return fill.reason

    def test_a_sell(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3), direction=OrderDirection.SHORT)])
        reason = self._held_reason(_start(held_executor, store, logger))
        assert 'not booked: a sell' in reason

    def test_an_order_with_no_reported_fee(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3), fee=None)])
        reason = self._held_reason(_start(held_executor, store, logger))
        assert 'no close instant, average price or fee' in reason

    def test_an_account_that_moved_between_the_two_reads(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        adapter = held_executor.broker.adapter
        adapter.set_closed_broker_orders([_filled('OQX8', 8, written_at + timedelta(minutes=3))])
        # A second fill landed between the seed and the start's own read
        adapter.set_broker_balances({'ZUSD': 877.512, 'XXBT': 0.002})
        reason = self._held_reason(_start(held_executor, store, logger))
        assert 'the account moved' in reason
        assert held_executor.portfolio.get_position('pos_btcusd_8') is None

    def test_an_account_that_moved_by_the_smallest_amount(self, held_executor, store, logger, tmp_path):
        # Both reads are the venue's own decimal string for the asset, so an unmoved account compares
        # exactly; a difference far below any tolerance is still a movement, and the fill holds
        written_at = _remember(store, tmp_path)
        adapter = held_executor.broker.adapter
        adapter.set_closed_broker_orders([_filled('OQX8', 8, written_at + timedelta(minutes=3))])
        adapter.set_broker_balances({'ZUSD': 938.756, 'XXBT': 0.001 + 1e-10})
        reason = self._held_reason(_start(held_executor, store, logger))
        assert 'the account moved' in reason

    def test_an_order_the_venue_still_lists_open(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        adapter = held_executor.broker.adapter
        adapter.set_closed_broker_orders([_filled('OQX8', 8, written_at + timedelta(minutes=3))])
        # Filled between the start's read of the open orders and its read of the closed ones
        adapter.set_broker_orders([BrokerOrder(
            broker_ref='OQX8', symbol='BTCUSD', direction=OrderDirection.LONG,
            order_type=OrderType.LIMIT, lots=0.001, status=BrokerOrderStatus.PENDING, price=60990.0,
            client_order_id=_key(8))])
        boot_read = _start(held_executor, store, logger)
        held = [fill for fill in boot_read.fills if fill.broker_ref == 'OQX8']
        assert held and held[0].booked_position_id is None
        assert 'also lists it among its open orders' in held[0].reason

    def test_a_buy_beside_a_sell_of_ours_in_the_same_read(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders([
            _filled('OQX8', 8, written_at + timedelta(minutes=3)),
            _filled('OQX9', 9, written_at + timedelta(minutes=4), direction=OrderDirection.SHORT),
        ])
        boot_read = _start(held_executor, store, logger)
        buy = next(fill for fill in boot_read.fills if fill.broker_ref == 'OQX8')
        assert buy.booked_position_id is None
        assert 'a sell of ours on the same instrument' in buy.reason

    def test_a_short_in_the_book_smaller_than_the_buy(self, held_executor, store, logger, tmp_path):
        # A short the buy could take is a close (#652-C's); a smaller one leaves the buy filed as an
        # entry that may still have closed part of it — the mirror of a sell beside a smaller long
        short = PositionCarryOver(
            position_id='pos_btcusd_7', symbol='BTCUSD', direction='short', lots=0.0005,
            original_lots=0.0005, entry_price=62000.0, entry_time='2026-11-24T02:00:00+00:00',
            entry_type='market', contract_size=1)
        written_at = _remember(store, tmp_path, notes=[short])
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3))])
        boot_read = _start(held_executor, store, logger)
        (fill,) = [fill for fill in boot_read.fills if fill.broker_ref == 'OQX8']
        assert fill.booked_position_id is None
        assert 'the book restores a short on the same instrument' in fill.reason

    def test_an_earlier_hold_of_this_kind(self, held_executor, store, logger, tmp_path):
        held_since = datetime.now(timezone.utc) - timedelta(hours=2)
        hold = BootReadHoldCarryOver(written_at_utc=held_since.isoformat(),
                                     read_from_utc=(held_since - timedelta(minutes=5)).isoformat(),
                                     client_order_ids=[_key(8)])
        _remember(store, tmp_path, hold=hold)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, held_since + timedelta(minutes=30))])
        reason = self._held_reason(_start(held_executor, store, logger))
        assert 'an earlier hold of this kind stands' in reason


class TestAMixedRead:

    def test_one_fill_booked_beside_one_held(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders([
            _filled('OQX8', 8, written_at + timedelta(minutes=3)),
            # A partial fill: the read files it unclear, so it holds beside the booked one
            _filled('OQX9', 9, written_at + timedelta(minutes=4), lots=0.002, filled=0.001),
        ])

        boot_read = _start(held_executor, store, logger)

        booked = next(fill for fill in boot_read.fills if fill.broker_ref == 'OQX8')
        held = next(fill for fill in boot_read.fills if fill.broker_ref == 'OQX9')
        assert booked.booked_position_id == 'pos_btcusd_8'
        assert held.fill_class == BootFillClass.UNCLEAR and held.booked_position_id is None
        assert boot_read.holds_entries()
        assert boot_read.get_holding_fills() == [held]
        assert 'OQX9' in boot_read.describe() and 'OQX8' not in boot_read.describe(), (
            'the hold names what it holds over, not what was booked')


class TestTheBookTheStartSpeaksAbout:

    def test_the_situation_and_the_cross_check_see_the_booked_position(
            self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3))])
        adopter = _adopter(held_executor, store, logger)

        assert adopter.run() is True

        situation = adopter.get_situation()
        assert [record.position_id for record in situation.restored_positions] == ['pos_btcusd_8'], (
            'the algo is told of the position the start booked, as of every one it restores')
        assert situation.book_shortfall == 0.0, 'the account holds the coins the booked position claims'
        assert not any('shortfall' in error.lower() for error in logger.errors)


class TestMoreThatStaysHeld:

    def test_a_sell_of_ours_still_open_at_the_venue(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        adapter = held_executor.broker.adapter
        adapter.set_closed_broker_orders([_filled('OQX8', 8, written_at + timedelta(minutes=3))])
        # A market sell of ours still working: it may be the close of this very buy
        adapter.set_broker_orders([BrokerOrder(
            broker_ref='OQX9', symbol='BTCUSD', direction=OrderDirection.SHORT,
            order_type=OrderType.MARKET, lots=0.001, status=BrokerOrderStatus.PENDING,
            client_order_id=_key(9))])
        boot_read = _start(held_executor, store, logger)
        buy = next(fill for fill in boot_read.fills if fill.broker_ref == 'OQX8')
        assert buy.booked_position_id is None
        assert 'a sell of ours on the same instrument is still open at the venue' in buy.reason

    def test_a_fill_without_an_average_price(self, held_executor, store, logger, tmp_path):
        written_at = _remember(store, tmp_path)
        held_executor.broker.adapter.set_closed_broker_orders(
            [_filled('OQX8', 8, written_at + timedelta(minutes=3), price=None)])
        boot_read = _start(held_executor, store, logger)
        (fill,) = boot_read.get_holding_fills()
        assert 'no close instant, average price or fee' in fill.reason

    def test_an_incomplete_read_books_nothing(self, held_executor, logger):
        closed_at = datetime.now(timezone.utc) - timedelta(minutes=3)
        fill = BootFill(
            client_order_id=_key(8), broker_ref='OQX8', symbol='BTCUSD', direction=OrderDirection.LONG,
            lots=0.001, filled_lots=0.001, closed_at=closed_at, fill_class=BootFillClass.UNBOOKED_ENTRY,
            reason='it opens a position the book does not hold', order_type=OrderType.LIMIT,
            average_fill_price=61000.0, reported_fee=0.244)
        boot_read = BootRead(written_at=closed_at, read_from=closed_at, read_to=closed_at,
                             complete=False, incomplete_reason='the read stopped at its cap', fills=[fill])

        notes = BootEntryBooker(held_executor, 'BTCUSD', 1e-8).book(
            boot_read, [], [], dict(_VENUE), hold_stands=False)

        assert notes == []
        assert 'not booked: the read is incomplete' in boot_read.fills[0].reason


class TestTheFeeOfAFoundFill:

    def test_a_limit_is_charged_as_a_maker_at_the_venues_cost(self, held_executor):
        filled_at = datetime(2026, 11, 28, 2, 41, 17, tzinfo=timezone.utc)

        tick_value, fee = held_executor.value_found_entry(
            symbol='BTCUSD', lots=0.001, price=61000.0, filled_at=filled_at, is_maker=True,
            reported_fee=0.244)

        assert fee is not None and fee.is_maker is True
        assert fee.cost == 0.244, 'the venue decides how much'
        assert 'estimated_cost' in fee.metadata, 'what the model computed stays readable beside it'
        assert fee.timestamp == filled_at, 'stamped with the venue\'s instant, not a clock not yet begun'
        assert tick_value > 0.0

    def test_a_market_order_is_charged_as_a_taker(self, held_executor):
        _, fee = held_executor.value_found_entry(
            symbol='BTCUSD', lots=0.001, price=61000.0,
            filled_at=datetime(2026, 11, 28, tzinfo=timezone.utc), is_maker=False, reported_fee=0.488)
        assert fee is not None and fee.is_maker is False and fee.cost == 0.488
