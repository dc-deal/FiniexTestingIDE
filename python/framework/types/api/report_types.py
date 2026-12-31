"""
Report API types — Pydantic models for the unified reporting pipeline (#391).

The canonical, fully-derived report model the postprocessor produces. The console,
file, and API renderers all consume it, so the data is identical across every
surface. Pydantic (not @dataclass) because the API serializes it directly — same
exception as api_types.py.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, computed_field

from python.framework.types.api.recording_state_types import RecordingState
from python.framework.types.autotrader_types.safety_session_types import FlattenOutcome
from python.framework.types.disturbance_episode_types import DisturbanceOrigin
from python.framework.types.fill_slippage_types import SlippageReference
from python.framework.types.live_types.broker_truth_types import (
    BrokerTruthPart,
    BrokerTruthReadReason,
)
from python.framework.types.live_types.live_execution_types import BrokerOrderStatus
from python.framework.types.live_types.reconciliation_types import ReconcileState

# The risk baseline is REUSED, not projected. It is already a Pydantic record that describes
# itself — kind, stamp, origin, and on spot the price and quantities its value can be
# re-derived from — and the safety report's job is to surface exactly that record. A parallel
# row type would be a hand-maintained copy of it, and a copy is what silently drops a field.
from python.framework.types.persistence_types import RiskBaseline
from python.framework.types.rendering_types import BatchStatus
from python.framework.types.run_kind_types import OrdersTo, RunType, TicksFrom
from python.framework.types.run_origin_types import CodeIdentity, CodeStand, RunChannel, RunOrigin
from python.framework.types.served_model import ServedModel
from python.framework.types.twin_pairing_types import TwinPairingRecord
from python.framework.types.run_outcome_types import RunOutcome, ShutdownMode
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.trading_env_types.broker_types import FeeSource
from python.framework.types.trading_env_types.entry_hold_types import EntryHoldLift, EntryHoldReason
from python.framework.types.trading_env_types.order_event_types import (
    OrderEventPlane,
    OrderEventType,
    OrderOperation,
)
from python.framework.types.trading_env_types.order_types import (
    CloseType,
    FeeReport,
    LimitFillEvidence,
    OrderAction,
    OrderDirection,
    OrderEndReason,
    OrderFeature,
    OrderInitiator,
    OrderStatus,
    OrderType,
    RejectionReason,
    StopTriggerBasis,
)
from python.framework.utils.trading_math.order_math import execution_rate_pct

# WHAT MAKES ONE ROW of each deployment view unique. Declared once, read by the response model
# below AND by the fold that produces the rows (`deployment_history_builder` passes SESSION_KEY
# as its `by=`), so the declaration cannot drift from the grouping it describes. Retyped in two
# places it would quietly start lying, and a consumer keying on it folds two rows into one (§49).
#
# `currency` is in both because a row is one per (thing × account currency) — a P&L column added
# over two currencies is not a number. It is absent from BOOKING_PERIOD_KEY for the opposite
# reason: a unit has exactly one account currency, so `unit_name` already implies it.
DEPLOYMENT_KEY = ('deployment_id', 'currency')
# WHAT IDENTIFIES ONE LEDGER ROW. The store's own `key` in `store_registrations.py` answers a
# different question — how an ENTRY is addressed, and an entry there is a FRAGMENT, one per run.
# Inside the fragments a row is finer, and nothing said so: nothing deduplicates and nothing
# checks, so a fragment written twice would be summed rather than noticed.
#
# Four parts because the store holds TWO row shapes and one key has to separate both:
#
#     aggregate row   run_id=...  currency=USD  unit_name=''         period_no=None
#     period row      run_id=...  currency=USD  unit_name='btc_run'  period_no=3
#
# `currency` is not redundant beside `unit_name`: a unit has exactly one account currency, but an
# AGGREGATE row carries no unit at all and is one per (run x currency).
LEDGER_ROW_KEY = ('run_id', 'currency', 'unit_name', 'period_no')
SESSION_KEY = ('run_id', 'currency')
BOOKING_PERIOD_KEY = ('run_id', 'unit_name', 'period_no')


class ExecutionRow(ServedModel):
    """One broker execution / fill (#330) — the projection of a BrokerTrade (#393)."""
    trade_id: str
    side: str               # 'buy' | 'sell'
    volume: float
    price: float
    fee: float
    fee_currency: str
    liquidity: str          # 'maker' | 'taker'
    timestamp: str          # ISO-8601 UTC, '' if absent
    # How many trade rows of the SAME unit carry this execution — 1 is only its own. A partial
    # close copies the position's entry fills onto every record it produces, so several rows
    # show one fill; `volume` is the fill's, the row's own share is its `lots`. Counted when the
    # report is built, over the whole unit, so it holds on a filtered list too. None on an
    # artifact written before contract 17.
    shared_by: int | None = None


class TradeHistoryRow(ServedModel):
    """One closed trade, rendered identically to CSV / console / API."""
    position_id: str
    """The id of the position the row belongs to. It is unique within its run unit."""

    symbol: str
    direction: OrderDirection
    """The direction of the position, `long` or `short`."""

    lots: float
    """
    The size the row states, in lots. Here what this record closed: the position's size when it
    opened is `entry_lots`.
    """

    entry_price: float
    entry_time: str         # ISO-8601 UTC
    exit_price: float
    exit_time: str          # ISO-8601 UTC
    duration_s: float
    close_reason: str       # '' (manual) | 'sl_triggered' | 'tp_triggered' | 'scenario_end' | 'closed_externally'
    gross_pnl: float
    total_fees: float
    net_pnl: float
    currency: str = ''      # account currency (#393 — for console P&L formatting)
    swap_cost: float = 0.0  # signed overnight swap for this trade (+ debit, − credit; #365)
    # The two cost columns that never reached a report surface (#244). `commission_cost`
    # now receives maker/taker too, so on an order-driven venue a trade finally shows its
    # charge instead of three zeros beside a real total. `spread_cost` is MEASURED, not
    # charged: it is the effective spread the fills crossed and it is already inside
    # gross_pnl, so it is reported beside total_fees and never inside it. Signed like
    # swap_cost above — a negative value is a price improvement, which is what a resting
    # limit order earns by filling inside the spread.
    commission_cost: float = 0.0
    spread_cost: float = 0.0
    # The spread its fills crossed against a quote the simulation MODELLED for ticks without
    # one (#602): in gross_pnl like `spread_cost`, beside it and never inside it, so the two
    # add up to the effective spread of the fills. 0 where every quote was recorded.
    modelled_spread_cost: float = 0.0
    # Trade analytics (#389) — excursion + risk-normalized result (defaulted: additive columns)
    mae_price: float = 0.0      # most adverse price reached while open
    mfe_price: float = 0.0      # most favorable price reached while open
    mae_pnl: float = 0.0        # gross P&L at the worst excursion
    mfe_pnl: float = 0.0        # gross P&L at the best excursion
    # MAE/MFE distance in the symbol's price unit (#167) — exact per-symbol pip_size
    # stamped at the source; price_unit labels it ('pip' on Forex, 'tick' on crypto).
    mae_distance: float = 0.0
    mfe_distance: float = 0.0
    price_unit: str = ''
    # Whether the bot saw this trade's exit (#627). False for a close made outside the bot
    # (`close_reason: closed_externally`): the exit price is the entry price, the gross P&L zero by
    # construction rather than measured, and the fees the ones the bot paid. True on every row
    # written before the field existed, none of which was such a close.
    exit_observed: bool = True
    r_multiple: float | None = None  # net_pnl / initial_risk; None when no stop loss
    # Full projection (#393) — lets the console audit table render purely from the model
    scenario_name: str = ''     # owning run unit (sim: scenario; live: session) → grouping
    # The chronological sort key within a unit; None for a position a session restored at boot,
    # which opened in another session's numbering
    entry_tick_index: Optional[int] = None
    exit_tick_index: int = 0
    entry_type: str = ''        # 'market' | 'limit' | 'stop' | 'stop_limit'
    stop_loss: float | None = None
    take_profit: float | None = None
    entry_side: str = ''        # 'buy' | 'sell'
    exit_side: str = ''
    entry_executions: list[ExecutionRow] = []   # #330 per-fill sub-lines (entry)
    exit_executions: list[ExecutionRow] = []    # #330 per-fill sub-lines (exit)
    # Submission-vs-fill slippage (#340) — adverse (>0 = paid worse than its reference); None
    # when no reference was captured (legacy / cleanup-only close). The entry is measured
    # against the submission mid; the exit too, except a stop-loss or take-profit exit, which is
    # measured against the level that fired (#631) — `exit_slippage_measured_against` says which
    entry_slippage: float | None = None
    exit_slippage: float | None = None
    entry_slippage_pct: float | None = None
    exit_slippage_pct: float | None = None
    exit_slippage_measured_against: SlippageReference | None = None
    # The level a stop-loss or take-profit exit fired at (#625) — also the logic's own, which
    # stop_loss and take_profit above never carry. None for every other exit.
    exit_level: float | None = None
    # What belongs to the TRADE rather than to one of its fills. `lots` is what this record
    # closed; `entry_lots` is the position's size when it opened, and `position_closes` how
    # many records the position produced in its unit — counted before any filter, so a filter
    # never changes it. Null where an older record carries no such figure.
    close_type: CloseType | None = None
    position_closes: int | None = None
    entry_lots: float | None = None

    @computed_field
    @property
    def duration_ticks(self) -> Optional[int]:
        """
        How many ticks of its unit the trade was open, from its entry to the tick it closed on.

        Derived rather than stored, so it cannot drift from the two indices it is read from. A
        position a session restored at boot has no entry index in this session's numbering; a
        record from before that was so still carries the index of the session that opened it, and
        an exit before its entry shows that.

        Returns:
            The exit tick index less the entry tick index; None for a restored position, or where
            the exit lies before the entry
        """
        if self.entry_tick_index is None or self.exit_tick_index < self.entry_tick_index:
            return None
        return self.exit_tick_index - self.entry_tick_index


class TradeAnalytics(ServedModel):
    """
    Aggregate trade analytics (#389) for ONE account currency — risk-normalized
    profitability + SL calibration. Per-currency so the P&L-denominated fields
    (MAE/MFE) never mix currencies (#393); R fields are dimensionless anyway.
    """
    currency: str = ''      # account currency this aggregate is over
    trade_count: int = 0    # trades in this currency group
    """How many trades closed. Here the ones in this account currency."""

    # None = not measured: no trade has a defined R, as with a logic that keeps its own exits
    expectancy: float | None    # mean R over trades with a defined R
    # None = not measured (no R-defined winner / loser) — never 0.0, which a reader cannot
    # tell from a measured zero. Gate on the counts, not on r_trade_count: a run can have
    # R-defined trades and still no winner among them.
    avg_win_r: float | None     # mean R of winners (R-defined)
    avg_loss_r: float | None    # mean R of losers (R-defined)
    r_trade_count: int      # trades with a defined R (had a stop loss)
    r_win_count: int = 0    # R-defined trades that won
    r_loss_count: int = 0   # R-defined trades that lost
    avg_mae_winners: float  # mean MAE P&L on winners — SL too tight if large vs win size
    avg_mae_losers: float   # mean MAE P&L on losers
    avg_mfe_losers: float   # mean MFE P&L on losers — "left on the table" read
    # Per-currency P&L totals (#393 — the trade-table TOTAL line, model-served for the API)
    gross_pnl: float = 0.0  # Σ gross P&L over the group
    net_pnl: float = 0.0    # Σ net P&L over the group
    total_fees: float = 0.0  # Σ fees over the group
    # The WORST single excursion, beside the means above (#537). A mean says how much heat the
    # average trade took; this says how much the worst one did, which is the figure a stop level
    # is actually judged against. Stored as the P&L magnitude; the means keep the sign.
    largest_mae: float = 0.0
    largest_mfe: float = 0.0
    # Mean holding time in seconds. Cheap here, and it is the axis a booking period makes
    # readable at all: a period whose trades average four hours is a different strategy from one
    # whose trades average four days, and net P&L cannot tell them apart.
    avg_trade_duration_s: float = 0.0
    # The same holding time in the unit's ticks, from each trade's `duration_ticks`. 0 over no
    # trade, like the seconds above
    avg_trade_duration_ticks: float = 0.0
    min_trade_duration_ticks: int = 0
    max_trade_duration_ticks: int = 0
    # The group's trades by direction and by outcome. A trade that realised nothing is neither a
    # winner nor a loser — the rule the portfolio counters and the booking periods share
    long_trades: int = 0
    short_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    # How the group's trades were closed, by `close_reason`; `manual_closes` is every trade the
    # other four do not name. `external_closes` counts `closed_externally` (#627)
    sl_closes: int = 0
    tp_closes: int = 0
    scenario_end_closes: int = 0
    external_closes: int = 0
    manual_closes: int = 0
    # Per trade: the group's totals over its trade count; 0.0 over no trade
    avg_gross_pnl: float = 0.0
    avg_fees: float = 0.0
    avg_net_pnl: float = 0.0
    # The longest unbroken run of winners / losers, in REALISATION order.
    #
    # It carries a warning with it: this figure is NOT combinable across groups, and it is the
    # one KPI here where the obvious reduction is wrong. A streak can cross a period boundary, so
    # `max()` of two periods understates the truth — 2 and 3 adjacent periods can be a run of 5.
    # Its ledger column is therefore `DERIVE`, never `MAX`.
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0


class TradeScenarioTotals(ServedModel):
    """Per-scenario trade-table totals (the per-scenario footer) — model-served, no renderer math."""
    scenario_name: str
    currency: str
    trade_count: int
    gross_pnl: float
    net_pnl: float
    total_fees: float
    total_swap: float = 0.0  # Σ signed swap over the scenario (#365)
    # Σ the trades' measured `spread_cost` — beside total_fees, never inside it, because it is
    # already in gross_pnl. None where the unit read a tick file without a quote: there no fill
    # crossed a recorded spread, so the sum of those zeros would read as a measurement it is
    # not. None as well on a report written before contract 32.
    total_spread_cost: float | None = None
    # Σ the trades' `modelled_spread_cost` (#602) — always a figure: 0 where nothing was modelled
    total_modelled_spread_cost: float = 0.0


class RunScopedReport(ServedModel):
    """
    The base of every report a run persists as its own artifact.

    It carries ONE field, and the reason is the whole point: a report body that does not name
    its run cannot be checked against the run that was asked for. Two different sweep
    combinations produce byte-identical portfolio bodies — measured — so a consumer receiving
    the wrong one has nothing to notice it by. The route is not proof; the payload is.

    Inheriting rather than repeating also puts `run_id` FIRST in every serialized artifact,
    where a reader looks for it.
    """
    run_id: str


class TradeHistoryReport(RunScopedReport):
    """The trade-history table + light metadata + per-currency analytics (#389/#393)."""
    trades: list[TradeHistoryRow]
    count: int
    symbols: list[str]      # distinct symbols present (filter UX)
    analytics: list[TradeAnalytics]  # one entry per account currency (no cross-currency mixing)
    scenario_totals: list[TradeScenarioTotals] = []  # per-scenario footer totals (no re-sum)
    # What makes one row of each list unique (§49). A trade is NOT its position: a partial close
    # books several records of one position, and two scenarios of one symbol each count from
    # `pos_<symbol>_1` — so the key needs the unit and the tick the record closed on. Measured
    # 2026-09-27: `position_id` alone repeats in 3 of 11 runs on disk, this key in none.
    keys: dict[str, list[str]] = {
        'trades': ['scenario_name', 'position_id', 'exit_tick_index'],
        'analytics': ['currency'],
        'scenario_totals': ['scenario_name', 'currency'],
    }


class OrderHistoryRow(ServedModel):
    """
    One order-lifecycle record (the resting/filled/rejected order list).

    A row is an EVENT in an order's life, not the order: one order appears as `pending`, then
    `executed`, then a `close` row per close. Rows are in append order within their unit, and
    that position is their identity — no field combination is unique by construction.

    A value that does not exist is null, never '' or 0.0: an empty string read as a value and a
    zero price is a price downstream. The closed vocabularies are enums, so the schema lists
    their values.
    """
    order_id: str
    """
    The id of the position the order belongs to; the orders of one position share it. A close
    refused before it was sent reads `close_` and that id.
    """

    scenario_name: str = '' # owning run unit (sim: scenario; live: session) — #393 grouping
    position_id: Optional[str] = None
    """The id of the position the row belongs to. Null until a position exists."""

    symbol: str
    direction: Optional[OrderDirection] = None
    """
    The direction of the position, `long` or `short`. On an open the one requested, on a close the
    one of the position it closes.
    """

    action: Optional[OrderAction] = None
    """Whether the order opens or closes a position. An order that extends a position opens."""

    status: OrderStatus
    requested_lots: Optional[float] = None      # null where the order did not know it
    executed_lots: Optional[float] = None       # null unless something executed
    executed_price: Optional[float] = None      # null unless something executed
    event_time: Optional[str] = None
    """
    When the row's event happened, on the run's own clock. ISO-8601 UTC; the submission on a
    `pending` row, else the fill, the refusal, the cancel or the expiry.
    """

    commission: float
    fee_source: Optional[FeeSource] = None      # where `commission` came from — the venue's own
                                                # figure, or our model's estimate; null unless
                                                # something executed
    order_type: Optional[OrderType] = None
    """
    How the order was asked to execute: its type, kept after a stop triggered. A refused order has it
    too, and a close is `market`.
    """

    close_type: Optional[CloseType] = None      # full / partial — close rows only
    rejection_reason: Optional[RejectionReason] = None
    """Why the order was refused, as a code. Null unless the row is `denied` or `rejected`."""

    rejection_message: Optional[str] = None             # null unless denied or rejected
    initiator: Optional[OrderInitiator] = None
    """
    Who ended the order without a fill, or asked for its cancel. Null unless the row is `cancelled`,
    `expired` or `unaccounted`.
    """

    end_reason: Optional[OrderEndReason] = None
    """
    Why the order ended without a fill, or why its cancel was asked for. Null unless the row is
    `cancelled`, `expired` or `unaccounted`.
    """

    # The order event this row was booked with (#631) — its key into the order-event stream.
    # Null on a pending row, which has no event yet, and on a record from before contract 44
    order_event_seq: Optional[int] = None
    # A fill's slippage (#631) — against the mid when a market order was sent, a limit's limit,
    # a stop's trigger, or the level a stop-loss or take-profit fired at; positive is a cost, in
    # price units and in percent of the reference. Null on a row that records no fill and on a
    # record from before contract 44; the price and the figures also where the reference was not
    # captured
    slippage_measured_against: Optional[SlippageReference] = None
    slippage_reference_price: Optional[float] = None
    slippage: Optional[float] = None
    slippage_pct: Optional[float] = None

    def failure_label(self) -> str:
        """
        What a failed order's row names as its reason.

        Returns:
            Its rejection reason when refused, its end reason when not — or the status alone,
            which for an undelivered order is the whole statement
        """
        if self.rejection_reason is not None:
            return self.rejection_reason.value
        if self.end_reason is not None:
            return self.end_reason.value
        return self.status.value


class FailedOrdersOfUnit(ServedModel):
    """How many failed orders of one run unit the order history lists."""
    scenario_name: str
    listed: int = 0


class FailedOrderReason(ServedModel):
    """How many listed failed orders share one status and one reason."""
    status: OrderStatus
    reason: str             # the row's failure label: rejection reason, end reason or status
    count: int = 0


class OrderHistoryReport(RunScopedReport):
    """The order-history table + light metadata (flat, like trade history)."""
    orders: list[OrderHistoryRow]
    count: int
    symbols: list[str]      # distinct symbols present (filter UX)
    # The failed orders among `orders` — denied, rejected, undelivered, unaccounted — counted
    # over the rows listed here. A long session's history keeps only its newest rows, so these
    # can be fewer than the execution statistics' `orders_failed`, which count every one.
    # One entry per unit (keyed by `scenario_name`), one per status and reason (keyed by both,
    # the most frequent first), and their total. A filter counts them again over what it kept.
    failed_listed: int = 0
    failed_by_unit: list[FailedOrdersOfUnit] = []
    failed_by_reason: list[FailedOrderReason] = []
    # What makes one row of each list unique (§49) — an order row has no key: it is an event, and
    # its position in the list is its identity
    keys: dict[str, list[str]] = {
        'orders': [], 'failed_by_unit': ['scenario_name'], 'failed_by_reason': ['status', 'reason']}


class OrderEventRow(ServedModel):
    """
    One transition in an order's life — a line of the run's order-event stream (#362).

    Where the order history keeps one row per ENDING, this keeps every step: the submission, the
    venue taking the order, a stop triggering, each cancel and amend asked for and its answer, an
    answer that was lost and the asking that settled it. `seq` orders the stream within its unit
    and `submitted_seq` ties every event to the submission it belongs to — one `order_id` repeats
    across the closes of a position. A value that does not exist is null.
    """
    scenario_name: str                          # owning run unit (sim: scenario; live: session)
    seq: int                                    # strictly increasing within the unit — THE order
    event_type: OrderEventType
    """What happened to the order in this step."""

    order_id: str
    """
    The id of the position the order belongs to; the orders of one position share it. A close
    refused before it was sent reads `close_` and that id.
    """

    submitted_seq: Optional[int] = None         # null only on `denied`, which was never submitted
    record_plane: OrderEventPlane = OrderEventPlane.BOT
    position_id: Optional[str] = None
    """The id of the position the row belongs to. Null while the order belongs to none."""

    action: Optional[OrderAction] = None
    """Whether the order opens or closes a position. An order that extends a position opens."""

    order_type: Optional[OrderType] = None
    """
    How the order was asked to execute: its type, kept after a stop triggered. Null where it is not
    known.
    """

    symbol: Optional[str] = None
    direction: Optional[OrderDirection] = None
    """
    The direction of the position, `long` or `short`. A close has the direction of the position it
    closes.
    """

    client_order_id: Optional[str] = None       # our wire key (live)
    broker_ref: Optional[str] = None            # the venue's handle (live)
    previous_broker_ref: Optional[str] = None   # the handle an amend replaced
    trade_id: Optional[str] = None
    lots: Optional[float] = None
    """
    The size the row states, in lots. Here the quantity of this step: asked for, executed or ended.
    """

    cum_lots: Optional[float] = None
    fill_price: Optional[float] = None
    """The price the execution happened at."""

    limit_price: Optional[float] = None
    trigger_price: Optional[float] = None
    fee: Optional[float] = None
    fee_currency: Optional[str] = None
    fee_source: Optional[FeeSource] = None      # the venue's own figure, or our model's estimate
    submission_mid: Optional[float] = None
    submission_time_msc: Optional[int] = None
    in_flight_ms: Optional[float] = None
    """
    How long the venue took to answer the submission, in milliseconds. It stands on the acceptance
    or refusal that answers it, modelled in a backtest and measured in a live session.
    """

    event_time: Optional[str] = None
    """When the row's event happened, on the run's own clock. ISO-8601 UTC."""

    ts_init: Optional[str] = None               # ISO-8601 UTC, when this process saw it — live only
    ts_event: Optional[str] = None              # ISO-8601 UTC, when the venue says it happened —
                                                # live only, where its answer gives a stamp
    initiator: Optional[OrderInitiator] = None
    """Who ended the order without a fill, or asked for its cancel. Null on every other step."""

    end_reason: Optional[OrderEndReason] = None
    """
    Why the order ended without a fill, or why its cancel was asked for. Null on every other step.
    """

    rejection_reason: Optional[RejectionReason] = None
    """Why the order was refused, as a code. Null where the order itself was not refused."""

    venue_reason: Optional[str] = None
    """The venue's own code for a refusal, passed on as it came."""

    message: Optional[str] = None
    """The sentence that goes with the row, for a person to read."""

    lost_request: Optional[OrderOperation] = None  # on unresolved / resolved: which request


class VenueOrderRow(ServedModel):
    """One order the venue reported as open, in the venue's own terms (#362)."""
    broker_ref: str                             # the venue's handle
    client_order_id: Optional[str] = None       # our wire key, where the order carries one
    symbol: str
    direction: OrderDirection
    order_type: OrderType
    lots: float                                 # as asked, not what remains
    filled_lots: float = 0.0                    # executed so far
    limit_price: Optional[float] = None         # the price it would fill at
    stop_price: Optional[float] = None          # the price that activates it
    status: BrokerOrderStatus


class VenuePositionRow(ServedModel):
    """One position the venue reported — a margin account's; spot has none (#362)."""
    symbol: str
    direction: OrderDirection
    lots: float
    entry_price: float
    broker_ref: Optional[str] = None


class ReconcileDivergenceRow(ServedModel):
    """
    A divergent reconciliation picture by identity (#362).

    Venue references for what the venue holds and the session cannot place, our order ids for
    what the session holds and the venue does not show, positions as counts.
    """
    ghost_orders: list[str] = []                # not ours, as far as we can tell
    abandoned_orders: list[str] = []            # this session's key, no local order left
    foreign_session_orders: list[str] = []      # an earlier session's key
    unconfirmed_orders: list[str] = []          # submit never answered, unseen at the venue
    orphan_orders: list[str] = []               # ours, and the venue does not hold them
    stale_orders: list[str] = []                # matched, but price or lots differ
    ghost_positions: int = 0
    orphan_positions: int = 0
    stale_positions: int = 0


class BrokerTruthRow(ServedModel):
    """
    What the venue reported when a live session asked it — a broker-truth line of the run's
    order-event stream (#362).

    Written at session start, at session end, and when the reconciliation picture changed. Each
    of the three venue parts is in one of three states: a value — an empty one says the venue
    holds nothing; null and named in `unread_parts`, where the read gave up; null and unnamed,
    where this occasion does not read it — positions on a spot account, balances on a reconcile
    line that does not cross between clean and divergent. `seq` shares the counter of the order
    events, so the two lists interleave in the order they were written.
    """
    scenario_name: str                          # owning run unit (the session)
    seq: int
    record_plane: OrderEventPlane = OrderEventPlane.BROKER_TRUTH
    read_reason: BrokerTruthReadReason
    reconcile_state: Optional[ReconcileState] = None      # on a reconcile line
    divergence: Optional[ReconcileDivergenceRow] = None   # on a divergent one
    venue_orders: Optional[list[VenueOrderRow]] = None
    venue_balances: Optional[dict[str, float]] = None     # unfiltered, quote currency included
    venue_positions: Optional[list[VenuePositionRow]] = None
    unread_parts: list[BrokerTruthPart] = []
    event_time: Optional[str] = None            # ISO-8601 UTC, canonical clock; null before a tick
    ts_init: Optional[str] = None               # ISO-8601 UTC, when this process saw the answer


class OrderEventsReport(RunScopedReport):
    """
    The run's order-event stream as two lists, every unit's lines in their own order: the steps
    of its orders, and — live only — what the venue reported when the session asked it.

    `truncated_tail` says the stream's last line was cut off — a session killed while writing it.
    The line is left out rather than guessed at; everything before it is complete.
    """
    events: list[OrderEventRow]
    count: int
    broker_truth: list[BrokerTruthRow] = []
    truncated_tail: bool = False
    # What makes one row unique — a served list declares it. `seq` is unique within a unit,
    # across both lists: they share one counter.
    keys: dict[str, list[str]] = {
        'events': ['scenario_name', 'seq'],
        'broker_truth': ['scenario_name', 'seq'],
    }


class VenueSnapshotRow(ServedModel):
    """
    What the venue held at one read of a live session (#362) — counted, with its balance sheet.
    The read itself, order by order, is the broker-truth line `seq` names on the order-event
    stream. A part the read gave up on is null and named in `unread_parts`.
    """
    seq: int                                            # the broker-truth line it comes from
    venue_order_count: Optional[int] = None             # orders the venue reported as open
    venue_balances: Optional[dict[str, float]] = None   # unfiltered, quote currency included
    venue_position_count: Optional[int] = None          # margin only; null on spot
    unread_parts: list[BrokerTruthPart] = []


class VenueReconciliation(ServedModel):
    """
    What a live session's reconciliation did over the whole session (#631): whether its
    configuration switched it on, the cycles that compared the venue with our books, the cycles
    that could not reach the venue, and the divergences seen.

    The counts are null when the comparison was switched off; both cycle counts at 0 say it was on
    and never came due before the session ended. `divergences_seen` is summed over the cycles, so
    one divergence that stood for three cycles counts three; the row's reconcile lines say what
    each picture was.
    """
    enabled: bool                                   # the session's configuration switched it on
    cycles_compared: Optional[int] = None           # cycles that read the venue and compared
    cycles_skipped: Optional[int] = None            # cycles that could not reach the venue
    divergences_seen: Optional[int] = None          # summed over the cycles that saw them


class VenueAccountRow(ServedModel):
    """
    One live session's account as its venue reported it — at the start, at the end, and what
    the reconciliation recorded in between (#362).

    A reconcile line is written only when the picture changes, and the reconciliation starts
    from clean — so the first line is always a divergent one, and `last_reconcile_state` says
    whether the last divergence recorded was followed by a clean picture.
    """
    name: str                                       # the session
    at_start: Optional[VenueSnapshotRow] = None     # null: the session stopped before its start read
    at_end: Optional[VenueSnapshotRow] = None       # null: the session ended without its end read
    reconcile_lines: int = 0                        # broker-truth lines a changed picture wrote
    divergent_lines: int = 0                        # of those, the ones that found a divergence
    last_reconcile_state: Optional[ReconcileState] = None      # the last line's; null: none written
    last_divergence: Optional[ReconcileDivergenceRow] = None   # the latest divergent picture
    reconciliation: Optional[VenueReconciliation] = None       # null: written before contract 44


class VenueAccountReport(RunScopedReport):
    """
    The venue's account per live session — AutoTrader only: a backtest's venue is its own book.
    The lines it is derived from are on the order-event stream, as its `broker_truth` list.
    """
    units: list[VenueAccountRow]
    key: list[str] = ['name']


class VenueEndpointPerformanceRow(ServedModel):
    """
    How one endpoint of the venue's REST API answered a live session (#631) — every call the
    session made to it, timed. The endpoint is the label the session's adapter gives the call,
    passed through as it is.
    """
    venue_endpoint: str     # the adapter's label for the call, such as a path of the venue's API
    calls: int
    avg_ms: float
    min_ms: float
    max_ms: float
    slow_calls: int = 0     # slower than the report's slow_call_threshold_ms
    failed_calls: int = 0   # the venue's error answers and the transport failures


class VenueApiPerformanceReport(RunScopedReport):
    """
    The venue REST API's performance as a live session's monitor measured it (#631) — per
    endpoint, busiest first, with the session's totals. AutoTrader only: a backtest calls no
    venue. Written whenever the session ran its monitor, with no endpoint when its adapter called
    none.
    """
    slow_call_threshold_ms: Optional[float] = None    # a call slower than this counted as slow
    slow_calls: int = 0                               # over every endpoint
    failed_calls: int = 0                             # over every endpoint
    endpoints: list[VenueEndpointPerformanceRow] = []
    key: list[str] = ['venue_endpoint']


class OpenPositionRow(ServedModel):
    """
    One position still OPEN at run end (#492) — the counterpart to ActiveOrderRow.

    The model has always reported the orders a run left standing; it never had to report
    the POSITIONS, because the run end used to flatten them. In live that flatten never
    reached the venue, and in simulation it invented an exit the strategy never chose, so
    both were removed and the position is reported as what it is.

    `unrealized_pnl` is a MARK, not a result: it is what the position was worth at the last
    tick. `valued` says whether there was a tick to value it at all — a boot that aborted
    before the first one carries the entry price and no valuation, never an invented number.

    There is deliberately no `adopted` flag. Whether a position was inherited at boot is
    answered by the cold-start section of the same report, keyed by the same `position_id` —
    and the one derivation available here (an empty `entry_trades`) is a constant False,
    because every position carries its executions, whether it was opened by this run or
    restored from the carry-over.
    """
    position_id: str
    direction: OrderDirection
    lots: float
    entry_price: float
    entry_time: str         # ISO-8601 UTC
    last_price: float = 0.0
    unrealized_pnl: float = 0.0
    valued: bool = False
    stop_loss: float | None = None
    take_profit: float | None = None


class FeeSourceFills(ServedModel):
    """
    The fills whose fee came from ONE fee source, and what those fees came to (#508).

    Folded from the order-event stream, where every event that executed something says whether
    its fee is the venue's own figure or our fee model's estimate. `fill_count` is the control
    total: the executed events `fill_fees` is the sum of. Swap is not a fill's fee and is not in
    it. A close the venue executed for a position no longer held here is in it with the venue's
    figure, although nothing could be booked for it and no fee total of the portfolio holds it.
    """
    fill_count: int         # executed events carrying this fee source
    fill_fees: float        # the sum of their fee, in the account currency


class DrawdownPeriodRow(ServedModel):
    """
    One of the deepest drawdown periods of a unit's account curve, from a peak until it was
    recovered (#529).

    A period opens with the first sample below the running peak and closes with the first sample
    back at or above it, so two rows never describe one fall. Ranked by `depth_pct`, deepest first:
    rank 1 is the period whose depth `account_max_dd_pct` measures.

    Args:
        rank: Its place among the deepest, 1 the deepest
        peak: The account value it fell from
        depth: How far below that peak its deepest sample lay, in the account currency
        depth_pct: That depth as a share of the peak, in percent; None where the peak was not above
            zero
        started_at: The first sample below the peak, ISO-8601 UTC; None where the run's clock was not
            set yet
        trough_at: The deepest sample, ISO-8601 UTC; None as above
        recovered_at: The first sample back at or above the peak, ISO-8601 UTC; None while the period
            was still open when the unit ended
        to_trough_s: Seconds from `started_at` to `trough_at`; None where either is unknown
        duration_s: Seconds from `started_at` to `recovered_at`; None while the period is open, and
            where an instant is unknown or lies before the start
    """
    rank: int
    peak: float
    depth: float
    depth_pct: float | None = None
    started_at: str | None = None
    trough_at: str | None = None
    recovered_at: str | None = None
    to_trough_s: float | None = None
    duration_s: float | None = None


class PortfolioUnitRow(ServedModel):
    """Headline P&L of one run unit (sim: a scenario; live: the session)."""
    name: str               # scenario name (sim) / profile/session label (live)
    symbol: str
    currency: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    # Ratio 0..1. A 0.0 with total_trades == 0 means NOT MEASURED — the discriminator is
    # total_trades on this same row. Deliberately not widened to None: unlike the R fields,
    # that discriminator is complete, and win_rate is a rankable sweep objective (#390).
    win_rate: float
    # None = undefined: either the run had no losing trade, or it never traded at all.
    # 0.0 therefore always means MEASURED and zero.
    profit_factor: float | None
    total_profit: float
    total_loss: float
    net_profit: float       # total_profit - total_loss
    # ACCOUNT drawdown — the whole account from its high to its low. A TRADE's own
    # excursion is `TradeRecord.mae_pnl` (#389) and is a different number.
    account_max_drawdown: float
    account_max_dd_pct: float = 0.0   # worst decline over the peak it fell FROM, per tick
    # WHICH PERIOD the two figures above describe (#497). An AutoTrader session inherits its
    # predecessor's curve through the cold-start carry-over, so the drawdown may span a month
    # of restarts — and nothing in the number itself says so. Empty stamp = this session began
    # its own curve, which is always the case in the simulation.
    drawdown_carried_from: str = ''
    drawdown_restarts: int = 0
    drawdown_started_at: str = ''   # when the curve began, not when it was last handed over
    # The five deepest drawdown periods of the same curve, deepest first (#529), the one still open among
    # them; their row key is `rank`
    account_drawdown_periods: list[DrawdownPeriodRow] = []
    account_drawdown_periods_key: list[str] = ['rank']
    # The fees of the trades the unit CLOSED — what every trade row, booking period and trade
    # analytic sums. `fees_charged` is everything the run charged, open positions included;
    # the two differ by the fees of what is still open (contract 18).
    total_fees: float
    fees_charged: float = 0.0
    # Full projection — the per-scenario linear block renders purely from these (defaulted:
    # additive columns; the per-currency aggregated section stays on PortfolioAggregator).
    data_broker_type: str = ''     # the broker whose ticks the unit read (box line "Data broker: …")
    data_sentiment_type: str = ''  # the unit's sentiment source, if any (#429; box line "· Sentiment: …")
    broker_name: str = ''
    spot_mode: bool = False
    total_long_trades: int = 0
    total_short_trades: int = 0
    max_equity: float = 0.0
    current_balance: float = 0.0
    initial_balance: float = 0.0
    conversion_rate: float | None = None
    # Currency split from the broker config (#265), stamped at capture — a renderer must
    # never split the symbol string itself.
    base_currency: str = ''
    quote_currency: str = ''
    # Spot dual-balance estimate — derived here, never in a renderer
    spot_est_current: float = 0.0
    spot_est_initial: float = 0.0
    spot_est_pnl: float = 0.0
    spot_est_pnl_pct: float = 0.0
    # None where the unit read a tick file without a quote, as on the trade history's totals:
    # no fill crossed a recorded spread there, and a zero would read as a measurement
    total_spread_cost: float | None = 0.0
    # The spread crossed against quotes modelled for ticks without one (#602)
    total_modelled_spread_cost: float = 0.0
    total_commission: float = 0.0
    total_swap: float = 0.0
    maker_fee: float = 0.0       # spot maker-side fee
    taker_fee: float = 0.0       # spot taker-side fee
    # The unit's fill fees by where each came from (#508): the venue's own figure, or our fee
    # model's estimate — every fee of a backtest is the estimate. One entry per fee source that
    # occurs, so an empty map is a unit that executed nothing.
    fill_fees_by_source: dict[FeeSource, FeeSourceFills] = {}
    has_error: bool = False     # hybrid unit (partial data + error) → CRITICAL marker
    # Spot mode — dual-balance + estimated portfolio value
    balances: dict[str, float] = {}
    initial_balances: dict[str, float] = {}
    # What unfilled orders still claim, and what is left of the balance after them (#489).
    # `usable` is derived here in the builder, never in a renderer.
    committed_funds: dict[str, float] = {}
    usable_funds: dict[str, float] = {}
    last_price: float = 0.0
    # #492 — what the unit still HELD when it ended. `net_profit` above stays realised;
    # these two are the wealth view and are never summed into it silently.
    open_positions: list[OpenPositionRow] = []
    unrealized_pnl: float = 0.0     # marked at the last tick; 0.0 when nothing was open
    final_equity: float = 0.0       # realised balance + what the open positions are worth
    # Whether `final_equity` is a real mark-to-market. False when something was still open
    # that no tick could price: the figure is then the balance alone, with the holding
    # counted at ZERO — which is the very understatement this section exists to remove, so
    # it must not be presented as a valuation.
    final_equity_valued: bool = True
    # The session-end policy this unit ran under (#492), 'orders/positions'. Empty on sim:
    # a scenario has no policy, its data simply ends.
    session_end_policy: str = ''

    @computed_field
    @property
    def open_position_count(self) -> int:
        """
        How many positions the unit still held when it ended.

        Derived rather than stored, so it cannot drift from the list it counts.

        Returns:
            The number of open positions
        """
        return len(self.open_positions)


class PortfolioAggregateRow(ServedModel):
    """Headline P&L rolled up per account currency (no cross-currency summing)."""
    currency: str
    unit_count: int         # scenarios in this currency group (live: 1)
    total_trades: int
    winning_trades: int
    losing_trades: int
    # Ratio 0..1. A 0.0 with total_trades == 0 means NOT MEASURED — the discriminator is
    # total_trades on this same row. Deliberately not widened to None: unlike the R fields,
    # that discriminator is complete, and win_rate is a rankable sweep objective (#390).
    win_rate: float
    # None = undefined: either the run had no losing trade, or it never traded at all.
    # 0.0 therefore always means MEASURED and zero.
    profit_factor: float | None
    total_profit: float
    total_loss: float
    net_profit: float
    account_max_drawdown: float
    # The peak it fell from and the share it was — taken from the SAME unit as the amount
    # above, never the deepest decline of one scenario over the highest peak of another. That
    # pairing was a real defect (#497) and the rule is the same here as in the console
    # aggregate: amount, percentage and the unit they describe travel together.
    max_equity: float = 0.0
    account_max_dd_pct: float = 0.0
    # WHICH account the three above describe. A backtest of several scenarios is several
    # independent accounts, and the trio is the deepest one's — named, so it does not read as
    # the run's own.
    account_max_drawdown_unit: str = ''
    total_fees: float               # Σ the units' closed-trade fees
    fees_charged: float = 0.0       # Σ what the units charged, open positions included
    # Σ the units' fill fees per fee source — counts and fees both add up across accounts
    fill_fees_by_source: dict[FeeSource, FeeSourceFills] = {}
    # #492 — the wealth view beside the realised one. Summed across the currency's units,
    # never folded into net_profit.
    unrealized_pnl: float = 0.0
    # The closing equity of the ONE account this row describes; None when the currency spans
    # several (a backtest of several scenarios), because no account ever held their sum. The
    # sum is `total_final_equity`, beside the capital it started from.
    final_equity: float | None = 0.0
    total_final_equity: float = 0.0
    total_initial_balance: float = 0.0
    open_position_count: int = 0


class PortfolioReport(RunScopedReport):
    """
    Portfolio headline as the unified array model: per-unit rows + per-currency
    roll-up. sim = N units + M currency aggregates; live = 1 unit + 1 aggregate.
    """
    units: list[PortfolioUnitRow]
    aggregates: list[PortfolioAggregateRow]
    # What makes one row of each list unique (§49). `units` shares its key with the roster in
    # `scenario-details` and with `run-summary.units_absent`: that is the join, and it is meant.
    keys: dict[str, list[str]] = {'units': ['name'], 'aggregates': ['currency']}


class ExecutionStatsRow(ServedModel):
    """
    Order-execution counts of one run unit (sim: a scenario; live: the session).

    Each count carries the name of what it counts (#362): `orders_submitted` the orders handed
    to the venue — opens and closes; `orders_adopted` the orders a previous
    session sent and this one took over at boot; every other `orders_<status>` the
    order-history rows that ended with that status. A refusal made here never reached the
    venue, so it is denied and not submitted.
    """
    name: str               # scenario name (sim) / profile/session label (live)
    symbol: str
    orders_submitted: int
    orders_adopted: int     # taken over at boot — live only; a backtest starts with none
    orders_executed: int    # open and close fills
    orders_denied: int
    orders_rejected: int
    orders_cancelled: int
    orders_expired: int
    orders_undelivered: int
    orders_unaccounted: int
    sl_tp_triggered: int    # closes triggered by stop-loss / take-profit
    # The rows that ended as a failure — denied, rejected, undelivered or unaccounted. Counted
    # where each row is booked, so it holds where the order history is capped
    orders_failed: int = 0


class ExecutionStatsTotals(ServedModel):
    """
    Order counts summed across all units. Counts are currency-agnostic, so this is
    ONE object (no per-currency split, unlike the portfolio roll-up).
    """
    orders_submitted: int = 0
    orders_adopted: int = 0
    orders_executed: int = 0
    orders_denied: int = 0
    orders_rejected: int = 0
    orders_cancelled: int = 0
    orders_expired: int = 0
    orders_undelivered: int = 0
    orders_unaccounted: int = 0
    sl_tp_triggered: int = 0
    orders_failed: int = 0


class FillSlippageSummary(ServedModel):
    """
    The slippage of a run's fills of one reference kind (#631) — re-derived over the fills
    themselves, never combined from per-unit figures, since a mean of means is not a mean. Per
    fill and unweighted, in percent of each fill's reference, so symbols compare; market and
    limit fills never share a figure, as a limit fill can only meet or beat its limit. The mean
    and the maximum are null when no fill of the kind was measured.
    """
    measured_against: SlippageReference
    fills: int                                  # the fills of this kind
    fills_measured: int                         # of those, the ones whose reference was captured
    adverse_pct_mean: Optional[float] = None
    adverse_pct_max: Optional[float] = None     # the costliest fill; positive is a cost


class FillSlippageRow(FillSlippageSummary):
    """The slippage of one unit's fills of one reference kind (#631)."""
    name: str                                   # the unit, as `units` names it


class ExecutionStatsReport(RunScopedReport):
    """Order-execution counts as the unified array model: per-unit rows + a summed total."""
    units: list[ExecutionStatsRow]
    totals: ExecutionStatsTotals
    # The slippage of the fills (#631): per unit and reference kind, and over every unit's fills
    fill_slippage: list[FillSlippageRow] = []
    fill_slippage_totals: list[FillSlippageSummary] = []
    # What makes one row of each list unique — a served list declares it
    keys: dict[str, list[str]] = {
        'units': ['name'],
        'fill_slippage': ['name', 'measured_against'],
        'fill_slippage_totals': ['measured_against'],
    }


class ActiveOrderRow(ServedModel):
    """
    One limit/stop order still resting when its unit's data ended.

    In a backtest the same order is recorded `expired` (reason scenario_end) in that same step.
    The snapshot is read after the expiry, from the lists the expiry deliberately leaves intact,
    so it says the order was resting when the data ended — not that it is still open. A LIMIT
    sits in the limit list; a STOP or STOP_LIMIT whose trigger was not reached in the stop list.
    """
    order_id: str
    order_type: OrderType   # limit · stop · stop_limit
    direction: OrderDirection
    lots: float
    entry_price: float      # limit price (LIMIT) / trigger price (STOP/STOP_LIMIT)
    limit_price: float | None = None    # STOP_LIMIT only
    stop_loss: float | None = None
    take_profit: float | None = None


class NeverConfirmedOrderRow(ServedModel):
    """
    One order whose in-flight phase ended without the venue ever confirming it (#362).

    `undelivered`: the venue confirmed it never received the order. `unaccounted`: we stopped
    asking, and the venue may still hold it — the case to check by hand.
    """
    order_id: str
    submitted_seq: int                  # the submission's seq in the order-event stream
    event_type: OrderEventType          # undelivered · unaccounted
    end_reason: OrderEndReason | None = None
    message: str | None = None


class PendingOrdersUnitRow(ServedModel):
    """
    How one run unit's orders left their in-flight phase, derived from its order-event stream.

    Per submission, the first word from the venue counts: accepted, rejected, never confirmed, or
    expired on the way — so `total_submitted` is their sum, and a row whose counts do not add up
    names an ending the stream lacks. An order a previous session sent is not a submission here.
    """
    name: str               # owning run unit (sim: scenario; live: session)
    symbol: str
    total_submitted: int = 0
    total_accepted: int = 0
    total_rejected: int = 0
    total_never_confirmed: int = 0      # undelivered + unaccounted
    total_expired: int = 0              # the data's end met the order on its way
    avg_in_flight_ms: float | None = None
    min_in_flight_ms: float | None = None
    max_in_flight_ms: float | None = None
    in_flight_count: int = 0    # answers with a measured duration → weighted avg on aggregation
    never_confirmed_orders: list[NeverConfirmedOrderRow] = []
    active_limit_orders: list[ActiveOrderRow] = []
    active_stop_orders: list[ActiveOrderRow] = []

    @computed_field
    @property
    def active_limit_count(self) -> int:
        """
        How many limit orders were still resting when the unit ended.

        Derived rather than stored, so it cannot drift from the list it counts.

        Returns:
            The number of active limit orders
        """
        return len(self.active_limit_orders)

    @computed_field
    @property
    def active_stop_count(self) -> int:
        """
        How many stop orders were still resting when the unit ended.

        Derived rather than stored, so it cannot drift from the list it counts.

        Returns:
            The number of active stop orders
        """
        return len(self.active_stop_orders)

    @computed_field
    @property
    def active_order_count(self) -> int:
        """
        How many orders of either kind were still resting when the unit ended.

        Returns:
            The active limit and stop orders together
        """
        return len(self.active_limit_orders) + len(self.active_stop_orders)


class PendingOrdersReport(RunScopedReport):
    """
    Pending-order lifecycle as the unified array model: per-unit rows, in both pipelines —
    derived from each unit's order-event stream (#362).
    """
    units: list[PendingOrdersUnitRow]
    # What makes one row unique — a served list declares it. The unit name: a scenario set whose
    # names repeat is refused at validation (`scenario_name_duplicate`), and an AutoTrader
    # session is one unit.
    key: list[str] = ['name']


class ModelledSpreadDetail(ServedModel):
    """
    What a scenario's ticks without a quote were given in place of one (#602) — enough to tell two
    runs apart by what their fills were charged, and to re-derive the charge from the archive.
    """
    factor: float                    # the share of the estimated spread applied; 0 models nothing
    estimator_version: int           # the version of the method the day estimates came from
    ticks_without_quote: int         # the scenario's ticks from files that recorded no quote
    ticks_modelled: int              # of those, the ones given a quote; the rest kept bid = ask
    median_spread_bps: float | None  # median full spread given, bps of the price; None if none
    day_digest: str                  # SHA256 over the day estimates used, the factor and the rules


class ScenarioDetailsRow(ServedModel):
    """Per-scenario execution + signal metadata (sim batch — the SCENARIO DETAILS section)."""
    name: str
    symbol: str
    data_broker_type: str = ''      # the scenario's data_broker_type ("<data_broker_type>/<symbol>")
    # What that broker IS, on the row a consumer filters — resolved once in DERIVE from its
    # authoritative owner, the same answer the `data_brokers` roll-up carries, so no reader has
    # to join the two to learn whether a scenario traded crypto or forex.
    market_type: str = ''
    # WHICH DATA this one scenario read (#518), beside the broker key it read it from. The
    # ledger records the same answer per RUN; this is the grain that says WHICH scenario, and
    # a set mixing brokers or eras is exactly where the run-level roll-up stops being enough.
    # Distinct, sorted, comma-joined by the shared encoding, so the two can be compared.
    data_format_versions: str = ''
    data_origin_classes: str = ''
    data_origin_evidence_grades: str = ''
    # Empty where the scenario mounted no BAR file — the only archive that stamps a basis.
    # Not filled from the broker declaration: that is the borrowing the stamp prevents (§31c).
    price_bases: str = ''
    # What its ticks without a quote were given instead (#602); None where it read none
    modelled_spread: ModelledSpreadDetail | None = None
    account_currency: str = ''      # resolved P&L denomination currency
    account_currency_explicit: bool = False  # True when set in config (not auto-derived)
    status: str = 'success'         # 'success' | 'failed' | 'hybrid' (partial + error)
    execution_time_ms: float = 0.0
    """
    How long the scenario took to compute, in milliseconds. Real time from its preparation to its
    result, on a clock that only moves forward; the market time it covered is another figure.
    """

    ticks_processed: int = 0
    # The algo's passes (#460): the ticks that arrived in one millisecond are one pass, so the
    # passes fall below the ticks where ticks share a millisecond. The heartbeat logic's passes
    # between ticks are counted apart. None in a record written before contract 57: not counted.
    algo_passes: Optional[int] = None
    ghost_passes: Optional[int] = None
    first_tick_time: str = ''       # ISO-8601 UTC, '' if none
    last_tick_time: str = ''
    tick_timespan_seconds: float = 0.0
    # What the decision logic did — None = NOT COUNTED: the decision tracker was off, which is
    # the simulation's default (`performance_tracking.worker_decision_tracking`). A 0 here is a
    # count. Before contract 9 an uncounted scenario read 0 on all four (#137 kept the tracker
    # off the hot path; the row served its defaults as figures).
    buy_signals: int | None = None
    sell_signals: int | None = None
    flat_signals: int | None = None
    trades_requested: int | None = None
    # The workers the scenario DECLARES, read from its configuration — known whether or not
    # anything was timed, and for a scenario refused before it ran as well.
    worker_count: int = 0
    error_type: str = ''
    error_message: str = ''

    @computed_field
    @property
    def non_flat_signals(self) -> Optional[int]:
        """
        The decisions that asked to buy or sell.

        Returns:
            The buy and sell signals together; None where the decisions were not counted
        """
        if self.buy_signals is None or self.sell_signals is None:
            return None
        return self.buy_signals + self.sell_signals

    @computed_field
    @property
    def non_flat_signal_pct(self) -> Optional[float]:
        """
        The decisions that asked to buy or sell, per pass — an algo pass or a heartbeat logic's
        pass between ticks, each deciding at most once (#460).

        Returns:
            In percent of the passes; 0.0 without a pass, None where the decisions were not counted
        """
        if self.non_flat_signals is None:
            return None
        passes = self._pass_count()
        return (self.non_flat_signals / passes * 100) if passes else 0.0

    @computed_field
    @property
    def trades_requested_pct(self) -> Optional[float]:
        """
        The trades the decisions requested, per pass — algo and heartbeat (#460).

        Returns:
            In percent of the passes; 0.0 without a pass, None where the decisions were not counted
        """
        if self.trades_requested is None:
            return None
        passes = self._pass_count()
        return (self.trades_requested / passes * 100) if passes else 0.0

    def _pass_count(self) -> int:
        """
        The passes the per-pass shares divide by: every pass that can decide, an algo pass and a
        heartbeat logic's pass between ticks alike.

        Returns:
            The algo and heartbeat passes; the ticks in a record written before passes were
            counted, where each tick was one pass
        """
        if self.algo_passes is None:
            return self.ticks_processed
        return self.algo_passes + (self.ghost_passes or 0)


class DataBrokerRow(ServedModel):
    """
    One data broker a run read ticks from, with what that broker IS and what was read over it.

    An AGGREGATE and therefore its own stage: it is derived once and serves every surface,
    rather than being rebuilt by whichever renderer happens to want it. The console used to
    group the scenario rows itself AND resolve the market type from a config manager it
    instantiated — two things a PRESENT layer may not do, and the second one silently: config
    answers what a broker is TODAY, so a re-render or a config edit would make the console
    disagree with the artifact beside it.

    `market_type` is resolved ONCE here from its authoritative owner. `price_bases` is NOT —
    it comes from the scenarios' stamps (§31c), because what a file was rendered from and what
    a render would produce today are two questions that disagree for as long as a re-render is
    unfinished.
    """
    data_broker_type: str
    market_type: str        # resolved once in DERIVE, never in a renderer
    scenario_count: int
    symbols: list[str]      # sorted, distinct
    price_bases: str = ''   # distinct, sorted, comma-joined across this broker's scenarios
    # Whose data the scenarios over this broker read (#647) — the data origin of their input files,
    # distinct, sorted, comma-joined, as each scenario row already says it. `external` names a
    # venue's published history; empty where no scenario recorded one (a scenario that failed
    # before its data was mounted)
    data_origin_classes: str = ''


class ScenarioDetailsReport(RunScopedReport):
    """
    Per-scenario execution/signal metadata (sim-only): one row per scenario, **including
    failed ones** (the section's job is the full scenario status grid).
    """
    units: list[ScenarioDetailsRow]
    # The per-broker roll-up over those rows. On the model so the console, the artifact and
    # the API read one derivation instead of three.
    data_brokers: list[DataBrokerRow] = []
    # What makes one row of each list unique (§49). A scenario is its name within its set — the
    # validator refuses a set naming one twice, and then lists BOTH refused copies, the one case
    # the key does not separate (their reason says why). `units` is the roster the per-unit
    # figures of `portfolio` join onto, on this key.
    keys: dict[str, list[str]] = {'units': ['name'], 'data_brokers': ['data_broker_type']}

    @computed_field
    @property
    def scenario_count(self) -> int:
        """
        How many scenarios the report lists, a failed one included.

        Returns:
            The number of unit rows
        """
        return len(self.units)

    @computed_field
    @property
    def failed_scenario_count(self) -> int:
        """
        How many of them did not end in success.

        Returns:
            The rows whose status is not `success`
        """
        return sum(1 for unit in self.units if unit.status != 'success')

    @computed_field
    @property
    def completed_scenario_count(self) -> int:
        """
        How many of them ended in success.

        Returns:
            All rows less the failed ones
        """
        return self.scenario_count - self.failed_scenario_count


class RunReporting(StrEnum):
    """
    Whether a run was commissioned to produce report artifacts.

    EXPECTED is the default because it is what every real run is; NONE is declared by a caller
    that deliberately runs without a report coordinator — today the simulation test path.
    """
    EXPECTED = 'expected'
    NONE = 'none'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return RUN_REPORTING_LABELS[self]


RUN_REPORTING_LABELS: Dict[RunReporting, str] = {
    RunReporting.EXPECTED: 'Reports expected',
    RunReporting.NONE: 'No reports',
}


class ParentKind(StrEnum):
    """
    What KIND of thing a run's `parent_id` names.

    The id alone is an untagged union: a sweep id and a deployment id are both an identity that
    groups runs without being one, and they are stored in one column with the same shape. A
    reader that must treat them differently — and the pruner does — has nothing to tell them
    apart by.

    Deriving it from `run_type` would be a rule nobody declared: a simulation's parent is a sweep
    and an AutoTrader session's is a deployment because no other kind of parent exists today, and
    a reader holding the id should not have to know that. A sealed trading day (#476) adds no
    kind — it is no run, it lives in its session's directory. A column says what a rule only
    implies.
    """
    SWEEP = 'sweep'
    DEPLOYMENT = 'deployment'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return PARENT_KIND_LABELS[self]


PARENT_KIND_LABELS: Dict[ParentKind, str] = {
    ParentKind.SWEEP: 'Sweep',
    ParentKind.DEPLOYMENT: 'Deployment',
}


class DataWindow(ServedModel):
    """
    The market window one unit of a run was DECLARED to cover — the date filter's axis.

    Declared, not measured: the header is written at the start, before a tick is read. What a
    scenario actually processed is on `scenario-details` (`first_tick_time` / `last_tick_time`).
    One window per unit and never one span over all of them — a span over several scenarios would
    cover the gaps between them and claim a run touched a week none of its scenarios read.
    """

    unit_name: str
    """
    The unit this entry belongs to. A scenario's name in a backtest; a session is one unit, named
    after its profile, or after its symbol where the profile has no name.
    """

    start_date: str
    """When the declared window starts, in UTC."""

    end_date: Optional[str] = None
    """
    When the declared window ends, in UTC. Null while it is open: a scenario limited by a tick count
    has no declared end, and a session on a live feed records its window at its start and never
    closes it on the record.
    """


class RunHeader(ServedModel):
    """
    What a run IS — written once, at the run's START, into its own directory.

    The single source of truth for a run's identity. Everything else that answers "which run is
    this" is derived from it.

    Written at the START, not the end, for one reason that decides the design: a run that
    crashes is exactly the run somebody needs to identify. A record produced on the way out
    is missing whenever it matters most.
    """

    run_id: str
    """A run's identity, made of a timestamp and a hash."""

    start_time: datetime
    """When the run started, in UTC."""

    run_type: RunType
    """
    Which pipeline ran the run. `simulation` is a backtest, `autotrader` an AutoTrader session. The run
    list serves the same value as `group`.
    """

    run_name: str
    """What the run ran, by name: the scenario set of a backtest, the profile of a session."""

    # Not `parent_run_id`: neither kind of parent is a run, and the name has to hold for both
    parent_id: Optional[str] = None
    """
    The sweep or the deployment a run belongs to. Null where the run stands alone. Read it together
    with `parent_kind`: from the id alone the two cannot be told apart.
    """

    parent_kind: Optional[ParentKind] = None
    """
    What kind of parent the parent id names. Null where the run stands alone; beside a `parent_id` it
    is null on a run recorded before the field existed, whose parent kind is unknown.
    """

    config_snapshot: str = ''
    """
    The name of the configuration file alone, without its folder. Two files may share it;
    `configuration_name` tells them apart.
    """

    configuration_name: Optional[str] = None
    """
    The configuration file, named by its path in the project. For a file outside the project it is the
    file name alone. Null on a run recorded before the field existed; the run list may still name the
    file, found through `config_id`.
    """

    config_id: str = ''
    """
    The identity of the content of the configuration a run was given. Two runs naming one id were given
    the same configuration. It is what the run was given, not what it ran with. Empty on a run from
    before configurations were registered, and where the registration failed.
    """

    rendered_config_id: str = ''
    """
    The identity of the configuration a run ran with, every default filled in. For a session it is the
    rendered profile, for a backtest the rendered scenario set. It is written before the first tick, so
    a run that died at once still names it. Empty on a run recorded before the field existed, and where
    the configuration could not be rendered or kept.
    """

    rendered_config_layers_id: Optional[str] = None
    """
    The identity of the record that says which layer set each value of the rendered configuration. It
    has the rendered configuration's shape with a layer at each value. Null on a run recorded before
    the field existed, and where the record could not be built or kept.
    """

    composite_definition_id: Optional[str] = None
    """
    The identity of the composite definition the run started under. The definition says which settings
    two accounts must share before their results add up. Null on a run recorded before the field
    existed, and where the definition could not be loaded or kept.
    """

    composite_definition_fingerprint: Optional[str] = None
    """
    The fingerprint of the composite rules that apply to this kind of run. Two runs with the same one
    group their results by the same rules. It is not `composite_definition_id`, which covers the rules
    of every kind of run. Null on a run recorded before the field existed, and where the definition
    could not be loaded.
    """

    composite_key_version: Optional[int] = None
    """
    Which version of the method the run's composite keys are made with. Keys of two versions are never
    compared. Null on a run recorded before the field existed, and where the definition could not be
    loaded.
    """

    twin_pairing: Optional[TwinPairingRecord] = None
    """
    How the session's strategy compares with the backtest its profile names. Null on a backtest, and on
    a session recorded before the field existed.
    """

    app_version: str = ''
    """The version of the application. On a run it is the version that produced it."""

    git_commit: Optional[str] = None
    """The commit the code came from. Null where it could not be read."""

    # Declared by the caller: no configuration says it, the simulation test path never builds a
    # report coordinator
    reporting: RunReporting = RunReporting.EXPECTED
    """
    Whether the run was meant to write reports. It tells a run that crashed before its report from one
    that was never meant to write any.
    """

    origin: Optional[RunOrigin] = None
    """
    Who started the run, for whom, and where. Null on a run recorded before the block existed: unknown,
    never a guess.
    """

    # Captured only for a run that is meant to report, because the capture costs a `git status`
    code_identity: Optional[CodeIdentity] = None
    """
    Which code ran. Null on a run recorded before the block existed, on one that was not meant to write
    reports, and where the code could not be read.
    """

    ticks_from: Optional[TicksFrom] = None
    """Where the run's ticks came from. Null on a run recorded before the field existed."""

    orders_to: Optional[OrdersTo] = None
    """
    Where the run's orders went. `venue` is the only value that means real money. Null on a run
    recorded before the field existed, and on a session whose dry-run setting was refused.
    """

    data_windows: Optional[list[DataWindow]] = None
    """
    The market window each unit was declared to cover. Null on a run recorded before the field existed.
    """

    run_purpose: Optional[RunPurpose] = None
    """
    What a run is for, as its configuration declares it. For a run older than the field it was filled in
    from the current declaration of its configuration; null where that could not be read.
    """

    features_beyond_venue: Optional[list[OrderFeature]] = None
    """
    The order features a scenario set allows beyond what its venue's API holds. Empty for every run
    whose configuration declares none. Null on a run recorded before the field existed.
    """

    report_contract: Optional[int] = None
    """
    The API contract the run's reports were written under. A run older than a contract that added a
    figure serves that figure as 0 or null: compare this number with the server's own to tell an old
    run from a wrong one. Null on a run from before the field.
    """


class RunConfigSnapshot(ServedModel):
    """
    The configuration a run was commissioned with, served beside the run that used it.

    A run's ledger row already says a configuration MOVED between two sessions — the deployment
    history draws a change mark from `param_hash` / `profile_hash`. What no reader could ask is
    WHAT moved, because both the file name and the content id are POINTERS and nothing served
    what they point at.

    `config` is the snapshot PARSED, read from the run-config store's frozen copy under
    `config_id` — the per-run copy in the run directory was retired (#546). Parsed is served
    because every other route on this API answers with a model, and because a consumer comparing
    two runs wants the difference in the VALUES rather than in the whitespace. It is the SOURCE
    the run was given; what an AutoTrader session ran with is the rendered profile its header
    names under `rendered_config_id` (#547), served as `RunRenderedConfig`. A stress variant
    run's source is the variant file with its base embedded under `base_scenario_set_content`
    (#674), so one `config_id` names the two.
    """
    run_id: str
    # The file name the run's header DECLARED, which is not always a configuration the store
    # holds: a run whose config could not be registered, or one that predates the store, names a
    # snapshot nothing can resolve. That case is a 404 naming the snapshot, never a 404 naming
    # the run.
    config_snapshot: str
    # Which file that was, as the run list names it; None where it is not known.
    configuration_name: Optional[str] = None
    # The content fingerprint the run-config store minted (#538). Served so a consumer can
    # assert the bytes it received are the ones the index attributes to this run, rather than
    # trusting the join. Empty for a run that predates the store.
    config_id: str
    # An absolute path in it is served without the machine's layout, so it can differ there from
    # the content `config_id` was made over.
    config: Dict[str, Any]


class RunRenderedConfig(ServedModel):
    """
    The configuration a run ran with, and which configuration layer set each of its values (#674).

    Both are documents frozen at the run's start and named by its header. They have one shape, so
    one path reaches a value in `rendered_config` and its layer in `rendered_config_layers`; a layer
    that stands above a value holds for everything under it.
    """

    run_id: str
    """The run this configuration was served for."""

    rendered_config_id: str
    """The id the run's header names the document by, made over the document as it was recorded."""

    rendered_config: Dict[str, Any]
    """
    What the run ran with: every default filled in, every layer merged. An absolute path in it is
    served without the machine's layout.
    """

    rendered_config_layers_id: Optional[str] = None
    """
    The id the run's header names the layers by. Null where the run recorded none: it is older than
    the record, or the layers could not be built or kept.
    """

    rendered_config_layers: Optional[Dict[str, Any]] = None
    """
    The layer that set each value, at the value's own path. Null where the run recorded none, and
    where the recorded document is gone or describes another configuration.
    """


class RunResultFigures(ServedModel):
    """What one run earned and did in ONE account currency, folded from its booking periods."""

    currency: str
    """The account currency the amounts are in. Amounts in two currencies are never added."""

    net_pnl: float
    """
    The realised profit or loss after fees. What is still open is not in it; here it covers the
    trading days the run has booked so far.
    """

    total_trades: int
    """
    How many trades closed. A position that is still open is not counted; here it covers the
    trading days the run has booked so far.
    """


def succeeded_units(total_units: int, failed_count: int) -> int:
    """
    How many of a run's units did not fail — the one rule every surface that serves it applies.

    Args:
        total_units: The run's units: its scenarios in a backtest, the session in live
        failed_count: How many of them failed

    Returns:
        The units that did not fail
    """
    return total_units - failed_count


class RunListFigures(ServedModel):
    """
    What a run DID, as the run-results ledger recorded it at the run's close — the part of a run
    list row that comes from the ledger rather than from the run index.

    Each figure is folded from the run's booking periods by the ledger's own declared reductions
    (`COLUMN_REDUCTION`), never summed here, and never across currencies.
    """
    results: list[RunResultFigures] = Field(default_factory=list)
    """
    What the run earned, one entry per account currency. Empty where it closed without figures, such as
    a backtest whose every scenario was refused before it ran.
    """

    run_outcome: Optional[RunOutcome] = None
    """How the run ended. Null where it was not recorded, which is never a clean run."""

    error_count: Optional[int] = None
    """How many errors the run logged. Null where it was not recorded, which is not the same as none."""

    warning_count: Optional[int] = None
    """
    How many warnings the validators raised about the run. Null where it was not recorded, which is
    not the same as none.
    """

    log_warning_count: Optional[int] = None
    """
    How many warnings the run logged. Null where it was not recorded, which is not the same as none.
    """

    tick_timespan_seconds: Optional[float] = None
    """
    The market time the processed ticks cover, in seconds. A stretch two scenarios share counts once.
    Null where it was not recorded.
    """

    total_units: Optional[int] = None
    """
    How many units the run had. Null where it is not known: a run recorded before contract 56, and one
    that still goes on.
    """

    failed_count: Optional[int] = None
    """How many of the units failed. Null where it is not known, as for `total_units`."""


class RunInfo(ServedModel):
    """One discoverable run in the report store — identity, plus what the ledger says it did."""
    run_id: str
    """A run's identity, made of a timestamp and a hash."""

    group: RunType
    """
    Which pipeline ran the run. `simulation` is a backtest, standalone or one combination of a sweep;
    `autotrader` is an AutoTrader session: mock, dry run or real orders. It never says whether the run
    is nested, which is what `parent_id` is for.
    """

    name: str
    """
    The name of what the row describes. On a run it is the scenario set it ran, or the profile an
    AutoTrader session ran.
    """

    artifacts: list[str] = Field(default_factory=list)
    """
    The report files the run wrote, by file name. The two pipelines write DIFFERENT sets, so ask only
    for what is listed: anything else is a 404. Empty means the run exists as logs alone; it is listed
    all the same, because an index that silently leaves runs out misleads.
    """

    stream_files: list[str] = Field(default_factory=list)
    """
    The run's stream files, by file name, such as its order events. Kept apart from `artifacts`: a live
    session writes them from its first order, so a session that died before its report has them, and
    counted as artifacts they would make it read as reported. They are served while the run goes on.
    """

    recording: Optional[RecordingState] = None
    """
    Whether a unit still records its state, judged when the answer is made. On a run it is the verdict
    the route for the latest state frame gives; it is never stored. Null where the run records no state
    frames or has written none yet, replays recorded data before its end, or its stream cannot be read.
    """

    start_time: datetime
    """When the run started, in UTC."""

    parent_id: Optional[str] = None
    """
    The sweep or the deployment a run belongs to. Null where the run stands alone. Read it together
    with `parent_kind`: from the id alone the two cannot be told apart.
    """

    parent_kind: Optional[ParentKind] = None
    """
    What kind of parent the parent id names. Null where the run stands alone; beside a `parent_id` it
    is null on a run indexed before the field existed, whose parent kind is unknown.
    """

    config_id: str = ''
    """
    The identity of the content of the configuration a run was given. Two runs naming one id were given
    the same configuration. Empty on a run from before configurations were registered, and where the
    registration failed.
    """

    app_version: str = ''
    """The version of the application. On a run it is the version that produced it."""

    git_commit: Optional[str] = None
    """The commit the code came from. Null where it could not be read."""

    config_snapshot: str = ''
    """
    The name of the configuration file alone, without its folder. Two files may share it;
    `configuration_name` tells them apart.
    """

    configuration_name: Optional[str] = None
    """
    The configuration file, named by its path in the project. For a run older than the field it is
    found through `config_id`; null where that names no file of the project, so the run belongs to no
    row of the configuration directory.
    """

    reporting: RunReporting = RunReporting.EXPECTED
    """
    Whether the run was meant to write reports. Read it together with `artifacts`: empty and `expected`
    means the run still goes on or died before it reported, empty and `none` means it was never meant
    to. Without the pair a crashed run looks like a deliberately silent one.
    """

    size_bytes: int = 0
    """
    How much the run holds on disk, in bytes. Stamped once when the run finished, not measured when
    asked. 0 means that no figure was recorded, because the run still goes on or is older than the
    field: show it as unknown, never as an empty run.
    """

    ticks_from: Optional[TicksFrom] = None
    """
    Where the run's ticks came from. With `group` and `orders_to` it separates a backtest, a mock
    session, a dry run and a real-money session. Null on a run indexed before the field existed:
    unknown, never a guess.
    """

    orders_to: Optional[OrdersTo] = None
    """
    Where the run's orders went. `venue` is the only value that means real money. Null on a run
    indexed before the field existed, and on a session whose dry-run setting was refused.
    """

    data_windows: Optional[list[DataWindow]] = None
    """
    The market window each unit was declared to cover. That is what a date filter asks, where
    `start_time` is only when the run was executed. Null on a run indexed before the field existed.
    """

    run_purpose: Optional[RunPurpose] = None
    """
    What a run is for, as its configuration declares it. Stamped at the start. For a run older than the
    field it is filled in when the index is rebuilt, from the CURRENT declaration of its configuration;
    null where that configuration can no longer be read.
    """

    report_contract: Optional[int] = None
    """
    The API contract the run's reports were written under. A run older than a contract that added a
    figure serves that figure as 0 or null: compare this number with the server's own to tell an old
    run from a wrong one. Null on a run from before the field.
    """

    origin_channel: Optional[RunChannel] = None
    """
    How it was started. The four `origin_` fields are the header's `origin` block, flattened so that a list can be
    filtered by them. Null on a run from before the block.
    """

    origin_client: Optional[str] = None
    """The caller's name. Null on a run from before the header recorded its origin."""

    origin_principal: Optional[str] = None
    """On whose behalf it was started. Null on a run from before the header recorded its origin."""

    origin_host: Optional[str] = None
    """The installation it was started on. Null on a run from before the header recorded its origin."""

    fixture_superseded: Optional[bool] = None
    """
    Whether this run of the fixture catalog is no longer its entry's current one. Derived each time the
    list is served, never written into the run. True: an older catalog production made it, or one that
    failed its check. False: the entry's current one made it. Null: no catalog production made this run.
    """

    results: Optional[list[RunResultFigures]] = None
    """
    What the run earned, one entry per account currency. It has THREE states. Null: the ledger holds
    nothing for this run, because it still goes on, died before it booked a day, or was never meant to
    report. Empty: it closed without figures. A list: its entries, keyed by `currency`.
    """

    run_outcome: Optional[RunOutcome] = None
    """How the run ended. Null where it was not recorded."""

    error_count: Optional[int] = None
    """How many errors the run logged. Null where it was not recorded, which is not the same as none."""

    warning_count: Optional[int] = None
    """
    How many warnings the validators raised about the run. Null where it was not recorded, which is
    not the same as none.
    """

    log_warning_count: Optional[int] = None
    """
    How many warnings the run logged. Null where it was not recorded, which is not the same as none.
    """

    tick_timespan_seconds: Optional[float] = None
    """
    The market time the processed ticks cover, in seconds. A run's units are covered together, so a
    stretch two scenarios share counts once. Null where it was not recorded.
    """

    total_units: Optional[int] = None
    """
    How many units the run had. They are its scenarios in a backtest, the session itself in live. Null
    where it is not known: a run recorded before contract 56, one that still goes on, one that died
    before its close.
    """

    failed_count: Optional[int] = None
    """How many of the units failed. Null where it is not known, as for `total_units`."""

    @computed_field
    @property
    def succeeded_count(self) -> Optional[int]:
        """
        How many of the units did not fail. It is what "2 of 3" reads.

        Returns:
            The units that did not fail; null where either count is not known
        """
        if self.total_units is None or self.failed_count is None:
            return None
        return succeeded_units(self.total_units, self.failed_count)

    @computed_field
    @property
    def has_reports(self) -> bool:
        """
        Whether the run wrote any report file. Derived from `artifacts`, so the two never disagree.

        Returns:
            True where the run lists at least one artifact
        """
        return bool(self.artifacts)


class RunListResponse(ServedModel):
    """
    The run index every other report route is addressed by (#391).

    `key` is what makes one row unique. Every list this API serves declares it: an unordered
    list of objects says nothing about its own identity, and a consumer keying on the obvious
    field folds rows together silently, in the direction that loses data.
    """
    key: list[str] = ['run_id']
    """What makes one row unique."""

    results_key: list[str] = ['currency']
    """
    What makes one entry of a run's `results` unique. A run with two account currencies has two
    entries, and they must never be folded into one.
    """

    runs: list[RunInfo]
    """The runs, newest first."""

    count: int
    """How many runs the answer holds."""


class RunSummaryCurrency(ServedModel):
    """
    Run-wide KPIs for ONE account currency (#390 prework). Composed once from the per-section
    aggregates (portfolio roll-up + trade analytics) — never re-derived. Per currency so the
    P&L-denominated fields never mix currencies.
    """
    currency: str
    """The account currency the amounts are in. Amounts in two currencies are never added."""

    net_pnl: float          # ← PortfolioAggregateRow.net_profit
    """The realised profit or loss after fees. What is still open is not in it."""

    profit_factor: float | None  # ← PortfolioAggregateRow (None = no losing trade)
    """
    What the winning trades won, divided by what the losing trades lost. Null where no trade lost,
    so a zero always means that nothing was won.
    """

    win_rate: float         # ← PortfolioAggregateRow.win_rate
    """
    The share of the closed trades that won, between 0 and 1. A zero beside no closed trade means
    that nothing was measured.
    """

    # ← PortfolioAggregateRow.account_max_drawdown. None only on a booking period sealed before
    # the account's equity curve had its first valuation: nothing was measured, and a zero
    # would say a decline was measured as none (#476).
    account_max_drawdown: float | None
    """
    The account's deepest drawdown so far, as an amount in its currency. Over several accounts it
    is the deepest of them, never a sum.
    """

    # The peak it fell from and the share it was, from the SAME unit as the amount. The
    # percentage is not derivable from the other two — it was measured against the peak
    # standing at the time — and the ledger is the one record that has to carry it, because
    # a live row is cumulative over its deployment and a reader comparing rows needs both.
    # None on the same terms as the amount.
    max_equity: float | None = 0.0
    """
    The highest value the account's equity reached. Over several accounts it is the peak of the one
    with the deepest drawdown, not the highest of all.
    """

    account_max_dd_pct: float | None = 0.0
    """
    The account's deepest drawdown, in percent of the peak it fell from. It is measured against the
    peak standing at the time, so it need not be the amount divided by the highest equity.
    """

    # ← PortfolioAggregateRow.account_max_drawdown_unit; '' on a booking period, which is one
    # unit's own row.
    account_max_drawdown_unit: str = ''
    """
    The unit whose account had the deepest drawdown. Empty on a booking period, which belongs to
    one unit.
    """

    total_fees: float       # ← PortfolioAggregateRow.total_fees (closed trades)
    """
    What closed trades cost in commission and swap. The fees of a position still open are not in
    it.
    """

    # ← PortfolioAggregateRow.fees_charged; None on a booking period, whose costs are its trades'
    fees_charged: float | None = None
    """Everything the run was charged in commission and swap, open positions included."""

    # The two halves `profit_factor` is the quotient OF. Carried because a rate cannot be
    # folded out of two rows while its COMPONENTS can be summed on any level: without these,
    # a session's profit factor is not recoverable from its booking periods and a
    # deployment's is not recoverable from its sessions (#537, CLAUDE.md §48). `win_rate`
    # already had this property through winning_trades / total_trades; this gives it to the
    # second rate. Appended, so older fragments read back as 0.0.
    gross_profit: float = 0.0   # ← PortfolioAggregateRow.total_profit (Σ of winning trades)
    """
    The net results of the winning trades, added up. Together with the losing side it lets a profit
    factor be formed over several rows.
    """

    gross_loss: float = 0.0     # ← PortfolioAggregateRow.total_loss  (Σ of losing trades, positive)
    """The net results of the losing trades, added up and stated as a positive amount."""

    total_trades: int
    """How many trades closed. A position that is still open is not counted."""

    winning_trades: int
    """How many closed trades ended with a net result above zero."""

    losing_trades: int
    """How many closed trades ended with a net result below zero."""

    # #492 — realised and valued, kept apart. A sweep that ranks on net_pnl alone puts a
    # combination still HOLDING a winner below one that closed it, which is the same distortion
    # the force-close used to cause in the other direction.
    unrealized_pnl: float = 0.0
    """
    The profit or loss of what is still open, valued at the last price. It is never part of the net
    result.
    """

    # The closing equity of ONE account — a booking period's always, the run's only when it has
    # one account in this currency, None otherwise. The sum over several accounts is
    # `total_final_equity`; how many there were is `unit_count` (None on a booking period).
    final_equity: float | None = 0.0
    """
    What the account was worth at the end, open positions included. It belongs to one account, so
    it is null where the row covers several.
    """

    total_final_equity: float | None = None
    """What all accounts were worth at the end, added up. No single account ever held the sum."""

    total_initial_balance: float | None = None
    """
    The cash the accounts started with, added up. An asset an account held at the start is not in
    it.
    """

    unit_count: int | None = None
    """How many units the figures come from. Here those with an account in this currency."""

    open_position_count: int = 0
    """How many positions were still open at the end."""

    expectancy: float | None    # ← TradeAnalytics.expectancy (None = no R-defined trade)
    """
    The average result of a trade, measured in what it risked (R). Only trades with a stop loss
    count, because without one nothing says what was risked.
    """

    avg_win_r: float | None     # ← TradeAnalytics (None = no R-defined winner)
    """The average result of the winning trades, measured in what they risked (R)."""

    avg_loss_r: float | None    # ← TradeAnalytics (None = no R-defined loser)
    """The average result of the losing trades, measured in what they risked (R)."""

    r_trade_count: int      # ← TradeAnalytics.r_trade_count
    """
    How many closed trades carried a stop loss, so that their result can be stated in R. The R
    figures rest on these trades alone.
    """

    r_win_count: int = 0
    """How many of the trades with an R won."""

    r_loss_count: int = 0
    """How many of the trades with an R lost."""

    # The excursion, duration and streak figures (#537) — the same shape TradeAnalytics computes,
    # carried here so a booking period and a whole run describe themselves with one vocabulary.
    # They are cheap: one pass over the records the analytics already walked.
    avg_mae_winners: float = 0.0
    """
    How far the winning trades stood in loss at their worst moment, on average. An amount before
    fees and negative, as a loss is; large beside the wins, it says the stop is tight.
    """

    avg_mae_losers: float = 0.0
    """
    How far the losing trades stood in loss at their worst moment, on average. An amount before
    fees and negative, as a loss is.
    """

    avg_mfe_losers: float = 0.0
    """
    How far the losing trades stood in profit at their best moment, on average. An amount before
    fees: what was within reach and not taken.
    """

    largest_mae: float = 0.0
    """
    The furthest any one trade stood in loss while it was open. An amount before fees, stated as a
    positive number.
    """

    largest_mfe: float = 0.0
    """The furthest any one trade stood in profit while it was open. An amount before fees."""

    avg_trade_duration_s: float = 0.0
    """How long a trade was open on average, in seconds."""

    max_consecutive_wins: int = 0
    """
    The most winning trades one account closed in a row. The streaks of several accounts are never
    joined.
    """

    max_consecutive_losses: int = 0
    """
    The most losing trades one account closed in a row. The streaks of several accounts are never
    joined.
    """


class BookingPeriodRow(ServedModel):
    """
    One booking period as the report renders it — the booking-periods table, one line per entry.

    Deliberately NOT the ledger row: this carries what a reader compares down a column, not what
    a ranking needs. The ledger keeps the full figure set; this keeps the ones that make a period
    legible beside its neighbours.
    """
    unit_name: str
    period_no: int
    opened_at: str
    closed_at: str
    reason: str
    currency: str
    trade_count: int
    # How many ticks the period applied (#476). 0 is a trading day the run never heard from — a
    # data gap the market calendar still counts — so a measure over the rows can leave it out.
    # None on a period recorded before contract 40.
    tick_count: int | None = None
    net_pnl: float
    total_fees: float
    # The costs split the way a trade row splits them, over the same trades `total_fees` is
    # summed from — the ones the period CLOSED. `commission_cost + swap_cost` is `total_fees`;
    # `spread_cost` is measured and stands beside it, never inside it. None on a period recorded
    # before contract 17.
    commission_cost: float | None = None
    swap_cost: float | None = None
    spread_cost: float | None = None
    # Crossed against modelled quotes (#602); None on a period recorded before contract 33
    modelled_spread_cost: float | None = None
    win_rate: float
    profit_factor: float | None
    opening_equity: float | None = None
    """
    What the account was worth when the booking period or the run unit began. For a period the close
    of the one before it, or the unit's first observed value.
    """

    # None where the account could not be valued at the seal — a spot holding before the first
    # tick priced it (#476); a zero would be an equity nobody measured
    final_equity: float | None = None
    # The period's OWN band and decline, not the cumulative ones: on this table the question is
    # what each period did, and the running figure would repeat the same number down the column.
    # None on a period that could value the account at no point (#476), and on a ledger row that
    # did not record them.
    min_equity: float | None = None
    max_equity: float | None = None
    period_max_drawdown: float | None = None
    """The deepest decline within one booking period, in the account's currency. Here this row's own."""

    # What the period CARRIES rather than what it did (contract 35): the account's decline since
    # its equity curve began — a backtest's scenario start; for an AutoTrader session the curve it
    # continues wherever its profile carries risk history over (`cold_start.enabled` and
    # `safety.persist_baseline`), whatever its deployment (#497) — and what was still open when
    # the period was sealed. The running decline repeats down the column on purpose; the period's
    # own band and decline stand above it. None on a period whose record does not hold them.
    account_max_drawdown: float | None = None
    account_max_dd_pct: float | None = None
    unrealized_pnl: float | None = None
    open_position_count: int | None = None


class BookingUnitTotalRow(ServedModel):
    """
    One unit's booking periods folded into its total, by the ledger's own declared reductions.

    A unit is one account, so every figure here is defined — its equity included, which no row
    over SEVERAL accounts can say. The rates are rebuilt from their summed components rather
    than averaged, the band is the widest one, and a decline is the deepest SINGLE period's: a
    fall that runs across a boundary is deeper than any period's own, and the account's curve
    decline beside it is the figure that carries that.
    """
    unit_name: str
    currency: str
    period_count: int
    opened_at: str
    closed_at: str
    trade_count: int
    net_pnl: float
    total_fees: float
    commission_cost: float | None = None
    swap_cost: float | None = None
    spread_cost: float | None = None
    modelled_spread_cost: float | None = None
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    win_rate: float
    profit_factor: float | None
    opening_equity: float | None = None
    final_equity: float | None = None
    min_equity: float | None = None
    max_equity: float | None = None
    deepest_period_drawdown: float | None = None
    # The account's curve decline and the share it was, as the ledger records it — cumulative
    # from the unit's start, and for a session in a deployment from the deployment's (#497).
    # None where none of the unit's periods measured one.
    account_max_drawdown: float | None = None
    account_max_dd_pct: float | None = None


class BookingPeriodsReport(RunScopedReport):
    """
    A run's booking periods, and whether they add up to the run (#537).

    The last line is the point of the table, and what it proves is COMPLETENESS: every closed
    trade reached exactly one period. It is not a check of the arithmetic — the period sum and
    `run_net_pnl` carry the same per-trade value along two different routes, so they agree on a
    wrong figure just as readily as on a right one. What one route has been through and the
    other has not is retention, windowing and transport, and that is exactly the class of fault
    a disagreement names. The builder's docstring draws the two routes.

    `reconciles` false is not an error to raise; it is the finding the table exists to surface
    (§12: reports calculate and render, they do not judge).
    """
    # Run-scoped, so `run_id` is the report's own and not a column: the pair below is what
    # separates the rows WITHIN it. Two lists, so one key each (§49); both are of the one
    # currency the report is about.
    keys: dict[str, list[str]] = {'periods': ['unit_name', 'period_no'],
                                  'unit_totals': ['unit_name']}
    periods: list[BookingPeriodRow] = Field(default_factory=list)
    # Each unit's periods folded into its total — one account each, so its equity is defined.
    unit_totals: list[BookingUnitTotalRow] = Field(default_factory=list)
    # Which currency the TOTALS are about, and every currency the ROWS carry. They differ on a
    # multi-currency run, where a sum across them would not be a number — so the rows keep
    # everything and the totals name their one currency (#539 audit).
    currency: str = ''
    currencies: list[str] = Field(default_factory=list)
    # The sums over the periods, and the counter the run keeps beside them.
    total_net_pnl: float = 0.0
    total_fees: float = 0.0
    total_trades: int = 0
    # None when the run reports NO figure for this currency — then the check did not run, and
    # saying so is the point: `reconciles: True` against a `run_net_pnl` that defaulted to 0.0
    # is a control total holding by accident, which is the failure this whole line exists to
    # prevent (§48).
    run_net_pnl: float | None = None
    run_total_trades: int | None = None
    reconciles: bool | None = None
    # The deepest single-period decline and the band across all of them — the column's own
    # extremes, which is what a reader scanning the table is comparing against.
    # None when no period could value the account at all
    deepest_period_drawdown: float | None = None
    # The sum of the units' closing equities: a TOTAL over separate accounts, defined the same
    # way `run-summary` defines it. It used to be the last row's own figure, i.e. one scenario
    # of several. None when a unit's closing equity was not recorded.
    total_final_equity: float | None = None

    @computed_field
    @property
    def period_count(self) -> int:
        """
        How many periods the report lists.

        Returns:
            The number of period rows
        """
        return len(self.periods)

    @computed_field
    @property
    def period_unit_count(self) -> int:
        """
        How many units booked the listed periods.

        Returns:
            The number of distinct unit names among the periods
        """
        return len({row.unit_name for row in self.periods})

    @computed_field
    @property
    def reconciliation_difference(self) -> Optional[float]:
        """
        How far the periods' total lies from the run's own figure.

        Returns:
            The periods' net P&L less the run's; None where the run reports no figure
        """
        if self.run_net_pnl is None:
            return None
        return self.total_net_pnl - self.run_net_pnl


class AbsentUnitRow(ServedModel):
    """
    One unit a run ATTEMPTED that produced nothing — and the reason, so the absence speaks.

    Args:
        name: The unit's name — the same key the roster and the portfolio rows carry
        reason: The sentence, for a person
        reason_code: The cause, for a program — the vocabulary of `scenario-details`'
            `error_type`: `ValidationError` for a refusal before the run, the exception's class
            for a crash (an AutoTrader session's too), `NoResults` when nothing failed and nothing
            was produced
        checks: For a refusal, the stable ids of the checks that refused it (`warmup_quality`,
            `tick_stretch_gap`, …) — what lets a reader ask "which scenarios did warmup cost me"
    """
    name: str
    reason: str = ''
    reason_code: str = ''
    checks: list[str] = []


class UnitRoster(BaseModel):
    """
    Which units a run declared, and what became of each one that is not counted.

    Built by each pipeline from its own source — the simulation from its batch and its loaded
    configuration, an AutoTrader session from itself — and folded into `RunSummary`. `declared` comes
    from the configuration and `absent` from the results, so the invariant
    `declared == disabled + len(absent) + unit_count` compares two sources rather than restating
    one (CLAUDE.md §48).

    Args:
        declared: Every unit the configuration names — `enabled: false` ones included
        disabled: The ones switched off, never attempted
        absent: The attempted ones that produced nothing, with the reason
    """
    declared: int
    disabled: int = 0
    absent: list[AbsentUnitRow] = []


class RunSummary(RunScopedReport):
    """
    Cross-section run KPI model (#390 prework): per-currency KPIs (P&L-denominated) + global
    order counts (currency-agnostic). The single object every consumer reads — sweep objective,
    console headline, API, live snapshot, dashboard — composed once off the section aggregates.
    """
    currencies: list[RunSummaryCurrency]
    orders_submitted: int = 0
    """How many orders were sent to the venue, to open and to close."""

    orders_adopted: int = 0
    """How many orders the session took over from the one before it. A backtest starts with none."""

    orders_executed: int = 0
    """How many orders were executed, to open and to close."""

    orders_denied: int = 0
    """
    How many orders were refused before anything was sent. Reasons are the lot size, the funds or a
    check of the run itself.
    """

    orders_rejected: int = 0
    """How many orders the venue refused."""

    orders_cancelled: int = 0
    """How many orders were cancelled, on request or by the venue."""

    orders_expired: int = 0
    """How many orders ran out of time. In a backtest that includes the end of its data."""

    orders_undelivered: int = 0
    """How many orders the venue confirmed it never received."""

    orders_unaccounted: int = 0
    """
    How many orders the session stopped asking about without an answer. The venue may still hold
    them.
    """

    sl_tp_triggered: int = 0
    """How many positions were closed because a stop loss or take profit level was reached."""

    unit_count: int = 0     # sim: N scenarios | live: 1
    """
    How many units the figures come from. Here all of the run: the scenarios of a backtest, 1 in a
    session.
    """

    # The market time the run processed, as its units' TICK TIMESPANS covered together: a stretch
    # two scenarios share counts once. None where no unit recorded one.
    tick_timespan_seconds: float | None = None
    """
    The market time the processed ticks cover, in seconds. A stretch two scenarios share counts
    once. Null where no unit recorded it.
    """

    tick_timespan_total_seconds: float | None = None
    """
    The market time of the run's units added up, in seconds. It measures the work, each scenario
    simulating its own stretch: one that two scenarios share counts twice.
    """

    # Which units are MISSING from the figures above, and why (contract 6). Before these, a run
    # of ten scenarios with two rejected read as a run of eight, with nothing on the response
    # saying so. `units_declared == units_disabled + len(units_absent) + unit_count` wherever
    # they are stated. None = NOT STATED: a run recorded before contract 6 never counted them,
    # and a 0 there would be a figure the equation then disproves (contract 9).
    units_declared: int | None = None
    """How many units the configuration names, switched-off ones included."""

    units_disabled: int | None = None
    """How many units were switched off and never attempted."""

    units_absent: list[AbsentUnitRow] | None = None
    """The units that were attempted and produced nothing, each with its reason."""

    # Weakest SIGNAL channel of the run (#433): min fresh ratio over all usages. None = no
    # SIGNAL worker was involved — deliberately NOT 1.0, which would claim a perfect feed.
    # Rides into the run-results ledger so a sweep/robustness ranking carries the data
    # quality its rows were produced under.
    signal_fresh_ratio: float | None = None
    """
    The share of ticks the weakest signal source was fresh for, between 0 and 1. It is the lowest
    over the run's signal sources, never their average.
    """

    # Feed disturbance totals (#451) — the executive line reads these, it does not re-scan
    # the episodes. Zero everywhere = the run saw no outage in either staleness domain.
    disturbance_episode_count: int = 0
    """
    How many times a feed went stale during the run. An outage two units saw counts for each of them.
    """

    disturbance_stale_seconds: float = 0.0
    """
    How long feeds were stale, all episodes added up, in seconds. Two feeds stale at the same time
    count twice, and so does one outage that two units saw.
    """

    disturbance_source_count: int = 0
    """
    How many data sources went stale at least once. The market data and a signal source count apart.
    """

    disturbance_stress_injected: int = 0
    """How many of the stale episodes a stress test caused on purpose."""

    # What makes one row of each list unique (§49). An absent unit is keyed like every other
    # per-unit row, so it can be matched against the roster in `scenario-details`.
    keys: dict[str, list[str]] = {'currencies': ['currency'], 'units_absent': ['name']}

    @computed_field
    @property
    def execution_rate_pct(self) -> float:
        """
        The share of the handled orders that executed, in percent. The aggregated portfolio's formula
        over the run's counts, read from them wherever the summary is read.

        Returns:
            Executed over sent plus adopted, in percent; 0.0 when no order was handled
        """
        return execution_rate_pct(self.orders_executed, self.orders_submitted, self.orders_adopted)


class RunResultRow(ServedModel):
    """
    One run-results ledger row (#390), typed. The parsed projection of the parquet `LEDGER_COLUMNS`:
    the JSON columns (`worker_versions`, `symbols`, `sweep_params`, `code_stand`) are parsed back to structured types
    so the optimization analysis + the (future) API read typed objects, not string-keyed DataFrame cells.
    """
    # Identity + provenance
    # None = written before row versioning existed, i.e. the producing logic is UNKNOWN —
    # never a substituted version, for the same reason `profit_factor` is None rather than
    # 0.0 when undefined. A ranking that mixes versions compares measures that changed (#497).
    logic_version: int | None = None
    param_hash: str
    status: str = 'ok'                           # 'ok' | 'error' (error = no usable data, excluded from ranking)
    error: str | None = None                     # failure reason when status == 'error'
    run_id: str
    run_timestamp: str                          # ISO-8601 UTC (stored verbatim)
    sweep_id: str | None = None
    sweep_params: dict[str, Any] | None = None   # the combination's concrete grid point
    sweep_objective: str | None = None           # the sweep spec's objective (report defaults to it)
    sweep_maximize: bool | None = None           # the sweep spec's rank direction
    scenario_set_name: str = ''
    app_version: str = ''                        # program version; '' = fragment predates the field
    git_commit: str | None = None
    git_branch: str | None = None
    git_dirty: bool = False
    decision_logic_type: str = ''
    decision_version: str = ''
    worker_versions: dict[str, str] = {}
    strategy_config_json: str = ''               # full resolved strategy_config (JSON string)
    symbols: list[str] = []
    data_broker_type: str = ''
    # WHICH DATA the row was produced over (#518) and WHICH PRICE its bars were rendered from
    # (§31c). Carried here and not only in the parquet: this model IS the typed read of a
    # ledger row and `_write_csv` builds the optimizer's export from its field list, so a
    # column the model does not declare is written to disk and reaches no reader — Pydantic
    # drops the unknown key without a word. Defaults are '' / 0 so a fragment written before
    # the columns existed still parses.
    input_plane: str = ''
    data_format_versions: str = ''
    data_origin_classes: str = ''
    data_origin_evidence_grades: str = ''
    input_files: int | None = None
    # The files whose origin no stamp attests (evidence grade other than `stamped`), whatever their
    # class. On a row of `logic_version` 21 or older: the files not production-and-stamped, so
    # there every stamped external file counted.
    unstamped_input_files: int | None = None
    price_bases: str = ''
    # Order features this backtest was allowed beyond what its venue's API holds (#625)
    features_beyond_venue: str = ''
    # The server clock rules the run's tick files were converted with (#562), comma-joined, e.g.
    # 'America/New_York+7h'. Empty when no file read stated a rule — a stream session, or a file
    # imported before the rule was written down. On a row of `logic_version` 21 or older: not recorded
    server_clock_rules: str = ''
    # The bar timeframes whose warmup reached back into a venue's published history (#561),
    # comma-joined. Empty when none did; on a row of `logic_version` 21 or older: not recorded
    external_warmup_timeframes: str = ''
    deployment_id: str = ''
    # The bot's DECLARED identity (#538) — live only, and the one identity on this row that does
    # not move. `scenario_set_name` is what the profile is CALLED, `deployment_id` is minted per
    # deployment; only this answers "is this the same bot as the row above" across both.
    bot_id: str = ''
    profile_hash: str = ''
    # None on a fragment written before the column existed, which means UNKNOWN and never a guess.
    run_type: Optional[RunType] = None
    # Where the run's orders went — `venue` is real money and nothing else (#362). None on a
    # fragment written before the column existed: not recorded.
    orders_to: OrdersTo | None = None
    # When the session's start found its account's declared exclusivity false on its own
    # instrument and held its entries (#499), ISO-8601 UTC — its start. The money figures on the
    # row stand, but their denominator is not provably the bot's own. None where the start found
    # nothing, on every backtest, and on a row of `logic_version` 22 or older: not recorded.
    exclusivity_violated_at: str | None = None
    # The five deepest drawdown periods of the account's curve at the seal, and when that curve
    # began (#529) — on period rows, read back for the deployment history. Not served on this row:
    # the sweep detail serves run-summary rows, which span accounts and hold none. None on a
    # run-summary row, before the curve's first valuation and on a row of `logic_version` 23 or
    # older: not recorded
    account_drawdown_periods: list[DrawdownPeriodRow] | None = Field(default=None, exclude=True)
    drawdown_started_at: str | None = Field(default=None, exclude=True)
    # What the run ran with (#547, on every row since #476): the run-config store ids of its
    # rendered configuration and of its frozen broker configuration — comma-joined where a
    # backtest traded under several. '' on a fragment written before the columns existed, and
    # where the run froze none.
    rendered_config_id: str = ''
    broker_config_id: str = ''
    # WHICH CODE a session started on, per repository (#559). None on a backtest and on a
    # fragment written before the column existed: no stand, never a change.
    code_stand: CodeStand | None = None
    # When this row was written — within seconds of the run's end. '' on an older fragment,
    # which is what makes a gap measured from it fall back to start-to-start and SAY so.
    recorded_at_utc: str = ''
    # How many candidates this run was selected FROM (#32). None on a fragment written before the
    # column existed — UNKNOWN — while 1 is a statement: this run was the only candidate. The
    # distinction is the whole point of the field, because a result picked as the best of 500 and
    # a result nobody compared cannot be discounted alike.
    trial_count: int | None = None
    # How the run ENDED and what its channels held, stamped at its close from the warnings-errors
    # outcome — the same value on every row of one run. None on a fragment written before the
    # columns existed: not recorded, never a clean run.
    run_outcome: RunOutcome | None = None
    error_count: int | None = None          # ERROR records in the error pot
    warning_count: int | None = None        # Tier-1 findings (validator-produced)
    log_warning_count: int | None = None    # Tier-2 WARNING records in the log pot
    tick_timespan_seconds: float | None = None   # the run's covered market time (contract 17)
    # How many units the run had and how many failed, from the same outcome (#666)
    total_units: int | None = None
    failed_count: int | None = None
    # What the run's accounts in this currency held at its end and started with, each summed
    # (#32-E) — what a sweep ranks by when it asks for the end equity, since `final_equity` is one
    # account's. None on a fragment written before the columns existed and while a session runs
    total_final_equity: float | None = None
    total_initial_balance: float | None = None
    # WHEN this row's run directory was deleted by a prune, empty while it was not. The row
    # outlives its evidence on purpose; this is what stops it from silently claiming its figures
    # can still be checked against the records they came from (§48).
    records_pruned_at: str = ''
    # === THE BOOKING PERIOD (#537) ======================================================
    # Which run unit booked it, its running number inside that unit, its two instants and
    # what closed it. `None` / '' on a row that books no period, which is what every row
    # written before this version is — absent, never a made-up period zero.
    unit_name: str = ''
    period_no: int | None = None
    period_opened_at: str = ''
    period_closed_at: str = ''
    period_close_reason: str = ''
    # The period's own equity band and its own decline, beside the cumulative trio above.
    period_max_equity: float | None = None
    period_min_equity: float | None = None
    period_max_drawdown: float | None = None
    """
    The deepest decline within one booking period, in the account's currency. On a row that stands for a
    whole run, the deepest of its periods.
    """

    # How many ticks the period applied (#476) — 0 a trading day the run never heard from
    period_tick_count: int | None = None
    period_opening_equity: float | None = None
    period_commission_cost: float | None = None
    period_swap_cost: float | None = None
    period_spread_cost: float | None = None
    period_modelled_spread_cost: float | None = None
    # What a period looks like beyond its net result.
    avg_mae_winners: float | None = None
    avg_mae_losers: float | None = None
    avg_mfe_losers: float | None = None
    largest_mae: float | None = None
    largest_mfe: float | None = None
    avg_trade_duration_s: float | None = None
    max_consecutive_wins: int | None = None
    max_consecutive_losses: int | None = None
    currency: str = ''
    # KPIs (the rankable objective fields)
    # A figure here with a number for its default reads None on the row of a run that measured
    # nothing — an error row without a currency, whose figures the ledger reader keeps empty
    # (#646; `COLUMN_NULL_MEANING` names each). The default stays for a fragment written before
    # the column existed.
    net_pnl: float | None = 0.0
    expectancy: float | None = None     # None = not measured (no R-defined trade)
    profit_factor: float | None = None  # None = undefined (no losing trade)
    win_rate: float | None = 0.0
    # None where no drawdown was measured — a session whose every sealed day came before its
    # account's first valuation — never a zero, for the reason the block below gives
    account_max_drawdown: float | None = None
    # None, never a zero. These arrive on a fragment only if the column existed when it was
    # written, and a fabricated 0.0 asserts a measurement nobody took — an equity of zero, a
    # drawdown of zero — where the truth is that the run predates the column. The same
    # convention `logic_version` and `signal_fresh_ratio` already follow. A reader that needs a
    # number then has to decide what an unknown means, which is the decision this default used
    # to make for it, silently and wrongly (CLAUDE.md §48).
    max_equity: float | None = None
    account_max_drawdown_pct: float | None = None
    unrealized_pnl: float | None = None
    final_equity: float | None = None
    open_position_count: int | None = None
    total_fees: float | None = 0.0
    # None, never 0.0: 499 fragments on disk predate these two columns, and a fabricated zero
    # would assert "this run won nothing and lost nothing" where the truth is "nobody wrote it
    # down". Same convention as `logic_version` and `signal_fresh_ratio` above.
    gross_profit: float | None = None
    gross_loss: float | None = None
    total_trades: int | None = 0
    winning_trades: int | None = 0
    losing_trades: int | None = 0
    avg_win_r: float | None = None
    avg_loss_r: float | None = None
    r_trade_count: int | None = 0
    # In LEDGER_COLUMNS since #389 and missing here for the same reason as the block above —
    # declared on disk, dropped on the way in.
    r_win_count: int | None = None
    r_loss_count: int | None = None
    # None where not measured — a booking-period row written before contract 42, when a period
    # carried no order counts of its own (#476), and a default of 0 turned that absence into a
    # measured zero on every folded row.
    orders_submitted: int | None = None
    orders_adopted: int | None = None
    orders_executed: int | None = None
    orders_denied: int | None = None
    orders_rejected: int | None = None
    orders_cancelled: int | None = None
    orders_expired: int | None = None
    orders_undelivered: int | None = None
    orders_unaccounted: int | None = None
    sl_tp_triggered: int | None = None
    # Weakest SIGNAL channel of the run (#433); None = no SIGNAL worker was involved
    signal_fresh_ratio: float | None = None

    @computed_field
    @property
    def run_kind(self) -> str:
        """
        What KIND of run this row belongs to, within its pipeline.

        Derived rather than stored, and for the same reason `has_reports` above is: the facts
        are already in the row, so a stored subtype would be a second encoding of them — and
        the copy nobody maintains is the one that eventually disagrees (§19). A sweep
        combination names its sweep; a session of a deployment names its deployment; anything
        else stands alone.

        Returns:
            'sweep' | 'continuous' | 'single_run', or '' when the pipeline itself is unknown
        """
        if self.run_type is None:
            return ''
        if self.sweep_id:
            return 'sweep'
        if self.deployment_id:
            return 'continuous'
        return 'single_run'

    @computed_field
    @property
    def succeeded_count(self) -> Optional[int]:
        """
        How many of the run's units did not fail — the run list's third count, under the same
        name and by the same rule (#666).

        Returns:
            The units that did not fail; None where either count is not known
        """
        if self.total_units is None or self.failed_count is None:
            return None
        return succeeded_units(self.total_units, self.failed_count)

    def measured_nothing(self) -> bool:
        """
        Whether this is the row of a run that measured nothing (#646).

        A run that errored after it produced figures keeps them, under its currency; only the row
        of a run that failed before it measured anything — status 'error' and no currency —
        holds no figure at all.

        Returns:
            True for an error row without a currency
        """
        return self.status == 'error' and not self.currency


class SweepBestCombination(ServedModel):
    """
    A sweep's first-ranked combination in one account currency (#666) — the head of what
    `GET /sweeps/{sweep_id}` ranks, by the same rule, so a list can show it without the detail.
    """
    currency: str
    run_id: str
    # The combination's value for the sweep's objective; None only where the objective is a
    # figure the run did not measure — such a run is never ranked first
    objective_value: Optional[float] = None
    sweep_params: dict[str, Any] | None = None   # the parameter values this combination ran with


class SweepSummary(ServedModel):
    """
    One sweep's at-a-glance line, derived from its ledger rows (#390).

    A sweep is not a run — it is a family of them. The run index lists standalone runs; this is
    the entry point for the other kind, and a consumer drills from here into the combinations.
    """
    sweep_id: str
    started: Optional[datetime] = None   # earliest run start in the sweep (UTC)
    duration_s: float = 0.0              # last - first run start (no per-run end in the ledger)
    run_count: int = 0                   # distinct combinations (run_ids)
    ok_run_count: int = 0
    errored_run_count: int = 0
    decision_logic_type: str = ''
    decision_version: str = ''
    base_config: str = ''                # the swept scenario set (sweep tag stripped)
    symbols: list[str] = []
    objective: str = ''
    maximize: bool = True
    features_beyond_venue: str = ''      # what its set allowed beyond the venue (comma-joined)
    # Its first-ranked combination in each account currency, by its own objective (#666); a
    # currency in which no combination carries a value for the objective has none
    best_combinations: list[SweepBestCombination] = []


class SweepListResponse(ServedModel):
    """Every recorded sweep, newest first."""
    key: list[str] = ['sweep_id']
    # A sweep's best combinations are one per account currency
    best_combinations_key: list[str] = ['currency']
    sweeps: list[SweepSummary]
    count: int


class SweepDetailResponse(ServedModel):
    """
    One sweep's combinations, ranked by its own objective.

    Ranked, not alphabetical: the question a sweep answers is which combination won, and each
    row carries its `run_id` so a consumer can open that run through the report routes.
    """
    # One row per combination and account currency: the ranking FOLDS each run's booking periods
    # back into one row per run × currency before it sorts (`optimization_analysis._scope`), so
    # the rows are keyed by the session key, not by the ledger's per-period row key.
    key: list[str] = list(SESSION_KEY)
    sweep_id: str
    objective: str
    maximize: bool
    combinations: list[RunResultRow]
    count: int
    # Combinations the ranking left out: they carry no value for the objective, which happens
    # only for a figure some runs did not measure. Without it a shorter list would read as the
    # whole sweep.
    unranked: int = 0


class CodeChangeDirection(StrEnum):
    """
    How one repository's code differs from the previous session's (#559).

    FORWARD and BACK carry a distance: the older commit stands in the newer session's recorded
    history, or the newer one in the older session's. UNKNOWN is every other commit that moved: a
    clone too shallow to hold the other one, or a commit nobody could read. UNCOMMITTED is one
    commit with other uncommitted changes on it. ADDED and REMOVED are a repository only the newer
    or only the older session used, which is what tells them from an old or a new commit that is
    merely unreadable.
    """
    FORWARD = 'forward'
    BACK = 'back'
    UNKNOWN = 'unknown'
    UNCOMMITTED = 'uncommitted'
    ADDED = 'added'
    REMOVED = 'removed'


class DeploymentCodeChange(ServedModel):
    """
    One repository whose code differs from the previous session's (#559).

    Args:
        repository_label: Which repository: `framework`; `strategy` when the two sessions used one
            other; `strategy` and its directory's name when they used several
        old_commit: The previous session's commit, as long as its stand recorded it, so one commit
            may read at two lengths. None when nobody could read it, and on `added`
        new_commit: This session's commit on the same terms, None on `removed` as well
        commits_between: How many commits apart the two stand on the first-parent line, in the
            direction `change_direction` names. None where no distance exists
        change_direction: How the code moved. Not the bare word: on a trade or an order row
            `direction` is long or short
        subject: The message of the commit that made the difference: the newer commit's, on `back`
            the commit it went back from. None where it was not read, on `uncommitted` and on
            `removed`
    """
    repository_label: str
    old_commit: Optional[str] = None
    new_commit: Optional[str] = None
    commits_between: Optional[int] = None
    change_direction: CodeChangeDirection
    subject: Optional[str] = None


class SessionBookingState(StrEnum):
    """
    Whether a deployment session's figures exist, and if not, why — the reason its `net_pnl` and
    `currency` can be None.

    BOOKED: its ledger rows carry figures
    FAILED: it failed before it measured anything — its ledger row is an error row without a
        currency (#646)
    NOT_BOOKED_YET: no ledger row names it yet — it runs before its first seal, or ended before
        reaching it (#645)
    """
    BOOKED = 'booked'
    FAILED = 'failed'
    NOT_BOOKED_YET = 'not_booked_yet'

    def has_booked_figures(self) -> bool:
        """
        Whether a session in this state carries booked figures — the line between a deployment's
        booked rows and the sessions counted beside them.

        Returns:
            True for BOOKED only
        """
        return self is SessionBookingState.BOOKED


class DeploymentSessionRow(ServedModel):
    """
    One session of a deployment, as the history reads it (#497).

    Args:
        index: Position in its series, 1-based — the sessions of one account currency, or the
            sessions without booked figures, which follow them oldest first
        run_id: The session's own run identity
        started: Its start, parsed from the run timestamp
        net_pnl: Realised P&L of that session — None on a session without booked figures, and
            `booking_state` says why: it failed before it measured anything (#646), or the run
            index registered it at its start and no ledger row names it yet, because it runs
            before its first seal or ended before reaching it (#645)
        max_drawdown_pct: `max_drawdown` as a share of the peak standing at the time — None where
            the session's rows carry none: rows written before the column existed, or a session whose every
            sealed day came before its account curve began
        bot_id: The DECLARED identity, and the only one that does not move. `bot` is what the
            profile is CALLED and an operator improves that; `deployment_id` is minted per
            deployment. A reader asking *is this the same bot as the row above* has no other
            column to ask, and it is what the carry-over state is filed under. Empty on a
            profile that declares none, and on a session that has booked nothing yet: the run
            index does not carry it, only a ledger row does
        currency: The row's account currency — None on a session without booked figures: a
            currency is known only from a ledger row that measured something
        booking_state: Whether the session's figures exist, and if not, why — `booked`, `failed`
            (it failed before it measured anything) or `not_booked_yet`
        ended: When the row of its close was written, i.e. when it stopped — None while the
            ledger holds no such row: the session is still running or died before its close,
            and its sealed trading days are rows already (#476); also None on a row written
            before the stamp existed
        strategy_changed: True when `param_hash` differs from the previous session's
        operation_changed: True when `profile_hash` differs from the previous session's
        orders_to: Where the session's orders went — `venue` is real money, `simulated` a
            rehearsal; None on a session recorded before the field existed
        orders_to_changed: True when `orders_to` differs from the previous session's — a
            deployment that went from a rehearsal to real money, or back
        exclusivity_violated_at: When the session's start found its account's declared
            exclusivity false on its own instrument (#499) — it held its entries, or an operator
            had accepted those orders at an earlier start — its start,
            ISO-8601 UTC. Its money figures stand, but their denominator is not provably the
            bot's own. None where the start found nothing, and on a session recorded before
            the field existed
        code_changes: What moved in the code since the previous session, one entry per repository
            that did. Empty when nothing moved, on the first session of a series, and on a session
            recorded before the field existed, which is no change: the sessions on either side of
            it are compared with each other
        account_drawdown_periods: The five deepest drawdown periods of the account's curve as the
            session read them at its last seal (#529), deepest first. The curve is carried across
            a restart, so the newest session of a currency holds the deployment's five since
            `drawdown_started_at`. None where the session recorded none: before its curve's first
            valuation, without booked figures, or recorded before the field existed
        drawdown_started_at: When that curve began, ISO-8601 UTC — the span the five cover. A
            session that started a curve of its own begins it anew, and the deployment's deepest
            drawdown over all its sessions can then lie in an earlier one. None on the same terms
    """
    index: int
    run_id: str
    started: Optional[datetime]
    net_pnl: Optional[float]
    max_drawdown: Optional[float]
    """
    The account's deepest drawdown so far, as an amount in its currency. Cumulative as of this
    session, against the peak it inherited, and never the session's own.
    """

    max_drawdown_pct: Optional[float]
    currency: Optional[str]
    booking_state: SessionBookingState
    # The ledger stores it as `scenario_set_name` on a live row. Carried so the overview can show
    # that two deployments belong to one bot: `--new-deployment` records no link back
    bot: str = ''
    """
    The bot's name, which is the name of the AutoTrader profile that ran it. An operator can change
    it; `bot_id` is the identity that does not move.
    """

    bot_id: str = ''
    ended: Optional[datetime] = None
    # Derived from the two stamps rather than stored
    ran_hours: Optional[float] = None
    """
    How long the session ran, in hours. The seconds its reports took are part of it, because its row
    is written as it closes.
    """

    gap_hours: Optional[float] = None
    """How many hours the bot was not running before the session."""

    # Set where the predecessor's row has no `recorded_at_utc` to measure from
    gap_between_starts: bool = False
    """
    Whether the gap could only be measured from one start to the next. It then contains the whole
    runtime of the session before and overstates the downtime.
    """

    strategy_changed: bool = False
    operation_changed: bool = False
    orders_to: Optional[OrdersTo] = None
    orders_to_changed: bool = False
    exclusivity_violated_at: Optional[str] = None
    code_changes: list[DeploymentCodeChange] = []
    account_drawdown_periods: Optional[list[DrawdownPeriodRow]] = None
    account_drawdown_periods_key: list[str] = ['rank']
    drawdown_started_at: Optional[str] = None


class DeploymentCaption(BaseModel):
    """
    What the detail view's heading and footer say about a whole deployment. Not served.

    Args:
        session_count: How many sessions it holds: distinct runs, not rows
        first_started: The earliest start any row can name, None when none can
        currencies: The account currencies of its rows, sorted; empty when no row produced a figure
        bot_id: The bot id the first session that names one names; '' when none does
    """
    session_count: int
    first_started: Optional[datetime] = None
    currencies: list[str] = []
    bot_id: str = ''


class DeploymentComparabilityAdvisory(ServedModel):
    """
    A deployment whose sessions were not all produced by the same profile — the same strategy
    parameters, the same operational settings, the same place the orders went. The code each
    session ran is counted apart, on `DeploymentCodeSummary`, and the broker configuration it traded
    with is not compared (#559).

    The per-session marks say WHERE something changed; this says WHETHER the history can be
    read as one series at all, and it says it BEFORE the table rather than inside it. The
    difference matters on a thirty-day run: eleven sessions with three parameter changes show
    three marks somewhere in the middle, and the reader has already added up the P&L column by
    the time they reach them.

    The sibling of `mixed_logic_version_advisory` (#390), which answers the same question for a
    sweep's ranking. Like it, this is an ANALYZER and renders no verdict — whether the halves
    may be compared is a judgement a person makes with what it reports.

    Args:
        sessions: How many sessions the deployment holds
        strategy_stands: Distinct `param_hash` values across them — what the bot DECIDED
        operation_stands: Distinct `profile_hash` values — what a session DID without changing
            what it decided (a safety threshold, a guard, a timeout, the capital declaration)
        longest_gap_hours: The longest stretch the bot was not running, None when no gap could
            be measured
        orders_to: Where its sessions' orders went, each value once — both `simulated` and
            `venue` mean the history mixes a rehearsal with real money, and its P&L column adds
            simulated fills to real ones. Sessions recorded before the field existed add nothing
    """
    sessions: int
    strategy_stands: int
    operation_stands: int
    longest_gap_hours: Optional[float] = None
    orders_to: list[OrdersTo] = []


class DeploymentCodeSummary(ServedModel):
    """
    How often a deployment's code moved, and when it last did (#559).

    One dated line and not the advisory's block, because the advisory reads a deployment's whole
    history and never ages: a change half a year old would print the block on every view, and every
    maintained deployment would end up under the same sign as a real strategy change.

    Args:
        code_stands: Distinct code stands over the sessions that recorded one. A rollback to an
            earlier stand adds none; an unreadable commit is a stand of its own every time
        sessions: How many sessions the deployment holds: distinct runs, not rows
        last_change_at: When the latest session whose code differs from the one before it started.
            None when that session's start cannot be read
        age_days: Whole days from then to the moment of the answer, None with it
    """
    code_stands: int
    sessions: int
    last_change_at: Optional[datetime] = None
    age_days: Optional[int] = None


class DeploymentSummary(ServedModel):
    """
    One deployment's at-a-glance line, for the list view.

    The sibling of `SweepSummary` (#390) and deliberately the same shape of answer: a reader
    scanning a dozen deployments wants to know which one to open, not what happened inside it.

    Args:
        sessions: How many sessions the row stands for — on a booked row the sessions in its
            currency, on the row of a deployment that has booked nothing all of its sessions
        sessions_without_figures: How many of the deployment's sessions have no booked figures —
            failed before they measured anything, or not booked yet. They have no currency, so
            they stand on every row of their deployment as this count rather than in a row of
            their own; on a deployment that books in two currencies the count repeats on each row
            and is never added across rows
        sessions_failed: How many of those failed before they measured anything
        first_started: When the deployment began
        last_started: When its most recent session began
        net_pnl: Realised P&L summed over its sessions — this one DOES add up. None on the row of
            the sessions without booked figures (see `currency`)
        max_drawdown_pct: `max_drawdown` as a share of the peak standing when it happened — None
            where the deepest session carries no share
        bot_id: The bot's DECLARED identity — see `DeploymentSessionRow.bot_id`. Two deployments
            sharing one `bot_id` are one bot restarted with `--new-deployment`
        currency: The account currency the figures are in. None only on the row of a deployment
            that has booked nothing: its sessions failed before they measured anything (#646) or
            no ledger row names them yet, and a currency is known only from a ledger row that
            measured something. Such a row carries no figure at all
        configuration_changed: True when the configuration moved, the advisory's question alone.
            False with `changed` true means only the code moved, and the advisory is null
        code_summary: How often the code moved and when it last did, None under two code stands
        orders_to: Where its sessions' orders went, each value once — `["venue"]` is a
            real-money deployment, `["simulated"]` a rehearsal, both a deployment that mixes the
            two (then `changed` is true as well). Empty when no session recorded it
        account_drawdown_periods: The deployment's five deepest drawdown periods in this
            currency (#529) — those of its newest session that recorded them, deepest first,
            derived here once so no reader repeats the choice. None where no session recorded them
        drawdown_started_at: When the curve those periods belong to began — the span they cover.
            A session that began a curve of its own begins it anew, and `max_drawdown`, taken over
            all sessions, can then lie in an earlier one
    """
    deployment_id: str
    """The id of the deployment, which all its sessions share."""

    sessions: int
    sessions_without_figures: int
    sessions_failed: int
    first_started: Optional[datetime]
    last_started: Optional[datetime]
    net_pnl: Optional[float]
    max_drawdown: Optional[float]
    """
    The account's deepest drawdown so far, as an amount in its currency. The largest of the
    sessions' figures and never their sum, because each carries the running one against the peak it
    inherited.
    """

    max_drawdown_pct: Optional[float]
    currency: Optional[str]
    bot: str = ''
    """
    The bot's name, which is the name of the AutoTrader profile that ran it. An operator can change
    it; `bot_id` is the identity that does not move.
    """

    bot_id: str = ''
    longest_gap_hours: Optional[float] = None
    """The longest stretch the bot was not running between two sessions, in hours."""

    changed: bool = False
    """
    Whether the sessions did not all run alike. The configuration moved, the code moved, or both.
    """

    configuration_changed: bool = False
    code_summary: Optional[DeploymentCodeSummary] = None
    orders_to: list[OrdersTo] = []
    account_drawdown_periods: Optional[list[DrawdownPeriodRow]] = None
    account_drawdown_periods_key: list[str] = ['rank']
    drawdown_started_at: Optional[str] = None


class DeploymentListResponse(ServedModel):
    """
    Every deployment, newest first (#539) — from its first session's start, not from its first
    sealed day (#645): the run index says which sessions a deployment holds, the ledger what they
    booked.

    One entry per (deployment x account currency), because a P&L column added up over two
    currencies is not a number — the same split the summary rows carry. Which is exactly why
    `key` names BOTH: a consumer keying on `deployment_id` alone folds two rows into one. The
    sessions without booked figures — failed before they measured anything, or not booked yet —
    have no currency: they are counted on the deployment's booked rows, and stand in an entry
    whose `currency` is None only where the deployment has booked nothing.
    """
    key: list[str] = list(DEPLOYMENT_KEY)
    deployments: list[DeploymentSummary]
    count: int


class DeploymentDetailResponse(ServedModel):
    """
    One deployment's sessions, oldest first — a life reads forwards.

    `unfinished` is the count of this deployment's runs that never reached their close. Which
    sessions the deployment holds is the run index's answer, and what they booked the LEDGER's,
    which holds a session's sealed trading days while it runs and the row of its close only at
    the end (#476): such a run is in the list without an `ended` when it sealed a day, and with no
    currency and no figures when it sealed none yet (#645). So every run the count names is in
    the list, and the two are never added — without the count, a session that died would read
    like one still running.

    There is deliberately NO reconciliation line here, and there cannot be one: over many runs
    no single run summary exists to sum against, so the second, independent derivation that
    makes a check a check is missing. Stated rather than left out — a missing check read as a
    passed one is the more expensive mistake.
    """
    key: list[str] = list(SESSION_KEY)
    # The key of `code_changes` on each session row: none. An entry's identity is its place in the
    # list, because a repository's root is not served and its label can repeat.
    code_changes_key: list[str] = []
    deployment_id: str
    sessions: list[DeploymentSessionRow]
    count: int
    unfinished: int = 0
    advisory: Optional[DeploymentComparabilityAdvisory] = None
    code_summary: Optional[DeploymentCodeSummary] = None


class DeploymentBookingPeriodRow(BookingPeriodRow):
    """
    A booking period seen from a DEPLOYMENT, which needs one field more than a run does.

    Inside a run report `run_id` would be redundant — the report is run-scoped and says it
    once. Across a deployment it is the only thing that tells two periods apart: `period_no`
    is a per-BOT counter carried through the cold-start state, and a session that writes no
    carry-over (a dry run, a mock session) leaves the floor at zero, so its successor starts at 1
    again. Three sessions of such a deployment then produce three rows numbered 1 — measured
    2026-09-22 on the only deployment in this tree.

    It is also the hinge: `run_id` is what the report routes and the run directory are
    addressed by, so a bar on a chart can be clicked through to the session that booked it.

    Additive by design — it IS a `BookingPeriodRow`, so a renderer written for the run report
    serves this without a change.
    """
    run_id: str = ''


class DeploymentBookingPeriodsResponse(ServedModel):
    """
    One deployment's booking periods, across every session it holds (#539).

    The thirty-day picture: one entry per booking period — a trading day, or the stretch a
    session actually covered — for a bot that restarted a dozen times. `/reports/runs/{run_id}/
    booking periods` answers the same shape for ONE run, so a consumer renders both with one
    component and this route saves it the N+1 walk over the sessions.

    Read from the LEDGER, which is the only store that holds a deployment's periods together.
    The rows are `BookingPeriodRow`s plus the one field a deployment needs — see
    `DeploymentBookingPeriodRow` — so a renderer written for the run report serves this too.

    **There is deliberately NO reconciliation here, and there cannot be one.** A run's table
    checks its periods against the figure the run derived by its own independent path; across
    many runs no such second figure exists, so the check would be `sum(rows) - sum(rows)` — a
    control total that holds by construction and can never fail (§48). Stated rather than left
    out: a missing check read as a passed one is the more expensive mistake.

    `sessions_without_periods` is what keeps a short list honest. A session whose ledger row
    predates the booking journal books nothing, and neither has a session that has not sealed
    its first trading day yet (#645) — both contribute no bar, and without the count an
    incomplete history is indistinguishable from a quiet one.
    """
    key: list[str] = list(BOOKING_PERIOD_KEY)
    deployment_id: str
    periods: list[DeploymentBookingPeriodRow] = Field(default_factory=list)
    count: int = 0
    currencies: list[str] = Field(default_factory=list)
    sessions: int = 0
    sessions_without_periods: int = 0


class PerformanceTracking(StrEnum):
    """
    Which of a backtest's two performance-tracking layers carried data (#137, #557).

    A description of the run's configuration, not a verdict: worker tracking is off in a default
    backtest, so most runs report `worker_off`.
    """
    BOTH_ON = 'both_on'             # worker statistics and event-loop profiling
    WORKER_OFF = 'worker_off'       # event-loop profiling only
    PROFILING_OFF = 'profiling_off' # worker statistics only
    ALL_OFF = 'all_off'             # neither

    @classmethod
    def of(cls, worker_on: bool, profiling_on: bool) -> 'PerformanceTracking':
        """
        The class two layer flags describe.

        Args:
            worker_on: Whether any scenario carried worker statistics
            profiling_on: Whether any scenario carried event-loop profiling

        Returns:
            The class
        """
        if worker_on and profiling_on:
            return cls.BOTH_ON
        if not worker_on and not profiling_on:
            return cls.ALL_OFF
        return cls.WORKER_OFF if not worker_on else cls.PROFILING_OFF


class RunMetaReport(RunScopedReport):
    """
    Run-level execution facts of a backtest (sim): scenario identity, the wall-clock timing
    split, the parallelism it ran with and the machine it ran on — projected once at DERIVE so
    PRESENT stays model-fed. Beside them, the run's throughput: derived from that timing together
    with the scenario details, the profiling aggregate and the run summary, once all of them
    exist (#557). The status is the warnings/errors outcome's, never repeated here.
    """
    scenario_count: int = 0     # all scenarios in the run (incl. failed / disabled)
    disabled_count: int = 0
    symbols: list[str] = []
    is_profile_run: bool = False
    debug_execution: bool = False
    # Timing split (wall-clock, primary orchestrator measurements)
    execution_time_s: float = 0.0
    warmup_time_s: float = 0.0
    tickrun_time_s: float = 0.0
    pickle_time_s: float = 0.0
    pickle_sample_mb: float = 0.0
    # #137 performance-tracking layer presence (any scenario): A = worker stats, B = event-loop profiling
    worker_tracking_on: bool = False
    profiling_tracking_on: bool = False
    # The parallelism the batch was configured with: whether scenarios ran side by side, and at
    # most how many at once
    parallel_scenarios: bool = False
    max_parallel_scenarios: int = 0
    # A Profile Run's generator profiles: how many, and their modes, sorted; none otherwise
    generator_profile_count: int = 0
    generator_profile_modes: list[str] = []
    # The machine the run ran on, read once when its report was derived: the processors that
    # bind (a cgroup quota may be fractional) and the memory limit and its use. None where
    # nothing was read
    machine_cpu_count: Optional[float] = None
    machine_memory_limit_bytes: Optional[int] = None
    machine_memory_used_bytes: Optional[int] = None
    # The throughput. The algo path's ticks summed over the scenarios; the ticks the loop
    # iterated — the clipping total where a tick budget clipped, the algo ticks otherwise —
    # and whether those two differ
    total_ticks_processed: int = 0
    loop_ticks: int = 0
    has_clipping: bool = False
    # The loop's ticks per second of tick run; the market time processed over the tick run;
    # the loop's ticks per hour of market time processed (its density); and the market hours
    # processed per scenario. 0.0 where the time they divide by is zero
    ticks_per_second: float = 0.0
    speedup: float = 0.0
    ticks_per_hour: float = 0.0
    avg_hours_per_unit: float = 0.0

    @computed_field
    @property
    def performance_tracking(self) -> PerformanceTracking:
        """
        Which performance-tracking layers carried data.

        Returns:
            The class the two layer flags describe
        """
        return PerformanceTracking.of(self.worker_tracking_on, self.profiling_tracking_on)

    @computed_field
    @property
    def symbol_count(self) -> int:
        """
        How many symbols the run's scenarios traded.

        Returns:
            The number of distinct symbols
        """
        return len(self.symbols)

    @computed_field
    @property
    def concurrent_scenarios(self) -> int:
        """
        How many scenarios ran at once: up to the parallel limit, one when sequential.

        Returns:
            The smaller of the limit and the scenario count when parallel, else 1
        """
        if not self.parallel_scenarios:
            return 1
        return min(self.max_parallel_scenarios, self.scenario_count)

    @computed_field
    @property
    def tickrun_execution_time_s(self) -> float:
        """
        The tick run without the time spent pickling results back.

        Returns:
            The tick run time less the pickle time
        """
        return self.tickrun_time_s - self.pickle_time_s

    @computed_field
    @property
    def machine_memory_available_bytes(self) -> Optional[int]:
        """
        The memory still free under the limit when the run's report was derived.

        Returns:
            The limit less what was in use, never below zero; None where nothing was read
        """
        if self.machine_memory_limit_bytes is None or self.machine_memory_used_bytes is None:
            return None
        return max(self.machine_memory_limit_bytes - self.machine_memory_used_bytes, 0)


class BlockSplittingSymbolRow(BaseModel):
    """
    Per-symbol block-splitting disposition (Profile Runs, sim-only): how much of the symbol's
    result hangs on positions the block edge left open, against trades the strategy itself
    closed — the distortion a split introduces. Facts are summed across the symbol's blocks;
    the ratios are derived in the builder.

    The quantity changed with #492: the edge used to force-close every position, so its
    impact was realised P&L on `scenario_end` trades. Positions now stay open and the impact
    is UNREALISED — the question is the same, the measure moved.
    """
    symbol: str
    generator_mode: str
    block_count: int = 0
    open_at_boundary_trades: int = 0
    open_at_boundary_pnl: float = 0.0   # unrealised
    natural_closed_trades: int = 0
    natural_closed_pnl: float = 0.0
    discarded_pending_orders: int = 0
    # Derived (builder)
    total_trades: int = 0
    total_pnl: float = 0.0
    open_at_boundary_pct: float = 0.0   # % of trades left open by the edge
    disposition_pct: float = 0.0          # |unrealised at edge| / |total P&L| * 100


class BlockSplittingReport(RunScopedReport):
    """
    Block-splitting disposition (Profile Runs, sim-only): per-symbol rows + the cross-symbol
    aggregate (rendered only when more than one symbol). The GOOD/MODERATE/HIGH/SEVERE label
    is a display class applied by the presenter — only the facts + ratios live here.
    """
    symbols: list[BlockSplittingSymbolRow] = []
    agg_open_at_boundary_trades: int = 0
    agg_total_trades: int = 0
    agg_open_at_boundary_pct: float = 0.0
    agg_disposition_pct: float = 0.0


class WorkerStatRow(ServedModel):
    """Per-worker timing within a unit (#398). call_count = actual computes (#420)."""
    worker_type: str
    worker_name: str
    call_count: int = 0
    total_time_ms: float = 0.0
    avg_time_ms: float = 0.0
    min_time_ms: float = 0.0
    max_time_ms: float = 0.0
    compute_basis: str = 'live'     # #420 cadence basis (live / bar_close)
    last_compute_tick: int = -1     # #420 tick index of the last real compute (idle telemetry)
    # Cadence, derived here so every surface reads the same figure. Null where it is not
    # defined: no tick processed (no ratio), a worker that never computed (no idle distance),
    # and on the run-level totals, which span several units' tick counts
    compute_ratio_pct: Optional[float] = None   # call_count / the unit's algo passes (#460)
    ticks_idle: Optional[int] = None            # ticks since the last real compute
    # On the run-level totals only: the mean of the units' own mean call times — every unit
    # weighs the same, whatever its calls. Null on a unit's row
    unit_mean_time_ms: Optional[float] = None


class WorkerDecisionUnitRow(ServedModel):
    """
    Per-unit worker + decision performance (#398, **unified** — sim scenario / AutoTrader
    session). Coordination fields included: both pipelines' orchestrators count the ticks that
    reach the algo path.

    The decision counters and timings exist only where the unit tracked them
    (`worker_decision_tracked`; the simulation's default is off, because the tracker sits on
    the hot path). Untracked they are null — a zero would claim that the logic decided nothing.
    The coordination fields are always counted.
    """
    name: str
    symbol: str
    # decision logic — named whether or not anything was counted; null only where the unit
    # produced no decision statistics at all (a session that ended at startup)
    decision_logic_type: Optional[str] = None
    decision_logic_name: Optional[str] = None
    worker_decision_tracked: bool = False
    decision_count: Optional[int] = None
    buy_signals: Optional[int] = None
    sell_signals: Optional[int] = None
    flat_signals: Optional[int] = None
    trades_requested: Optional[int] = None
    decision_total_time_ms: Optional[float] = None
    decision_avg_time_ms: Optional[float] = None
    decision_min_time_ms: Optional[float] = None
    decision_max_time_ms: Optional[float] = None
    # coordination (both pipelines)
    ticks_processed: int = 0
    # The algo's passes and the heartbeat passes (#460), as the scenario details count them; None
    # in a record written before contract 57, where they were not counted
    algo_passes: Optional[int] = None
    ghost_passes: Optional[int] = None
    parallel_workers: bool = False
    parallel_time_saved_ms: float = 0.0
    parallel_avg_saved_per_tick_ms: float = 0.0     # parallel_time_saved_ms / ticks_processed
    # per-worker timing
    workers: list[WorkerStatRow] = []

    # The unit's own sums are computed fields: read from its rows wherever the row is read, so a
    # record written before they existed answers them too (#557)
    @computed_field
    @property
    def timed_worker_count(self) -> int:
        """
        How many workers the unit timed — 0 where it did not track them; the configured count is
        the scenario details' `worker_count`.

        Returns:
            The number of worker rows
        """
        return len(self.workers)

    @computed_field
    @property
    def worker_call_count(self) -> int:
        """
        The unit's worker calls together.

        Returns:
            The workers' calls summed
        """
        return sum(worker.call_count for worker in self.workers)

    @computed_field
    @property
    def worker_time_ms(self) -> float:
        """
        The unit's worker time together.

        Returns:
            The workers' time summed
        """
        return sum(worker.total_time_ms for worker in self.workers)

    @computed_field
    @property
    def algo_time_ms(self) -> Optional[float]:
        """
        The algo path's own time: the workers and the decision logic.

        Returns:
            The worker time and the decision time; None where the decisions were not timed
        """
        if self.decision_total_time_ms is None:
            return None
        return self.worker_time_ms + self.decision_total_time_ms

    @computed_field
    @property
    def algo_avg_per_tick_ms(self) -> Optional[float]:
        """
        The algo path's own time per tick processed.

        Returns:
            The algo time over the ticks; 0.0 without a tick, None where it is not timed
        """
        if self.algo_time_ms is None:
            return None
        return self.algo_time_ms / self.ticks_processed if self.ticks_processed > 0 else 0.0

    @computed_field
    @property
    def algo_avg_per_pass_ms(self) -> Optional[float]:
        """
        The algo path's own time per pass: the algo's passes and the heartbeat passes, each of
        which runs it once (#460) — a slice of ticks that arrived in one millisecond is one pass.

        Returns:
            The algo time over the passes; 0.0 without a pass, None where it is not timed or the
            record was written before contract 57
        """
        if self.algo_time_ms is None or self.algo_passes is None:
            return None
        passes = self.algo_passes + (self.ghost_passes or 0)
        return self.algo_time_ms / passes if passes > 0 else 0.0

    @computed_field
    @property
    def non_flat_signals(self) -> Optional[int]:
        """
        The decisions that asked to buy or sell.

        Returns:
            The buy and the sell signals together; None where they were not counted
        """
        if self.buy_signals is None or self.sell_signals is None:
            return None
        return self.buy_signals + self.sell_signals


class DecisionTotals(ServedModel):
    """
    The decision logic's figures over the units that tracked their decisions (#557).

    The time is the units' times added up; the mean decision is rebuilt from it, and the mean of
    the units' own means — every unit weighing the same — stands beside it.
    """
    total_ticks: int = 0
    total_decisions: int = 0
    total_non_flat_signals: int = 0
    decision_total_time_ms: float = 0.0
    decision_avg_time_ms: float = 0.0           # total time over the decisions; 0.0 without one
    decision_unit_mean_time_ms: float = 0.0     # mean of the units' means; 0.0 without a unit


class WorkerDecisionBottlenecks(ServedModel):
    """
    The slowest performers over the units that tracked their decisions (#557) — measurements,
    each null where nothing qualifies; whether one deserves a warning is a validator's verdict.

    The slowest unit by its algo time per tick, and the slowest worker and decision logic by the
    mean of their per-unit mean call times, each counted only above zero and the first among
    equals; the slowest worker's worst unit beside it. The worst parallel unit is the one whose
    parallel workers saved the least time — the first among equals, and possibly below zero.
    """
    slowest_algo_unit: Optional[str] = None
    slowest_algo_unit_avg_per_tick_ms: Optional[float] = None
    slowest_algo_unit_time_ms: Optional[float] = None
    slowest_worker: Optional[str] = None
    slowest_worker_mean_ms: Optional[float] = None
    slowest_worker_worst_unit: Optional[str] = None
    slowest_worker_worst_unit_ms: Optional[float] = None
    slowest_decision_logic: Optional[str] = None
    slowest_decision_logic_mean_ms: Optional[float] = None
    worst_parallel_unit: Optional[str] = None
    worst_parallel_time_saved_ms: Optional[float] = None


class WorkerDecisionReport(RunScopedReport):
    """
    Per-unit worker + decision stats (#398, unified): one row per scenario/session, plus the
    per-worker timing totals rolled up across units, the decision logic's totals and the slowest
    performers — the last two over the units that tracked their decisions. The
    coordination-overhead % breakdown (worker / decision / coordination split) is
    profiling-derived and stays with the Profiling section — it is NOT part of this report.
    """
    units: list[WorkerDecisionUnitRow]
    worker_totals: list[WorkerStatRow] = []     # per-worker timing summed across units
    # Null where no unit tracked its decisions — and on a record written before contract 52
    decision_totals: Optional[DecisionTotals] = None
    bottlenecks: Optional[WorkerDecisionBottlenecks] = None


class ProfilingOperationRow(ServedModel):
    """One event-loop operation's timing within a unit (#399)."""
    operation: str
    total_time_ms: float = 0.0
    avg_time_ms: float = 0.0
    call_count: int = 0
    pct: float = 0.0            # share of the unit's total_per_tick time


class InterTickStatsRow(ServedModel):
    """Inter-tick interval distribution for a unit (#399) — market-side time between ticks."""
    min_ms: float = 0.0
    p5_ms: float = 0.0
    median_ms: float = 0.0
    mean_ms: float = 0.0
    p95_ms: float = 0.0
    max_ms: float = 0.0
    interval_count: int = 0
    gaps_removed: int = 0
    threshold_s: float = 0.0


class ClippingRow(ServedModel):
    """Tick-clipping (budget filter) stats for a unit (#399) — sim-only."""
    ticks_total: int = 0
    ticks_kept: int = 0
    ticks_clipped: int = 0
    clipping_rate_pct: float = 0.0
    budget_ms: float = 0.0


class ProfilingUnitRow(ServedModel):
    """Per-unit event-loop profiling (#399, sim-only): operation timing + inter-tick + clipping."""
    name: str
    symbol: str
    total_ticks: int = 0
    avg_per_tick_ms: float = 0.0
    total_ms: float = 0.0                   # total_per_tick across all operations
    # The instants the algo computed in, one pass each (#460): how many, their time, and the time
    # of one — what a processing budget is held to. Null on a record written before contract 57;
    # the average also where the algo never computed
    algo_passes: Optional[int] = None
    algo_pass_ms: Optional[float] = None
    avg_per_algo_pass_ms: Optional[float] = None
    bottleneck_operation: str = ''          # the highest-share operation
    bottleneck_pct: float = 0.0
    operations: list[ProfilingOperationRow] = []
    inter_tick: InterTickStatsRow | None = None
    clipping: ClippingRow | None = None


class WarmupPhaseRow(ServedModel):
    """One warmup phase (#399, run-level)."""
    name: str
    duration_s: float = 0.0
    # Share of the whole warmup; 0.0 when it took no time, null on a record written before
    # contract 52
    pct: Optional[float] = None


class WorkerDecisionBreakdownRow(ServedModel):
    """
    Where one unit's `worker_decision` operation time went (#399): its workers, its decision
    logic, and the coordination between them — the profiled total less the two, never below 0.

    Built where both tracking layers measured the unit: the operation's total from the event-loop
    profiling, the workers' and the decision's time from the worker/decision statistics. The
    shares are of that total; whether the coordination share is too high is a validator's verdict.
    """
    name: str
    total_time_ms: float = 0.0
    total_ticks: int = 0
    worker_execution_ms: float = 0.0
    decision_logic_ms: float = 0.0          # 0.0 where the unit did not track its decisions
    coordination_overhead_ms: float = 0.0
    worker_execution_pct: float = 0.0
    decision_logic_pct: float = 0.0
    coordination_overhead_pct: float = 0.0


class ProfilingBottleneckRow(ServedModel):
    """Cross-scenario bottleneck frequency for one operation (#399)."""
    operation: str
    scenario_count: int = 0     # in how many scenarios this op was the bottleneck
    total_scenarios: int = 0
    pct: float = 0.0
    status: str = ''            # display class only: 'expected' (hot path) | 'infra' | 'none'


class ProfilingAggregate(ServedModel):
    """Run-level profiling roll-up (#399) — composed from the unit rows by the aggregator."""
    scenarios: int = 0
    total_ticks: int = 0
    total_time_s: float = 0.0
    avg_per_tick_ms: float = 0.0
    # The units' algo passes and the time of one, from their summed time (#460). Null on a
    # record written before contract 57; the average also where no algo computed
    total_algo_passes: Optional[int] = None
    avg_per_algo_pass_ms: Optional[float] = None
    most_common_bottleneck: str = ''
    most_common_bottleneck_pct: float = 0.0
    p5_min_ms: float = 0.0      # P5 range across scenarios
    p5_max_ms: float = 0.0
    # The P95 of the units' time per algo pass (#460) — per tick on a record written before
    # contract 57, as it was computed then
    p95_processing_ms: float = 0.0
    suggested_budget_ms: float = 0.0    # P95 + 10% margin
    budget_active: bool = False
    # How many scenarios took longer per algo pass than their own fastest 5% of tick intervals.
    # A COUNT, not a verdict — whether that warrants a warning is decided by PostRunValidator
    # (_check_budget). The console reads it only to know whether a budget hint is worth showing.
    scenarios_over_p5: int = 0
    # Clipping roll-up (only meaningful when budget_active)
    clipping_total_ticks: int = 0
    clipping_total_kept: int = 0
    clipping_total_clipped: int = 0
    clipping_budgets: list[float] = []          # distinct budget values across scenarios
    avg_operation_times: list[ProfilingOperationRow] = []   # per op, cross-scenario avg (avg_time_ms)
    bottlenecks: list[ProfilingBottleneckRow] = []
    # The profiled units' summed operation time: its mean, and the slowest unit with its time and
    # how far above that mean it lies. Null where no unit was profiled, the deviation also where
    # the mean is not above zero — and all four on a record written before contract 52
    profiled_unit_mean_ms: Optional[float] = None
    slowest_profiled_unit: Optional[str] = None
    slowest_profiled_unit_ms: Optional[float] = None
    slowest_profiled_unit_deviation_pct: Optional[float] = None

    @computed_field
    @property
    def clipping_budget_count(self) -> int:
        """
        How many distinct tick budgets the units ran with.

        Returns:
            The number of distinct budgets
        """
        return len(self.clipping_budgets)

    @computed_field
    @property
    def clipping_rate_pct(self) -> float:
        """
        The share of the clipping total the budget clipped.

        Returns:
            The clipped ticks over the clipping total in percent; 0.0 without a clipping total
        """
        if self.clipping_total_ticks <= 0:
            return 0.0
        return self.clipping_total_clipped / self.clipping_total_ticks * 100


class ProfilingReport(RunScopedReport):
    """
    Per-unit event-loop profiling + run-level roll-up + warmup (#399, **sim-only**). Closes the
    #398 residual: the `worker_decision` operation Total now lives here, so the worker/decision
    breakdown reads it from the model instead of the profiling map.
    """
    units: list[ProfilingUnitRow]
    aggregate: ProfilingAggregate = ProfilingAggregate()
    warmup_phases: list[WarmupPhaseRow] = []
    # One row per unit both tracking layers measured, in the profiling's unit order; null on a
    # record written before contract 52
    worker_decision_breakdowns: Optional[list[WorkerDecisionBreakdownRow]] = None
    # What makes one row of each list unique (§49)
    keys: dict[str, list[str]] = {
        'units': ['name'], 'warmup_phases': ['name'], 'worker_decision_breakdowns': ['name']}

    # The whole warmup and its slowest phase are computed fields over `warmup_phases`, so a
    # record written before they existed answers them too (#557)
    @computed_field
    @property
    def warmup_total_s(self) -> float:
        """
        The whole warmup.

        Returns:
            The phases' durations summed
        """
        return sum(phase.duration_s for phase in self.warmup_phases)

    def _slowest_phase(self) -> Optional[WarmupPhaseRow]:
        """
        The slowest warmup phase — the first among equals.

        Returns:
            The phase; None without one
        """
        return max(self.warmup_phases, key=lambda phase: phase.duration_s, default=None)

    @computed_field
    @property
    def warmup_slowest_phase(self) -> Optional[str]:
        """
        The slowest warmup phase's name.

        Returns:
            The name; None without a phase
        """
        slowest = self._slowest_phase()
        return slowest.name if slowest else None

    @computed_field
    @property
    def warmup_slowest_s(self) -> Optional[float]:
        """
        The slowest warmup phase's duration.

        Returns:
            The duration; None without a phase
        """
        slowest = self._slowest_phase()
        return slowest.duration_s if slowest else None

    @computed_field
    @property
    def warmup_slowest_pct(self) -> Optional[float]:
        """
        The slowest warmup phase's share of the whole warmup.

        Returns:
            The share in percent; 0.0 when the warmup took no time, None without a phase
        """
        slowest = self._slowest_phase()
        if slowest is None:
            return None
        total = self.warmup_total_s
        return (slowest.duration_s / total * 100) if total > 0 else 0.0


class BrokerSymbolRow(ServedModel):
    """Static symbol specification (one row of the TRADED SYMBOLS table)."""
    symbol: str
    volume_min: float = 0.0
    volume_max: float = 0.0
    volume_step: float = 0.0
    contract_size: int = 0
    tick_size: float = 0.0
    base_currency: str = ''
    quote_currency: str = ''
    swap_long: float = 0.0
    """
    The overnight rate a long position pays or earns past rollover. Its unit is the broker's swap
    mode, which this row does not name, so it is no amount of money. 0.0 where the venue charges no
    swap.
    """

    swap_short: float = 0.0
    """
    The overnight rate a short position pays or earns past rollover. Its unit is the broker's swap
    mode, which this row does not name, so it is no amount of money. 0.0 where the venue charges no
    swap.
    """


class BrokerInfoRow(ServedModel):
    """One broker's static configuration plus its scenario list and traded symbols."""
    broker_type: str
    market_type: str = ''
    company: str = ''
    server: str = ''
    trade_mode: str = ''
    leverage: int = 0
    margin_mode: str = ''
    margin_call_level: float = 0.0
    stopout_level: float = 0.0
    hedging_allowed: bool = False
    config_hash: str = ''
    # Where the run froze the broker configuration it traded with (#547) — the run-config store
    # id of the whole configuration, of which `config_hash` digests the symbol specs and the fee
    # structure (the detected tier's rates where a live session applied them). A session and a
    # backtest freeze it alike. Empty on a run recorded before its pipeline froze it, and where
    # the store could not be written.
    broker_config_id: str = ''
    scenarios: list[str] = []
    symbols: list[BrokerSymbolRow] = []
    # Where the venue reports a fill's fee, as the broker's adapter declares it (#631) — a fact
    # of the venue, the same in a backtest and a session. Null on a record from before contract 44
    fee_report: Optional[FeeReport] = None
    # Whether this run's fills should carry the venue's own fee: the executor's answer in a
    # session — false in a dry run, whose fills are simulated — and false in a backtest, which
    # has no venue. Null on an older record, and where a session never built its executor
    venue_fee_expected: Optional[bool] = None
    # How the venue decides its resting orders, as the broker's adapter declares it (#605): the
    # price that fires a stop, and what proves a resting limit filled. The backtest and a dry run
    # fill by it, so it is what a backtest's stops and limits were simulated on. Null on a record
    # from before contract 68
    stop_trigger_basis: Optional[StopTriggerBasis] = None
    limit_fill_evidence: Optional[LimitFillEvidence] = None

    @computed_field
    @property
    def scenario_count(self) -> int:
        """
        How many scenarios traded with the broker.

        Returns:
            The number of scenarios
        """
        return len(self.scenarios)


class BrokerReport(RunScopedReport):
    """
    Broker configuration view: one unit per broker, each with its scenario list and
    per-symbol specs. Unified — sim builds one unit per broker from the batch, the live
    session one unit for its own broker + traded symbol (no scenario grid).
    """
    units: list[BrokerInfoRow]
    # One unit per broker (§49).
    key: list[str] = ['broker_type']



class ColdStartOrderRow(BaseModel):
    """
    One resting order the boot step rebuilt into the session's shadow (#355 / #493).

    Args:
        order_id: Internal id, recovered from the client key's counter
        client_order_id: The wire key the venue echoed back
        broker_ref: The venue's own reference
        direction: LONG / SHORT
        order_type: LIMIT / STOP / STOP_LIMIT
        lots: The size the order was placed with
        filled_lots: How much the venue had already executed at boot
        price: The resting price
    """
    order_id: str
    client_order_id: str = ''
    broker_ref: str = ''
    direction: str = ''
    order_type: str = ''
    lots: float = 0.0
    filled_lots: float = 0.0
    price: Optional[float] = None


class ColdStartSkippedRow(BaseModel):
    """
    One resting order at the venue the boot step left alone, and why (#493).

    Args:
        reason: foreign_key / unknown_session / in_flight / other_symbol
        client_order_id: The key it carried, when it carried one
        broker_ref: The venue's own reference
        symbol: The instrument — may differ from the session's
        order_type: What the venue reported
        lots: Order size
        price: The resting price
        key_is_ours: Whether its key names a session this bot has used; None when it carries
            no key of our shape. Recorded because `reason` cannot answer it — an
            `other_symbol` order may be our own or a stranger's
    """
    reason: str
    client_order_id: str = ''
    broker_ref: str = ''
    symbol: str = ''
    order_type: str = ''
    lots: float = 0.0
    price: Optional[float] = None
    key_is_ours: Optional[bool] = None


class ColdStartPositionRow(BaseModel):
    """
    One position the session read back from its own carry-over (#355).

    The entry price is REMEMBERED, not synthesised — which is why this row exists at all: a
    reader has to be able to tell a position this session opened from one it inherited, since
    the entry fee was charged to the run before it.

    Args:
        position_id: Internal position id, as minted when it was opened
        direction: LONG / SHORT
        lots: Currently open size
        entry_price: The remembered entry price
        entry_time: Entry time, ISO-8601 UTC
        status: OPEN / PARTIALLY_CLOSED
    """
    position_id: str
    direction: str = ''
    lots: float = 0.0
    entry_price: float = 0.0
    entry_time: str = ''
    status: str = ''


class ColdStartBootFillRow(BaseModel):
    """
    One closed order of ours with a fill that the start's boot read found, and how it was filed (#652).

    Args:
        client_order_id: The wire key it was sent under
        broker_ref: The venue's reference
        symbol: Its instrument
        direction: LONG (a buy) / SHORT (a sell)
        lots: The size it was sent with
        filled_lots: What of it the venue executed
        closed_at: When the venue closed it, ISO-8601 UTC; '' where the venue reported none
        fill_class: accounted_for / unbooked_entry / unbooked_close / unclear / in_flight — what the
            read FOUND; a fill the start booked keeps its class
        reason: Why it was filed so, in a few words; for an entry the start did not book, also why not
        average_fill_price: The venue's average execution price; None where it reported none
        reported_fee: The venue's total fee for what it executed, in the quote currency; None where it
            reported none
        booked_position_id: The position the start booked the fill as, from the venue's execution
            (#652-B) — what the start DID; None for a fill it did not book. A booked fill holds no entries
        adopted_order_id: The order id the start adopted an order in flight under, to follow it to its
            end (#652-D) — what the start DID; None for an entry it did not adopt
    """
    client_order_id: str = ''
    broker_ref: str = ''
    symbol: str = ''
    direction: str = ''
    lots: float = 0.0
    filled_lots: float = 0.0
    closed_at: str = ''
    fill_class: str = ''
    reason: str = ''
    average_fill_price: Optional[float] = None
    reported_fee: Optional[float] = None
    booked_position_id: Optional[str] = None
    adopted_order_id: Optional[str] = None


class ColdStartReport(RunScopedReport):
    """
    What the session found at boot, and what was decided about it (#355 / #493).

    Live-only. Present whenever the boot step ran and the venue reported anything; absent for
    a simulation, a dry run (which cannot query the venue) and a Field Study (excluded).

    The record exists because of the rule that no case may disappear through a yes: the
    situation is filed whether the algo accounted for it or not, so "the algo said it was
    fine" can never look the same as "nothing was found" thirty restarts later.

    Args:
        symbol: The instrument this session traded
        applied: Whether the boot went on to APPLY what this report lists. False for a boot
            that refused to start — the rows then describe what WOULD have been adopted and
            restored, and a reader who is not told that reads a session that never traded as
            one that inherited a book
        skipped_reasons: The distinct reasons in `skipped`, derived once here so no renderer
            has to aggregate (a renderer formats; it does not compute)
        adopted: Resting orders rebuilt into the shadow
        skipped: Resting orders left alone, each with its reason
        restored_positions: The book read back from the carry-over
        book_shortfall: How much the restored book claimed beyond what the account held
        adoption_mode: The resolved policy ('auto' / 'operator_confirm')
        attended: Whether a human declared they were watching the start
        carry_over_present: Whether a carry-over document was found
        carry_over_saved_at: When it was written, ISO-8601 UTC (provenance)
        decision_logic_class: The decision logic that was asked, empty when none was
        decision_logic_accounted_for: What it answered; None when it was not asked or answered
            wrongly
        decision_logic_note: Its reason, in its own words
        boot_read_done: Whether the start read the venue's closed orders since the carry-over (#652)
            — False for a first start and at margin
        boot_read_written_at: The write its book was measured against, ISO-8601 UTC; '' unread
        boot_read_from: Where the read began, ISO-8601 UTC; '' unread
        boot_read_to: Where it ended, ISO-8601 UTC; '' unread
        boot_read_complete: Whether it reached the end of its range; None unread
        boot_read_incomplete_reason: Why not, in a few words; '' when it did or was not made
        boot_fills: Every closed order of ours with a fill inside the range, each filed
    """
    symbol: str = ''
    applied: bool = False
    skipped_reasons: list[str] = []
    adopted: list[ColdStartOrderRow] = []
    skipped: list[ColdStartSkippedRow] = []
    restored_positions: list[ColdStartPositionRow] = []
    book_shortfall: float = 0.0
    adoption_mode: str = ''
    attended: bool = False
    carry_over_present: bool = False
    carry_over_saved_at: str = ''
    decision_logic_class: str = ''
    decision_logic_accounted_for: Optional[bool] = None
    decision_logic_note: str = ''
    boot_read_done: bool = False
    boot_read_written_at: str = ''
    boot_read_from: str = ''
    boot_read_to: str = ''
    boot_read_complete: Optional[bool] = None
    boot_read_incomplete_reason: str = ''
    boot_fills: list[ColdStartBootFillRow] = []

    @computed_field
    @property
    def adopted_count(self) -> int:
        """
        How many resting orders the boot adopted, or would have.

        Returns:
            The number of adopted rows
        """
        return len(self.adopted)

    @computed_field
    @property
    def boot_fill_count(self) -> int:
        """
        How many closed orders of ours with a fill the boot read found (#652).

        Returns:
            The number of boot fill rows
        """
        return len(self.boot_fills)

    @computed_field
    @property
    def restored_count(self) -> int:
        """
        How many positions the boot restored, or would have.

        Returns:
            The number of restored rows
        """
        return len(self.restored_positions)

    @computed_field
    @property
    def skipped_count(self) -> int:
        """
        How many orders the boot left alone.

        Returns:
            The number of skipped rows
        """
        return len(self.skipped)


class SafetyLimits(BaseModel):
    """
    What the circuit breaker was ARMED with for this session (#356 / #314).

    Carried so a drawdown figure can be read against the threshold it was measured for. A
    report showing "worst drawdown 8 %" without saying whether the limit was 5 % or 30 %
    describes an incident or a quiet session and the reader cannot tell which.

    Args:
        min_floor: The account-value floor below which new entries are blocked, 0 = off
        min_floor_key: Which config key the profile wrote it under — `min_equity` on spot,
            `min_balance` on margin. Since #356 both denominate the SAME quantity, the
            account value, and the account model only decides the spelling; naming the key
            here is what keeps that from reading as two different limits
        max_drawdown_pct: Soft block threshold as a share of the baseline, 0 = off
        max_drawdown_abs: Soft block threshold as an amount, 0 = off
        max_daily_loss_abs: Daily loss limit as an amount, 0 = off
        max_daily_loss_pct: Daily loss limit as a share of the day's baseline, 0 = off
        baseline_mode: The CONFIGURED denominator — 'fixed' or 'high_water_mark'. May
            differ from the baseline record's own `kind`: a restored record keeps its kind
            and governs the session, and the two fields side by side are what show it
        persist_baseline: Whether the baseline was allowed to survive a restart
        emergency_flatten_enabled: Whether the HARD stop was armed at all
        max_drawdown_pct_hard: Hard stop threshold as a share of the baseline, 0 = off
        max_drawdown_abs_hard: Hard stop threshold as an amount, 0 = off
        spot_liquidate_to_quote: Whether the hard stop was allowed to SELL a spot holding
    """
    min_floor: float = 0.0
    min_floor_key: str = ''
    max_drawdown_pct: float = 0.0
    max_drawdown_abs: float = 0.0
    max_daily_loss_abs: float = 0.0
    max_daily_loss_pct: float = 0.0
    baseline_mode: str = ''
    persist_baseline: bool = True
    emergency_flatten_enabled: bool = False
    max_drawdown_pct_hard: float = 0.0
    max_drawdown_abs_hard: float = 0.0
    spot_liquidate_to_quote: bool = False


class SafetyDayRow(BaseModel):
    """
    One trading day, its own denominator, and the worst loss measured against it.

    Args:
        day: The trading day, YYYY-MM-DD — the date it opened, in the anchor's timezone
        baseline: The DAY_START record, so this row's percentage names its denominator
        baseline_value: That record's value, 0.0 when the day never took one
        worst_loss_abs: The deepest drop below it during the day
        worst_loss_pct: The same drop as a share of it. One instant, not two — a day-start
            baseline does not move inside its own day
        worst_loss_at: When that low was seen, ISO-8601 UTC
        limit_hit: Whether a DAILY limit fired on this day. A day can trip its own limit
            while the session drawdown stays well inside its threshold, which is the entire
            reason a daily limit exists beside a session one
    """
    day: str
    baseline: Optional[RiskBaseline] = None
    baseline_value: float = 0.0
    worst_loss_abs: float = 0.0
    worst_loss_pct: float = 0.0
    worst_loss_at: str = ''
    limit_hit: bool = False


class EntryHoldRow(BaseModel):
    """
    One time the session held its entries (#499): it managed and closed what was its own and opened
    nothing new, from its start to its end.

    A reason can hold twice in one session — lifted, and found again — so a row is its reason and
    its start together. Both instants are on the session's clock, which begins with its first
    market data; what the start found before then is dated by nothing rather than by a wall-clock
    reading a replay could never repeat.

    Args:
        reason: Why the entries were held
        held_at: When the hold began, ISO-8601 UTC; None — from the session's start, before its
            clock began
        detail: What held them, as the operator was told
        lifted_at: When it ended, ISO-8601 UTC; None while it stood at the end, and for a hold
            lifted at the start
        lifted_by: How it ended; None — still held when the session ended
    """
    reason: EntryHoldReason
    held_at: Optional[str] = None
    detail: str = ''
    lifted_at: Optional[str] = None
    lifted_by: Optional[EntryHoldLift] = None


class SafetyReport(RunScopedReport):
    """
    The risk denominator this session ran against, and how far it moved (#356 / #314).

    Live-only, and present whenever a baseline was taken — including a session that ran with
    the limits switched OFF. That case is deliberately not skipped: a session measuring its
    drawdown without acting on it is what says what WOULD have fired, which is the record a
    parity proof wants before anything is armed.

    Every figure here names its denominator. Four quantities in this codebase are called
    "initial" and none of them records when or at what price it was taken, so a bare "−12 %"
    could not be traced to the number that produced it. The baseline record travels whole —
    its kind, its stamp, its origin, and on spot the price and holdings it can be re-derived
    from — rather than as a copied float.

    The session extremes are RUNNING MAXIMA, not the value at the end. A session that
    touched 18 % at hour three and recovered would otherwise be indistinguishable from one
    that never moved, and over thirty unattended days that is the difference that matters.

    Args:
        symbol: The instrument this session traded
        enabled: Whether the circuit breaker was switched on
        baseline: The session denominator as the record that describes itself. None when
            none was ever taken — a session that saw no valuable tick
        baseline_value: That record's value, 0.0 when there is none. Repeated flat so a
            consumer reading only the top level has the denominator
        baseline_restored: Whether it came back from the previous session rather than being
            struck by this one. The whole point of #356, and one boolean away from invisible
        final_value: The last account value the breaker checked
        worst_drawdown_abs: The deepest drop below the baseline, in account currency
        worst_drawdown_abs_at: When that low was seen, ISO-8601 UTC
        worst_drawdown_pct: The deepest drop as a SHARE of the baseline — a separate
            instant, because a high-water-mark baseline moves and then the largest amount
            and the largest share are two different moments. With a fixed baseline they
            coincide
        worst_drawdown_pct_at: When THAT low was seen, ISO-8601 UTC
        soft_limit_used_pct: How much of the configured soft drawdown limit the worst
            excursion consumed, as a percentage — 100 means it fired. None when no soft
            drawdown limit was configured, which is not the same as 0
        hard_limit_used_pct: The same measure against the HARD threshold. None when the
            hard stop was not armed
        block_count: How often the soft block ENGAGED — transitions, not ticks spent blocked
        blocked_at_end: Whether new entries were still blocked when the session ended
        reason_at_end: The breaker's reason at that moment, empty when it was not blocked
        limits: What was armed
        days: One row per trading day the session ran through
        days_limit_hit: How many of those days tripped a daily limit
        worst_day: The trading day of the deepest daily loss, empty when no day took a
            baseline. Derived here rather than in a renderer: thirty rows do not belong on
            a console, and a renderer that picks the maximum out of them has built its own
            aggregate, which is how two surfaces come to disagree about the same figure
        worst_day_loss_abs: That day's loss, in account currency
        worst_day_loss_pct: That day's loss as a share of ITS OWN day-start baseline
        flatten_fired: Whether the HARD stop tripped
        flatten_reason: What tripped it, with its numbers
        flatten_outcome: How the hard stop ended — complete, holdings_kept or unconfirmed.
            None when it never fired, which a reader must be able to tell apart from every
            outcome it can have
        flatten_unconfirmed: Positions whose close was sent and not confirmed. These are at
            the venue and nobody has confirmed otherwise
        flatten_kept: Spot holdings the hard stop kept on purpose (spot_liquidate_to_quote
            off): open at the venue by decision, not by failure
        entry_holds: Every time the session held its entries (#499), in the order they began
        entry_holds_key: What makes one of those rows unique
    """
    symbol: str = ''
    enabled: bool = False
    baseline: Optional[RiskBaseline] = None
    baseline_value: float = 0.0
    baseline_restored: bool = False
    final_value: float = 0.0
    worst_drawdown_abs: float = 0.0
    worst_drawdown_abs_at: str = ''
    worst_drawdown_pct: float = 0.0
    worst_drawdown_pct_at: str = ''
    soft_limit_used_pct: Optional[float] = None
    hard_limit_used_pct: Optional[float] = None
    block_count: int = 0
    blocked_at_end: bool = False
    reason_at_end: str = ''
    limits: SafetyLimits = SafetyLimits()
    days: list[SafetyDayRow] = []
    days_limit_hit: int = 0
    worst_day: str = ''
    worst_day_loss_abs: float = 0.0
    worst_day_loss_pct: float = 0.0
    flatten_fired: bool = False
    flatten_reason: str = ''
    flatten_outcome: Optional[FlattenOutcome] = None
    flatten_unconfirmed: list[str] = []
    flatten_kept: list[str] = []
    entry_holds: list[EntryHoldRow] = []
    entry_holds_key: list[str] = ['reason', 'held_at']

    @computed_field
    @property
    def day_count(self) -> int:
        """
        How many trading days the session measured against its daily limit.

        Returns:
            The number of day rows
        """
        return len(self.days)

    @computed_field
    @property
    def entry_hold_count(self) -> int:
        """
        How often the session held its entries.

        Returns:
            The number of entry-hold rows
        """
        return len(self.entry_holds)

    @computed_field
    @property
    def entries_held_at_end(self) -> bool:
        """
        Whether a hold still stood when the session ended.

        Returns:
            True when any row was never lifted
        """
        return any(row.lifted_by is None for row in self.entry_holds)


class SignalUsageRow(ServedModel):
    """
    One scenario's use of a signal source: its window (archive plane) plus what the
    strategy actually decided on in that window (runtime plane, #433 Part C).

    The two planes answer different questions and can disagree legitimately — an archive
    gap shorter than max_staleness_minutes produces zero stale ticks.
    """
    scenario: str
    symbol: str = ''
    window_start: str = ''          # ISO-8601 UTC — the scenario window, or the session span
    window_end: str = ''            # ISO-8601 UTC ('' when the scenario ends on max_ticks)
    coverage_ratio: Optional[float] = None   # share of the window not swallowed by an
    #                                          archive gap; None = no archive to measure
    #                                          against (a live feed). NOT 1.0 — a default
    #                                          of "fully covered" would assert coverage for
    #                                          something that was never measurable.
    fresh_ticks: int = 0
    stale_ticks: int = 0
    blind_ticks: int = 0            # nothing resolvable — NOT an archive gap (that is stale)
    fresh_ratio: float = 0.0        # fresh / total ticks; 0.0 when the run processed none
    # How often this unit's resolution gate held a snapshot's visibility instant back
    # because the producer's availability stamp stepped BACKWARDS, and the largest step it
    # absorbed. A property of the SERIES this unit ordered, which is why it sits here and
    # not on the source row: in simulation every scenario builds its own provider over its
    # own window-trimmed slice, so a source-level number could not say WHICH window met the
    # correction. Derived from our own gate rather than read from the producer's counter
    # (§41), so simulation and live report the same number over the same archive.
    availability_clamps: int = 0
    max_clamp_correction_ms: float = 0.0


class SignalSourceRow(ServedModel):
    """
    One signal source: its archive provenance + measured cadence, plus one usage row per
    scenario bound to it. Empty provenance means UNKNOWN, never a positive assertion; a
    source carrying several values renders as 'mixed'.
    """
    source: str
    series_kind: str = 'archive'            # 'archive' (analysable for continuity) or
    #                                         'feed' (received live — no archive plane at
    #                                         all)
    # Whether the producer's output was real or generated — its envelope's `data_origin`, named
    # apart here because a data ORIGIN is whose data it is (`data_origin_class`)
    data_nature: str = ''                   # 'live' / 'synthetic' / 'mixed' / '' = unknown
    config_fingerprint: str = ''            # producer input-config hash; '' = pre-contract
    prompt_version: str = ''                # producer prompt generation; 'mixed' means the
    #                                         run spans a prompt change — more than one series,
    #                                         and scores are not comparable across the boundary.
    #                                         The archive spans v1/v2/v3/v4 from 2026-08-23 on.
    #                                         '' = not recorded (archive projection omits it)
    cadence_seconds: float = 0.0            # measured median snapshot distance
    snapshot_count: int = 0
    archive_start: str = ''                 # ISO-8601 UTC
    archive_end: str = ''                   # ISO-8601 UTC
    gap_counts: dict[str, int] = {}         # category → count; EMPTY means not measured,
    #                                         which for a feed means not measurable. A
    #                                         renderer must not print it as 'no gaps'.
    sequence: str = ''                      # stream position verdict, '' when unstated
    trigger_reasons: dict[str, int] = {}    # scheduled / boot / breaking / manual / external
    trigger_unknown: int = 0                # envelopes with no reason (producer pre-contract)
    usages: list[SignalUsageRow] = []

    @computed_field
    @property
    def usage_count(self) -> int:
        """
        How many worker usages read the source.

        Returns:
            The number of usage rows
        """
        return len(self.usages)


class SignalReport(RunScopedReport):
    """
    Signal configuration view (#433): one unit per signal source, each with its archive
    provenance and the scenarios consuming it. Unified — both pipelines build it from the
    same shared data preparation, so sim batch and mock session render identically.
    """
    units: list[SignalSourceRow]


class FeedStabilityEpisodeRow(ServedModel):
    """
    One observed outage span of a data source (#451).

    The span is what the run experienced, never what a stress window planned. An empty
    `stale_to` means the source never recovered — the run ended inside the outage.
    """
    unit: str = ''
    symbol: str = ''
    stale_from: str = ''            # ISO-8601 UTC
    stale_to: str = ''              # ISO-8601 UTC ('' = never recovered)
    duration_seconds: float = 0.0   # measured (live: wall axis, sim: canonical axis)
    disturbance_origin: DisturbanceOrigin = DisturbanceOrigin.LIVE_REAL
    label: str = ''                 # the stress event's label ('' for a real outage)


class FeedStabilitySourceRow(ServedModel):
    """
    One data source's stability over the run: its episodes plus the per-tick counters
    of its domain (#451).

    The counters answer "how much of the run was decided on degraded data", the episodes
    answer "when and how often" — a ratio alone cannot separate one long outage from
    forty short ones.
    """
    source: str
    domain: str = 'tick'            # 'tick' (market data) | 'signal' (a SIGNAL source)
    stale_seconds: float = 0.0      # summed episode duration
    episode_count: int = 0
    disturbance_origins: list[DisturbanceOrigin] = []   # distinct, across the episodes
    fresh_ticks: int = 0
    stale_ticks: int = 0
    blind_ticks: int = 0            # signal domain only (nothing resolvable)
    episodes: list[FeedStabilityEpisodeRow] = []

    @computed_field
    @property
    def fresh_tick_pct(self) -> Optional[float]:
        """
        The share of the source's counted ticks that were fresh.

        Returns:
            In percent of fresh, stale and blind together; None where no tick was counted
        """
        total = self.fresh_ticks + self.stale_ticks + self.blind_ticks
        return (self.fresh_ticks / total * 100) if total else None


class FeedStabilityReport(RunScopedReport):
    """
    Feed stability view (#451): one row per source across BOTH staleness domains —
    the tick stream (#436) and every SIGNAL source (#434) — in both pipelines.

    Live-real and stress-injected disturbances travel the same path and differ only by
    the origin column; the report states the facts, any verdict stays in a validator.
    """
    units: list[FeedStabilitySourceRow]
    episode_count: int = 0
    stale_seconds: float = 0.0
    stress_injected_count: int = 0
    source_count: int = 0


class WarningTier(StrEnum):
    """
    Which CHANNEL produced a warning row — the tier IS the origin question, answered once.

    Named for what the value means rather than for its severity: 'major' / 'minor' read like
    a severity and are not one. The VALUES stay as they are because they are the wire contract
    the API and FiniexViewer already consume; only the names are ours to make honest.
    """
    VALIDATOR_PRODUCED = 'major'    # Tier 1 — a check decided it, so check/domain are filled
    LOGGER_PRODUCED = 'minor'       # Tier 2 — the log pot: an observation nobody adjudicated


class WarningRow(ServedModel):
    """One warning notice (#395). See docs/architecture/warnings_errors_tiers.md."""
    tier: WarningTier = WarningTier.VALIDATOR_PRODUCED
    scope: str = 'run'              # 'run' (batch-global) | unit name (per-scenario / session)
    message: str = ''
    # Origin — WHICH ASSERTION decided this. `check` is its stable id, `domain` its area. Both
    # are empty on a LOGGER_PRODUCED row: no assertion decided it, and the channel is already
    # named by `tier` — putting it here too would be the same value in two fields.
    check: str = ''
    domain: str = ''


class LogEntryRow(ServedModel):
    """
    One entry from a logger's pot, with the fields the record carries.

    The buffered `LogRecord` reaches DERIVE intact; reducing it to its message here would make
    level, time and scope unreachable for every surface behind this model — console, artifact
    and API alike (#391). The two times are §9's pair: `observed_at` is when we recorded it,
    `event_time` is the run's own clock, absent when none was attached.
    """
    level: str
    observed_at: datetime
    scope: str = ''
    message: str = ''
    event_time: Optional[datetime] = None


class UnitErrorRow(ServedModel):
    """Per-unit error record (#395): the villain + validation errors + the logged ERROR pot."""
    name: str
    symbol: str = ''
    error_type: str = ''            # ProcessResult villain (uncaught exception)
    error_message: str = ''
    validation_errors: list[str] = []   # ValidationResult.errors (is_valid=False)
    logged_errors: list[LogEntryRow] = []   # scenario/session logger ERROR pot (§35)
    traceback: str = ''

    @computed_field
    @property
    def validation_error_count(self) -> int:
        """
        How many validation errors the unit carries.

        Returns:
            The number of validation errors
        """
        return len(self.validation_errors)

    @computed_field
    @property
    def logged_error_count(self) -> int:
        """
        How many ERROR records the unit's log pot holds.

        Returns:
            The number of logged errors
        """
        return len(self.logged_errors)


class WarningsErrorsOutcome(ServedModel):
    """Run-level outcome (#395) — the Executive headline reads this, it does not re-scan."""
    # The canonical grading (#372), stamped once at DERIVE from the pipeline's own result object.
    # Every surface — console, artifact, API — reads this instead of re-deriving a verdict from the
    # counts below. None only where no grading was stamped.
    run_outcome: Optional[RunOutcome] = None
    failed_count: int = 0
    total_units: int = 0
    failed_unit_names: list[str] = []
    first_failure_name: Optional[str] = None    # None where no unit failed
    first_failure_error: Optional[str] = None   # None also where the failed unit left no message
    emergency_reason: Optional[str] = None      # live villain; None on a backtest and where none was given
    shutdown_mode: Optional[ShutdownMode] = None
    """
    How a live session ended, `normal` or `emergency`; null on a backtest. Null means not
    applicable, never unknown. An operator's stop also reads `emergency`, and `operator_interrupted`
    tells it from a crash.
    """

    # An operator Ctrl+C also arrives as `emergency`, so the mode alone cannot
    # separate a deliberate stop from a crash — this flag is the discriminator get_outcome() uses.
    operator_interrupted: bool = False
    # A live session that could not complete its warmup history at its first tick also ends as
    # 'emergency' and is graded FAILED, but it refused rather than crashed (#588) — this flag
    # tells the two apart. False on a sim run (not applicable).
    refused_at_first_tick: bool = False
    # How many entries each channel held, counted HERE the same way in both pipelines — the rows
    # above cannot be counted instead, because the simulation summarizes its whole log pot in ONE
    # warning row while the AutoTrader writes a row per entry. None only where nothing recorded
    # them — never zero. The artifacts written before the counts existed were back-filled from
    # their own rows (`python/experiments/backfill_run_counts.py`), which is why a stored run
    # answers the same three numbers here as in the run list.
    error_count: int | None = None          # ERROR records in the error pot
    warning_count: int | None = None        # Tier-1 findings (validator-produced)
    log_warning_count: int | None = None    # Tier-2 WARNING records in the log pot

    @computed_field
    @property
    def succeeded_count(self) -> int:
        """
        The units that did not fail.

        Returns:
            All units less the failed ones
        """
        return succeeded_units(self.total_units, self.failed_count)

    @computed_field
    @property
    def success_rate_pct(self) -> float:
        """
        The units that did not fail, in percent of all units.

        Returns:
            The share; 0.0 over no unit
        """
        return (self.succeeded_count / self.total_units * 100) if self.total_units > 0 else 0.0

    @computed_field
    @property
    def batch_status(self) -> BatchStatus:
        """
        Whether none, some or all of the units failed — a description of the two counts, not a
        grading: that is `run_outcome`.

        Returns:
            The status the counts describe
        """
        return BatchStatus.of_counts(self.failed_count, self.total_units)

    @computed_field
    @property
    def first_failure_messages(self) -> list[str]:
        """
        The first failure's message, line by line, as far as it says something.

        A validation failure opens with a line that only names the scenario as having failed
        validation; that line is left out, and so is every empty one.

        Returns:
            The message lines; empty without a first failure
        """
        lines = [line.strip() for line in (self.first_failure_error or '').split('\n') if line.strip()]
        return [line for line in lines
                if not (line.startswith("Scenario '") and 'failed validation:' in line)]

    @computed_field
    @property
    def first_failure_more_messages(self) -> int:
        """
        The first failure's message lines beyond the first one.

        Returns:
            The meaningful lines less one, never below zero
        """
        return max(len(self.first_failure_messages) - 1, 0)

    @computed_field
    @property
    def other_failed_count(self) -> int:
        """
        The failed units besides the first one named.

        Returns:
            The failed count less one, never below zero
        """
        return max(self.failed_count - 1, 0)


class WarningsErrorsReport(RunScopedReport):
    """
    Unified warnings & errors section (#395, both pipelines). Tiered: errors (always) +
    Tier-1 major warnings (validator-produced) + Tier-2 minor warnings (log pot). The
    reporting pipeline only reads — every verdict is decided by a validator upstream.
    See docs/architecture/warnings_errors_tiers.md.
    """
    warnings: list[WarningRow] = []
    errors: list[UnitErrorRow] = []
    outcome: WarningsErrorsOutcome = WarningsErrorsOutcome()
    # What makes one row of each list unique (§49). An error row is one per unit. A warning has
    # NO identity beyond its place in the list, and the empty key says exactly that: warnings are
    # events, nothing collapses them, and a session that logs one twice has two rows with the
    # same text — keyed on anything but position, they would fold into one.
    keys: dict[str, list[str]] = {'errors': ['name'], 'warnings': []}

    @computed_field
    @property
    def error_unit_count(self) -> int:
        """
        How many units carry an error — not how many errors were logged.

        Returns:
            The number of error rows
        """
        return len(self.errors)


class AggregatedPortfolioSpotScenarioRow(ServedModel):
    """Per-scenario spot dual-balance view (the executive spot block, #397)."""
    scenario_name: str
    quote_currency: str = ''
    base_currency: str = ''
    quote_balance: float = 0.0
    base_balance: float = 0.0
    quote_initial: float = 0.0
    base_initial: float = 0.0
    last_price: float = 0.0
    est_current: float = 0.0        # quote + base*last_price (0 if no base holdings)
    est_initial: float = 0.0
    has_base_holdings: bool = False


class AggregatedPortfolioRow(ServedModel):
    """
    Full per-currency (or per-mode, for mixed batches) aggregate — the rich detail view that
    `PortfolioAggregator` used to feed inline (#397). Composes the lean `PortfolioAggregateRow`
    (the headline / `RunSummary` source) and adds the cross-domain extras: balances, cost split,
    per-currency execution, pending, and the spot dual-balance. Derived values (avg win/loss,
    recovery factor, %s) are computed in the builder; presenters only format.
    """
    headline: PortfolioAggregateRow
    is_spot: bool = False
    label: str = ''                 # '' | 'Margin' | 'Spot' (mixed-batch tag)
    # Trade extras
    total_long_trades: int = 0
    total_short_trades: int = 0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    # Balances (per-currency sums of per-scenario portfolio stats)
    initial_balance: float = 0.0
    final_balance: float = 0.0
    avg_initial: float = 0.0
    balance_pnl: float = 0.0        # final_balance - initial_balance (executive "Total P&L")
    balance_pnl_pct: float = 0.0
    # Risk. The recovery factor is None over several accounts: their summed P&L over one
    # account's drawdown is a quotient of two different populations.
    recovery_factor: float | None = 0.0
    account_max_dd_pct: float = 0.0
    account_max_drawdown_scenario: str = ''
    # The highest peak ANY account reached, with its scenario — not the peak the drawdown above
    # fell from, which is `headline.max_equity`. One name for both was how the console printed
    # one scenario's decline beside another's peak.
    highest_equity: float = 0.0
    highest_equity_scenario: str = ''
    # Cost split. The spread is None as soon as one unit's is: a sum over the units that had a
    # quote would read as the whole
    total_spread_cost: float | None = 0.0
    total_modelled_spread_cost: float = 0.0
    total_commission: float = 0.0
    total_swap: float = 0.0
    maker_fee: float = 0.0
    taker_fee: float = 0.0
    avg_spread: float | None = 0.0
    # Execution (per currency)
    orders_submitted: int = 0
    orders_adopted: int = 0
    orders_executed: int = 0
    orders_denied: int = 0
    orders_rejected: int = 0
    orders_cancelled: int = 0
    orders_expired: int = 0
    orders_undelivered: int = 0
    orders_unaccounted: int = 0
    sl_tp_triggered: int = 0
    execution_rate_pct: float = 0.0     # orders_executed / (orders_submitted + orders_adopted)
    # Pending — the units' in-flight counters, summed
    pending_total_submitted: int = 0
    pending_total_accepted: int = 0
    pending_total_rejected: int = 0
    pending_total_never_confirmed: int = 0
    pending_total_expired: int = 0
    pending_avg_in_flight_ms: float | None = None
    pending_min_in_flight_ms: float | None = None
    pending_max_in_flight_ms: float | None = None
    pending_active_limit_count: int = 0
    pending_active_stop_count: int = 0
    # Spot dual-balance (only populated for spot rows)
    spot_scenarios: list[AggregatedPortfolioSpotScenarioRow] = []
    spot_total_est_current: float = 0.0
    spot_total_est_initial: float = 0.0
    spot_has_base_holdings: bool = False

    # Read from the row's own fields, so a record written before they existed answers them too
    @computed_field
    @property
    def total_costs(self) -> float:
        """
        Every cost category added up: the spread, the modelled spread, commission, swap, maker
        and taker. The spread is measured inside the gross P&L and is no fee, so this is not
        `total_fees`; an unmeasured spread is left out of it.

        Returns:
            The categories together, in the order they stand
        """
        return ((self.total_spread_cost or 0.0) + self.total_modelled_spread_cost
                + self.total_commission + self.total_swap + self.maker_fee + self.taker_fee)

    @computed_field
    @property
    def spot_total_est_pnl(self) -> Optional[float]:
        """
        The estimated value's move over the run.

        Returns:
            The current estimate less the initial one; None where no unit held a base asset it
            could value, or the estimate started at nothing — the balance P&L is then the whole
            statement
        """
        if not self.spot_has_base_holdings or self.spot_total_est_initial <= 0:
            return None
        return self.spot_total_est_current - self.spot_total_est_initial

    @computed_field
    @property
    def spot_total_est_pnl_pct(self) -> Optional[float]:
        """
        The estimated value's move in percent of where it started.

        Returns:
            The percentage; None where the move is
        """
        pnl = self.spot_total_est_pnl
        return None if pnl is None else pnl / self.spot_total_est_initial * 100


class AggregatedPortfolioCurrency(ServedModel):
    """
    One currency group (#397). `combined` feeds the "AGGREGATED PORTFOLIO" section (margin+spot
    together, as `PortfolioAggregator` grouped by currency only); `margin`/`spot` feed the executive
    block which splits a mixed batch. For pure margin / pure spot, only `combined` is used.
    """
    currency: str
    scenario_count: int = 0
    scenario_names: list[str] = []
    is_spot: bool = False           # pure-spot currency (executive renders the spot path)
    is_mixed: bool = False          # both margin + spot present → use margin/spot sub-rows
    combined: AggregatedPortfolioRow
    margin: AggregatedPortfolioRow | None = None   # only when is_mixed
    spot: AggregatedPortfolioRow | None = None     # only when is_mixed


class AggregatedPortfolioReport(RunScopedReport):
    """
    Aggregated per-currency portfolio — the rich detail view (#397, retires `PortfolioAggregator`).
    `RunSummary` stays the lean KPI headline; this is the comprehensive single-concern object
    (LEAN's Portfolio-vs-Trade split). **Sim batch** (multi-currency aggregation is a sim concern;
    live keeps the lean `PortfolioReport.aggregates`).
    """
    currencies: list[AggregatedPortfolioCurrency] = []


# ============================================================================
# Robustness — Multi-Window + IS/OOS validation (#367, sim-only)
# ============================================================================

class RobustnessWindowRow(BaseModel):
    """One window's robustness metric + its IS/OOS role and (Profile Run) regime/session."""
    name: str
    role: str                   # 'in_sample' | 'out_of_sample' | 'unassigned'
    regime: str = ''            # Profile Runs only (from the source block)
    session: str = ''           # Profile Runs only
    currency: str = ''
    metric_value: float = 0.0   # the configured primary metric (a RobustnessMetric value)
    net_pnl: float = 0.0        # secondary, non-aggregated reference
    expectancy: float | None = None     # None = not measured (no R-defined trade)
    # Final equity against the starting value, in percent, open positions marked; None when
    # the window had no starting value to measure against.
    equity_return_pct: float | None = None
    total_trades: int = 0
    profitable: bool = False


class RobustnessDistribution(BaseModel):
    """Distribution of the primary metric across all windows (the Stage-2 powerful form)."""
    window_count: int = 0
    pct_profitable: float = 0.0
    mean: float = 0.0
    median: float = 0.0
    std: float = 0.0
    best_value: float = 0.0
    best_window: str = ''
    worst_value: float = 0.0
    worst_window: str = ''
    # std / |mean| — stability across windows (lower = more consistent); 0 when mean is 0.
    coefficient_of_variation: float = 0.0


class RobustnessRoleAggregate(BaseModel):
    """Aggregate of the primary metric over one role's windows (IS or OOS)."""
    role: str
    window_count: int = 0
    mean_metric: float = 0.0
    median_metric: float = 0.0
    pct_profitable: float = 0.0


class RobustnessRegimeRow(BaseModel):
    """Per-regime breakdown of the primary metric (Profile Runs only)."""
    regime: str
    window_count: int = 0
    mean_metric: float = 0.0
    pct_profitable: float = 0.0


class WalkForwardClass(StrEnum):
    """
    Where the Walk-Forward Efficiency lies against the run's thresholds (#367, #557).

    One classification for every reader: the robustness report serves it, and the post-run
    validator's insufficient-bucket and OVERFIT advisories fire on it.
    """
    INCONCLUSIVE = 'inconclusive'   # a bucket holds fewer windows than the minimum
    UNDEFINED = 'undefined'         # no efficiency: the in-sample mean was not profitable
    ROBUST = 'robust'               # at or above the robust threshold
    MODERATE = 'moderate'           # between the two thresholds
    OVERFIT = 'overfit'             # below the overfit threshold

    @classmethod
    def of(cls, in_sample_windows: int, out_of_sample_windows: int, min_windows: int,
           efficiency: Optional[float], robust_threshold: float,
           overfit_threshold: float) -> 'WalkForwardClass':
        """
        The class an efficiency falls into, given the windows it rests on.

        Args:
            in_sample_windows: The in-sample bucket's windows
            out_of_sample_windows: The out-of-sample bucket's windows
            min_windows: The fewest windows a bucket may hold for the efficiency to count
            efficiency: The Walk-Forward Efficiency; None where undefined
            robust_threshold: At or above it, robust
            overfit_threshold: Below it, overfit

        Returns:
            The class
        """
        if in_sample_windows < min_windows or out_of_sample_windows < min_windows:
            return cls.INCONCLUSIVE
        if efficiency is None:
            return cls.UNDEFINED
        if efficiency >= robust_threshold:
            return cls.ROBUST
        if efficiency < overfit_threshold:
            return cls.OVERFIT
        return cls.MODERATE


class RobustnessReport(RunScopedReport):
    """
    Multi-window robustness + IS/OOS validation (#367, sim-only). The facts, and the class the
    efficiency falls into — derived here once; the advisories it warrants fire from
    `PostRunValidator`, which reads the same class.
    """
    enabled: bool = False
    metric: str = 'net_pnl'                 # the primary metric name
    windows: list[RobustnessWindowRow] = []
    distribution: RobustnessDistribution | None = None
    in_sample: RobustnessRoleAggregate | None = None
    out_of_sample: RobustnessRoleAggregate | None = None
    # OOS mean / IS mean — degradation measure; None when IS mean ≤ 0 (degradation undefined).
    walk_forward_efficiency: float | None = None
    params_constant: bool = True            # all windows share the resolved strategy_config
    drifting_windows: list[str] = []        # windows whose params differ from the first
    disposition_pct: float = 0.0            # block-splitting distortion (trust-gate input)
    # Whether the disposition can suppress the verdict: False for a metric that values what a
    # window still holds, which nothing left open at an edge distorts.
    disposition_gates_verdict: bool = True
    regime_breakdown: list[RobustnessRegimeRow] = []
    # Config thresholds carried for a self-describing render (display class) + API consistency.
    overfit_wfe_threshold: float = 0.5
    robust_wfe_threshold: float = 0.8
    disposition_trust_pct: float = 25.0
    min_windows: int = 3

    @computed_field
    @property
    def walk_forward_class(self) -> WalkForwardClass:
        """
        Where the Walk-Forward Efficiency lies against the report's thresholds.

        Returns:
            The class, inconclusive where a bucket is missing or below the minimum
        """
        return WalkForwardClass.of(
            self.in_sample.window_count if self.in_sample else 0,
            self.out_of_sample.window_count if self.out_of_sample else 0,
            self.min_windows, self.walk_forward_efficiency,
            self.robust_wfe_threshold, self.overfit_wfe_threshold)

    @computed_field
    @property
    def drift_count(self) -> int:
        """
        How many windows ran with parameters other than the first window's.

        Returns:
            The number of drifting windows
        """
        return len(self.drifting_windows)

