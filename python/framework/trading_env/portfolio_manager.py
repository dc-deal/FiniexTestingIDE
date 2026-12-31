"""
FiniexTestingIDE - Portfolio Manager ()
Tracks account balance, equity, open positions, and P&L with full fee tracking
"""

from collections import deque
from dataclasses import asdict, replace
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple, Union

from python.framework.exceptions.algo_clock_errors import ClockNotInjectedError
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.persistence.position_book_projection import (
    carry_over_to_position,
    position_to_carry_over,
)
from python.framework.trading_env.abstract_trading_fee import AbstractTradingFee
from python.framework.trading_env.algo_masks.algo_position import AlgoPosition
from python.framework.trading_env.broker_config import BrokerConfig
from python.framework.trading_env.drawdown_period_ring import DrawdownPeriodRing
from python.framework.trading_env.trading_fees import MakerTakerFee, SwapFee
from python.framework.types.config_types.market_config_types import SwapRolloverConfig
from python.framework.types.market_types.market_data_types import TickData
from python.framework.types.persistence_types import (
    AccountDrawdownCarryOver,
    CarriedDrawdownPeriod,
    PositionCarryOver,
)
from python.framework.types.portfolio_types.portfolio_aggregation_types import (
    DrawdownPeriod,
    PortfolioStats,
)
from python.framework.types.portfolio_types.portfolio_trade_record_types import (
    CloseReason,
    EntryType,
    TradeRecord,
)
from python.framework.types.portfolio_types.portfolio_types import (
    COMMISSION_FEE_TYPES,
    Position,
    PositionStatus,
    PositionValuation,
)
from python.framework.types.trading_env_types.broker_trade_types import BrokerTrade
from python.framework.types.trading_env_types.broker_types import (
    FeeType,
    SwapMode,
    SymbolSpecification,
)
from python.framework.types.trading_env_types.order_types import (
    CloseType,
    ModificationRejectionReason,
    ModificationResult,
    OrderAction,
    OrderDirection,
    direction_to_side,
)
from python.framework.types.trading_env_types.submission_metadata_types import SubmissionMetadata
from python.framework.types.trading_env_types.trading_env_stats_types import (
    AccountInfo,
    CostBreakdown,
)
from python.framework.utils.market_calendar import MarketCalendar
from python.framework.utils.time_utils import mt5_weekday_to_python, parse_iso_datetime
from python.framework.utils.trading_math.pnl_math import gross_pnl_from_price_diff
from python.framework.utils.trading_math.price_trigger import mid_price


class _UnsetType:
    """Sentinel to distinguish 'not provided' from 'set to None' (remove SL/TP)."""

    def __repr__(self) -> str:
        return 'UNSET'


UNSET = _UnsetType()


