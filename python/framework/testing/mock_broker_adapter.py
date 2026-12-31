"""
FiniexTestingIDE - Mock Broker Adapter
Simulates broker responses for testing LiveTradeExecutor without a real broker.

Extends AbstractAdapter with mock data and configurable execution behavior
(instant fill, delayed, reject, timeout). Constructed without a config it uses a
minimal Kraken-BTCUSD-shaped specification (the unit tests); a mock AutoTrader
session passes the broker's own static JSON and its broker type.

Implements the Tier-3 layers (_build/_do_request/_parse) natively — the
"mock transport" lives in do_request_* and mutates internal mock state
(counter, _mock_pending). _build_* layers pack parameters into a dict;
_parse_* layers turn the mock raw dict into a BrokerResponse.

Modes:
    instant_fill:  submit returns FILLED immediately
    delayed_fill:  submit returns PENDING, query returns FILLED
    reject_all:    submit + modify return REJECTED
    timeout:       submit returns PENDING, query stays PENDING

Usage:
    adapter = MockBrokerAdapter(mode="instant_fill")
    broker_config = BrokerConfig(BrokerType.KRAKEN_SPOT, adapter)
    executor = LiveTradeExecutor(broker_config, ...)
"""

import copy
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from python.framework.exceptions.connection_errors import ConnectionAttemptFailedError
from python.framework.trading_env.adapters.abstract_adapter import AbstractAdapter
from python.framework.types.live_types.live_execution_types import BrokerOrderStatus, BrokerResponse
from python.framework.types.live_types.reconciliation_types import BrokerOrder, BrokerPosition
from python.framework.types.market_types.market_data_types import TickData
from python.framework.types.trading_env_types.broker_trade_types import BrokerTrade
from python.framework.types.trading_env_types.broker_types import (
    BrokerSpecification,
    BrokerType,
    MarginMode,
    SwapMode,
    SymbolSpecification,
)
from python.framework.types.trading_env_types.order_types import (
    FeeReport,
    LimitFillEvidence,
    LimitOrder,
    MarketOrder,
    OrderCapabilities,
    OrderDirection,
    OrderSide,
    OrderType,
    StopTriggerBasis,
)
from python.framework.utils.trading_math.price_trigger import taken_price


class MockExecutionMode(Enum):
    """Configurable execution behavior for mock adapter."""
    INSTANT_FILL = 'instant_fill'
    DELAYED_FILL = 'delayed_fill'
    REJECT_ALL = 'reject_all'
    TIMEOUT = 'timeout'


class MockDivergenceMode(Enum):
    """
    Broker-truth divergence injection for reconciliation tests (#151).

    Perturbs the broker truth-pull return values so the Reconciler can be
    exercised against ghost / orphan / stale scenarios deterministically.
    """
    NONE = 'none'
    DROP_ORDERS = 'drop_orders'            # broker reports no open orders → local pendings become orphans
    PHANTOM_POSITION = 'phantom_position'  # broker reports an extra position → ghost (MARGIN)
    STALE_PRICE = 'stale_price'            # broker entry price differs → stale (MARGIN)
    DROP_BALANCE = 'drop_balance'          # broker reports no asset balances → spot orphan signal


# ============================================
# Minimal broker config for mock (based on real Kraken BTCUSD)
# ============================================
_MOCK_BROKER_CONFIG: Dict[str, Any] = {
    'broker_info': {
        'company': 'MockBroker',
        'server': 'mock_test',
        'name': 'mock_test',
        'trade_mode': 'demo',
        'leverage': 1,
        'hedging_allowed': False,
    },
    'fee_structure': {
        'model': 'maker_taker',
        'maker_fee': 0.16,
        'taker_fee': 0.26,
        'fee_currency': 'quote',
    },
    'symbols': {
        'BTCUSD': {
            'description': 'BTC vs USD',
            'base_currency': 'BTC',
            'quote_currency': 'USD',
            'trade_allowed': True,
            'volume_min': 0.00005,
            'volume_max': 10000,
            'volume_step': 1e-8,
            'contract_size': 1,
            'tick_size': 0.1,
            'digits': 1,
            'stops_level': 0,
            'freeze_level': 0,
        },
        'ETHUSD': {
            'description': 'ETH vs USD',
            'base_currency': 'ETH',
            'quote_currency': 'USD',
            'trade_allowed': True,
            'volume_min': 0.002,
            'volume_max': 10000,
            'volume_step': 1e-8,
            'contract_size': 1,
            'tick_size': 0.01,
            'digits': 2,
            'stops_level': 0,
            'freeze_level': 0,
        },
    },
}


