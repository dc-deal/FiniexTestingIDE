"""
FiniexTestingIDE - Booking a Buy the Boot Read Proved (#652-B)

The boot read (#652-A) finds the fills of ours the book does not hold and holds the session's entries
over them. The commonest one has nothing unclear about it: a resting limit buy of ours filled while
the bot was down. The venue's closed-order record names the order by our key, its executed volume,
its average price, its fee and its close instant — the very fields a live fill is booked from (#508).
This step books such a fill as the note the stopped session would have written, so the start holds
the position instead of holding its entries until a hand reconciliation.

Only a BUY is booked. At spot a sell of ours could close part of a restored long or open against it,
and nothing on the wire says which. And only where nothing else is in doubt: the read complete, no
earlier hold of this kind standing (its read reaches back before the book's write), the order not
also listed open at the venue (a fill between the two reads would be booked twice), no sell of ours
on the instrument closed in the same read or still open at the venue, and the account
unmoved between the balance read that seeded the session and the start's own — the seed then already
holds the fill, so the note moves no balance. Every refusal keeps the fill held, with its reason.

The fee stays out of this run's totals, as a restored note's does: the run's account was seeded
after it was paid. It lives on the note, and reaches the trade record when the position closes.
"""

from dataclasses import replace
from typing import Dict, List, Optional

from python.framework.persistence.position_book_projection import fee_to_carry_over
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.types.autotrader_types.cold_start_types import BootFill, BootFillClass, BootRead
from python.framework.types.live_types.reconciliation_types import BrokerOrder
from python.framework.types.persistence_types import PositionCarryOver
from python.framework.types.portfolio_types.portfolio_trade_record_types import EntryType
from python.framework.types.portfolio_types.portfolio_types import PositionStatus
from python.framework.types.trading_env_types.order_types import OrderDirection, OrderType
from python.framework.utils.broker_asset_utils import normalize_broker_asset
from python.framework.utils.run_id_utils import parse_client_order_id

# How an order type opens a position — the same pairing a fill makes
_ENTRY_TYPE_OF = {
    OrderType.MARKET: EntryType.MARKET,
    OrderType.LIMIT: EntryType.LIMIT,
    OrderType.STOP: EntryType.STOP,
    OrderType.STOP_LIMIT: EntryType.STOP_LIMIT,
}