class PortfolioManager:
    """
    Portfolio Manager - Tracks account state and positions.

    :
    - Direct attributes for statistics (no nested _statistics object)
    - CostBreakdown object for _cost_tracking (separate concern)
    - Always-copy public API for safety
    - FULLY TYPED: Returns dataclasses instead of dicts
    - CURRENCY: Uses 'account_currency' instead of 'currency' for clarity
    """

    def __init__(
        self,
        logger: AbstractLogger,
        initial_balance: float,
        account_currency: str,
        broker_config: BrokerConfig,
        leverage: int,
        margin_call_level: float,
        stop_out_level: float,
        trade_history_max: int = 5000,
        spot_mode: bool = False,
        initial_balances: Optional[Dict[str, float]] = None,
        clock_fn: Optional[Callable[[], datetime]] = None,
        swap_rollover: Optional[SwapRolloverConfig] = None,
        portfolio_cache: bool = True,
    ):
        """
        Initialize portfolio manager.

        Args:
            initial_balance: Starting balance (margin mode)
            account_currency: Account currency (e.g., "USD", "EUR", "JPY")
            broker_config: Broker configuration (for symbol specifications)
            leverage: Account leverage
            margin_call_level: Margin call threshold percentage
            stop_out_level: Stop out threshold percentage
            trade_history_max: Max trade records to retain (0=unlimited)
            spot_mode: Enable spot trading mode (asset transfer instead of P&L accumulation)
            initial_balances: Asset inventory for spot mode (e.g., {'USD': 50.0, 'ETH': 0.0})
            portfolio_cache: True marks open positions lazily, only when something asks; False
                keeps every open position current at every event that can change its figures —
                the reference a verification run compares the lazy marking against (#653)
        """
        self._logger = logger
        self.account_currency = account_currency
        self.broker_config = broker_config
        # Canonical clock — the executor's get_current_time (advanced by BOTH event
        # sources: tick + heartbeat/ghost), the single time source for event
        # timestamps (#365 / §9). None in direct unit-test construction → _clock_now
        # raises (no wall-clock fallback); such tests must inject clock_fn.
        self._clock_fn = clock_fn
        self.leverage = leverage
        self.margin_call_level = margin_call_level
        self.stop_out_level = stop_out_level
        self._last_conversion_rate: Optional[float] = None

        # Unified balance system — always dict, both margin and spot
        self._spot_mode = spot_mode
        self._initial_balances: Dict[str, float] = (
            dict(initial_balances) if initial_balances
            else {account_currency: initial_balance}
        )
        self._balances: Dict[str, float] = dict(self._initial_balances)

        # Swap / overnight-funding accrual config (#365) — injected by the executor's
        # MarketClock (the single resolver). None for spot/crypto or unknown broker → no accrual.
        self._swap_rollover: Optional[SwapRolloverConfig] = swap_rollover
        # The next rollover after each position's last accrual (#528): until the clock reaches it,
        # an accrual crosses none and costs one comparison. Not a cache of anything the market
        # says — the instant follows from the date and the configured rollover alone, the way a
        # trading day's boundary does — so it is not the kind of cache a worker may not keep.
        self._swap_due_utc: Dict[str, datetime] = {}

        # Account state

        # Positions
        self._positions_dirty = False  # Performance: Lazy evaluation state
        # The reference mode (#653): False keeps every position current at every event instead
        self._portfolio_cache = portfolio_cache
        # What an algo receives for each open position (#653): one mask per position, made on the
        # first read and dropped when the position leaves the book
        self._algo_positions: Dict[str, AlgoPosition] = {}
        self.open_positions: Dict[str, Position] = {}
        self._trade_history_max = trade_history_max
        self._trade_history: deque[TradeRecord] = deque(
            maxlen=trade_history_max if trade_history_max > 0 else None
        )
        self._trade_history_limit_warned = False
        # Who is told of each trade record as it is filed — a session's trade stream (#476)
        self._trade_listeners: List[Callable[[TradeRecord], None]] = []

        # Position counter
        self._position_counter = 0

        # Cost tracking as CostBreakdown object
        self._cost_tracking = CostBreakdown(currency=account_currency)

        # Statistics as direct attributes (no nested object)
        self._total_trades = 0
        self._total_long_trades = 0
        self._total_short_trades = 0
        self._winning_trades = 0
        self._losing_trades = 0
        # The fees of the trades this run CLOSED — the population every trade row, booking
        # period and trade analytic sums, kept here because the trade history is a bounded
        # deque and a long run drops its oldest records. What the run CHARGED, open positions
        # included, is the cost tracking's `total_fees` (`fees_charged` in the stats).
        self._closed_trade_fees = 0.0
        self._total_profit = 0.0
        self._total_loss = 0.0
        self._account_max_drawdown = 0.0
        self._max_equity = self.balance
        self._account_max_drawdown_pct = 0.0
        # Which period the three figures above describe (#497). Set only by
        # `restore_drawdown_state`, i.e. only in an AutoTrader session that inherited a predecessor's
        # curve. A simulation starts at its scenario start by definition and never touches them.
        self._drawdown_carried_from = ''
        self._drawdown_restarts = 0
        # When the curve BEGAN — minted once at the first sample and copied forward verbatim.
        # Deliberately NOT `taken_at_utc`, which is re-stamped on every write and therefore
        # walks toward the present while the session count grows: a report asking "since when"
        # and reading the handoff stamp understates exactly the span the count exists to show.
        self._drawdown_started_at = ''
        # Whether the three figures above describe anything MEASURED yet. A live boot writes
        # the carry-over before the first tick, and at that moment `_max_equity` is only the
        # opening balance — writing it as a peak would hand the successor a high nobody
        # reached, and a funded account starting below it would report a drawdown that never
        # happened. Set by the first successful sample, and by a restore.
        self._drawdown_established = False
        # The deepest drawdown periods of the same curve (#529): the closed ones kept by the ring,
        # the open one held here as plain fields, because every sample may move it. `_period_depth`
        # is 0.0 exactly when no period is open.
        self._drawdown_periods = DrawdownPeriodRing()
        self._period_depth = 0.0
        self._period_depth_pct: Optional[float] = None
        self._period_peak = 0.0
        self._period_started_at: Optional[datetime] = None
        self._period_trough_at: Optional[datetime] = None

        # Current market state (lazy evaluation)
        self._current_tick: Optional[TickData] = None
        self._current_prices: Dict[str, tuple[float, float]] = {}

    # ============================================
    # Unified Balance System
    # ============================================

    @property
    def balance(self) -> float:
        """Account balance in account currency. Reads from _balances."""
        return self._balances.get(self.account_currency, 0.0)

    @balance.setter
    def balance(self, value: float) -> None:
        """Set account balance. Writes to _balances."""
        self._balances[self.account_currency] = value

    @property
    def initial_balance(self) -> float:
        """Initial balance in account currency."""
        return self._initial_balances.get(self.account_currency, 0.0)

    def get_balances(self) -> Dict[str, float]:
        """
        Get all currency balances.

        Returns:
            Copy of current balances dict
        """
        return dict(self._balances)

    def get_asset_balance(self, currency: str) -> float:
        """
        Get balance for specific currency.

        Args:
            currency: Currency code (e.g., 'USD', 'ETH')

        Returns:
            Current balance for the currency (0.0 if not tracked)
        """
        return self._balances.get(currency, 0.0)

    def is_spot_mode(self) -> bool:
        """Check if portfolio operates in spot mode."""
        return self._spot_mode

    def get_spot_equity(self, current_price: float) -> float:
        """
        Calculate total portfolio value in account currency for spot mode.

        Converts all balances to account currency using current mid price.
        Reads only _balances dict — no position update, no cache trigger (O(1)).

        Args:
            current_price: Current mid price of the traded symbol

        Returns:
            Total portfolio value in account currency
        """
        total = 0.0
        for currency, amount in self._balances.items():
            if currency == self.account_currency:
                total += amount
            else:
                total += amount * current_price
        return total

    # ============================================
    # Position Management
    # ============================================

    # Generate position ID
    def raise_position_counter_floor(self, floor: int) -> None:
        """
        Lift the position counter so it cannot re-mint an id that already exists (#355).

        The counter starts at 0 with the process. A session that ADOPTS a still-open
        `pos_btcusd_1` from its predecessor would otherwise mint exactly that id for its own
        next order. Raising only — never lowering — so calling it twice, or with a stale
        value, cannot hand out an id twice.

        Args:
            floor: The highest counter already in use (from adoption or the carry-over)
        """
        self._position_counter = max(self._position_counter, floor)

    def get_position_counter(self) -> int:
        """
        The highest position counter minted so far.

        Returns:
            The counter value; 0 when nothing has been minted
        """
        return self._position_counter

    def get_next_position_id(self, symbol) -> str:
        self._position_counter += 1
        return f'pos_{symbol.lower()}_{self._position_counter}'

    def _clock_now(self) -> datetime:
        """
        Canonical event time for position records — the executor's injected clock
        (get_current_time): the tick timestamp on a tick pass, the heartbeat/ghost
        time on a between-tick resolution. Never wall-clock, never the stale last
        tick (#365 / §9 — both event sources advance this clock). Raises
        ClockNotInjectedError if no clock_fn was injected — event timestamps must
        always come from the canonical source, never a silent wall-clock fallback;
        direct-construction tests must inject clock_fn.

        Returns:
            Timezone-aware UTC datetime — the canonical current time
        """
        if self._clock_fn is None:
            raise ClockNotInjectedError(
                'PortfolioManager event time requested before a clock was injected '
                '(clock_fn). Event timestamps must come from the canonical clock, '
                'never a wall-clock fallback.'
            )
        return self._clock_fn()

    def _record_fee_cost(self, fee: AbstractTradingFee) -> None:
        """
        Categorize a single trading fee into the cost-tracking breakdown.

        Args:
            fee: Trading fee to record (spread / commission / swap / maker-taker)
        """
        # FeeType.SPREAD is deliberately absent: the spread is no longer a fee object (#244).
        # It is measured per trade against the midpoint at each fill and accumulated in
        # `_record_spread_attribution` below — counted, never subtracted.
        if fee.fee_type == FeeType.COMMISSION:
            self._cost_tracking.total_commission += fee.cost
        elif fee.fee_type == FeeType.SWAP:
            self._cost_tracking.total_swap += fee.cost
        elif fee.fee_type == FeeType.MAKER_TAKER and isinstance(fee, MakerTakerFee):
            if fee.is_maker:
                self._cost_tracking.maker_fee += fee.cost
            else:
                self._cost_tracking.taker_fee += fee.cost

        self._cost_tracking.total_fees += fee.cost

    def _record_spread_attribution(self, trade_record: TradeRecord) -> None:
        """
        Accumulate one trade's spread into the run's cost breakdown — measured and modelled
        apart (#602).

        Its own path, beside `_record_fee_cost` and deliberately not inside it: everything
        that enters there also enters `total_fees` on the line below, and the whole point of
        the spread is that it is already inside `gross_pnl` and must not be subtracted a
        second time (#244). The field it feeds has always been labelled "(implicit)".

        Args:
            trade_record: The trade, carrying its effective spread costs, signed
        """
        self._cost_tracking.total_spread_cost += trade_record.spread_cost
        self._cost_tracking.total_modelled_spread_cost += trade_record.modelled_spread_cost

    def open_position(
        self,
        order_id: str,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        entry_price: float,
        entry_tick_value: float,
        entry_bid: float,
        entry_ask: float,
        digits: int,
        contract_size: int,
        entry_tick_index: int,
        entry_fee: Optional[AbstractTradingFee] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        comment: str = '',
        entry_type: EntryType = EntryType.MARKET,
        broker_ref: Optional[str] = None,
        entry_trades: Optional[List[BrokerTrade]] = None,
        entry_submission: Optional[SubmissionMetadata] = None,
        pip_size: float = 0.0,
        price_unit: str = '',
        entry_quote_modelled: bool = False,
    ) -> Position:
        """
        Open new position.

        Accepts entry_fee, which is None on a quote-driven venue: its spread is paid inside
        the crossing fill price, so there is no per-side fee to attach (#244).

        Args:
            broker_ref: External broker reference from PendingOrder (#330)
            entry_trades: Per-execution BrokerTrade list from PendingOrder.trades (#330)
            entry_submission: Submission-moment snapshot from PendingOrder (#340/#345)
            pip_size: Authoritative pip size for the symbol (#167)
            price_unit: Report unit label for pip_size ('pip' / 'tick', #167)
            entry_quote_modelled: Whether entry_bid/entry_ask were modelled for a tick without
                a quote (#602)
        """
        # order_id becomes position id.
        position_id = order_id

        # Create position
        position = Position(
            position_id=position_id,
            symbol=symbol,
            direction=direction,
            lots=lots,
            original_lots=lots,
            entry_price=entry_price,
            entry_time=self._clock_now(),
            stop_loss=stop_loss,
            take_profit=take_profit,
            entry_type=entry_type,
            comment=comment,
            # Trade record fields
            entry_tick_value=entry_tick_value,
            entry_bid=entry_bid,
            entry_ask=entry_ask,
            digits=digits,
            contract_size=contract_size,
            entry_tick_index=entry_tick_index,
            broker_ref=broker_ref,
            entry_trades=list(entry_trades) if entry_trades else [],
            entry_submission=entry_submission if entry_submission else SubmissionMetadata(),
            pip_size=pip_size,
            price_unit=price_unit,
            entry_quote_modelled=entry_quote_modelled,
        )

        # Attach entry fee
        if entry_fee:
            position.add_fee(entry_fee)

            # Update cost tracking object
            self._record_fee_cost(entry_fee)

        # Add to open positions
        self.open_positions[position_id] = position
        # No tick has to follow it: a fill booked in a stop's wait is read as it stands, and an
        # unmarked position reads as worth nothing at margin
        self._positions_dirty = True

        # Spot mode: asset transfer on open
        if self._spot_mode:
            spec = self.broker_config.get_symbol_specification(symbol)
            fee_cost = entry_fee.cost if entry_fee else 0.0
            if direction == OrderDirection.LONG:
                # BUY: spend quote currency, receive base currency
                total_cost = lots * entry_price + fee_cost
                self._balances[spec.quote_currency] -= total_cost
                self._balances[spec.base_currency] = (
                    self._balances.get(spec.base_currency, 0.0) + lots
                )
            else:
                # SELL: spend base currency, receive quote currency
                revenue = lots * entry_price - fee_cost
                self._balances[spec.base_currency] -= lots
                self._balances[spec.quote_currency] += revenue

        # Marked once as it opens, in both modes: the fill's quote belongs to its excursion, and a
        # position read before the next mark would otherwise carry no price at all (#653)
        self._remark_position(position)
        self._keep_current_if_uncached()
        return position

    def close_position_portfolio(
        self,
        position_id: str,
        exit_price: float,
        exit_tick_value: float,
        exit_tick_index: int,
        exit_fee: Optional[AbstractTradingFee] = None,
        close_reason: CloseReason = CloseReason.MANUAL,
        exit_trades: Optional[List[BrokerTrade]] = None,
        exit_submission: Optional[SubmissionMetadata] = None,
        exit_bid: float = 0.0,
        exit_ask: float = 0.0,
        exit_quote_modelled: bool = False,
        exit_level: Optional[float] = None,
    ) -> float:
        """
        Close position and realize P&L.

        Args:
            position_id: Position to close
            exit_price: Price at which position is closed
            exit_tick_value: Tick value at exit for P&L conversion
            exit_tick_index: Tick counter at close time
            exit_fee: Optional exit fee (commission or final swap)
            close_reason: Why the position was closed
            exit_trades: Per-execution BrokerTrade list from close PendingOrder (#330)
            exit_submission: Submission-moment snapshot from close PendingOrder (#340/#345)
            exit_bid: Bid at the closing fill — with exit_ask, the book this close
                crossed. It is what keeps the spread MEASURABLE after the fact (#244):
                the spread is not charged as a fee, so nothing else records it
            exit_ask: Ask at the closing fill
            exit_quote_modelled: Whether exit_bid/exit_ask were modelled for a tick without a
                quote (#602)
            exit_level: The level a stop-loss or take-profit close fired at, None for every
                other close (#625)

        Returns:
            Realized P&L amount
        """
        if position_id not in self.open_positions:
            raise ValueError(f'Position {position_id} not found')

        # Ensure position has latest P&L before closing
        self._ensure_positions_updated()

        position = self.open_positions[position_id]

        # Add exit fee if provided
        if exit_fee:
            position.add_fee(exit_fee)

            # Update cost tracking
            self._record_fee_cost(exit_fee)

        # Calculate final P&L and update balances
        if self._spot_mode:
            spec = self.broker_config.get_symbol_specification(position.symbol)
            exit_fee_cost = exit_fee.cost if exit_fee else 0.0
            if position.direction == OrderDirection.LONG:
                # Close LONG = SELL: spend base, receive quote
                revenue = position.lots * exit_price - exit_fee_cost
                self._balances[spec.base_currency] -= position.lots
                self._balances[spec.quote_currency] += revenue
            else:
                # Close SHORT = BUY back: spend quote, receive base
                cost = position.lots * exit_price + exit_fee_cost
                self._balances[spec.quote_currency] -= cost
                self._balances[spec.base_currency] = (
                    self._balances.get(spec.base_currency, 0.0) + position.lots
                )
            # Refresh P&L against the actual exit_price (not the stale
            # mark-to-market cache). In live mode the broker fill price
            # can differ from the last marked tick, which would otherwise
            # leave the trade record inconsistent with the balance delta.
            position.update_current_price(
                exit_price, exit_price, exit_tick_value, position.digits)
            realized_pnl = position.unrealized_pnl
        else:
            # Margin mode — existing logic, plus the exit fee (#506). The pre-close refresh
            # at the top of this method ran BEFORE the fee was attached, so `unrealized_pnl`
            # was still gross of it — and `_create_trade_record` reads `total_fees` (which
            # HAS the fee) beside `net_pnl` (which did not), so the record contradicted
            # itself and the balance moved by the figure without it. Re-marking against the
            # same prices the refresh uses puts the fee into the money and into the record as
            # one number. Only when there IS an exit fee: a spread broker passes None and
            # takes the untouched path.
            # Re-marked against the exit price, as the spot branch does: that folds the fee in and
            # books the price the record names. Booked from the last mark instead, a close that
            # filled away from it — a fill the venue reports, a target at its level — recorded one
            # price and booked another (measured 2026-10-25, #209, #629). A close at the mark
            # re-marks to the same figure.
            position.update_current_price(
                exit_price, exit_price, exit_tick_value, position.digits)
            realized_pnl = position.unrealized_pnl
            self.balance += realized_pnl


        # Mark position as closed
        position.status = PositionStatus.CLOSED
        position.close_time = self._clock_now()
        position.close_price = exit_price
        position.exit_tick_value = exit_tick_value
        position.exit_tick_index = exit_tick_index
        # The book this close crossed. Stamped BEFORE the record is built, because
        # `get_spread_cost()` reads it to measure the exit half-spread (#244).
        position.exit_bid = exit_bid
        position.exit_ask = exit_ask
        position.exit_quote_modelled = exit_quote_modelled

        # Create TradeRecord from closed position
        trade_record = self._create_trade_record(
            position, CloseType.FULL, close_reason,
            exit_trades=exit_trades,
            exit_submission=exit_submission,
            exit_level=exit_level,
        )
        self._record_spread_attribution(trade_record)
        self._file_trade_record(trade_record)
        del self.open_positions[position_id]
        self._algo_positions.pop(position_id, None)
        self._swap_due_utc.pop(position_id, None)

        # Update statistics
        self._update_statistics(position, realized_pnl, trade_record.total_fees)

        return realized_pnl

    def partial_close_position(
        self,
        position_id: str,
        close_lots: float,
        exit_price: float,
        exit_tick_value: float,
        exit_tick_index: int,
        exit_fee: Optional[AbstractTradingFee] = None,
        close_reason: CloseReason = CloseReason.MANUAL,
        exit_trades: Optional[List[BrokerTrade]] = None,
        exit_submission: Optional[SubmissionMetadata] = None,
        exit_bid: float = 0.0,
        exit_ask: float = 0.0,
        exit_quote_modelled: bool = False,
        exit_level: Optional[float] = None,
    ) -> float:
        """
        Partially close a position: realize P&L on closed lots, keep remainder open.

        Args:
            position_id: Position to partially close
            close_lots: Number of lots to close (must be < position.lots)
            exit_price: Price at which partial close happens
            exit_tick_value: Tick value at exit for P&L conversion
            exit_tick_index: Tick counter at close time
            exit_fee: Optional exit fee (proportional to close_lots)
            close_reason: Why the partial close happened
            exit_trades: Per-execution BrokerTrade list from close PendingOrder (#330)
            exit_submission: Submission-moment snapshot from close PendingOrder (#340/#345)
            exit_bid: Bid at the closing fill — with exit_ask, the book this close
                crossed. It is what keeps the spread MEASURABLE after the fact (#244):
                the spread is not charged as a fee, so nothing else records it
            exit_ask: Ask at the closing fill
            exit_quote_modelled: Whether exit_bid/exit_ask were modelled for a tick without a
                quote (#602)
            exit_level: The level a stop-loss or take-profit close fired at, None for every
                other close (#625)

        Returns:
            Realized P&L for the closed portion
        """
        if position_id not in self.open_positions:
            raise ValueError(f'Position {position_id} not found')

        # Ensure position has latest P&L before partial close
        self._ensure_positions_updated()

        position = self.open_positions[position_id]

        # Calculate proportions
        close_ratio = close_lots / position.lots
        remaining_ratio = 1.0 - close_ratio

        # --- P&L for closed portion (proportional), valued at the price it filled at (#629).
        # The last mark is the price before the close: a fill away from it — a venue's slippage —
        # was recorded at the fill and booked at the mark. The open remainder keeps its mark.
        closed_gross_pnl = position.valuation_at(
            exit_price, exit_price, exit_tick_value, position.digits).gross_pnl * close_ratio
        closed_fees = position.get_total_fees() * close_ratio

        # Add exit fee if provided
        if exit_fee:
            closed_fees += exit_fee.cost

            # Update cost tracking
            self._record_fee_cost(exit_fee)

        closed_net_pnl = closed_gross_pnl - closed_fees

        # The exit fee is charged on the closed portion ALONE and never joins the position's
        # fees, so the record's cost columns take it on top of their share — by its type, the
        # way `total_fees` above already took it. Left out, `commission_cost + swap_cost` fell
        # short of `total_fees` by exactly the exit fee on every partial close at a maker/taker
        # venue (measured 2026-09-29).
        exit_commission = (exit_fee.cost if exit_fee and exit_fee.fee_type in COMMISSION_FEE_TYPES
                           else 0.0)
        exit_swap = exit_fee.cost if exit_fee and exit_fee.fee_type == FeeType.SWAP else 0.0

        # --- Update balances ---
        if self._spot_mode:
            spec = self.broker_config.get_symbol_specification(position.symbol)
            exit_fee_cost = exit_fee.cost if exit_fee else 0.0
            if position.direction == OrderDirection.LONG:
                # Partial close LONG = SELL portion: spend base, receive quote
                revenue = close_lots * exit_price - exit_fee_cost
                self._balances[spec.base_currency] -= close_lots
                self._balances[spec.quote_currency] += revenue
            else:
                # Partial close SHORT = BUY back portion: spend quote, receive base
                cost = close_lots * exit_price + exit_fee_cost
                self._balances[spec.quote_currency] -= cost
                self._balances[spec.base_currency] = (
                    self._balances.get(spec.base_currency, 0.0) + close_lots
                )
        else:
            # Margin mode — existing logic
            self.balance += closed_net_pnl


        # --- Create TradeRecord for closed portion (BEFORE mutating position) ---
        spread_cost, modelled_spread_cost = position.spread_costs_for_partial(
            close_ratio, exit_price, exit_bid, exit_ask, exit_tick_value, exit_quote_modelled)
        trade_record = TradeRecord(
            position_id=position.position_id,
            symbol=position.symbol,
            direction=position.direction,
            lots=close_lots,
            close_type=CloseType.PARTIAL,
            entry_lots=position.original_lots,
            entry_price=position.entry_price,
            entry_time=position.entry_time,
            entry_tick_value=position.entry_tick_value,
            entry_bid=position.entry_bid,
            entry_ask=position.entry_ask,
            exit_price=exit_price,
            exit_time=self._clock_now(),
            exit_tick_value=exit_tick_value,
            entry_tick_index=position.entry_tick_index,
            exit_tick_index=exit_tick_index,
            digits=position.digits,
            contract_size=position.contract_size,
            spread_cost=spread_cost,
            commission_cost=position.get_commission_cost() * close_ratio + exit_commission,
            swap_cost=position.get_swap_cost() * close_ratio + exit_swap,
            total_fees=closed_fees,
            gross_pnl=closed_gross_pnl,
            net_pnl=closed_net_pnl,
            stop_loss=position.stop_loss,
            take_profit=position.take_profit,
            mae_price=position.mae_price,
            mfe_price=position.mfe_price,
            mae_pnl=position.mae_pnl,
            mfe_pnl=position.mfe_pnl,
            initial_risk=self._initial_risk(position, close_lots),
            close_reason=close_reason,
            exit_level=exit_level,
            entry_type=position.entry_type,
            comment=position.comment,
            account_currency=self.account_currency,
            entry_trades=list(position.entry_trades),
            exit_trades=list(exit_trades) if exit_trades else [],
            entry_side=direction_to_side(position.direction, OrderAction.OPEN),
            exit_side=direction_to_side(position.direction, OrderAction.CLOSE),
            entry_submission=position.entry_submission,
            exit_submission=exit_submission if exit_submission else SubmissionMetadata(),
            pip_size=position.pip_size,
            price_unit=position.price_unit,
            modelled_spread_cost=modelled_spread_cost,
            entry_quote_modelled=position.entry_quote_modelled,
            exit_quote_modelled=exit_quote_modelled,
        )
        self._record_spread_attribution(trade_record)
        self._file_trade_record(trade_record)

        # --- Mutate position: reduce lots, scale fees for remaining portion ---
        position.lots = round(position.lots - close_lots, 8)

        for fee in position.fees:
            fee.cost *= remaining_ratio

        position.status = PositionStatus.PARTIALLY_CLOSED

        # Recalculate P&L for remaining lots
        position.gross_pnl *= remaining_ratio
        position.unrealized_pnl = position.gross_pnl - position.get_total_fees()

        # Update statistics (partial close counts as a completed trade)
        self._update_statistics(position, closed_net_pnl, trade_record.total_fees)

        return closed_net_pnl

    def retire_dust_position(self, position_id: str) -> bool:
        """
        Take a position out of the book when what is left of it can no longer be traded (#507).

        SPOT only, and the reason is the difference between a HOLDING and a POSITION. At spot
        the inventory lives in `_balances`; a position is our record of a trade we are
        managing on top of it. When the venue's own fill leaves a remainder below the
        symbol's `volume_min`, that remainder is a real holding — the account has the coins —
        but it is no longer a trade anyone can act on: no order can sell it, so it can never
        be closed, trailed or reversed.

        Left in the book it is worse than useless. Four of the five CORE logics refuse to
        open anything while a position is open, so an unsellable 0.00002 blocks the bot for
        the rest of its life, and `trend_channel_reference` spends one of its `max_positions`
        slots on it.

        **Balances are deliberately untouched, and that is what makes this not a write-off.**
        The coins stay exactly where they are and remain visible in every balance figure; the
        boot cross-check then reports the venue holding slightly more than the book, which is
        the true statement and is the direction it does not treat as an error (#355). No trade
        record is written either: nothing was traded, and a record for a close that never
        happened would be the same lie one level down.

        MARGIN is excluded by construction rather than by preference: there the position IS
        the exposure, with no inventory beside it, so retiring the record would write off
        something real. It cannot arise there anyway — every MT5 symbol carries
        `volume_min == volume_step == 0.01`, so a remainder is a multiple of the minimum and
        is either zero or large enough (§31b).

        Args:
            position_id: The position whose remainder can no longer be traded

        Returns:
            True when a position was retired, False when there was nothing to retire or the
            account is not a spot account
        """
        if not self._spot_mode:
            return False

        position = self.open_positions.pop(position_id, None)
        if position is None:
            return False
        self._algo_positions.pop(position_id, None)

        position.status = PositionStatus.CLOSED
        self._positions_dirty = True
        return True

    def _initial_risk(self, position: Position, lots: float) -> Optional[float]:
        """
        Gross loss (account currency) had the stop loss been hit — the R-multiple
        denominator. None when the trade had no stop loss.

        Args:
            position: The position being closed
            lots: Lots of the closed portion (full close = position.lots; partial = close_lots)

        Returns:
            Initial risk in account currency, or None if no stop loss
        """
        if position.stop_loss is None:
            return None
        return gross_pnl_from_price_diff(
            abs(position.entry_price - position.stop_loss),
            position.digits, position.entry_tick_value, lots)

    def _create_trade_record(
        self,
        position: Position,
        close_type: CloseType,
        close_reason: CloseReason = CloseReason.MANUAL,
        exit_trades: Optional[List[BrokerTrade]] = None,
        exit_submission: Optional[SubmissionMetadata] = None,
        exit_level: Optional[float] = None,
        exit_observed: bool = True,
    ) -> TradeRecord:
        """
        Convert closed Position to TradeRecord.

        Args:
            position: Closed position with all data
            close_type: FULL or PARTIAL close
            close_reason: Why the position was closed
            exit_trades: Per-execution BrokerTrade list from close PendingOrder (#330)
            exit_submission: Submission-moment snapshot from close PendingOrder (#340/#345)
            exit_level: The level a stop-loss or take-profit close fired at, None for every
                other close (#625)
            exit_observed: False for a close made outside the bot, whose exit nobody here saw
                (#627)

        Returns:
            TradeRecord with all fields for P&L verification
        """
        return TradeRecord(
            position_id=position.position_id,
            symbol=position.symbol,
            direction=position.direction,
            lots=position.lots,
            close_type=close_type,
            entry_lots=position.original_lots,
            entry_price=position.entry_price,
            entry_time=position.entry_time,
            entry_tick_value=position.entry_tick_value,
            entry_bid=position.entry_bid,
            entry_ask=position.entry_ask,
            exit_price=position.close_price,
            exit_time=position.close_time,
            exit_tick_value=position.exit_tick_value,
            entry_tick_index=position.entry_tick_index,
            exit_tick_index=position.exit_tick_index,
            digits=position.digits,
            contract_size=position.contract_size,
            spread_cost=position.get_spread_cost(),
            commission_cost=position.get_commission_cost(),
            swap_cost=position.get_swap_cost(),
            total_fees=position.get_total_fees(),
            gross_pnl=position.gross_pnl,
            net_pnl=position.unrealized_pnl,
            stop_loss=position.stop_loss,
            take_profit=position.take_profit,
            mae_price=position.mae_price,
            mfe_price=position.mfe_price,
            mae_pnl=position.mae_pnl,
            mfe_pnl=position.mfe_pnl,
            initial_risk=self._initial_risk(position, position.lots),
            close_reason=close_reason,
            exit_level=exit_level,
            entry_type=position.entry_type,
            comment=position.comment,
            account_currency=self.account_currency,
            entry_trades=list(position.entry_trades),
            exit_trades=list(exit_trades) if exit_trades else [],
            entry_side=direction_to_side(position.direction, OrderAction.OPEN),
            exit_side=direction_to_side(position.direction, OrderAction.CLOSE),
            entry_submission=position.entry_submission,
            exit_submission=exit_submission if exit_submission else SubmissionMetadata(),
            pip_size=position.pip_size,
            price_unit=position.price_unit,
            modelled_spread_cost=position.get_modelled_spread_cost(),
            entry_quote_modelled=position.entry_quote_modelled,
            exit_quote_modelled=position.exit_quote_modelled,
            exit_observed=exit_observed,
        )

    def close_note_externally(self, record: PositionCarryOver, exit_tick_index: int) -> TradeRecord:
        """
        Book a position note whose holding left the account outside the bot (#627).

        An operator sold the holding at the venue while the bot was down, and a start declared so.
        The session read its balances from the venue, so the sale is already in them: nothing here
        moves a balance — a close through `close_position_portfolio` would take the coins a second
        time and credit the proceeds twice. The note never enters `open_positions`, so no pass of
        the decision logic sees it open.

        The bot never saw the exit, so the record carries the entry price as its exit price: its
        gross P&L is zero by construction, not measured, and its fees are the ones the bot paid at
        the entry. Pricing it at the market of the moment it is booked — possibly days after the
        sale — would invent a result nobody realised; the venue's own execution is what can
        replace it (#652's read of the venue's closed orders).

        Args:
            record: The note read back from the carry-over
            exit_tick_index: Tick counter at the booking

        Returns:
            The trade record it filed
        """
        if not self._spot_mode:
            # Margin (#209, 2026-11-22): unreachable today — the cold start restores no margin note,
            # so none is declared closed. Refused rather than booked: a margin position is a venue
            # object, its close is read from the venue, and a note over it is the older answer.
            raise ValueError(
                f'Position note {record.position_id} cannot be booked as closed outside the bot: '
                f'only a spot note is the bot\'s own record; a margin position comes from the venue.')
        position = carry_over_to_position(record)
        position.update_current_price(
            position.entry_price, position.entry_price, position.entry_tick_value, position.digits)
        realized_pnl = position.unrealized_pnl
        position.status = PositionStatus.CLOSED
        position.close_time = self._clock_now()
        position.close_price = position.entry_price
        position.exit_tick_value = position.entry_tick_value
        position.exit_tick_index = exit_tick_index
        # No book was crossed at the exit, so it carries none: the exit's spread leg measures 0.0
        trade_record = self._create_trade_record(
            position, CloseType.FULL, CloseReason.CLOSED_EXTERNALLY, exit_observed=False)
        self._record_spread_attribution(trade_record)
        self._file_trade_record(trade_record)
        self._update_statistics(position, realized_pnl, trade_record.total_fees)
        return trade_record

    # ============================================
    # Performance - Caching
    # ============================================

    def modify_position(
        self,
        position_id: str,
        new_stop_loss: Union[float, None, _UnsetType] = UNSET,
        new_take_profit: Union[float, None, _UnsetType] = UNSET
    ) -> ModificationResult:
        """
        Modify position SL/TP with validation.

        Uses UNSET sentinel to distinguish "don't change" from "set to None" (remove SL/TP).
        Validates levels against current prices before applying.

        Args:
            position_id: Position to modify
            new_stop_loss: New SL level (UNSET=no change, None=remove, float=set)
            new_take_profit: New TP level (UNSET=no change, None=remove, float=set)

        Returns:
            ModificationResult with success status and rejection reason
        """
        if position_id not in self.open_positions:
            return ModificationResult(
                success=False,
                rejection_reason=ModificationRejectionReason.POSITION_NOT_FOUND)

        position = self.open_positions[position_id]

        # Determine effective levels after modification (for cross-validation)
        effective_sl = position.stop_loss if isinstance(
            new_stop_loss, _UnsetType) else new_stop_loss
        effective_tp = position.take_profit if isinstance(
            new_take_profit, _UnsetType) else new_take_profit

        # Validate against current prices
        if position.symbol not in self._current_prices:
            self._logger.warning(
                f'No current price for {position.symbol} — cannot validate SL/TP')
            return ModificationResult(
                success=False,
                rejection_reason=ModificationRejectionReason.NO_CURRENT_PRICE)

        bid, ask = self._current_prices[position.symbol]

        rejection = self._validate_sl_tp_levels(
            position.direction, bid, ask, effective_sl, effective_tp)
        if rejection is not None:
            return ModificationResult(success=False, rejection_reason=rejection)

        # Apply changes
        if not isinstance(new_stop_loss, _UnsetType):
            position.stop_loss = new_stop_loss
        if not isinstance(new_take_profit, _UnsetType):
            position.take_profit = new_take_profit

        return ModificationResult(success=True)

    def _validate_sl_tp_levels(
        self,
        direction: OrderDirection,
        bid: float,
        ask: float,
        stop_loss: Optional[float],
        take_profit: Optional[float]
    ) -> Optional[ModificationRejectionReason]:
        """
        Validate SL/TP levels against current prices and each other.

        Args:
            direction: Position direction (LONG/SHORT)
            bid: Current bid price
            ask: Current ask price
            stop_loss: Stop loss level to validate (None = no SL)
            take_profit: Take profit level to validate (None = no TP)

        Returns:
            None if valid, ModificationRejectionReason if invalid
        """
        if stop_loss is not None:
            if direction == OrderDirection.LONG and stop_loss >= bid:
                self._logger.warning(
                    f'Invalid SL for LONG: sl={stop_loss} >= bid={bid}')
                return ModificationRejectionReason.INVALID_SL_LEVEL
            if direction == OrderDirection.SHORT and stop_loss <= ask:
                self._logger.warning(
                    f'Invalid SL for SHORT: sl={stop_loss} <= ask={ask}')
                return ModificationRejectionReason.INVALID_SL_LEVEL

        if take_profit is not None:
            if direction == OrderDirection.LONG and take_profit <= bid:
                self._logger.warning(
                    f'Invalid TP for LONG: tp={take_profit} <= bid={bid}')
                return ModificationRejectionReason.INVALID_TP_LEVEL
            if direction == OrderDirection.SHORT and take_profit >= ask:
                self._logger.warning(
                    f'Invalid TP for SHORT: tp={take_profit} >= ask={ask}')
                return ModificationRejectionReason.INVALID_TP_LEVEL

        # SL and TP must not cross each other
        if stop_loss is not None and take_profit is not None:
            if direction == OrderDirection.LONG and stop_loss >= take_profit:
                self._logger.warning(
                    f'SL/TP cross for LONG: sl={stop_loss} >= tp={take_profit}')
                return ModificationRejectionReason.SL_TP_CROSS
            if direction == OrderDirection.SHORT and stop_loss <= take_profit:
                self._logger.warning(
                    f'SL/TP cross for SHORT: sl={stop_loss} <= tp={take_profit}')
                return ModificationRejectionReason.SL_TP_CROSS

        return None

    def mark_dirty(self, tick: TickData):
        """
        Mark positions as needing update (LAZY EVALUATION).

        Args:
            tick: Current tick data with bid/ask prices
        """
        self._positions_dirty = True
        self._current_tick = tick
        self._current_prices[tick.symbol] = (tick.bid, tick.ask)
        self._keep_current_if_uncached()

    def on_clock_advanced(self) -> None:
        """
        The canonical clock moved without a new price — a heartbeat or a between-tick fill.

        Under the lazy marking nothing happens here: a swap accrues up to the clock on the next
        refresh. The reference mode accrues it now, so no position is ever behind the clock.

        Returns:
            None
        """
        self._keep_current_if_uncached()

    def _keep_current_if_uncached(self) -> None:
        """
        Bring every open position up to date now — in the reference mode only (#653).

        Under the lazy marking (the ordinary behaviour) this is a no-op and the positions are
        marked when something asks; with the cache off they are current after every event that
        can change their figures, which is what a verification run compares the lazy path to.

        Returns:
            None
        """
        if self._portfolio_cache:
            return
        self._ensure_positions_updated()

    def _calculate_tick_value(
        self,
        symbol_spec: SymbolSpecification,
        current_price: float
    ) -> float:
        """
        Calculate tick_value dynamically.

        tick_value = tick_size * contract_size * conversion_rate
        This is the monetary value of one point (price_diff * 10^digits).

        For Forex (tick_size=0.00001, contract_size=100000): factor = 1.0
        For Spot  (tick_size=0.01,    contract_size=1):      factor = 0.01

        Args:
            symbol_spec: Static symbol specification
            current_price: Current market price

        Returns:
            tick_value for P&L calculations
        """
        tick_value, conversion_rate = self._tick_value_and_rate(symbol_spec, current_price)
        self._last_conversion_rate = conversion_rate
        return tick_value

    def _tick_value_and_rate(
        self,
        symbol_spec: SymbolSpecification,
        current_price: float
    ) -> Tuple[float, Optional[float]]:
        """
        The tick value and the conversion rate behind it — computed, nothing recorded.

        Split from _calculate_tick_value, which records the rate for the portfolio statistics: an
        algo reading a position's P&L must not move a figure the run reports (#653).

        Args:
            symbol_spec: Static symbol specification
            current_price: Current market price

        Returns:
            The tick value, and the rate it converted at (None when the quote is the account currency)
        """
        base_factor = symbol_spec.tick_size * symbol_spec.contract_size

        # Quote Currency matches Account Currency
        if self.account_currency == symbol_spec.quote_currency:
            return base_factor, None

        # Base Currency matches Account Currency
        elif self.account_currency == symbol_spec.base_currency:
            if current_price <= 0:
                raise ValueError(
                    f'Invalid price for tick_value calculation: {current_price}'
                )
            return base_factor / current_price, current_price

        # Cross Currency - Not supported
        else:
            raise NotImplementedError(
                f'Cross-currency conversion not supported: '
                f'Account: {self.account_currency}, '
                f'Symbol: {symbol_spec.symbol} '
                f'(Base: {symbol_spec.base_currency}, Quote: {symbol_spec.quote_currency})'
            )

    def _accrue_all_swaps(self) -> None:
        """
        Accrue overnight swap for every open position up to the canonical clock (#365).

        Runs on every position refresh (cheap when no rollover was crossed) so closes and
        heartbeat resolutions accrue up to their event time too. No-op for spot markets,
        markets without a swap rollover (crypto), or when there are no open positions.
        """
        if self._spot_mode or self._swap_rollover is None or not self.open_positions:
            return

        now = self._clock_now()
        for position in list(self.open_positions.values()):
            self._accrue_swap(position, now)

    def _accrue_swap(self, position: Position, now: datetime) -> None:
        """
        Accrue swap for one position from its last-accrued instant up to now.

        Adds one signed SwapFee per broker rollover crossed (triple on the configured
        weekday), using swap_long / swap_short and the deterministic entry_tick_value anchor.

        Args:
            position: Open position to accrue swap on
            now: Canonical current time (the upper accrual bound)
        """
        if now <= position.swap_accrued_until:
            return
        # No rollover lies before the one due next, so the window crosses none. Measured
        # 2026-11-11: an accrual that searches its window for rollovers costs about 5.3 µs per
        # position and pass at margin, two thirds of it the search itself.
        due = self._swap_due_utc.get(position.position_id)
        if due is not None and now < due:
            position.swap_accrued_until = now
            return

        spec = self.broker_config.get_symbol_specification(position.symbol)
        if spec.swap_mode != SwapMode.POINTS:
            position.swap_accrued_until = now
            return

        triple_weekday_py = mt5_weekday_to_python(spec.swap_rollover3days)
        rollovers = MarketCalendar.iter_swap_rollovers(
            position.swap_accrued_until,
            now,
            self._swap_rollover.local_time,
            self._swap_rollover.timezone,
            triple_weekday_py,
        )

        rate = (spec.swap_long if position.direction == OrderDirection.LONG
                else spec.swap_short)
        for rollover_utc, multiplier in rollovers:
            fee = SwapFee(
                swap_rate_points=rate,
                days_held=multiplier,
                tick_value=position.entry_tick_value,
                lots=position.lots,
                timestamp=rollover_utc,
            )
            position.add_fee(fee)
            self._record_fee_cost(fee)

        position.swap_accrued_until = now
        self._swap_due_utc[position.position_id], _ = MarketCalendar.next_swap_rollover(
            now, self._swap_rollover.local_time, self._swap_rollover.timezone, triple_weekday_py)

    def _ensure_positions_updated(self) -> None:
        """
        Ensure positions are updated with latest prices (LAZY EVALUATION).

        Performance:
        - Only updates if _positions_dirty = True
        - Builds symbol specs on-demand (not every tick!)
        """
        # Accrue overnight swap up to the canonical clock (#365) — NOT gated by the dirty
        # flag, so closes + heartbeat resolutions accrue up to their event time too.
        self._accrue_all_swaps()

        if not self._positions_dirty:
            return

        # Update all positions with current prices
        for position in self.open_positions.values():
            self._remark_position(position)

        self._positions_dirty = False

    def _remark_position(self, position: Position) -> None:
        """
        Recompute ONE position's P&L against the latest prices.

        Extracted from the lazy refresh above because the close path needs the same
        recomputation on its own: a fee attached AFTER the refresh is invisible until the
        position is marked again, and `update_current_price` is what folds the fee list into
        `unrealized_pnl`. Re-marking with unchanged prices is idempotent — the same gross
        P&L, so the excursion extrema do not move either.

        Args:
            position: The open position to re-mark; a no-op while its symbol has no price yet
        """
        symbol = position.symbol

        # Skip if no price data for this symbol yet
        if symbol not in self._current_prices:
            return

        # Get cached symbol spec (BrokerConfig already caches!)
        spec = self.broker_config.get_symbol_specification(symbol)

        # Calculate tick_value
        bid, ask = self._current_prices[symbol]
        current_price = mid_price(bid, ask)
        tick_value = self._calculate_tick_value(spec, current_price)

        # Update position P&L
        position.update_current_price(
            bid=bid,
            ask=ask,
            tick_value=tick_value,
            digits=spec.digits
        )

    def get_open_positions(self) -> List[Position]:
        """
        Get all open positions — the engine's own objects, for the framework's side only.

        With the lazy marking (the default) this triggers no P&L update, so Position.unrealized_pnl
        may be stale (last mark_dirty cycle); an algo receives get_algo_positions() instead (#653).
        Callers that need current P&L must call _ensure_positions_updated()
        beforehand — this is intentional to keep the hot path (algo tick
        loop) free of redundant recalculations.

        Returns:
            Snapshot list of open Position objects
        """
        self._keep_current_if_uncached()
        return list(self.open_positions.values())

    def get_position_book(self) -> List[PositionCarryOver]:
        """
        Project the open positions onto the notes a carry-over can hold (#355).

        Spot positions are not objects the venue holds — a holding is a balance, and a balance
        carries no entry price and no owner. They are OUR record, derived from our own fills,
        so if they are not written down a restarted bot reads its own holding as flat. Margin
        positions sit at the venue and come back from there (#209).

        Returns:
            One note per open position, newest position last
        """
        return [position_to_carry_over(p) for p in self.open_positions.values()]

    def restore_position_book(self, records: List[PositionCarryOver]) -> int:
        """
        Rebuild open positions from an earlier session's notes (#355).

        The running marks are NOT restored — they are recomputed from the next tick — and the
        restored fees are deliberately not fed through _record_fee_cost: that cost was incurred
        by the run that charged it, and counting it again would move a fee out of one run's
        books into another's. The position's own net P&L still carries it, which is what the
        closing trade record needs.

        Args:
            records: The notes read back from the carry-over

        Returns:
            How many positions were restored
        """
        for record in records:
            self.open_positions[record.position_id] = carry_over_to_position(record)

        if records:
            self._positions_dirty = True
            self._keep_current_if_uncached()

        return len(records)

    def add_trade_listener(self, listener: Callable[[TradeRecord], None]) -> None:
        """
        Register a listener for every trade record, called as the record is filed.

        The history above keeps the newest records only; a listener sees every one. A session
        writes each into its trade stream, so a session killed on day 29 keeps every trade it
        closed (#476).

        Args:
            listener: Function receiving each TradeRecord as it is filed
        """
        self._trade_listeners.append(listener)

    def get_trade_history(self) -> List[TradeRecord]:
        """
        Get list of all completed trades.

        Returns:
            List of TradeRecord objects with full audit trail
        """
        return list(self._trade_history)

    def get_position(self, position_id: str) -> Optional[Position]:
        """Get specific position by ID"""
        self._keep_current_if_uncached()
        return self.open_positions.get(position_id)

    def value_position(self, position: Position) -> Optional[PositionValuation]:
        """
        What a position is worth at its symbol's latest quote — computed, nothing written.

        The same formula and tick value the mark uses, without recording the conversion rate the
        portfolio statistics report.

        Args:
            position: The position to value

        Returns:
            Its valuation, or None while its symbol has no quote yet
        """
        prices = self._current_prices.get(position.symbol)
        if prices is None:
            return None
        bid, ask = prices
        spec = self.broker_config.get_symbol_specification(position.symbol)
        tick_value, _ = self._tick_value_and_rate(spec, mid_price(bid, ask))
        return position.valuation_at(bid, ask, tick_value, spec.digits)

    def get_algo_positions(self, symbol: Optional[str] = None) -> List[AlgoPosition]:
        """
        The open positions as an algo receives them (#653).

        One mask per position, reused from read to read; it computes what moves with the market
        when read, so the lazy marking never reaches the algo.

        Args:
            symbol: Only this symbol's positions, None for all

        Returns:
            A mask for each open position
        """
        return [self._algo_position_for(position) for position in self.open_positions.values()
                if symbol is None or position.symbol == symbol]

    def get_algo_position(self, position_id: str) -> Optional[AlgoPosition]:
        """
        One open position as an algo receives it (#653).

        Args:
            position_id: The position's identifier

        Returns:
            Its mask, or None when no such position is open
        """
        position = self.open_positions.get(position_id)
        if position is None:
            return None
        return self._algo_position_for(position)

    def _algo_position_for(self, position: Position) -> AlgoPosition:
        """
        The mask of an open position, made on its first read.

        A position rebuilt under an id a mask already holds — a restored book — gets a new mask.

        Args:
            position: An open position

        Returns:
            Its mask
        """
        mask = self._algo_positions.get(position.position_id)
        if mask is None or not mask.is_mask_of(position):
            mask = AlgoPosition(position, self._value_for_algo)
            self._algo_positions[position.position_id] = mask
        return mask

    def _value_for_algo(self, position: Position) -> Optional[PositionValuation]:
        """
        A position's valuation when an algo reads it, its swap booked up to the canonical clock.

        The booking is what reading the account info already does: the same amounts at the same
        rollover instants, booked when read rather than at the next refresh (margin only).

        Args:
            position: The open position read

        Returns:
            Its valuation, or None while its symbol has no quote yet or once the position has left
            the book — a mask kept past a reset or a restored book books nothing for a stale object
        """
        if self.open_positions.get(position.position_id) is not position:
            return None
        if not self._spot_mode and self._swap_rollover is not None:
            self._accrue_swap(position, self._clock_now())
        return self.value_position(position)

    # ============================================
    # Account Information - for example, for decision
    # ============================================

    def get_account_info(self, order_direction: OrderDirection) -> AccountInfo:
        """
        Get current account information.

        Returns account state including:
        - balance: Total account balance
        - equity: Balance + unrealized P&L
        - margin_used: Margin locked in open positions
        - free_margin: Available margin for new trades
        - margin_level: (equity / margin_used) * 100

        Returns:
            AccountInfo dataclass with all account metrics
        """
        # Ensure positions have latest prices (lazy update)
        self._ensure_positions_updated()

        # Calculate total unrealized P&L
        unrealized_pnl = sum(
            pos.unrealized_pnl for pos in self.open_positions.values()
        )

        # Equity = Balance + Unrealized P&L
        equity = self.balance + unrealized_pnl

        # Three figures only a MARGIN account has. At spot they are not computed at all — not
        # merely blanked (2026-09-24, taking the question #497 was carrying).
        #
        # They were invented rather than wrong by a little: `margin_currency == quote_currency`
        # at Kraken spot and leverage is 1, so `calculate_margin` takes the branch that
        # multiplies no price and 0.1 ETH worth 300 USD was charged as 0.1. `free_margin`
        # inherited that and moved with the holdings' unrealized P&L, pointing BOTH ways — it
        # offered capital the account did not have on a rise and withheld capital it did have
        # on a fall. Nothing in the framework read them (measured: no consumer outside this
        # construction, and both callers of `get_free_margin` sit behind `not spot_mode`), but
        # a bot author saw two plausibly named fields carrying numbers.
        #
        # Skipping the loop is the second half: it is one broker-adapter call per OPEN POSITION
        # per call, on a method the decision path reaches through `get_free_entry_capital`.
        margin_used: Optional[float] = None
        free_margin: Optional[float] = None
        margin_level: Optional[float] = None

        if not self._spot_mode:
            margin_used = 0.0
            if self._current_tick is not None:
                for pos in self.open_positions.values():
                    position_margin = self.broker_config.calculate_margin(
                        pos.symbol, pos.lots, self._current_tick, order_direction
                    )
                    margin_used += position_margin

            # Free margin (calculated AFTER loop!)
            free_margin = equity - margin_used

            # Margin level
            margin_level = (equity / margin_used) * 100 if margin_used > 0 else 0.0

        # Position stats
        total_lots = sum(pos.lots for pos in self.open_positions.values())

        # Spot mode: equity = total portfolio value (all balances in account currency)
        # Overrides margin-style equity for consistent algo visibility
        if self._spot_mode and self._current_tick is not None:
            # VALUATION reads the midpoint, never the traded price (§31c): marking a holding to
            # the last print is one-sided by construction. The tick answers it — computing it
            # here also shadowed the `mid_price` imported above, inside a function that feeds
            # equity, drawdown and the safety breaker.
            equity = self.get_spot_equity(self._current_tick.mid)

        return AccountInfo(
            balance=self.balance,
            equity=equity,
            margin_used=margin_used,
            free_margin=free_margin,
            margin_level=margin_level,
            open_positions=len(self.open_positions),
            total_lots=total_lots,
            currency=self.account_currency,
            leverage=self.leverage,
            balances=dict(self._balances) if self._spot_mode else None,
        )

    def get_account_value(self) -> Optional[float]:
        """
        The account's value on ONE scale — what every risk measure reads.

        Public since #356, and the rename is the point: it used to be named for the drawdown
        series because that was its only consumer. The live circuit breaker is the second,
        and it was reading something else — `get_balance()` on margin, i.e. SETTLED CASH,
        which by construction moves only on realised P&L. So the account model that can lose
        more than it holds was the one whose breaker could not see an open loss coming, while
        the drawdown series three methods away had the right number all along.

        There is exactly one right formula per account model, and mixing them inside a
        single running maximum is worse than picking the wrong one consistently. SPOT holds
        its value in the BALANCES — `balance` is the QUOTE balance alone, so the margin-style
        `balance + unrealized_pnl` counts a held asset's GAIN and never its VALUE, and a
        purchase then reads as a drawdown of roughly the position size (measured: 603 USD
        against the real 1.57 on a 1000 USD account). MARGIN holds its value in the position,
        so there the margin-style formula is the correct one. This mirrors
        `get_account_info`, which overrides its own equity for spot for the same reason.

        Returns:
            The account value, or None when spot mode has no price to value the holdings
            against — an unvalued holding is not a drawdown, and guessing one would invent
            the number. A caller that measures risk must treat None as "cannot measure yet",
            never as zero
        """
        # SPOT is answered from the BALANCES alone (`get_spot_equity` is O(1) and says so), so
        # the value needs no position refresh — and with nothing open none happens, which is
        # what keeps a per-tick drawdown affordable in the account model the 30-day run uses
        # (#497). An OPEN position is marked below all the same, for its excursion.
        if self._spot_mode:
            if self._current_tick is None:
                return None
            # The VALUE needs no marked position — but an open position's excursion does: its
            # MAE / MFE extremes are tracked where it is marked, so skipping the mark here left a
            # spot trade's excursion measured at its entry and its close alone (measured
            # 2026-09-29: 31 of 40 spot trades read MAE 0 on a gain). A position is re-marked
            # only on a tick that takes its price past an extreme — two comparisons otherwise,
            # where a mark on every tick measured +1.6 µs per tick per open position.
            for position in self.open_positions.values():
                prices = self._current_prices.get(position.symbol)
                if prices and position.extends_excursion(*prices):
                    self._remark_position(position)
            # The tick answers it (§31c): valuation reads the midpoint, and the sibling site
            # in get_account_info values the same holdings the same way.
            return self.get_spot_equity(self._current_tick.mid)

        self._ensure_positions_updated()
        return self._calculate_equity()

    def read_account_value(self) -> Optional[float]:
        """
        The account's value as `get_account_value` defines it — computed, nothing written.

        For a reader that must not move the run it shows, a screen above all. At margin
        `get_account_value` accrues swaps and marks the open positions, and clears the flag that
        asks for the mark: read between a fill and the next tick, it would change what a booking
        period sealed in that gap reads. The price is that a swap due since the last pass is not
        in this figure yet.

        Returns:
            The account value, or None while the holdings or a position have no price
        """
        if self._spot_mode:
            if self._current_tick is None:
                return None
            return self.get_spot_equity(self._current_tick.mid)
        value = self.balance
        for position in self.open_positions.values():
            valuation = self.value_position(position)
            if valuation is None:
                return None
            value += valuation.unrealized_pnl
        return value

    def _extend_equity_curve(self, equity: Optional[float] = None) -> Optional[float]:
        """
        Add one point to the equity curve and carry the running maximum and drawdown.

        NOTE the name overpromises and deliberately stays: no curve is retained. Two floats
        are carried, and nothing else — a retained series at tick cadence over thirty days is
        unbounded memory and belongs to #476's day records (#497).

        Args:
            equity: A value the caller already holds, to avoid a second evaluation of the
                same quantity on the same tick. None evaluates it here

        Returns:
            The value that was sampled, or None when none could be evaluated — handed back so a
            caller that needs the same quantity does not pay for it twice (#537: the booking
            period's equity band observes exactly this figure, and on MARGIN this evaluation is
            6.7 % of tick time)
        """
        if equity is None:
            equity = self.get_account_value()
        if equity is None:
            return None

        if not self._drawdown_established:
            self._drawdown_established = True
            if not self._drawdown_started_at:
                # When the curve began, on the canonical clock: replay time in a backtest, the
                # event time in a session — one time axis with the run's other records, so two
                # runs of one backtest agree. It was the wall clock until 2026-11-12, which put a
                # replay's curve start on the day the backtest ran. A run whose clock was never
                # set (a session that ends before its first pass) has no instant to name, and the
                # start stays unrecorded; a portfolio built without a clock still raises.
                try:
                    self._drawdown_started_at = self._clock_now().isoformat()
                except ClockNotInjectedError:
                    if self._clock_fn is None:
                        raise
        if equity > self._max_equity:
            self._max_equity = equity
        drawdown = self._max_equity - equity
        if drawdown > self._account_max_drawdown:
            self._account_max_drawdown = drawdown

        # The PERCENTAGE is measured against the peak STANDING AT THIS MOMENT, and that is
        # the whole reason it is carried here rather than derived later from the two floats
        # above. Those two describe different instants: the deepest decline fell from the
        # peak that was current THEN, and a later, higher peak does not make it shallower.
        # Dividing the final figures by each other understates every run that recovered —
        # which is every profitable one. The live safety reading has always divided by its
        # baseline of the moment (autotrader_event_loop.py), so this is also what puts the
        # two pipelines on one construction (#497).
        if self._max_equity > 0:
            drawdown_pct = drawdown / self._max_equity * 100.0
            if drawdown_pct > self._account_max_drawdown_pct:
                self._account_max_drawdown_pct = drawdown_pct

        # The drawdown period this sample belongs to (#529): a sample below the peak opens one or
        # deepens it, a sample back at or above the peak closes it. Only those read the clock; a
        # sample that does neither costs the two comparisons and nothing else.
        if drawdown > 0.0:
            if drawdown > self._period_depth:
                self._deepen_drawdown_period(drawdown)
        elif self._period_depth > 0.0:
            self._close_drawdown_period()
        return equity

    def _deepen_drawdown_period(self, drawdown: float) -> None:
        """
        Open a drawdown period at this sample, or carry the open one to its new depth.

        Args:
            drawdown: How far this sample lies below the peak, deeper than the period went so far
        """
        stamp = self._drawdown_period_stamp()
        if self._period_depth == 0.0:
            # The peak cannot move while the period is open: a new peak is what closes it
            self._period_peak = self._max_equity
            self._period_started_at = stamp
        self._period_depth = drawdown
        self._period_depth_pct = (drawdown / self._max_equity * 100.0
                                  if self._max_equity > 0 else None)
        self._period_trough_at = stamp

    def _close_drawdown_period(self) -> None:
        """
        Close the open drawdown period at this sample — the curve is back at or above its peak —
        and hand it to the ring.
        """
        self._drawdown_periods.admit(self._drawdown_period_record(self._drawdown_period_stamp()))
        self._clear_open_drawdown_period()

    def _clear_open_drawdown_period(self) -> None:
        """Forget the open drawdown period, so the next sample below the peak opens a new one."""
        self._period_depth = 0.0
        self._period_depth_pct = None
        self._period_peak = 0.0
        self._period_started_at = None
        self._period_trough_at = None

    def _open_drawdown_period(self) -> Optional[DrawdownPeriod]:
        """
        The drawdown period open right now.

        Returns:
            The period, not yet recovered; None when the curve stands at its peak
        """
        if self._period_depth == 0.0:
            return None
        return self._drawdown_period_record(None)

    def _drawdown_period_record(self, recovered_at: Optional[datetime]) -> DrawdownPeriod:
        """
        The open drawdown period as a record, its instants in ISO-8601. They are converted here,
        when a period closes or is reported, and kept as the clock's datetime until then: a falling
        curve deepens its period on every sample, and a conversion there was half of what a
        deepening sample cost (the cost probe of #529).

        A period still open has no duration yet: it would run to the instant its figures were
        taken, which no field of the record names — at a seal after a gap, the event that crossed
        the boundary, a weekend later — so the figure could not be derived again from its record.

        Args:
            recovered_at: The instant the period recovered, None while it is open

        Returns:
            The period
        """
        started_at, trough_at = self._period_started_at, self._period_trough_at
        return DrawdownPeriod(
            peak=self._period_peak, depth=self._period_depth, depth_pct=self._period_depth_pct,
            started_at=started_at.isoformat() if started_at is not None else None,
            trough_at=trough_at.isoformat() if trough_at is not None else None,
            recovered_at=recovered_at.isoformat() if recovered_at is not None else None,
            to_trough_s=self._seconds_since(started_at, trough_at),
            duration_s=self._seconds_since(started_at, recovered_at))

    @staticmethod
    def _seconds_since(start: Optional[datetime], end: Optional[datetime]) -> Optional[float]:
        """
        The seconds a drawdown period took between two of its instants, on the run's own clock.

        An instant is None where the clock was not set yet. An end before the start comes from a
        carried period whose successor replays an earlier window — a mock session restarted over
        the same data — and measures nothing.

        Args:
            start: The earlier instant
            end: The later instant

        Returns:
            The seconds between them, or None where either is unknown or the end lies before the start
        """
        if start is None or end is None or end < start:
            return None
        return (end - start).total_seconds()

    def _drawdown_period_stamp(self) -> Optional[datetime]:
        """
        The instant a drawdown period moves, on the canonical clock.

        A session's run-end sample can move a period against a restored peak before its first pass,
        when the executor's clock was never set; that instant stays unnamed, the way the curve's
        own start does. A portfolio built without a clock still raises.

        Returns:
            The instant, UTC, or None where the clock was not set yet
        """
        try:
            return self._clock_now()
        except ClockNotInjectedError:
            if self._clock_fn is None:
                raise
            return None

    def sample_equity(self, equity: Optional[float] = None) -> Optional[float]:
        """
        Add one point to the equity series (#492, widened by #497).

        The reported drawdown is only as true as this series is dense. It used to be written
        by `_update_statistics` alone, whose two callers are both position CLOSES — which
        makes the number the largest decline across a string of closed trades rather than
        the largest decline of the equity curve. Those are two different measures, and only
        the second one is what "maximum drawdown" means outside this repository.

        So a close is now one REASON to sample among others, never the only one. Both
        pipelines call this per tick; the run end keeps its own sample as the floor.

        Args:
            equity: A value the caller already holds — the live event loop evaluates exactly
                this quantity for its circuit breaker and would otherwise pay for it twice.
                None evaluates it here

        Returns:
            The value that was sampled, or None when none could be evaluated. Returned rather
            than discarded because the booking period's equity band needs exactly this number on
            exactly this tick (#537), and evaluating it a second time would double a cost the
            note above already measures
        """
        return self._extend_equity_curve(equity)

    def restore_drawdown_state(self, carried: AccountDrawdownCarryOver) -> None:
        """
        Continue a predecessor's equity curve instead of starting a new one (#497).

        A thirty-day unattended run restarts, and #476 rehearses restarts on purpose. Without
        this the reported drawdown describes the segment since the last one — silently, because
        nothing in the figure says which period it covers. It is the same drift #356 fixed for
        the risk baseline one plane up, at the reader this issue owns.

        The PEAK is restored rather than re-anchored: a session resuming at a drawn-down value
        would otherwise treat that value as its high and report no loss at all. The deepest
        decline and its percentage come back with it, because a past trough leaves no other
        trace and the percentage cannot be re-derived from the two floats — it was measured
        against the peak standing at that moment.

        LIVE ONLY, by construction rather than by convention: the caller is the AutoTrader boot
        path, and nothing in the simulation constructs a cold-start store. A backtest that read
        a predecessor's peak would depend on a file outside its own inputs, which is a
        reproducibility leak rather than a feature.

        Args:
            carried: The predecessor's record, read from the cold-start carry-over
        """
        self._max_equity = carried.max_equity
        self._account_max_drawdown = carried.max_drawdown
        self._account_max_drawdown_pct = carried.max_drawdown_pct
        self._drawdown_carried_from = carried.taken_at_utc
        self._drawdown_restarts = carried.restarts + 1
        # The START is inherited unchanged — a restart does not begin a new curve. A record
        # written before the field existed carries '', and the first sample then mints one:
        # a late start is a worse answer than the real one, and the honest one for a curve
        # whose beginning was never recorded.
        self._drawdown_started_at = carried.curve_started_utc
        self._drawdown_established = True
        # The drawdown periods continue too (#529): the closed ones the predecessor kept, and the one
        # it left open — it fell from the peak restored above, and recovers against it
        self._drawdown_periods.restore(
            [DrawdownPeriod(**period.model_dump()) for period in carried.drawdown_periods])
        self._clear_open_drawdown_period()
        open_period = carried.open_drawdown_period
        if open_period is not None:
            self._period_peak = open_period.peak
            self._period_depth = open_period.depth
            self._period_depth_pct = open_period.depth_pct
            self._period_started_at = (parse_iso_datetime(open_period.started_at)
                                       if open_period.started_at else None)
            self._period_trough_at = (parse_iso_datetime(open_period.trough_at)
                                      if open_period.trough_at else None)

    def is_equity_curve_established(self) -> bool:
        """
        Whether the account's equity curve describes anything measured yet (#476).

        A first valuation establishes it, and so does a predecessor's curve this session
        continues. Before either, the peak is only the opening balance and the deepest decline a
        zero nobody measured — a booking period sealed then carries no curve figures at all.

        Returns:
            True once the curve's figures are measured or inherited
        """
        return self._drawdown_established

    def get_account_drawdown_pct(self, equity: Optional[float]) -> Optional[float]:
        """
        How far an account value lies below the curve's running peak, in percent of that peak (#529).

        The peak is the one every equity sample raises and the drawdown periods are measured
        against, so a state frame's reading and the periods describe one curve. A value read
        between two samples can stand above that peak — a frame written at a new high before the
        pass samples it, the run's last frame before the run-end sample — and then lies nothing
        below it. Reading it never samples: a frame records the curve and does not move it.

        Args:
            equity: The account value, as `get_account_value` returned it; None where it was not
                valued

        Returns:
            The share below the peak, 0.0 at or above it; None without a value, before the curve's
            first valuation, or where the peak is not above zero
        """
        if equity is None or not self._drawdown_established or self._max_equity <= 0:
            return None
        return max(self._max_equity - equity, 0.0) / self._max_equity * 100.0

    def get_account_drawdown_carry_over(self) -> Optional[AccountDrawdownCarryOver]:
        """
        The record the next session continues from (#497).

        Written at the cold-start store's existing points — boot, shutdown, and a structural
        change of the open book — never on a tick cadence: one write costs 11 ms plus the
        index rebuild on this tree (§42), which has no business in an event loop. A crash
        between two of those loses the deepening since the last one; sealing the report plane
        against that is #476's subject, not this one.

        None until the curve describes something real, and the boot write is exactly why:
        it happens before the first tick, when `_max_equity` is still only the opening
        balance. Written as a peak, that number would hand the successor a high nobody
        reached — and a funded account opening below it would report a drawdown that never
        happened. The store reads None as "not supplied" and leaves the predecessor's record
        untouched, which is the right answer in both cases.

        Returns:
            The current peak, deepest decline and its percentage stamped for the successor,
            or None while nothing has been measured or inherited
        """
        if not self._drawdown_established:
            return None
        open_period = self._open_drawdown_period()
        return AccountDrawdownCarryOver(
            max_equity=self._max_equity,
            max_drawdown=self._account_max_drawdown,
            max_drawdown_pct=self._account_max_drawdown_pct,
            # Wall-clock is correct here (§9): this stamps when WE wrote the record, an
            # observation of our own act, and nothing decides on it.
            taken_at_utc=datetime.now(timezone.utc).isoformat(),
            restarts=self._drawdown_restarts,
            curve_started_utc=self._drawdown_started_at,
            drawdown_periods=[CarriedDrawdownPeriod(**asdict(period))
                              for period in self._drawdown_periods.get_kept()],
            open_drawdown_period=(None if open_period is None
                                  else CarriedDrawdownPeriod(**asdict(open_period))),
        )

    def get_total_trades(self) -> int:
        """Get total number of completed trades."""
        return self._total_trades

    def get_winning_trades(self) -> int:
        """Get number of winning trades."""
        return self._winning_trades

    def get_losing_trades(self) -> int:
        """Get number of losing trades."""
        return self._losing_trades

    def ensure_positions_updated(self) -> None:
        """
        Ensure unrealized P&L is current before reading position data.

        Public facade for lazy position update. Call before snapshotting
        positions for display or reporting outside the normal tick cycle.
        """
        self._ensure_positions_updated()

    def _calculate_equity(self) -> float:
        """Get current equity (balance + unrealized P&L)"""
        unrealized_pnl = sum(
            pos.unrealized_pnl for pos in self.open_positions.values()
        )
        return self.balance + unrealized_pnl

    def get_free_margin(self, order_direction: OrderDirection) -> float:
        """
        Get free margin — MARGIN accounts only.

        A spot account has none, and since 2026-09-24 it no longer receives an invented figure.
        Refused loudly rather than returning None, because every caller here treats the answer
        as a number to compare against: both of them already sit behind `not spot_mode`, so
        reaching this at spot is a programming error and not an operator one.

        Args:
            order_direction: The direction the margin would be posted for

        Returns:
            The free margin

        """
        if self._spot_mode:
            raise ValueError(
                'get_free_margin() has no answer at spot — a spot account posts no margin. '
                'The question a decision actually has is answered by '
                'AbstractTradeExecutor.get_free_entry_capital(symbol, direction) (#502).')
        account = self.get_account_info(order_direction)
        return account.free_margin

    # ============================================
    # Cost Tracking ( & TYPED)
    # ============================================

    def get_cost_breakdown(self) -> CostBreakdown:
        """
        Get breakdown of all trading costs.

        Returns immutable copy (safe for external use).

        Returns:
            CostBreakdown with total_spread_cost, total_commission, total_swap, total_fees
        """
        return replace(self._cost_tracking)

    # ============================================
    # Statistics ( & TYPED)
    # ============================================

    def _update_statistics(self, position: Position, realized_pnl: float,
                           closed_fees: float) -> None:
        """
        Update trading statistics after position close.

        A trade that realised exactly nothing is neither a winner nor a loser — the rule the
        trade analytics and the booking periods apply, so every surface counts one population.
        It used to count as a loser here, which made `avg_loss` divide by a trade that lost
        nothing and put a different `losing_trades` in the run summary than in its own periods.

        Args:
            position: The position (or the portion) that closed
            realized_pnl: What the close realised, net of fees
            closed_fees: The fees of the trade record the close produced
        """
        self._total_trades += 1
        self._closed_trade_fees += closed_fees

        if position.direction == OrderDirection.LONG:
            self._total_long_trades += 1
        if position.direction == OrderDirection.SHORT:
            self._total_short_trades += 1

        if realized_pnl > 0:
            self._winning_trades += 1
            self._total_profit += realized_pnl
        elif realized_pnl < 0:
            self._losing_trades += 1
            self._total_loss += abs(realized_pnl)

        # Extend the equity curve. Shared with the run-end sample (#492) so the series
        # carries ONE scale: this used to call `_calculate_equity()` directly, which in
        # spot mode leaves a held asset's VALUE out — so the closes wrote quote-scale
        # points into the same maximum the spot-scale sample writes to.
        self._extend_equity_curve()

    def get_portfolio_statistics(self) -> PortfolioStats:
        """
        Get portfolio statistics with fee breakdown.

        Creates new PortfolioStats from direct attributes.
        Always returns new object (safe for external use).
        """
        # Ensure positions have latest values for accurate stats
        self._ensure_positions_updated()

        # Calculate win rate
        if self._total_trades > 0:
            win_rate = self._winning_trades / self._total_trades
        else:
            win_rate = 0.0

        # Profit factor — gross profit / gross loss. Two DIFFERENT cases used to share the
        # value 0.0, and only total_trades told them apart: a run that never traded (nothing
        # measured) and a run whose trades all lost (measured, and it was zero). The first is
        # None; None means undefined here exactly as it does for a run with no losing trade.
        if self._total_trades == 0:
            profit_factor = None
        elif self._total_loss > 0:
            profit_factor = self._total_profit / self._total_loss
        else:
            profit_factor = 0.0 if self._total_profit == 0 else None

        return PortfolioStats(
            total_trades=self._total_trades,
            total_long_trades=self._total_long_trades,
            total_short_trades=self._total_short_trades,
            winning_trades=self._winning_trades,
            losing_trades=self._losing_trades,
            total_profit=self._total_profit,
            total_loss=self._total_loss,
            account_max_drawdown=self._account_max_drawdown,
            max_equity=self._max_equity,
            account_max_drawdown_pct=self._account_max_drawdown_pct,
            drawdown_carried_from=self._drawdown_carried_from,
            drawdown_restarts=self._drawdown_restarts,
            drawdown_started_at=self._drawdown_started_at,
            account_drawdown_periods=self._drawdown_periods.get_deepest(
                self._open_drawdown_period()),
            win_rate=win_rate,
            profit_factor=profit_factor,
            total_spread_cost=self._cost_tracking.total_spread_cost,
            total_modelled_spread_cost=self._cost_tracking.total_modelled_spread_cost,
            total_commission=self._cost_tracking.total_commission,
            total_swap=self._cost_tracking.total_swap,
            maker_fee=self._cost_tracking.maker_fee,
            taker_fee=self._cost_tracking.taker_fee,
            total_fees=self._closed_trade_fees,
            fees_charged=self._cost_tracking.total_fees,
            currency=self.account_currency,  # Account currency
            broker_name=self.broker_config.get_broker_name(),
            broker_type=self.broker_config.broker_type,
            current_conversion_rate=self._last_conversion_rate,
            current_balance=self.balance,
            initial_balance=self.initial_balance,
            spot_mode=self._spot_mode,
            balances=self.get_balances(),
            initial_balances=dict(self._initial_balances),
            unrealized_pnl=sum(
                pos.unrealized_pnl for pos in self.open_positions.values()),
        )

    def reset(self) -> None:
        """Reset portfolio to initial state"""
        self._balances = dict(self._initial_balances)
        self.open_positions.clear()
        self._algo_positions.clear()
        self._trade_history.clear()
        self._position_counter = 0

        # Reset cost tracking object
        self._cost_tracking = CostBreakdown()

        # Reset direct attributes
        self._total_trades = 0
        self._total_long_trades = 0
        self._total_short_trades = 0
        self._winning_trades = 0
        self._losing_trades = 0
        self._closed_trade_fees = 0.0
        self._total_profit = 0.0
        self._total_loss = 0.0
        self._account_max_drawdown = 0.0
        self._max_equity = self.balance
        self._account_max_drawdown_pct = 0.0
        # A reset discards an inherited curve along with the figures it produced — keeping the
        # provenance beside zeroed floats would claim a month of history for an empty record.
        self._drawdown_carried_from = ''
        self._drawdown_restarts = 0
        self._drawdown_started_at = ''
        self._drawdown_established = False
        self._drawdown_periods.clear()
        self._clear_open_drawdown_period()

    def _file_trade_record(self, trade_record: TradeRecord) -> None:
        """
        File a trade record: into the bounded history, into the log, and to every listener.

        Args:
            trade_record: The record of a close, full or partial
        """
        if (self._trade_history_max > 0
                and not self._trade_history_limit_warned
                and len(self._trade_history) >= self._trade_history_max):
            self._trade_history_limit_warned = True
            self._logger.warning(
                f'⚠️ Trade history limit reached ({self._trade_history_max}). '
                f'Oldest entries will be discarded. Full history available in scenario log.'
            )
        self._trade_history.append(trade_record)
        self._log_trade_record(trade_record)
        for listener in self._trade_listeners:
            listener(trade_record)

    def _log_trade_record(self, record: TradeRecord) -> None:
        """
        Log trade record details for debugging.

        Args:
            record: Completed TradeRecord to log
        """
        # A position restored at boot has no entry tick in this session's numbering
        restored = record.entry_tick_index is None
        entry_tick = '—' if restored else record.entry_tick_index
        duration_ticks = '—' if restored else record.exit_tick_index - record.entry_tick_index

        self._logger.debug(
            f'📊 TRADE RECORD #{len(self._trade_history)} | {record.position_id}\n'
            f'   {record.symbol} {record.direction} {record.lots} lots\n'
            f'   Entry: {record.entry_price:.5f} @ tick {entry_tick} | '
            f'Exit: {record.exit_price:.5f} @ tick {record.exit_tick_index} | '
            f'Duration: {duration_ticks} ticks\n'
            f'   Tick Value: entry={record.entry_tick_value:.5f}, exit={record.exit_tick_value:.5f}\n'
            f'   Gross P&L: {record.gross_pnl:.2f} | Fees: {record.total_fees:.2f} '
            f'(spread={record.spread_cost:.2f}) | Net P&L: {record.net_pnl:.2f} {record.account_currency}'
        )