class MockBrokerAdapter(AbstractAdapter):
    """
    Mock broker adapter for testing LiveTradeExecutor.

    Provides real symbol specifications (BTCUSD from Kraken config)
    with configurable execution behavior. No network calls.
    """

    def __init__(
        self,
        mode: MockExecutionMode = MockExecutionMode.INSTANT_FILL,
        broker_config: Optional[Dict[str, Any]] = None,
        trades_per_fill: int = 1,
        broker_type: BrokerType = BrokerType.KRAKEN_SPOT,
    ):
        """
        Initialize mock adapter.

        Args:
            mode: Execution behavior (instant_fill, delayed_fill, reject_all, timeout)
            broker_config: Override config (default: BTCUSD mock config)
            broker_type: The broker this mock stands in for. It decides the market's pip mode,
                so a mock of an MT5 broker has to say so: answering KRAKEN_SPOT for every broker
                gave an MT5 EURUSD session the crypto pip size (0.00001 instead of 0.0001). The
                default serves the bare construction the unit tests use, whose config IS Kraken's
            trades_per_fill: How many BrokerTrade records to emit per fill (#326).
                Default 1 = single trade for the full volume. > 1 splits the
                fill volume evenly into N records with small price offsets —
                used by partial-fill regression tests.
        """
        config = broker_config or _MOCK_BROKER_CONFIG.copy()
        # Deep copy symbols to avoid mutation
        if broker_config is None:
            config = copy.deepcopy(_MOCK_BROKER_CONFIG)

        super().__init__(config)

        self._broker_type = broker_type
        self._mode = mode
        self._order_counter = 0
        # Track pending orders for delayed_fill mode
        self._mock_pending: Dict[str, Dict[str, Any]] = {}
        # Every broker_ref a cancel reached, in call order. A cancel is a VENUE action, and
        # without a record of it a test can only observe that our own book forgot the order
        # — which is exactly what a cleanup that never reached the venue also looks like.
        self._cancelled_refs: List[str] = []
        # What a cancel found still working. A venue keeps a cancelled order readable, so a
        # read after the cancel answers CANCELLED rather than naming no such order.
        self._venue_cancelled: Set[str] = set()
        # Injected transport faults, per operation ('submit' / 'query' / 'cancel' /
        # 'modify') → (message, terminal). A test cannot otherwise produce the state #487
        # is about: the sync paths catch their own exception and return a failure RESPONSE,
        # so nothing downstream ever sees a raise. The `terminal` half is the whole point —
        # only a NON-terminal fault reaches BrokerOrderStatus.UNRESOLVED, and a plain
        # ConnectionError classifies TERMINAL, i.e. produces REJECTED instead.
        self._transport_faults: Dict[str, Tuple[str, bool]] = {}
        # Configurable fill price offset (simulates slippage)
        self._slippage_points: float = 0.0
        # Last-seen tick per symbol (fed via on_tick) — used to fill
        # orders at the current market price instead of a static fallback.
        self._last_ticks: Dict[str, TickData] = {}

        # === #326 Trade Record Emission ===
        # Per-broker_ref trade records, populated on fill. Looked up later
        # by do_request_trades_query. Empty until an order produces fills.
        self._trades_per_fill: int = trades_per_fill
        self._mock_trades: Dict[str, List[Dict[str, Any]]] = {}
        self._trade_counter: int = 0

        # === #508 The venue's own fee ===
        # The rates this mock VENUE charges, as (maker %, taker %). None charges the rates the
        # broker configuration declares — a resting limit the maker rate, every other fill the
        # taker rate, as the executor files them — so the fee it reports equals the executor's
        # estimate; a test sets its own to play an account whose real tier is not the declared one.
        self._venue_fee_rates: Optional[Tuple[float, float]] = None
        # Whether a fill's answer carries the fee — off plays a venue that declares the fee in
        # its answer and then sends an answer without it, which must be booked visibly.
        self._fee_in_status_answer: bool = True

        # === #151 Broker Truth-Pull state ===
        # Settable broker-side truth for reconciliation tests, returned by the
        # get_broker_* pulls (perturbed by _divergence_mode). Seeded directly by
        # tests via set_broker_* — independent of the local shadow side.
        self._divergence_mode: MockDivergenceMode = MockDivergenceMode.NONE
        self._broker_orders: List[BrokerOrder] = []
        # #652 — the orders the venue finished, read by the boot read and by #487's resolution
        self._closed_broker_orders: List[BrokerOrder] = []
        self._broker_positions: List[BrokerPosition] = []
        self._broker_balances: Dict[str, float] = {}

    # ============================================
    # Configuration (required by AbstractAdapter)
    # ============================================

    def _validate_config(self) -> None:
        """Mock config is always valid."""
        pass

    def get_broker_name(self) -> str:
        """Get mock broker name."""
        return self._broker_name

    def get_broker_type(self) -> BrokerType:
        """The broker this mock stands in for."""
        return self._broker_type

    def get_capability_label(self) -> str:
        """
        The mock carries market orders only, whatever the venue it stands in for offers, so a
        refusal names the mock and never the venue. Measured 2026-09-29: "Venue 'Kraken' does not
        offer: ['stop_limit']" sent the reader after a venue that offers it.

        Returns:
            The mock's own label, naming the venue it stands in for
        """
        return f"The mock adapter (standing in for '{self.get_broker_name()}')"

    def get_order_capabilities(self) -> OrderCapabilities:
        """Mock supports market orders only (feature gating). Trade-level
        reporting is True so the live executor exercises the trades-query
        drain path during tests."""
        return OrderCapabilities(
            market_orders=True,
            limit_orders=False,
            stop_orders=False,
            stop_limit_orders=False,
            trailing_stop=False,
            iceberg_orders=False,
            hedging_allowed=False,
            partial_fills_supported=False,
            trade_level_reporting=True,
            # Like Kraken, the answer that reports a fill carries its fee — where the broker's
            # fee model charges one per fill at all; a spread broker's does not (#508).
            fee_report=(FeeReport.STATUS_ANSWER if self._charges_fee_per_fill()
                        else FeeReport.NOT_REPORTED),
            # The rule of the venue it stands in for (#605) — Kraken's for a kraken_spot profile,
            # held equal to KrakenAdapter's by a test — so what a mock session's broker report
            # says matches the venue it rehearses. It carries market orders only, so no fill on
            # it reads the rule.
            stop_trigger_basis=(StopTriggerBasis.LAST if self._broker_type is BrokerType.KRAKEN_SPOT
                                else StopTriggerBasis.BID_ASK),
            limit_fill_evidence=(LimitFillEvidence.PUBLIC_TRADE
                                 if self._broker_type is BrokerType.KRAKEN_SPOT
                                 else LimitFillEvidence.QUOTE),
            # It stands in for Kraken, whose API holds no level for a position (#625).
            offered_order_features=frozenset(),
        )

    # ============================================
    # Order Creation (required by AbstractAdapter)
    # ============================================

    def create_market_order(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        **kwargs
    ) -> MarketOrder:
        """
        Create market order object.

        Args:
            symbol: Trading symbol
            direction: LONG or SHORT
            lots: Order size
            **kwargs: Additional parameters

        Returns:
            MarketOrder object
        """
        return MarketOrder(
            symbol=symbol,
            direction=direction,
            lots=lots,
            stop_loss=kwargs.get('stop_loss'),
            take_profit=kwargs.get('take_profit'),
            comment=kwargs.get('comment', ''),
        )

    def create_limit_order(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        price: float,
        **kwargs
    ) -> LimitOrder:
        """
        Create limit order (not supported in mock adapter).

        Args:
            symbol: Trading symbol
            direction: LONG or SHORT
            lots: Order size
            price: Limit price
            **kwargs: Additional parameters

        Returns:
            LimitOrder object
        """
        raise NotImplementedError(
            'MockBrokerAdapter does not support limit orders')

    # ============================================
    # Order Validation (required by AbstractAdapter)
    # ============================================

    def validate_order(
        self,
        symbol: str,
        lots: float,
    ) -> tuple[bool, Optional[str]]:
        """
        Validate order parameters against mock broker limits.

        Args:
            symbol: Trading symbol
            lots: Order size

        Returns:
            (is_valid, error_message)
        """
        if symbol not in self.broker_config['symbols']:
            return False, f'Symbol {symbol} not available in mock broker'
        return self._validate_lot_size(symbol, lots)

    # ============================================
    # Symbol Information (required by AbstractAdapter)
    # ============================================

    def get_all_aviable_symbols(self) -> List[str]:
        """Return list of mock symbols."""
        return list(self.broker_config['symbols'].keys())

    def get_symbol_specification(self, symbol: str) -> SymbolSpecification:
        """
        Get symbol specification from mock config.

        Args:
            symbol: Trading symbol (e.g., "BTCUSD")

        Returns:
            SymbolSpecification with static properties
        """
        if symbol not in self.broker_config['symbols']:
            available = list(self.broker_config['symbols'].keys())
            raise ValueError(
                f"Symbol '{symbol}' not found in mock config. "
                f"Available: {available}"
            )

        raw = self.broker_config['symbols'][symbol]
        base_currency = raw.get('base_currency', symbol[:3])
        quote_currency = raw.get('quote_currency', symbol[3:])

        return SymbolSpecification(
            symbol=symbol,
            description=raw.get('description', ''),
            volume_min=raw.get('volume_min', 0.0001),
            volume_max=raw.get('volume_max', 10000.0),
            volume_step=raw.get('volume_step', 1e-8),
            volume_limit=raw.get('volume_limit', 0.0),
            # Read like the live adapter reads it: a mock session handed the Kraken seed checks
            # the same minimum order value at boot as the live session would (#608)
            cost_min=raw.get('cost_min', 0.0),
            tick_size=raw.get('tick_size', 0.1),
            digits=raw.get('digits', 1),
            contract_size=raw.get('contract_size', 1),
            base_currency=base_currency,
            quote_currency=quote_currency,
            margin_currency=quote_currency,
            trade_allowed=raw.get('trade_allowed', True),
            swap_mode=SwapMode.NONE,
            swap_long=0.0,
            swap_short=0.0,
            swap_rollover3days=0,
            stops_level=raw.get('stops_level', 0),
            freeze_level=raw.get('freeze_level', 0),
        )

    def get_broker_specification(self) -> BrokerSpecification:
        """Get mock broker specification."""
        return BrokerSpecification(
            company=self._broker_name,
            server='mock_test',
            broker_type=self._broker_type,
            trade_mode='demo',
            leverage=1,
            margin_mode=MarginMode.NONE,
            margin_call_level=0.0,
            stopout_level=0.0,
            stopout_mode='percent',
            trade_allowed=True,
            expert_allowed=True,
            hedging_allowed=False,
            limit_orders=0,
        )

    # ============================================
    # Live Execution — Tier-3 Layers (Native Mock Implementation)
    # ============================================
    #
    # The mock has no real transport — no HTTP, no RPC. The Tier-3 layers
    # implement the mock execution semantics directly:
    #   _build_*    Pure — pack parameters into a dict
    #   do_request_*  Mock transport — mutates _order_counter and
    #                  _mock_pending, returns a status-tagged raw dict
    #   parse_*_response  Pure — turn the raw dict into a BrokerResponse
    # ============================================

    def is_live_capable(self) -> bool:
        """Mock adapter supports live execution."""
        return True

    def on_tick(self, tick: TickData) -> None:
        """
        Store the latest tick so the submit layer can fill market orders
        at the current price (ask for LONG, bid for SHORT).
        """
        self._last_ticks[tick.symbol] = tick

    def _resolve_market_fill_price(
        self,
        symbol: str,
        direction: OrderDirection,
        expected_price: Optional[float],
    ) -> float:
        """
        Determine fill price for a market order.

        Priority:
        1. Explicit ``expected_price`` kwarg (test override).
        2. Last tick seen via on_tick — ask for LONG, bid for SHORT.
        3. Fallback constant (legacy tests without tick feed).

        Args:
            symbol: Trading symbol
            direction: LONG (BUY) or SHORT (SELL)
            expected_price: Optional explicit override

        Returns:
            Fill price in quote currency
        """
        if expected_price is not None:
            return expected_price
        last_tick = self._last_ticks.get(symbol)
        if last_tick is not None:
            return taken_price(direction, last_tick.bid, last_tick.ask)
        # Legacy fallback — tests that never feed a tick still work.
        return 50000.0

    # --- Build payloads (pure parameter packing) ---

    def build_submit_payload(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        order_type: OrderType,
        **kwargs,
    ) -> Dict[str, Any]:
        return {
            'symbol': symbol,
            'direction': direction,
            'lots': lots,
            'order_type': order_type,
            'expected_price': kwargs.get('expected_price'),
            # #473 — echoed so the mock suites exercise the same round trip the venue does.
            'client_order_id': kwargs.get('client_order_id'),
        }

    def build_query_payload(self, broker_ref: str) -> Dict[str, Any]:
        return {'broker_ref': broker_ref}

    def build_cancel_payload(self, broker_ref: str) -> Dict[str, Any]:
        return {'broker_ref': broker_ref}

    def build_modify_payload(
        self,
        broker_ref: str,
        symbol: str,
        order_type: OrderType,
        new_price: Optional[float] = None,
        new_limit_price: Optional[float] = None,
        new_stop_loss: Optional[float] = None,
        new_take_profit: Optional[float] = None,
    ) -> Dict[str, Any]:
        return {
            'broker_ref': broker_ref,
            'symbol': symbol,
            'order_type': order_type,
            'new_price': new_price,
            'new_limit_price': new_limit_price,
            'new_stop_loss': new_stop_loss,
            'new_take_profit': new_take_profit,
        }

    def build_trades_query_payload(self, broker_ref: str) -> Dict[str, Any]:
        return {'broker_ref': broker_ref}

    # --- Mock transport (mutates mock state, returns status-tagged raw) ---

    def _raise_injected_fault(self, operation: str) -> None:
        """
        Raise the fault a test injected for this operation, if there is one.

        Nothing is mutated before it raises — the venue was never reached, so whatever it
        held before the call it still holds.

        Args:
            operation: 'submit', 'query', 'cancel', 'modify', or a read of the account —
                'openorders', 'closedorders', 'balances', 'positions'
        """
        fault = self._transport_faults.get(operation)
        if fault is None:
            return
        message, terminal = fault
        raise ConnectionAttemptFailedError(message, terminal=terminal)

    def do_request_submit(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulate broker submit transport. Mutates _order_counter and,
        for DELAYED_FILL/TIMEOUT, _mock_pending. Returns a status-tagged
        raw dict that parse_submit_response converts to a BrokerResponse.
        """
        self._raise_injected_fault('submit')
        self._order_counter += 1
        broker_ref = f'MOCK-{self._order_counter:06d}'
        symbol = payload['symbol']
        direction = payload['direction']
        lots = payload['lots']
        expected_price = payload['expected_price']

        if self._mode == MockExecutionMode.REJECT_ALL:
            return {
                'status': 'REJECTED',
                'broker_ref': broker_ref,
                'rejection_reason': 'Mock broker: reject_all mode',
            }

        market_price = self._resolve_market_fill_price(symbol, direction, expected_price)

        if self._mode == MockExecutionMode.INSTANT_FILL:
            fill_price = market_price + self._slippage_points
            # #326: emit synthetic trade records for this fill
            fill_fee = self._record_mock_trades(
                broker_ref=broker_ref,
                symbol=symbol,
                direction=direction,
                total_lots=lots,
                fill_price=fill_price,
                is_maker=False,  # mock submits are market = taker
            )
            return self._filled_answer(broker_ref, fill_price, lots, fill_fee)

        # DELAYED_FILL or TIMEOUT: return pending, track internally for later fill
        self._mock_pending[broker_ref] = {
            'symbol': symbol,
            'direction': direction,
            'lots': lots,
            'submitted_at': datetime.now(timezone.utc),
            'expected_price': market_price,
            # A limit that rested and filled later provided liquidity — the maker rate (#508)
            'order_type': payload.get('order_type'),
        }
        return {
            'status': 'PENDING',
            'broker_ref': broker_ref,
        }

    def do_request_query(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulate broker query transport. DELAYED_FILL flips PENDING→FILLED
        on first query; TIMEOUT keeps the order PENDING forever. An order a
        cancel found working reads CANCELLED. Unknown broker_ref yields a
        REJECTED tag.
        """
        self._raise_injected_fault('query')
        broker_ref = payload['broker_ref']

        if broker_ref not in self._mock_pending:
            if broker_ref in self._venue_cancelled:
                return {'status': 'CANCELLED', 'broker_ref': broker_ref}
            return {
                'status': 'REJECTED',
                'broker_ref': broker_ref,
                'rejection_reason': 'Unknown broker_ref',
            }

        if self._mode == MockExecutionMode.TIMEOUT:
            return {
                'status': 'PENDING',
                'broker_ref': broker_ref,
            }

        order_data = self._mock_pending.pop(broker_ref)
        fill_price = order_data['expected_price'] + self._slippage_points
        # #326: emit synthetic trade records for this DELAYED_FILL resolution
        fill_fee = self._record_mock_trades(
            broker_ref=broker_ref,
            symbol=order_data['symbol'],
            direction=order_data['direction'],
            total_lots=order_data['lots'],
            fill_price=fill_price,
            is_maker=order_data['order_type'] is OrderType.LIMIT,
        )
        return self._filled_answer(broker_ref, fill_price, order_data['lots'], fill_fee)

    def do_request_cancel(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulate broker cancel transport. Idempotent — discards any
        pending state for the broker_ref and returns CANCELLED.
        """
        # Raised BEFORE anything is popped or recorded: the venue was never reached, so it
        # still holds the order.
        self._raise_injected_fault('cancel')
        broker_ref = payload['broker_ref']
        if self._mock_pending.pop(broker_ref, None) is not None:
            self._venue_cancelled.add(broker_ref)
        self._cancelled_refs.append(broker_ref)
        return {
            'status': 'CANCELLED',
            'broker_ref': broker_ref,
        }

    def do_request_trades_query(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulate broker trades-query transport. Returns the synthetic trade
        records recorded at fill time (see _record_mock_trades). Unknown
        broker_ref returns an empty list — equivalent to "no trades yet".
        """
        broker_ref = payload['broker_ref']
        return {
            'broker_ref': broker_ref,
            'trades': self._mock_trades.get(broker_ref, []),
        }

    def do_request_modify(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulate broker modify transport. REJECT_ALL fails the modify;
        unknown broker_ref fails; otherwise applies new_price / SL / TP
        to the mock pending entry and returns FILLED (modification
        accepted).
        """
        self._raise_injected_fault('modify')
        broker_ref = payload['broker_ref']

        if self._mode == MockExecutionMode.REJECT_ALL:
            return {
                'status': 'REJECTED',
                'broker_ref': broker_ref,
                'rejection_reason': 'Mock broker: reject_all mode',
            }

        if broker_ref not in self._mock_pending:
            return {
                'status': 'REJECTED',
                'broker_ref': broker_ref,
                'rejection_reason': f'Unknown broker_ref: {broker_ref}',
            }

        order_data = self._mock_pending[broker_ref]
        if payload['new_price'] is not None:
            order_data['expected_price'] = payload['new_price']
        if payload['new_stop_loss'] is not None:
            order_data['stop_loss'] = payload['new_stop_loss']
        if payload['new_take_profit'] is not None:
            order_data['take_profit'] = payload['new_take_profit']

        return {
            'status': 'FILLED',
            'broker_ref': broker_ref,
        }

    # --- Parse responses (pure raw→BrokerResponse) ---

    _STATUS_MAP: Dict[str, BrokerOrderStatus] = {
        'FILLED': BrokerOrderStatus.FILLED,
        'PENDING': BrokerOrderStatus.PENDING,
        'REJECTED': BrokerOrderStatus.REJECTED,
        'CANCELLED': BrokerOrderStatus.CANCELLED,
    }

    def parse_submit_response(
        self,
        raw: Dict[str, Any],
        ts_init: datetime,
        direction: Optional[OrderDirection] = None,
        order_type: Optional[OrderType] = None,
    ) -> BrokerResponse:
        # The two dry-run arguments are part of the Tier-3 contract (#505). This mock has no
        # dry-run mode — it decides its own fills — so it accepts and ignores them, which is
        # what an adapter for a venue without a rehearsal mode does. An adapter that HAS one
        # reads them; see KrakenAdapter.parse_submit_response for the shape to copy.
        return BrokerResponse(
            broker_ref=raw['broker_ref'],
            status=self._STATUS_MAP[raw['status']],
            fill_price=raw.get('fill_price'),
            filled_lots=raw.get('filled_lots'),
            fill_fee=raw.get('fill_fee'),
            rejection_reason=raw.get('rejection_reason'),
            ts_init=ts_init,
        )

    def parse_query_response(
        self,
        raw: Dict[str, Any],
        broker_ref: str,
        ts_init: datetime,
        market: Optional[TickData] = None,
    ) -> BrokerResponse:
        return BrokerResponse(
            broker_ref=raw['broker_ref'],
            status=self._STATUS_MAP[raw['status']],
            fill_price=raw.get('fill_price'),
            filled_lots=raw.get('filled_lots'),
            fill_fee=raw.get('fill_fee'),
            rejection_reason=raw.get('rejection_reason'),
            ts_init=ts_init,
        )

    def parse_cancel_response(self, raw: Dict[str, Any], broker_ref: str, ts_init: datetime) -> BrokerResponse:
        return BrokerResponse(
            broker_ref=raw['broker_ref'],
            status=self._STATUS_MAP[raw['status']],
            ts_init=ts_init,
        )

    def parse_modify_response(self, raw: Dict[str, Any], original_broker_ref: str, ts_init: datetime) -> BrokerResponse:
        return BrokerResponse(
            broker_ref=raw['broker_ref'],
            status=self._STATUS_MAP[raw['status']],
            rejection_reason=raw.get('rejection_reason'),
            ts_init=ts_init,
        )

    def parse_trades_query_response(
        self,
        raw: Dict[str, Any],
        broker_ref: str,
        order_id: str,
    ) -> List[BrokerTrade]:
        """
        Convert mock trade dicts into BrokerTrade records. The mock stores
        intermediate dicts at _record_mock_trades time; this layer injects
        the caller-supplied order_id (which the mock does not own) and the
        parent_broker_ref into each BrokerTrade.
        """
        out: List[BrokerTrade] = []
        for t in raw.get('trades', []):
            out.append(BrokerTrade(
                trade_id=t['trade_id'],
                parent_broker_ref=broker_ref,
                order_id=order_id,
                volume=t['volume'],
                price=t['price'],
                fee=t['fee'],
                fee_currency=t['fee_currency'],
                timestamp=t['timestamp'],
                side=t['side'],
                is_maker=t['is_maker'],
            ))
        return out

    # ============================================
    # Mock Configuration Helpers
    # ============================================

    def set_mode(self, mode: MockExecutionMode) -> None:
        """
        Change execution mode at runtime.

        Args:
            mode: New execution behavior
        """
        self._mode = mode

    def _record_mock_trades(
        self,
        broker_ref: str,
        symbol: str,
        direction: OrderDirection,
        total_lots: float,
        fill_price: float,
        is_maker: bool,
    ) -> float:
        """
        Synthesize per-execution trade records for a mock fill (#326).

        Splits total_lots evenly across self._trades_per_fill records. For N>1,
        applies small price offsets around fill_price to model book-walking.
        Stores trade dicts in self._mock_trades — parse_trades_query_response
        maps these to BrokerTrade later, when the caller supplies an order_id.

        Args:
            broker_ref: Parent order's broker reference
            symbol: Trading symbol (for fee currency resolution)
            direction: LONG or SHORT
            total_lots: Filled volume to split across trades
            fill_price: Center price; multi-trade splits offset around this
            is_maker: True for limit/maker, False for market/taker

        Returns:
            The fee charged for the whole fill — the sum of its records' fees
        """
        n = self._trades_per_fill
        symbol_config = self.broker_config.get('symbols', {}).get(symbol, {})
        quote_currency = symbol_config.get('quote_currency', 'USD')
        # Adapter receives `direction` as the OUTBOUND trade operation —
        # the executor already reversed it for close orders. Direct mapping
        # LONG → BUY, SHORT → SELL (no action lookup needed at this layer).
        side = OrderSide.BUY if direction == OrderDirection.LONG else OrderSide.SELL
        records: List[Dict[str, Any]] = []
        for i in range(n):
            self._trade_counter += 1
            volume = total_lots / n
            # Symmetric price offset around fill_price for n > 1
            price_offset = 0.0
            if n > 1:
                price_offset = (i - (n - 1) / 2.0) * 0.01
            price = fill_price + price_offset
            records.append({
                'trade_id': f'MOCK-TRADE-{self._trade_counter:06d}',
                'volume': volume,
                'price': price,
                # One fee rule for the records and the answers. A spread broker charges nothing
                # per fill — its cost is the spread inside the fill price — so its executions
                # carry no fee: they used to carry the maker/taker fallback rates, which the
                # executor never books for such a broker (#508).
                'fee': self.venue_fee_for(symbol, volume, price, is_maker) or 0.0,
                'fee_currency': quote_currency,
                'timestamp': datetime.now(timezone.utc),
                'side': side,
                'is_maker': is_maker,
            })
        self._mock_trades[broker_ref] = records
        return sum(record['fee'] for record in records)

    def _filled_answer(
        self,
        broker_ref: str,
        fill_price: float,
        filled_lots: float,
        fill_fee: float,
    ) -> Dict[str, Any]:
        """
        The raw answer that reports an order filled — with its fee, where this venue reports
        one there (#508).

        Args:
            broker_ref: The order's reference
            fill_price: The price it filled at
            filled_lots: The volume it filled
            fill_fee: The fee charged for that volume

        Returns:
            The raw answer, FILLED
        """
        answer: Dict[str, Any] = {
            'status': 'FILLED',
            'broker_ref': broker_ref,
            'fill_price': fill_price,
            'filled_lots': filled_lots,
        }
        if self._charges_fee_per_fill() and self._fee_in_status_answer:
            answer['fill_fee'] = fill_fee
        return answer

    def _charges_fee_per_fill(self) -> bool:
        """
        Whether the broker this mock stands in for charges a fee on every fill.

        Returns:
            True for a maker/taker fee model; False for a spread model, whose cost is inside
            the fill price
        """
        return self.broker_config.get('fee_structure', {}).get('model') == 'maker_taker'

    def _venue_fee_pct(self, is_maker: bool) -> float:
        """
        The rate this mock venue charges a fill — its own where a test set one, otherwise the
        rate the broker configuration declares.

        Args:
            is_maker: True for a maker fill

        Returns:
            The rate in percent
        """
        if self._venue_fee_rates is not None:
            return self._venue_fee_rates[0] if is_maker else self._venue_fee_rates[1]
        return self.get_maker_fee() if is_maker else self.get_taker_fee()

    def venue_fee_for(
        self,
        symbol: str,
        lots: Optional[float],
        price: Optional[float],
        is_maker: bool = False,
    ) -> Optional[float]:
        """
        The fee this venue charges for an executed volume — for a test venue that builds its
        own answers and has to report the fee in them the way this one does (#508).

        Args:
            symbol: The instrument
            lots: The executed volume; None or zero where nothing executed
            price: Its average price
            is_maker: True for a maker fill

        Returns:
            The fee, or None where nothing executed or the broker charges nothing per fill
        """
        if not lots or price is None or not self._charges_fee_per_fill():
            return None
        contract_size = (self.broker_config.get('symbols', {}).get(symbol, {})
                         .get('contract_size', 1))
        return lots * contract_size * price * self._venue_fee_pct(is_maker) / 100.0

    def set_venue_fee_rates(self, maker_pct: float, taker_pct: float) -> None:
        """
        Charge rates of this venue's own instead of the declared ones (#508) — the account whose
        real tier differs from what the configuration says, which is what makes the venue's
        reported fee differ from the executor's estimate.

        Args:
            maker_pct: The maker rate in percent
            taker_pct: The taker rate in percent
        """
        self._venue_fee_rates = (maker_pct, taker_pct)

    def set_fee_in_status_answer(self, enabled: bool) -> None:
        """
        Send a fill's answer with or without its fee (#508). Off plays a venue that declares
        the fee in its answer and then sends one without it.

        Args:
            enabled: True to report the fee in the answer
        """
        self._fee_in_status_answer = enabled

    def get_maker_fee(self) -> float:
        """Get mock maker fee percentage."""
        return self._get_config_value('fee_structure.maker_fee', 0.16)

    def get_taker_fee(self) -> float:
        """Get mock taker fee percentage."""
        return self._get_config_value('fee_structure.taker_fee', 0.26)

    # ============================================
    # Broker Truth-Pull (#151) — settable test state + divergence injection
    # ============================================
    #
    # The pulls override the public AbstractAdapter methods directly (no
    # transport for a test double). Tests seed broker truth via the setters and
    # choose a MockDivergenceMode; the Reconciler reconciles this against the
    # local shadow state.

    def set_transport_fault(
        self,
        operation: str,
        message: Optional[str],
        terminal: bool = False,
    ) -> None:
        """
        Make one broker operation fail as a transport fault, or clear it with None.

        `terminal` decides which state the caller ends in, and the two are not
        interchangeable: a NON-terminal fault is classified TRANSIENT by the ladder and
        becomes BrokerOrderStatus.UNRESOLVED — the venue may or may not hold the order —
        while a terminal one becomes REJECTED. #487 is about the first; a test that wants
        it must not inject the second.

        Args:
            operation: 'submit', 'query', 'cancel', 'modify', or a read of the account —
                'openorders', 'closedorders', 'balances', 'positions'
            message: The error text the fault carries, or None to clear it
            terminal: True when a retry could not fix it (→ REJECTED rather than UNRESOLVED)
        """
        if message is None:
            self._transport_faults.pop(operation, None)
            return
        self._transport_faults[operation] = (message, terminal)

    def work_order(self, broker_ref: str, symbol: str, direction: OrderDirection, lots: float,
                   expected_price: float, order_type: OrderType = OrderType.MARKET) -> None:
        """
        Work an order a previous process sent, as the venue does after that process died (#652-D).

        From here the status read answers for it as for an order this mock took itself: pending in
        TIMEOUT mode, filled on the first read in DELAYED_FILL mode, cancelled after a cancel.

        Args:
            broker_ref: The reference the venue gave it
            symbol: Its instrument
            direction: Its side
            lots: Its size
            expected_price: The price it fills at
            order_type: How it was sent
        """
        self._mock_pending[broker_ref] = {
            'symbol': symbol,
            'direction': direction,
            'lots': lots,
            'submitted_at': datetime.now(timezone.utc),
            'expected_price': expected_price,
            'order_type': order_type,
        }

    def end_at_venue(self, broker_ref: str) -> None:
        """
        End a working order on the venue's own initiative — a cancel in its interface, unasked.

        Args:
            broker_ref: The order's reference
        """
        if self._mock_pending.pop(broker_ref, None) is not None:
            self._venue_cancelled.add(broker_ref)

    def get_cancelled_refs(self) -> List[str]:
        """
        Every broker_ref this mock was asked to cancel, in call order.

        Returns:
            The cancelled references (empty when nothing was cancelled)
        """
        return list(self._cancelled_refs)

    def set_broker_orders(self, orders: List[BrokerOrder]) -> None:
        """
        Seed the broker-side open orders returned by get_broker_orders.

        Args:
            orders: Broker open-order truth for the next reconcile
        """
        self._broker_orders = list(orders)

    def set_closed_broker_orders(self, orders: List[BrokerOrder]) -> None:
        """
        Seed the orders the venue finished, returned by the closed-orders reads.

        An order whose fill arrived after its session was killed is seeded here, with its
        `ts_event` as the instant the venue closed it (#652).

        Args:
            orders: Broker closed-order truth
        """
        self._closed_broker_orders = list(orders)

    def set_broker_positions(self, positions: List[BrokerPosition]) -> None:
        """
        Seed the broker-side positions returned by get_broker_positions.

        Args:
            positions: Broker position truth for the next reconcile (MARGIN)
        """
        self._broker_positions = list(positions)

    def set_broker_balances(self, balances: Dict[str, float]) -> None:
        """
        Seed the broker-side balances returned by get_broker_balances.

        Args:
            balances: Asset → amount truth for the next reconcile / flat-check
        """
        self._broker_balances = dict(balances)

    def set_divergence_mode(self, mode: MockDivergenceMode) -> None:
        """
        Select the divergence perturbation applied to the broker truth-pulls.

        Args:
            mode: MockDivergenceMode to apply
        """
        self._divergence_mode = mode

    def get_broker_orders(self) -> List[BrokerOrder]:
        """
        Return seeded broker open orders, perturbed by the divergence mode.

        Returns:
            List of BrokerOrder ([] under DROP_ORDERS)
        """
        self._raise_injected_fault('openorders')
        if self._divergence_mode == MockDivergenceMode.DROP_ORDERS:
            return []
        return list(self._broker_orders)

    def get_closed_broker_orders(
        self,
        start: datetime,
        end: datetime,
        client_order_id: Optional[str] = None,
    ) -> List[BrokerOrder]:
        """
        The orders the venue finished, as seeded, narrowed the way a venue narrows them.

        A seeded order with a close instant is in the answer when it closed inside the range
        (start exclusive, end inclusive, the close time alone); one seeded without a close
        instant is always in it. The resolution that reads them (#487) is tested with an adapter
        double of its own: `tests/autotrader/live_executor/conftest.py`.

        Args:
            start: Range start (exclusive)
            end: Range end (inclusive)
            client_order_id: Narrow the answer to one wire key

        Returns:
            The seeded closed orders inside the range (empty when none was seeded)
        """
        self._raise_injected_fault('closedorders')
        return [order for order in self._closed_broker_orders
                if (client_order_id is None or order.client_order_id == client_order_id)
                and (order.ts_event is None or start < order.ts_event <= end)]

    def get_broker_balances(self) -> Dict[str, float]:
        """
        Return seeded broker balances, perturbed by the divergence mode.

        Returns:
            Asset → amount dict ({} under DROP_BALANCE)
        """
        self._raise_injected_fault('balances')
        if self._divergence_mode == MockDivergenceMode.DROP_BALANCE:
            return {}
        return dict(self._broker_balances)

    def get_broker_positions(self) -> List[BrokerPosition]:
        """
        Return seeded broker positions, perturbed by the divergence mode.

        PHANTOM_POSITION appends a ghost; STALE_PRICE shifts each entry price.

        Returns:
            List of BrokerPosition
        """
        self._raise_injected_fault('positions')
        if self._divergence_mode == MockDivergenceMode.PHANTOM_POSITION:
            return list(self._broker_positions) + [
                BrokerPosition(
                    symbol='BTCUSD',
                    direction=OrderDirection.LONG,
                    lots=0.001,
                    entry_price=50000.0,
                    broker_ref='MOCK-GHOST-001',
                )
            ]
        if self._divergence_mode == MockDivergenceMode.STALE_PRICE:
            return [
                BrokerPosition(
                    symbol=p.symbol,
                    direction=p.direction,
                    lots=p.lots,
                    entry_price=p.entry_price * 1.01,
                    broker_ref=p.broker_ref,
                )
                for p in self._broker_positions
            ]
        return list(self._broker_positions)