class BootEntryBooker:
    """
    Books a buy the boot read proved as the note the stopped session would have written (#652-B).
    """

    def __init__(self, executor: LiveTradeExecutor, symbol: str, book_dust: float):
        """
        Args:
            executor: The session's executor — its portfolio, its broker and its fee model
            symbol: The session's instrument
            book_dust: Below this, in base units, two amounts are the same
        """
        self._executor = executor
        self._symbol = symbol
        self._book_dust = book_dust

    def book(
        self,
        boot_read: BootRead,
        book: List[PositionCarryOver],
        venue_open_orders: List[BrokerOrder],
        venue_balances: Optional[Dict[str, float]],
        hold_stands: bool,
    ) -> List[PositionCarryOver]:
        """
        Book every buy the read proved, and file every refusal on its fill.

        The read's fills are replaced in place: a booked one carries the position it became, a refused
        one the reason it stays held.

        Args:
            boot_read: What the read of the venue's closed orders found
            book: The notes this start restores
            venue_open_orders: Every order the venue lists open at this start
            venue_balances: Asset → amount as the start read them; None when they could not be read
            hold_stands: Whether an earlier hold of this kind is carried over

        Returns:
            The notes booked, in the order read
        """
        candidates = [index for index, fill in enumerate(boot_read.fills)
                      if fill.fill_class == BootFillClass.UNBOOKED_ENTRY]
        if not candidates:
            return []

        refusal = self._refusal_for_the_read(boot_read, venue_balances, hold_stands)
        notes: List[PositionCarryOver] = []
        known_ids = {record.position_id for record in book}
        for index in candidates:
            fill = boot_read.fills[index]
            why = refusal or self._refusal_for_the_fill(fill, boot_read, book, venue_open_orders)
            note = None if why else self._note_for(fill)
            if note is None and not why:
                why = 'the fee model charges nothing per fill, yet the venue reported a fee'
            if note is not None and note.position_id in known_ids:
                note, why = None, f'the book already holds a position {note.position_id}'
            if note is None:
                boot_read.fills[index] = replace(fill, reason=f'{fill.reason}; not booked: {why}')
                continue
            known_ids.add(note.position_id)
            notes.append(note)
            boot_read.fills[index] = replace(fill, booked_position_id=note.position_id)
        return notes

    def _refusal_for_the_read(
        self,
        boot_read: BootRead,
        venue_balances: Optional[Dict[str, float]],
        hold_stands: bool,
    ) -> str:
        """
        What keeps every fill of this read from being booked.

        Args:
            boot_read: What the read found
            venue_balances: Asset → amount as the start read them; None when unreadable
            hold_stands: Whether an earlier hold of this kind is carried over

        Returns:
            The reason in a few words; '' when the read itself allows booking
        """
        if not boot_read.complete:
            return 'the read is incomplete'
        if hold_stands:
            return 'an earlier hold of this kind stands, and its read reaches back before the book\'s write'
        if not self._executor.portfolio.is_spot_mode():
            return 'only a spot start books a fill as its own note'
        if venue_balances is None:
            return 'the account\'s balances could not be read'
        return self._account_movement(venue_balances)

    def _account_movement(self, venue_balances: Dict[str, float]) -> str:
        """
        Whether the account moved between the balance read that seeded the session and the start's own.

        The seed was read before the cold start, the closed orders after it. Where the account did not
        move between the two, the seed already holds every fill the read found, and a note over one
        moves no balance. Where it moved — a fill between the reads, a deposit, a balance the two reads
        count differently — nothing tells which, so nothing is booked.

        The two are compared EXACTLY, with no tolerance: both are the venue's own decimal string
        for the asset, parsed by float(), so an account that did not move compares bit-identical, and any
        difference is a real one. A comparison that fails holds the fill, which costs an opportunity and
        never money.

        Args:
            venue_balances: Asset → amount as the start read them

        Returns:
            The movement in a few words; '' when both reads agree on the instrument's two assets
        """
        spec = self._executor.broker.get_symbol_specification(self._symbol)
        seeded = self._executor.portfolio.get_balances()
        moved = []
        for asset in (spec.base_currency, spec.quote_currency):
            now = sum(amount for name, amount in venue_balances.items()
                      if normalize_broker_asset(name) == asset)
            then = seeded.get(asset, 0.0)
            if now != then:
                moved.append(f'{asset} {then} → {now}')
        if not moved:
            return ''
        return ('the account moved between the balance read that seeded the session and the start\'s '
                f"own ({', '.join(moved)})")

    def _refusal_for_the_fill(
        self,
        fill: BootFill,
        boot_read: BootRead,
        book: List[PositionCarryOver],
        venue_open_orders: List[BrokerOrder],
    ) -> str:
        """
        What keeps this one fill from being booked.

        Args:
            fill: A fill filed as an entry the book does not hold
            boot_read: What the read found
            book: The notes this start restores
            venue_open_orders: Every order the venue lists open at this start

        Returns:
            The reason in a few words; '' when the fill may be booked
        """
        if fill.direction != OrderDirection.LONG:
            return 'a sell — at spot it may close part of a restored long or open against it'
        if fill.symbol != self._symbol:
            return f'its instrument {fill.symbol} is not this session\'s'
        if fill.order_type not in _ENTRY_TYPE_OF:
            return 'the venue named no order type a position can be opened by'
        if fill.lots - fill.filled_lots > self._book_dust:
            return f'a partial fill of {fill.filled_lots} of {fill.lots}'
        if fill.closed_at is None or not fill.average_fill_price or fill.reported_fee is None:
            return 'the venue reported no close instant, average price or fee for it'
        if any(order.broker_ref == fill.broker_ref for order in venue_open_orders):
            return 'the venue also lists it among its open orders'
        # A sell of ours still working — in flight or resting — may be the close of this very buy
        if any(order.symbol == fill.symbol and order.direction != OrderDirection.LONG
               and parse_client_order_id(order.client_order_id) is not None
               for order in venue_open_orders):
            return 'a sell of ours on the same instrument is still open at the venue'
        if any(other.symbol == fill.symbol and other.direction != OrderDirection.LONG
               for other in boot_read.fills):
            return 'a sell of ours on the same instrument closed in the same read'
        if any(record.symbol == fill.symbol and record.direction != OrderDirection.LONG.value
               for record in book):
            return 'the book restores a short on the same instrument'
        if parse_client_order_id(fill.client_order_id) is None:
            return 'its key is not one of ours'
        return ''

    def _note_for(self, fill: BootFill) -> Optional[PositionCarryOver]:
        """
        The note the stopped session would have written for this fill.

        Args:
            fill: A buy of ours the venue filled whole, with its price, fee and instant

        Returns:
            The note; None where the fee model charges nothing per fill and the venue reported a fee
        """
        parsed = parse_client_order_id(fill.client_order_id)
        price = fill.average_fill_price
        filled_at = fill.closed_at
        # A limit that rested provided liquidity; a market order took it. The order type is all a
        # closed order says of how it filled — the fill path's approximation, made without a fill type
        is_maker = fill.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT)
        tick_value, fee = self._executor.value_found_entry(
            symbol=fill.symbol, lots=fill.filled_lots, price=price, filled_at=filled_at,
            is_maker=is_maker, reported_fee=fill.reported_fee)
        if fee is None and fill.reported_fee > 0.0:
            return None
        spec = self._executor.broker.get_symbol_specification(fill.symbol)
        adapter = self._executor.broker.adapter
        return PositionCarryOver(
            # The id the stopped session minted: the adoption route's shape over the wire key's counter
            position_id=f'pos_{fill.symbol.lower()}_{parsed[1]}',
            symbol=fill.symbol,
            direction=OrderDirection.LONG.value,
            lots=fill.filled_lots,
            original_lots=fill.filled_lots,
            entry_price=price,
            entry_time=filled_at.isoformat(),
            entry_type=_ENTRY_TYPE_OF[fill.order_type].value,
            entry_tick_value=tick_value,
            # No book was seen at the fill: both sides carry its price, so its spread leg measures 0.0
            entry_bid=price,
            entry_ask=price,
            broker_ref=fill.broker_ref,
            status=PositionStatus.OPEN.value,
            digits=spec.digits,
            contract_size=spec.contract_size,
            pip_size=adapter.get_pip_size(fill.symbol),
            price_unit=adapter.get_pip_mode().unit_label,
            fees=[fee_to_carry_over(fee)] if fee is not None else [],
        )
