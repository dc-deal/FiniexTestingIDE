"""
FiniexTestingIDE - Kraken Broker Adapter
JSON-based implementation for Kraken crypto exchange

ARCHITECTURE:
- __init__: Reads JSON config (Tier 1+2, backtesting)
- enable_live(): Loads credentials, enables Tier 3 (live execution)
- get_symbol_specification(): From JSON
- get_broker_specification(): From JSON
- Order creation: Tier 1+2 (always available)
- Order execution: Tier 3 (requires enable_live(), Kraken REST API)

Backtesting works without API access. Order execution in a live-adapter session requires
enable_live().
"""

import base64
import hashlib
import hmac
import json
import threading
import time
import urllib.parse
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from python.configuration.credential_guard import assert_real_credential
from python.configuration.credentials_cascade import (
    resolve_credentials_file,
    tracked_credentials_path,
    workspace_credentials_path,
)
from python.framework.exceptions.live_execution_errors import UnreadableVenueAnswerError
from python.framework.trading_env.adapters.kraken_error_codes import raise_for_kraken_errors
from python.framework.types.config_types.market_config_types import BrokerTransportConfig
from python.framework.types.live_types.live_execution_types import BrokerOrderStatus, BrokerResponse
from python.framework.types.live_types.reconciliation_types import (
    BrokerOrder,
    BrokerPosition,
    ClosedOrdersRead,
)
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
    IcebergOrder,
    LimitFillEvidence,
    LimitOrder,
    MarketOrder,
    OrderCapabilities,
    OrderDirection,
    OrderSide,
    OrderType,
    StopLimitOrder,
    StopTriggerBasis,
)
from python.framework.utils.http_attempt import send_classified

from .abstract_adapter import AbstractAdapter
from .dry_run_simulator import DryRunOrderSimulator

# Kraken's limit for a client order id, verified against their API docs (#355).
_CL_ORD_ID_MAX_LEN: int = 18

# How many ClosedOrders pages the boot read follows before it calls its evidence incomplete
# (#652). A page holds up to 50 orders, so this reaches 1,000 orders closed since the last
# carry-over write — a shared account's foreign orders count toward it.
_CLOSED_ORDERS_PAGE_CAP: int = 20


class KrakenAdapter(AbstractAdapter):
    """
    Kraken Crypto Exchange Adapter.

    Tier 1+2: JSON-based config, validation, symbol specs (backtesting, always available).
    Tier 3: Live order execution via Kraken REST API (requires enable_live()).

    Kraken-Specific Features:
    - Maker/Taker fee structure (from fee_structure in config)
    - No swap fees (spot trading)
    - Leverage = 1 for pure spot (no margin)
    - Currencies explicit in config (base_currency, quote_currency)
    - Dry-run mode: validate=true on AddOrder (venue validates, fills are simulated locally,
      no money moved)
    """

    # Kraken order status → BrokerOrderStatus
    _STATUS_MAP: Dict[str, BrokerOrderStatus] = {
        'pending': BrokerOrderStatus.PENDING,
        'open': BrokerOrderStatus.PENDING,
        'closed': BrokerOrderStatus.FILLED,
        'canceled': BrokerOrderStatus.CANCELLED,
        'expired': BrokerOrderStatus.EXPIRED,
    }

    # Kraken descr.ordertype → OrderType (broker truth-pull, #151)
    # The take-profit pair maps onto STOP because this project has no inverted-trigger type;
    # both are "wait for a price, then act". The trailing pair collapses onto TRAILING_STOP
    # for the same reason — a read at this granularity says "a trailing stop", which is true,
    # and nothing routable accepts the type anyway. `settle-position` is deliberately absent:
    # it is a margin instrument and cannot occur on a spot account.
    _ORDERTYPE_MAP: Dict[str, OrderType] = {
        'market': OrderType.MARKET,
        'limit': OrderType.LIMIT,
        'stop-loss': OrderType.STOP,
        'stop-loss-limit': OrderType.STOP_LIMIT,
        'take-profit': OrderType.STOP,
        'take-profit-limit': OrderType.STOP_LIMIT,
        'trailing-stop': OrderType.TRAILING_STOP,
        'trailing-stop-limit': OrderType.TRAILING_STOP,
        'iceberg': OrderType.ICEBERG,
    }

    # Types whose `descr.price` is a TRIGGER rather than a limit price, and whose
    # `descr.price2` carries the limit where they have one.
    _TRIGGER_PRICED_ORDERTYPES = frozenset({
        'stop-loss', 'stop-loss-limit', 'take-profit', 'take-profit-limit',
    })
    # Types whose price fields are RELATIVE offsets to the last traded price, not prices.
    # Reading either as an absolute number produces a plausible-looking wrong level.
    _OFFSET_PRICED_ORDERTYPES = frozenset({'trailing-stop', 'trailing-stop-limit'})

    # Sentinel key marking a raw response as a dry-run handoff. The
    # do_request_* layer tags the raw dict; parse_*_response detects
    # the tag and delegates to DryRunOrderSimulator for the synthetic
    # BrokerResponse so the response's receipt stamp matches the parse stage.
    _DRY_RUN_SENTINEL = '__dry_run_op__'
    # The venue's own answer to the validate call, carried through the same handoff. It is
    # the ONLY thing that says what Kraken UNDERSTOOD of the order — its `descr` names the
    # resolved pair, the effective order type and any conditional close. Without it a
    # dry-run test can observe nothing but "the call did not raise", which is why one named
    # `..._with_sltp_dryrun` passed while the levels reached nothing.
    _DRY_RUN_VALIDATED = '__dry_run_validated__'

    def __init__(self, broker_config: Dict[str, Any]):
        """
        Initialize Kraken adapter with broker configuration.

        Args:
            broker_config: Kraken config loaded from JSON
        """
        super().__init__(broker_config)

        # The fee rates are deliberately NOT cached here — see get_maker_fee (#337).

        # Tier 3 state (disabled until enable_live() is called)
        self._live_enabled: bool = False
        self._api_key: str = ''
        self._api_secret: str = ''
        self._api_base_url: str = ''
        self._dry_run: bool = True
        self._rate_limit_interval_s: float = 1.0
        self._request_timeout_s: int = 15
        self._last_request_time: float = 0.0
        # Serialize private API calls + strictly-monotone nonce (see _do_fetch_private)
        self._private_lock = threading.Lock()
        self._last_nonce: int = 0

        # Dry-run lifecycle simulator. Always instantiated so DRYRUN-*
        # refs remain queryable even if dry_run is toggled off mid-run.
        # Tier-3 transport layers route to it when self._dry_run is True
        # or when the broker_ref carries the DRYRUN-* prefix.
        capabilities = self.get_order_capabilities()
        self._dry_run_simulator: DryRunOrderSimulator = DryRunOrderSimulator(
            stop_trigger_basis=capabilities.stop_trigger_basis, limit_fill_evidence=capabilities.limit_fill_evidence)

    # ============================================
    # Configuration
    # ============================================

    def _validate_config(self) -> None:
        """
        Validate Kraken-specific configuration.

        Called after _validate_common_config() in base class.
        """
        # Kraken requires fee_structure with maker_taker model
        fee_structure = self.broker_config.get('fee_structure')
        if not fee_structure:
            raise ValueError(
                "❌ Kraken config requires 'fee_structure' section"
            )

        fee_model = fee_structure.get('model')
        if fee_model != 'maker_taker':
            raise ValueError(
                f"❌ Kraken requires fee_structure.model='maker_taker', got '{fee_model}'"
            )

        # Validate maker/taker fees exist
        if 'maker_fee' not in fee_structure or 'taker_fee' not in fee_structure:
            raise ValueError(
                "❌ Kraken fee_structure requires 'maker_fee' and 'taker_fee'"
            )

    def get_broker_name(self) -> str:
        """Get broker company name."""
        return self._broker_name

    def get_broker_type(self) -> BrokerType:
        """Get broker type identifier."""
        return BrokerType.KRAKEN_SPOT

    # ============================================
    # Capability Queries
    # ============================================

    def get_order_capabilities(self) -> OrderCapabilities:
        """
        Get Kraken order capabilities — what the VENUE offers, not what we route.

        Kraken Spot supports:
        - Common: Market, Limit
        - Extended: Stop, StopLimit, Iceberg
        - NOT supported: trailing stops through this adapter (Kraken offers
          `trailing-stop` on spot, but nothing here builds or triggers one)

        `stop_orders` said False until #500, with the reason "Kraken uses StopLimit
        instead" — which is not true: Kraken offers a plain `stop-loss` that triggers to
        market, and this adapter's own READ side has always mapped it to OrderType.STOP.
        The write half denied what the read half accepted. Declaring the venue truthfully
        is separate from declaring what the pipeline has built: the pre-flight intersects
        this with the executor's own set and names whichever side is short.

        `iceberg_orders` stays True for the same reason — AddOrder carries `iceberg` and
        `displayvol` — even though no executor branch places one. That is the pipeline
        being short, and the intersection already says so.
        """
        return OrderCapabilities(
            market_orders=True,
            limit_orders=True,
            stop_orders=True,
            stop_limit_orders=True,
            trailing_stop=False,
            iceberg_orders=True,
            hedging_allowed=self._hedging_allowed,
            partial_fills_supported=True,
            # Measured 2026-10-11 with real orders (probe_kraken_fee_at_fill): QueryOrders
            # carries the order's total `fee` in the FIRST answer that says closed, and it
            # does not change afterwards (#508). Declared in a dry run too: a capability
            # describes the venue, and a session caches it before it knows whether it is a
            # dry run. The executor tells a dry run's answers apart by where they come from.
            fee_report=FeeReport.STATUS_ANSWER,
            # From Kraken's own documentation, read 2026-11-24 (#605). A stop-loss triggers on the
            # last traded price: AddOrder's `trigger` is `index` or `last`, "Default: last"
            # (docs.kraken.com/api/docs/rest-api/add-order), and this adapter sends none. Its
            # matching engine is a central limit order book with one queue per price, matched by
            # price and time (kraken.com/legal/exchangetradingrules) — so a public trade THROUGH a
            # resting limit's price proves it was met; one only at the price fills the front of
            # that queue.
            stop_trigger_basis=StopTriggerBasis.LAST,
            limit_fill_evidence=LimitFillEvidence.PUBLIC_TRADE,
            # Its API takes no stop or target for a position: no level on an order, no bracket,
            # no one-cancels-other, on REST, WebSocket or FIX (its API team, 2026-10-27, #625).
            offered_order_features=frozenset(),
        )

    # ============================================
    # Order Creation (FEATURE GATED)
    # ============================================

    def create_market_order(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        **kwargs
    ) -> MarketOrder:
        """
        Create Kraken market order.
        """

        # Validate order
        is_valid, error = self.validate_order(symbol, lots)
        if not is_valid:
            raise ValueError(f'Invalid market order: {error}')

        return MarketOrder(
            symbol=symbol,
            direction=direction,
            lots=lots,
            stop_loss=kwargs.get('stop_loss'),
            take_profit=kwargs.get('take_profit'),
            max_slippage=kwargs.get('max_slippage'),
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
        Create Kraken limit order.
        """

        # Validate order
        is_valid, error = self.validate_order(symbol, lots)
        if not is_valid:
            raise ValueError(f'Invalid limit order: {error}')

        if price <= 0:
            raise ValueError(f'Invalid limit price: {price}')

        return LimitOrder(
            symbol=symbol,
            direction=direction,
            lots=lots,
            price=price,
            stop_loss=kwargs.get('stop_loss'),
            take_profit=kwargs.get('take_profit'),
            expiration=kwargs.get('expiration'),
            comment=kwargs.get('comment', ''),
        )

    def create_stop_limit_order(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        stop_price: float,
        limit_price: float,
        **kwargs
    ) -> StopLimitOrder:
        """
        Create Kraken stop-limit order.
        """

        # Validate order
        is_valid, error = self.validate_order(symbol, lots)
        if not is_valid:
            raise ValueError(f'Invalid stop-limit order: {error}')

        if stop_price <= 0:
            raise ValueError(f'Invalid stop price: {stop_price}')
        if limit_price <= 0:
            raise ValueError(f'Invalid limit price: {limit_price}')

        return StopLimitOrder(
            symbol=symbol,
            direction=direction,
            lots=lots,
            stop_price=stop_price,
            limit_price=limit_price,
            stop_loss=kwargs.get('stop_loss'),
            take_profit=kwargs.get('take_profit'),
            comment=kwargs.get('comment', ''),
        )

    def create_iceberg_order(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        visible_lots: float,
        price: float,
        **kwargs
    ) -> IcebergOrder:
        """
        Create Kraken iceberg order.
        """

        # Validate order
        is_valid, error = self.validate_order(symbol, lots)
        if not is_valid:
            raise ValueError(f'Invalid iceberg order: {error}')

        if visible_lots > lots:
            raise ValueError(
                f'Visible lots ({visible_lots}) cannot exceed total lots ({lots})'
            )

        return IcebergOrder(
            symbol=symbol,
            direction=direction,
            lots=lots,
            visible_lots=visible_lots,
            price=price,
            stop_loss=kwargs.get('stop_loss'),
            take_profit=kwargs.get('take_profit'),
            comment=kwargs.get('comment', ''),
        )

    # ============================================
    # Order Validation (JSON-based)
    # ============================================

    def validate_order(
        self,
        symbol: str,
        lots: float
    ) -> tuple[bool, Optional[str]]:
        """
        Validate order parameters against Kraken limits.

        Args:
            symbol: Trading symbol
            lots: Order size

        Returns:
            (is_valid, error_message)
        """
        # Check symbol exists
        if symbol not in self.broker_config['symbols']:
            available = list(self.broker_config['symbols'].keys())
            raise ValueError(
                f"Symbol '{symbol}' not found. Available: {available}"
            )

        symbol_info = self.broker_config['symbols'][symbol]

        # Check trading allowed
        if not symbol_info.get('trade_allowed', True):
            return False, f'Trading not allowed for {symbol}'

        # Use common lot size validation from base class
        return self._validate_lot_size(symbol, lots)

    # ============================================
    # Symbol Information (JSON-based)
    # ============================================

    def get_all_aviable_symbols(self) -> List[str]:
        """
        Return list of all configured symbols.

        Returns:
            List of symbol strings (e.g., ["BTCUSD", "ETHUSD"])
        """
        return list(self.broker_config['symbols'].keys())

    def get_symbol_specification(self, symbol: str) -> SymbolSpecification:
        """
        Get fully typed symbol specification from JSON config.

        Args:
            symbol: Trading symbol (e.g., "BTCUSD")

        Returns:
            SymbolSpecification with all static properties
        """
        if symbol not in self.broker_config['symbols']:
            available = list(self.broker_config['symbols'].keys())
            raise ValueError(
                f"Symbol '{symbol}' not found in Kraken config.\n"
                f"Available symbols: {available}"
            )

        raw = self.broker_config['symbols'][symbol]

        # Kraken has explicit currencies in config
        base_currency = raw.get('base_currency', symbol[:3])
        quote_currency = raw.get('quote_currency', symbol[3:])
        # Crypto spot: margin in quote currency (USD usually)
        margin_currency = quote_currency

        return SymbolSpecification(
            # Identity
            symbol=symbol,
            description=raw.get('description', ''),

            # Trading Limits
            volume_min=raw.get('volume_min', 0.0001),
            volume_max=raw.get('volume_max', 10000.0),
            volume_step=raw.get('volume_step', 0.00000001),
            volume_limit=raw.get('volume_limit', 0.0),

            # Price Properties
            tick_size=raw.get('tick_size', 0.01),
            digits=raw.get('digits', 2),
            contract_size=raw.get('contract_size', 1),

            # Currency Information (explicit in Kraken config)
            base_currency=base_currency,
            quote_currency=quote_currency,
            margin_currency=margin_currency,

            # Trading Permissions
            trade_allowed=raw.get('trade_allowed', True),

            # Swap Configuration (none for crypto spot)
            swap_mode=SwapMode.NONE,
            swap_long=0.0,
            swap_short=0.0,
            swap_rollover3days=0,

            # Order Restrictions
            stops_level=raw.get('stops_level', 0),
            freeze_level=raw.get('freeze_level', 0),

            # Order Value Limit — absent in a cache written before it was read
            cost_min=raw.get('cost_min', 0.0),
        )

    def get_broker_specification(self) -> BrokerSpecification:
        """
        Get fully typed broker specification from JSON config.

        Returns:
            BrokerSpecification with all static broker properties
        """
        broker_info = self.broker_config.get('broker_info', {})
        trading_permissions = self.broker_config.get('trading_permissions', {})

        # Determine margin mode based on leverage
        leverage = broker_info.get('leverage', 1)
        if leverage == 1:
            margin_mode = MarginMode.NONE
        else:
            margin_mode_str = broker_info.get('margin_mode', 'retail_netting')
            try:
                margin_mode = MarginMode(margin_mode_str.lower())
            except ValueError:
                margin_mode = MarginMode.RETAIL_NETTING

        return BrokerSpecification(
            # Broker Identity
            company=broker_info.get('company', 'Kraken'),
            server=broker_info.get('server', 'kraken_spot'),
            broker_type=self.get_broker_type(),

            # Account Type
            trade_mode=broker_info.get('trade_mode', 'demo'),

            # Leverage & Margin (spot = no margin)
            leverage=leverage,
            margin_mode=margin_mode,
            margin_call_level=broker_info.get('margin_call_level', 0.0),
            stopout_level=broker_info.get('stopout_level', 0.0),
            stopout_mode=broker_info.get('stopout_mode', 'percent'),

            # Trading Permissions
            trade_allowed=trading_permissions.get('trade_allowed', True),
            expert_allowed=True,  # Always true for API trading
            hedging_allowed=broker_info.get('hedging_allowed', False),
            limit_orders=trading_permissions.get('limit_orders', 1000)
        )

# ============================================
# Fee Getters (Kraken-specific)
# ============================================

    def get_maker_fee(self) -> float:
        """
        Get maker fee percentage.

        Maker = adds liquidity (limit orders that don't immediately fill)

        Read LIVE from the config rather than cached at construction (#337). Nothing mutates
        the block after construction TODAY — every writer runs before the adapter exists — so
        this is not a fix for a live defect; it removes a second copy of a value that already
        has an owner, and `MockBrokerAdapter` has always read it this way, so the two adapters
        no longer disagree about the mechanism. A per-fill read costs one dict walk.

        The default is unreachable: `_validate_config` refuses a config without the key.

        Returns:
            Maker fee as percentage (e.g., 0.40 for 0.40%)
        """
        return self._get_config_value('fee_structure.maker_fee', 0.25)

    def get_taker_fee(self) -> float:
        """
        Get taker fee percentage.

        Taker = removes liquidity (market orders, limit orders that fill immediately)

        Returns:
            Taker fee as percentage (e.g., 0.80 for 0.80%)
        """
        return self._get_config_value('fee_structure.taker_fee', 0.40)

    # ============================================
    # Live Execution — Tier 3 Setup
    # ============================================

    def enable_live(
        self,
        credentials_file: str,
        dry_run: bool,
        transport: BrokerTransportConfig,
    ) -> None:
        """
        Enable Tier 3 live execution by loading credentials and broker settings.

        Args:
            credentials_file: Credentials filename (resolved via cascade)
            dry_run: True = validate only, no real orders placed
            transport: Per-broker transport tuning (api_base_url, rate_limit_interval_s,
                       request_timeout_s, poll_interval_ms). poll_interval_ms is read
                       by LiveTradeExecutor, not the adapter itself.
        """
        self._api_key, self._api_secret = self._load_credentials(credentials_file)
        self._api_base_url = transport.api_base_url
        self._dry_run = dry_run
        self._rate_limit_interval_s = transport.rate_limit_interval_s
        self._request_timeout_s = transport.request_timeout_s
        self._live_enabled = True

    def is_live_capable(self) -> bool:
        """
        Whether this adapter supports live order execution.

        Returns:
            True after enable_live() has been called with valid credentials
        """
        return self._live_enabled

    def get_dry_run(self) -> bool:
        """
        Whether dry-run mode is active (venue validates, fills are simulated locally, no money
        moved).

        Returns:
            True if dry_run is enabled
        """
        return self._dry_run

    def reads_venue_account(self) -> bool:
        """
        Whether the account reads reach Kraken. Not in dry run: there every read of open
        orders, closed orders, balances and positions answers itself with an empty result
        (`_do_request_openorders` and its siblings), which describes no account.

        Returns:
            False in dry run
        """
        return not self._dry_run

    # ============================================
    # Live Execution — Tier 3 Methods
    #
    # Tier 3 is split into three pure layers (transport-neutral contract
    # defined on AbstractAdapter):
    #   build_*_payload     — pure, no I/O, no state
    #   do_request_*        — transport (HTTP for Kraken), raises on error
    #   parse_*_response    — pure w.r.t. broker payload (delegates to
    #                          DryRunOrderSimulator on the dry-run branch)
    #
    # LiveRequestProcessor composes these layers directly — see its
    # submit/query/cancel/modify orchestrators. Dry-run flows through the
    # DryRunOrderSimulator owned by this adapter: do_request_* runs the
    # real broker call when validation is still desired (validate=true
    # for submit) and tags the raw with the operation kind; the parse
    # layer hands off to the simulator with the parse-stage receipt stamp.
    # ============================================

    # --- Build payloads (pure) ---

    def build_submit_payload(
        self,
        symbol: str,
        direction: OrderDirection,
        lots: float,
        order_type: OrderType,
        **kwargs
    ) -> Dict[str, str]:
        """
        Build Kraken AddOrder payload from order parameters.

        Pure — no I/O, no state mutation. The validate flag for dry-run
        is appended by the orchestrator, not here.

        Args:
            symbol: Trading symbol (e.g., 'BTCUSD')
            direction: LONG or SHORT
            lots: Order size
            order_type: MARKET, LIMIT, STOP or STOP_LIMIT
            **kwargs: limit_price (LIMIT and STOP_LIMIT), stop_price (STOP/STOP_LIMIT
                trigger), client_order_id (#473)

        Returns:
            Kraken-formatted POST data dict
        """
        pair = self._resolve_kraken_pair(symbol)
        kraken_type = 'buy' if direction == OrderDirection.LONG else 'sell'
        # Only the types this builder knows are mapped. Anything else used to fall through
        # to 'limit' silently — so a STOP_LIMIT, had the executor's gate ever let one through,
        # would have gone on the wire as a plain LIMIT at its limit price. Refusing here is the
        # second line behind the executor's own gate: the wire cannot receive a type the
        # builder has not been taught.
        #
        # STOP maps to Kraken's `stop-loss` rather than `take-profit`: this project's STOP is
        # a breakout entry (buy above the market, sell below), which is exactly how Kraken
        # defines stop-loss. `take-profit` is the inverted side and has no type here.
        if order_type == OrderType.MARKET:
            kraken_ordertype = 'market'
        elif order_type == OrderType.LIMIT:
            kraken_ordertype = 'limit'
        elif order_type == OrderType.STOP:
            kraken_ordertype = 'stop-loss'
        elif order_type == OrderType.STOP_LIMIT:
            kraken_ordertype = 'stop-loss-limit'
        else:
            raise ValueError(
                f'KrakenAdapter cannot build an AddOrder payload for {order_type.value}: '
                f'MARKET, LIMIT, STOP and STOP_LIMIT are mapped to a Kraken ordertype. '
                f'Another type needs its own mapping before the executor may route it.'
            )

        data: Dict[str, str] = {
            'pair': pair,
            'type': kraken_type,
            'ordertype': kraken_ordertype,
            'volume': str(lots),
        }

        # Kraken's two price fields, and their meaning depends on the ordertype:
        #   limit             price = limit
        #   stop-loss         price = TRIGGER
        #   stop-loss-limit   price = TRIGGER, price2 = limit
        # There is no `stopprice` request parameter — that name exists only in Kraken's
        # RESPONSES (OpenOrders / QueryOrders), and sending it would be silently ignored.
        # A resting type with no price is OUR defect, and it must not be posted. Kraken
        # answers `EGeneral:Invalid arguments:price`, which costs a round trip and reads
        # like a venue problem — while the real cause is a caller that named the key
        # something else. The executor's own gate refuses this first; this is the second
        # line behind it, for the same reason the unmapped-type branch raises.
        if order_type == OrderType.LIMIT:
            self._require_price(data, 'price', kwargs.get('limit_price'),
                                order_type, 'limit_price')
        elif order_type == OrderType.STOP:
            self._require_price(data, 'price', kwargs.get('stop_price'),
                                order_type, 'stop_price')
        elif order_type == OrderType.STOP_LIMIT:
            self._require_price(data, 'price', kwargs.get('stop_price'),
                                order_type, 'stop_price')
            self._require_price(data, 'price2', kwargs.get('limit_price'),
                                order_type, 'limit_price')

        # #473 — a key we chose ourselves, so a submit whose answer was lost can still be
        # ASKED about: the txid is exactly what did not arrive. Kraken accepts free-format
        # ASCII up to 18 characters and returns it in OpenOrders / QueryOrders.
        client_order_id = kwargs.get('client_order_id')
        if client_order_id:
            data['cl_ord_id'] = str(client_order_id)[:_CL_ORD_ID_MAX_LEN]

        # The fee in the QUOTE currency, on both sides (#508). The spot books charge it there,
        # and the fee read from the venue's answer is stated there. Kraken's documentation
        # names `fcib` (the base currency) as the default when selling; measured 2026-10-11,
        # this account was charged in ZUSD on every sell and every order read back `fciq`
        # although none was sent. Sending it makes the books' assumption a guarantee rather
        # than the account's present habit. `validate=true` accepts it on both sides.
        data['oflags'] = 'fciq'

        return data

    @classmethod
    def _require_price(
        cls,
        data: Dict[str, str],
        key: str,
        value: Optional[float],
        order_type: OrderType,
        kwarg_name: str,
    ) -> None:
        """
        Write a price field a resting type cannot go on the wire without. Pure.

        `_put_price` treats None as "omit the field", which is right for an optional price.
        For a resting type the price is not optional, and omitting it silently produced an
        order the venue refused for a reason that named its own parameter rather than our
        missing kwarg. Measured 2026-09-07 against the live API: renaming the LIMIT kwarg
        left a caller passing the old name, and the only symptom was
        `EGeneral:Invalid arguments:price` from Kraken.

        Args:
            data: The payload being built, mutated in place
            key: The Kraken field to write
            value: The price, or None — which is the error
            order_type: The type being built, for the message
            kwarg_name: The kwarg this price was expected under, for the message

        Returns:
            None
        """
        if value is None:
            raise ValueError(
                f'KrakenAdapter cannot build an AddOrder payload for '
                f'{order_type.value}: no {kwarg_name} was passed, so Kraken\'s "{key}" '
                f'field would be missing. The venue would refuse this naming its own '
                f'parameter, which hides that the caller used a different kwarg name.'
            )
        cls._put_price(data, key, value)

    @staticmethod
    def _put_price(data: Dict[str, str], key: str, value: Optional[float]) -> None:
        """
        Write a price field, refusing anything Kraken would read as an offset. Pure.

        Kraken's `price` and `price2` accept a leading `+`, `-` or `#`, and a trailing `%`,
        to mean an amount RELATIVE to the last traded price. So `str(-1.5)` is not an error
        the venue reports back — it is a valid order 1.5 below the last trade, at a price
        nobody chose. A non-positive number can only be a defect on our side, and it has to
        fail here rather than execute there.

        Args:
            data: The payload being built, mutated in place
            key: 'price' or 'price2'
            value: The absolute price to send, or None to omit the field
        """
        if value is None:
            return
        if value <= 0:
            raise ValueError(
                f'KrakenAdapter refuses to send {key}={value!r}: Kraken reads a signed or '
                f'percentage-suffixed price as an offset from the last traded price, so a '
                f'non-positive value would place a valid order at an unintended price.'
            )
        data[key] = str(value)

    def build_query_payload(self, broker_ref: str) -> Dict[str, str]:
        """
        Build Kraken QueryOrders payload.

        Pure — no I/O, no state.

        Args:
            broker_ref: Kraken txid

        Returns:
            POST data dict
        """
        return {'txid': broker_ref}

    def build_cancel_payload(self, broker_ref: str) -> Dict[str, str]:
        """
        Build Kraken CancelOrder payload.

        Pure — no I/O, no state.

        Args:
            broker_ref: Kraken txid

        Returns:
            POST data dict
        """
        return {'txid': broker_ref}

    def build_modify_payload(
        self,
        broker_ref: str,
        symbol: str,
        order_type: OrderType,
        new_price: Optional[float] = None,
        new_limit_price: Optional[float] = None,
        new_stop_loss: Optional[float] = None,
        new_take_profit: Optional[float] = None,
    ) -> Dict[str, str]:
        """
        Build Kraken AmendOrder payload.

        Pure — no I/O, no state. Kraken AmendOrder modifies the order
        in-place (no cancel-replace): it targets the order by txid and
        keeps the same order identifiers. No pair is required. AmendOrder
        does not modify SL/TP — those kwargs are accepted for interface
        symmetry and silently ignored here.

        AmendOrder has TWO price fields and they are not interchangeable:
        `trigger_price` activates a triggered type, `limit_price` is what it fills at.
        Everything used to go into `limit_price`, so amending a resting stop's trigger
        would have moved its limit instead — and a STOP_LIMIT's limit amend never left
        the process at all (#500).

        Args:
            broker_ref: Current Kraken txid (the order to amend)
            symbol: Trading symbol — unused (AmendOrder targets by txid)
            order_type: The type being amended — decides which field new_price goes to
            new_price: New limit price, or the new TRIGGER of a triggered type
                (None=no change)
            new_limit_price: New limit price of a STOP_LIMIT (None=no change)
            new_stop_loss: Ignored — Kraken AmendOrder does not modify SL
            new_take_profit: Ignored — Kraken AmendOrder does not modify TP

        Returns:
            POST data dict
        """
        data: Dict[str, str] = {'txid': broker_ref}
        if order_type in (OrderType.STOP, OrderType.STOP_LIMIT):
            self._put_price(data, 'trigger_price', new_price)
            self._put_price(data, 'limit_price', new_limit_price)
        else:
            self._put_price(data, 'limit_price', new_price)
        return data

    def build_trades_query_payload(self, broker_ref: str) -> Dict[str, str]:
        """
        Build Kraken trades-query payload (#326).

        Pure — no I/O, no state. The payload carries only the order's txid;
        do_request_trades_query performs the two-call Kraken pattern
        (QueryOrders trades=true → QueryTrades) internally.

        Args:
            broker_ref: Kraken order txid

        Returns:
            POST data dict
        """
        return {'txid': broker_ref}

    # --- HTTP transport (raises on error) ---

    def do_request_submit(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send AddOrder request to Kraken. Raises on HTTP/API error.

        In dry-run mode, first calls Kraken with validate=true so the
        broker validates pair, lot size, cost minimum, and margin —
        an invalid order still raises and surfaces as REJECTED. On
        successful validation the call hands off to DryRunOrderSimulator
        via a sentinel-tagged dict so parse_submit_response can produce
        the synthetic BrokerResponse with the parse-stage receipt stamp.

        Args:
            payload: Pre-built AddOrder payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        if self._dry_run:
            validated = self._fetch_private(
                '/0/private/AddOrder',
                {**payload, 'validate': 'true'},
            )
            return {
                self._DRY_RUN_SENTINEL: 'submit',
                self._DRY_RUN_VALIDATED: validated,
                'lots': float(payload['volume']),
                # Kraken's two price fields mean different things per ordertype (see
                # build_submit_payload): limit → price is the limit; stop-loss → price is
                # the TRIGGER; stop-loss-limit → price is the trigger and price2 the limit.
                # Split here, where the ordertype is known, so the simulator never receives
                # one field meaning two things.
                'ordertype': payload.get('ordertype'),
                'price': float(payload['price']) if 'price' in payload else None,
                'price2': float(payload['price2']) if 'price2' in payload else None,
            }
        return self._fetch_private('/0/private/AddOrder', payload)

    def do_request_query(self, payload: Dict[str, str]) -> Dict[str, Any]:
        """
        Send QueryOrders request to Kraken. Raises on HTTP/API error.

        Dry-run orders (DRYRUN-* refs) do not exist at the broker —
        delegate to the simulator via a sentinel-tagged dict.

        Args:
            payload: Pre-built QueryOrders payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        broker_ref = payload['txid']
        if self._dry_run or broker_ref.startswith('DRYRUN-'):
            return {
                self._DRY_RUN_SENTINEL: 'query',
                'broker_ref': broker_ref,
            }
        return self._fetch_private('/0/private/QueryOrders', payload)

    def do_request_cancel(self, payload: Dict[str, str]) -> Dict[str, Any]:
        """
        Send CancelOrder request to Kraken. Raises on HTTP/API error.

        Dry-run orders (DRYRUN-* refs) do not exist at the broker —
        delegate to the simulator via a sentinel-tagged dict.

        Args:
            payload: Pre-built CancelOrder payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        broker_ref = payload['txid']
        if self._dry_run or broker_ref.startswith('DRYRUN-'):
            return {
                self._DRY_RUN_SENTINEL: 'cancel',
                'broker_ref': broker_ref,
            }
        return self._fetch_private('/0/private/CancelOrder', payload)

    def do_request_modify(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send AmendOrder request to Kraken. Raises on HTTP/API error.

        Dry-run orders (DRYRUN-* refs) do not exist at the broker —
        delegate to the simulator via a sentinel-tagged dict that
        carries new_price for the in-place amend.

        Args:
            payload: Pre-built AmendOrder payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        broker_ref = payload['txid']
        if self._dry_run or broker_ref.startswith('DRYRUN-'):
            return {
                self._DRY_RUN_SENTINEL: 'modify',
                'broker_ref': broker_ref,
                # BOTH legs. Reading only `limit_price` meant an amended STOP trigger never
                # reached the simulator, so a rehearsal kept watching the old level (#505).
                'new_limit_price': (
                    float(payload['limit_price']) if 'limit_price' in payload else None),
                'new_trigger_price': (
                    float(payload['trigger_price']) if 'trigger_price' in payload else None),
            }
        return self._fetch_private('/0/private/AmendOrder', payload)

    def do_request_trades_query(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fetch per-execution trade records for an order (#326). Two-call Kraken
        pattern internally:
            1. QueryOrders(trades=true)  → list of trade IDs for this order
            2. QueryTrades(txid=ids)     → full trade detail per ID

        Dry-run orders (DRYRUN-* refs) do not produce real trade records —
        returns a sentinel-tagged dict that parse_trades_query_response
        converts to an empty list.

        Args:
            payload: Pre-built trades-query payload (carries the order's txid)

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run; otherwise
            wraps the QueryTrades response under 'trades_raw')
        """
        broker_ref = payload['txid']
        if self._dry_run or broker_ref.startswith('DRYRUN-'):
            return {
                self._DRY_RUN_SENTINEL: 'trades_query',
                'broker_ref': broker_ref,
            }

        # Step 1 — get trade IDs from QueryOrders(trades=true)
        order_resp = self._fetch_private(
            '/0/private/QueryOrders',
            {'txid': broker_ref, 'trades': 'true'},
        )
        order_data = order_resp.get(broker_ref, {})
        trade_ids: List[str] = order_data.get('trades', []) or []
        if not trade_ids:
            return {'broker_ref': broker_ref, 'trades_raw': {}}

        # Step 2 — get full trade detail from QueryTrades (comma-separated ids)
        trades_resp = self._fetch_private(
            '/0/private/QueryTrades',
            {'txid': ','.join(trade_ids)},
        )
        return {'broker_ref': broker_ref, 'trades_raw': trades_resp}

    # --- Parse responses (pure) ---

    @staticmethod
    def _dry_run_prices(
        order_type: OrderType,
        raw: Dict[str, Any],
    ) -> Tuple[Optional[float], Optional[float]]:
        """
        Split Kraken's two AddOrder price fields into the two the simulator names (#505).

        `price` means the limit of a LIMIT and the TRIGGER of a triggered type; `price2` is
        the limit of a stop-limit. One field meaning two things is what let an amend cross a
        STOP_LIMIT's legs, so the meaning is resolved here, where the ordertype is known.

        Args:
            order_type: The order type being submitted
            raw: The sentinel-tagged dry-run dict carrying `price` and `price2`

        Returns:
            (limit_price, trigger_price) — either may be None
        """
        price = raw.get('price')
        price2 = raw.get('price2')
        if order_type == OrderType.LIMIT:
            return price, None
        if order_type == OrderType.STOP:
            return None, price
        if order_type == OrderType.STOP_LIMIT:
            return price2, price
        return None, None

    def parse_submit_response(
        self,
        raw: Dict[str, Any],
        ts_init: datetime,
        direction: Optional[OrderDirection] = None,
        order_type: Optional[OrderType] = None,
    ) -> BrokerResponse:
        """
        Parse Kraken AddOrder response into BrokerResponse.

        Pure w.r.t. broker payload. In dry-run mode delegates to the
        DryRunOrderSimulator (which is stateful — counter + per-order
        tracking) so the response is a freshly-issued PENDING with a
        synthetic DRYRUN-* ref. Real-mode parse is unchanged.

        Args:
            raw: Raw Kraken result dict
            ts_init: When this process received the answer (UTC)
            direction: DRY-RUN only — which side of the quote a fill takes (#505)
            order_type: DRY-RUN only — which fill rule the simulated venue applies

        Returns:
            BrokerResponse — PENDING in both modes; dry-run uses
            simulator-issued synthetic ref
        """
        if raw.get(self._DRY_RUN_SENTINEL) == 'submit':
            if direction is None or order_type is None:
                # Guessing LONG/MARKET here would turn a caller's omission into a plausible
                # wrong fill, which is the one thing the dry-run rewrite exists to prevent.
                raise ValueError(
                    f'❌ Dry-run submit for {raw.get("ordertype")} reached the parse layer '
                    f'without direction/order_type. The orchestrator supplies both; a caller '
                    f'invoking parse_submit_response directly has to as well (#505).')
            limit_price, trigger_price = self._dry_run_prices(order_type, raw)
            response = self._dry_run_simulator.submit(
                lots=raw['lots'],
                ts_init=ts_init,
                direction=direction,
                order_type=order_type,
                limit_price=limit_price,
                trigger_price=trigger_price,
            )
            # The simulator issues the synthetic ref; the VENUE said what it made of the
            # order. Both belong on the response — the ref is ours, the description is
            # Kraken's, and only the second one can be asserted against.
            return replace(response, raw_response=raw.get(self._DRY_RUN_VALIDATED))

        txid_list = raw.get('txid', [])
        broker_ref = txid_list[0] if txid_list else ''
        return BrokerResponse(
            broker_ref=broker_ref,
            status=BrokerOrderStatus.PENDING,
            ts_init=ts_init,
            raw_response=raw,
        )

    def parse_query_response(
        self,
        raw: Dict[str, Any],
        broker_ref: str,
        ts_init: datetime,
        market: Optional[TickData] = None,
    ) -> BrokerResponse:
        """
        Parse Kraken QueryOrders response into BrokerResponse.

        Pure w.r.t. broker payload. In dry-run mode delegates to the
        simulator, which advances the per-order poll counter and answers
        whether the MARKET has reached the order's price (#505). Real-mode parse maps
        Kraken status codes to BrokerOrderStatus and extracts fill
        data when terminal.

        Args:
            raw: Raw Kraken result dict
            broker_ref: The txid that was queried
            ts_init: When this process received the answer (UTC)
            market: DRY-RUN only — the quote when this poll was decided; a real Kraken
                response carries its own state and ignores it

        Returns:
            BrokerResponse with current status
        """
        if raw.get(self._DRY_RUN_SENTINEL) == 'query':
            return self._dry_run_simulator.query(broker_ref, ts_init, market=market)

        # An answer that does not mention the txid is not a state, and it used to become
        # one: `raw.get(broker_ref, {})` then `.get('status', 'pending')` turned "Kraken has
        # never heard of this order" into "it is still working". Measured 2026-09-08 —
        # QueryOrders for a txid Kraken never minted returns `{}`, and the parse reported
        # PENDING with is_terminal False. The same applies to a status WORD we do not map:
        # we cannot name the state, so we must not name one. Both become UNKNOWN.
        order_info = raw.get(broker_ref)
        if order_info is None:
            return BrokerResponse(
                broker_ref=broker_ref,
                status=BrokerOrderStatus.UNKNOWN,
                ts_init=ts_init,
                raw_response=raw,
            )

        kraken_status = order_info.get('status', '')
        status = self._STATUS_MAP.get(kraken_status, BrokerOrderStatus.UNKNOWN)

        # `vol_exec` is read on EVERY status, not only FILLED. Kraken has no
        # PARTIALLY_FILLED: a half-filled order stays `open` and reports what already
        # executed alongside it — so reading the field only on FILLED made a partial fill
        # not merely unhandled but unrepresentable, and the executed half invisible until
        # the rest filled. A CANCELLED or EXPIRED order can carry one too, which is the
        # dangerous form: the venue took part of it and then the order ended.
        filled_lots, fill_price, fill_fee = self._executed_price_and_fee(order_info)
        # When the venue closed the order — Kraken's `closetm`, epoch seconds, documented on
        # QueryOrders for an order it reports closed, cancelled or expired; an open order
        # carries none (#461). The venue's time of the state, beside our receipt
        ts_event = self._close_instant(order_info)

        return BrokerResponse(
            broker_ref=broker_ref,
            status=status,
            fill_price=fill_price,
            filled_lots=filled_lots,
            fill_fee=fill_fee,
            ts_init=ts_init,
            ts_event=ts_event,
            raw_response=raw,
        )

    def parse_cancel_response(
        self,
        raw: Dict[str, Any],
        broker_ref: str,
        ts_init: datetime,
    ) -> BrokerResponse:
        """
        Parse Kraken CancelOrder response into BrokerResponse.

        Pure w.r.t. broker payload. Dry-run path delegates to the
        simulator so the cancelled ref is removed from its internal
        state (so subsequent queries do not see PENDING).

        The answer is READ, not assumed (#487). Kraken reports how many orders it actually
        cancelled; `count: 0` with no error means the cancel named nothing, and reporting
        that as CANCELLED drops a resting order from our books while the venue keeps
        working it. It becomes UNKNOWN — the venue answered and its answer says nothing
        about this order, which calls for a wider read rather than a booking.

        Measured 2026-09-13 (`probe_kraken_order_identity.py`): Kraken does not in fact
        produce `count: 0` for an order that is already gone — it raises
        `EOrder:Unknown order` (or `EOrder:Invalid order` for a reference it never minted),
        which the §43 ladder classifies before this parser is reached. So on THIS venue the
        zero branch is unreachable; it is here for the contract Kraken documents and for the
        second adapter (#209), not because it fires today.

        Args:
            raw: Raw Kraken result dict
            broker_ref: The txid that was cancelled
            ts_init: When this process received the answer (UTC)

        Returns:
            BrokerResponse(status=CANCELLED), or UNKNOWN when nothing was cancelled
        """
        if raw.get(self._DRY_RUN_SENTINEL) == 'cancel':
            return self._dry_run_simulator.cancel(broker_ref, ts_init)

        # A missing `count` is NOT read as zero: an answer that does not carry the field
        # says nothing either way, and defaulting it to 0 would invent a refusal.
        count = raw.get('count')
        cancelled = count is None or int(count) > 0

        return BrokerResponse(
            broker_ref=broker_ref,
            status=BrokerOrderStatus.CANCELLED if cancelled else BrokerOrderStatus.UNKNOWN,
            ts_init=ts_init,
            raw_response=raw,
        )

    def parse_modify_response(
        self,
        raw: Dict[str, Any],
        original_broker_ref: str,
        ts_init: datetime,
    ) -> BrokerResponse:
        """
        Parse Kraken AmendOrder response into BrokerResponse.

        Pure w.r.t. broker payload. AmendOrder modifies the order in-place:
        the order identifiers stay the same, so the broker_ref is unchanged
        (the response carries an amend_id in raw_response for auditing). No
        index swap is required. Dry-run path delegates to the simulator,
        which applies the new price in-place under the same ref.

        Args:
            raw: Raw Kraken result dict
            original_broker_ref: The order's txid (unchanged by the amend)
            ts_init: When this process received the answer (UTC)

        Returns:
            BrokerResponse with the unchanged broker_ref
        """
        if raw.get(self._DRY_RUN_SENTINEL) == 'modify':
            return self._dry_run_simulator.modify(
                broker_ref=raw['broker_ref'],
                ts_init=ts_init,
                new_limit_price=raw['new_limit_price'],
                new_trigger_price=raw['new_trigger_price'],
            )

        return BrokerResponse(
            broker_ref=original_broker_ref,
            status=BrokerOrderStatus.PENDING,
            ts_init=ts_init,
            raw_response=raw,
        )

    def parse_trades_query_response(
        self,
        raw: Dict[str, Any],
        broker_ref: str,
        order_id: str,
    ) -> List[BrokerTrade]:
        """
        Parse Kraken QueryTrades response into List[BrokerTrade] (#326).

        Pure w.r.t. broker payload. Maps each tradeid → BrokerTrade. Kraken
        fields: ordertxid (parent), pair, time (Unix seconds), type
        (buy/sell), ordertype (limit-class = maker), price, vol, fee.

        Dry-run sentinel returns an empty list — synthetic dry-run orders
        do not produce real per-execution detail. Documented limitation.

        Args:
            raw: Raw Kraken result dict (output of do_request_trades_query)
            broker_ref: The order's broker_ref (cross-checked against ordertxid)
            order_id: OUR internal order_id (injected into every BrokerTrade)

        Returns:
            List of BrokerTrade records, empty if order produced no trades
            (or dry-run path)
        """
        if raw.get(self._DRY_RUN_SENTINEL) == 'trades_query':
            return []

        trades_raw: Dict[str, Any] = raw.get('trades_raw', {}) or {}
        out: List[BrokerTrade] = []
        for trade_id, trade_data in trades_raw.items():
            is_maker = self._maker_from_trade(trade_data)
            # Kraken returns 'buy'/'sell' natively — direct mapping to OrderSide.
            side = (
                OrderSide.BUY
                if trade_data.get('type') == 'buy'
                else OrderSide.SELL
            )
            fee_currency = self._resolve_quote_currency_from_pair(
                trade_data.get('pair', '')
            )
            out.append(BrokerTrade(
                trade_id=trade_id,
                parent_broker_ref=trade_data.get('ordertxid', broker_ref),
                order_id=order_id,
                volume=float(trade_data.get('vol', 0.0)),
                price=float(trade_data.get('price', 0.0)),
                fee=float(trade_data.get('fee', 0.0)),
                fee_currency=fee_currency,
                timestamp=datetime.fromtimestamp(
                    float(trade_data.get('time', 0.0)),
                    tz=timezone.utc,
                ),
                side=side,
                is_maker=is_maker,
            ))
        return out

    # ============================================
    # Tier 3 — Broker Truth-Pull (#151 Reconciliation)
    # ============================================
    #
    # In dry-run, the pulls return empty (a sentinel-tagged dict the parser maps
    # to []/{}): synthetic dry-run state has no symbol/direction detail to
    # reconstruct broker truth, and the Reconciler skips DRYRUN-* refs anyway.
    # OpenPositions is margin-only — empty on Kraken spot.
    # ============================================

    def _build_openorders_payload(self) -> Dict[str, str]:
        """
        Build Kraken OpenOrders payload. Pure.

        Returns:
            POST data dict (no required params)
        """
        return {}

    def _build_closedorders_payload(
        self,
        start: datetime,
        end: datetime,
        client_order_id: Optional[str] = None,
        close_time_only: bool = False,
        cursor: Optional[str] = None,
    ) -> Dict[str, str]:
        """
        Build Kraken ClosedOrders payload. Pure.

        Kraken takes the range as unix SECONDS. `cl_ord_id` narrows it to one wire key and
        is measured to work here without a txid (2026-09-13) — which QueryOrders does NOT
        do, and that asymmetry is the reason this route exists at all.

        The range filters on the open AND the close time by default (`closetime=both`:
        start < opentm and closetm <= end), so an order sent before `start` and filled after
        it is not in the answer. The boot read asks with `close_time_only`, which filters on
        the close time alone (start < closetm <= end), and pages with a cursor, the way
        Kraken's reference documents both (2026-11-26).

        Args:
            start: Range start (UTC, exclusive)
            end: Range end (UTC, inclusive)
            client_order_id: Our wire key, when the question is about one order
            close_time_only: Filter on the close time alone, and page with a cursor
            cursor: The cursor the previous page answered with, for the next page

        Returns:
            POST data dict
        """
        payload = {
            'start': str(int(start.timestamp())),
            'end': str(int(end.timestamp())),
        }
        if client_order_id:
            payload['cl_ord_id'] = str(client_order_id)[:_CL_ORD_ID_MAX_LEN]
        if close_time_only:
            payload['closetime'] = 'close'
            payload['with_cursor'] = 'true'
        if cursor:
            payload['cursor'] = cursor
        return payload

    def read_closed_orders(self, start: datetime, end: datetime) -> ClosedOrdersRead:
        """
        Read every order of the account that closed inside a range, page by page.

        Kraken answers 50 orders a page and names the next page with `cursor.next`; the read
        follows it until it is absent, up to a cap of pages. The whole read is one call of the
        caller's ladder, so a page that fails fails the read, and a retry starts over — a read
        changes nothing at the venue.

        Args:
            start: Range start (UTC, exclusive)
            end: Range end (UTC, inclusive)

        Returns:
            The orders that closed inside the range, and whether the read reached its end
        """
        orders: List[BrokerOrder] = []
        cursor: Optional[str] = None
        for page in range(1, _CLOSED_ORDERS_PAGE_CAP + 1):
            raw = self._do_request_closedorders(self._build_closedorders_payload(
                start, end, close_time_only=True, cursor=cursor))
            orders.extend(self._parse_closedorders_response(raw))
            cursor = self._next_closedorders_cursor(raw)
            if cursor is None:
                return ClosedOrdersRead(orders=orders, complete=True, pages=page)
        return ClosedOrdersRead(orders=orders, complete=False, pages=_CLOSED_ORDERS_PAGE_CAP)

    def _next_closedorders_cursor(self, raw: Dict[str, Any]) -> Optional[str]:
        """
        The cursor of the next ClosedOrders page, when the answer names one. Pure.

        Args:
            raw: Raw Kraken result dict of one page

        Returns:
            The cursor, or None on the last page and in a dry run
        """
        if raw.get(self._DRY_RUN_SENTINEL) is not None:
            return None
        cursor_block = raw.get('cursor') or {}
        next_cursor = cursor_block.get('next') if isinstance(cursor_block, dict) else None
        return str(next_cursor) if next_cursor else None

    def _build_balance_payload(self) -> Dict[str, str]:
        """
        Build Kraken Balance payload. Pure.

        Returns:
            POST data dict (no required params)
        """
        return {}

    def _build_openpositions_payload(self) -> Dict[str, str]:
        """
        Build Kraken OpenPositions payload. Pure.

        Returns:
            POST data dict (docalcs=true → broker computes net P&L)
        """
        return {'docalcs': 'true'}

    def _do_request_openorders(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fetch open (resting) orders from Kraken. Raises on HTTP/API error.

        Dry-run returns a sentinel-tagged dict → empty parse.

        Args:
            payload: Pre-built OpenOrders payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        if self._dry_run:
            return {self._DRY_RUN_SENTINEL: 'openorders'}
        return self._fetch_private('/0/private/OpenOrders', payload)

    def _do_request_closedorders(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fetch closed (terminal) orders from Kraken. Raises on HTTP/API error.

        Dry-run returns a sentinel-tagged dict → empty parse.

        Args:
            payload: Pre-built ClosedOrders payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        if self._dry_run:
            return {self._DRY_RUN_SENTINEL: 'closedorders'}
        return self._fetch_private('/0/private/ClosedOrders', payload)

    def _do_request_balance(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fetch account balances from Kraken. Raises on HTTP/API error.

        Dry-run returns a sentinel-tagged dict → empty parse.

        Args:
            payload: Pre-built Balance payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run)
        """
        if self._dry_run:
            return {self._DRY_RUN_SENTINEL: 'balance'}
        return self._fetch_private('/0/private/Balance', payload)

    def _do_request_openpositions(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fetch open positions from Kraken (margin only). Raises on HTTP/API error.

        Dry-run returns a sentinel-tagged dict → empty parse.

        Args:
            payload: Pre-built OpenPositions payload

        Returns:
            Raw Kraken result dict (sentinel-tagged in dry-run; empty on spot)
        """
        if self._dry_run:
            return {self._DRY_RUN_SENTINEL: 'openpositions'}
        return self._fetch_private('/0/private/OpenPositions', payload)

    @staticmethod
    def _maker_from_trade(trade_data: Dict[str, Any]) -> bool:
        """
        Whether a fill provided liquidity — the VENUE's answer where it gives one. Pure.

        Kraken's QueryTrades carries a `maker` boolean per fill. It used to be ignored in
        favour of inferring from the ordertype, which is wrong in a way that cannot be seen
        from our side: a `stop-loss-limit` whose limit crosses the book the moment it
        triggers is a TAKER, and every one of them was booked as a maker. Our own synthetic
        fee derives maker-ness the same way, so a fee-drift audit (#327) compared a wrong
        estimate against a wrongly-parsed truth and saw agreement.

        The ordertype inference stays as the fallback for a payload that carries no flag —
        a limit-class order rests more often than not, so it is the better guess, but it
        IS a guess and the venue's own field wins.

        Args:
            trade_data: One Kraken trade record

        Returns:
            True when the fill provided liquidity
        """
        declared = trade_data.get('maker')
        if isinstance(declared, bool):
            return declared

        ordertype = str(trade_data.get('ordertype', ''))
        return (
            ordertype.startswith('limit')
            or ordertype in ('take-profit-limit', 'stop-loss-limit')
        )

    def _parse_openorders_response(self, raw: Dict[str, Any]) -> List[BrokerOrder]:
        """
        Parse Kraken OpenOrders response into List[BrokerOrder]. Pure.

        Kraken shape: {'open': {txid: {status, descr:{pair,type,ordertype,price}, vol, ...}}}.

        An ordertype this adapter cannot name becomes OrderType.UNKNOWN rather than LIMIT.
        The row is still returned — the venue reported it, and the exclusive-account check
        (#489) asks whether a stranger is working our symbol, so dropping it would hide the
        one order most worth seeing.

        Args:
            raw: Raw Kraken result dict (output of _do_request_openorders)

        Returns:
            List of BrokerOrder (empty in dry-run / when none open)
        """
        if raw.get(self._DRY_RUN_SENTINEL) is not None:
            return []

        return [
            self._broker_order_from_entry(txid, info, BrokerOrderStatus.PENDING)
            for txid, info in (raw.get('open', {}) or {}).items()
        ]

    def _broker_order_from_entry(
        self,
        txid: str,
        info: Dict[str, Any],
        unmapped_status: BrokerOrderStatus,
    ) -> BrokerOrder:
        """
        Convert one Kraken order entry into a BrokerOrder. Pure.

        Shared by the OPEN and CLOSED pulls, which report the same per-order shape under
        two different top-level keys — the only thing that differs is what an unmappable
        status word should fall back to.

        Args:
            txid: The venue's reference, i.e. the key of this entry
            info: The entry body as the venue reported it
            unmapped_status: What a status word this adapter cannot name becomes

        Returns:
            The parsed BrokerOrder, carrying the untouched entry for forensics
        """
        descr = info.get('descr', {}) or {}
        kraken_type = descr.get('type', 'buy')
        # A MISSING ordertype used to default to 'limit', which is the same lie as the
        # unknown-type fallback and harder to notice — there is nothing to name in the
        # report either.
        kraken_ordertype = descr.get('ordertype') or ''
        status = self._STATUS_MAP.get(info.get('status', ''), unmapped_status)
        price, stop_price = self._prices_from_descr(kraken_ordertype, descr)
        _, average_fill_price, reported_fee = self._executed_price_and_fee(info)
        return BrokerOrder(
            broker_ref=txid,
            symbol=self._resolve_symbol_from_pair(descr.get('pair', '')),
            direction=OrderDirection.LONG if kraken_type == 'buy' else OrderDirection.SHORT,
            order_type=self._ORDERTYPE_MAP.get(kraken_ordertype, OrderType.UNKNOWN),
            lots=float(info.get('vol', 0.0)),
            # `vol` is the ORIGINAL size; `vol_exec` is what already executed. Adoption
            # needs both, or it rebuilds a half-filled order at full size (#355).
            filled_lots=float(info.get('vol_exec', 0.0) or 0.0),
            status=status,
            price=price,
            stop_price=stop_price,
            # #473 — read our own key back. Without it a resting order we placed and a
            # resting order somebody else placed are the same unknown row.
            client_order_id=info.get('cl_ord_id') or None,
            ts_event=self._close_instant(info),
            # #652 — what a found fill is booked at, read by the rule the status answer is
            average_fill_price=average_fill_price,
            reported_fee=reported_fee,
            raw=info,
        )

    @staticmethod
    def _executed_price_and_fee(
        info: Dict[str, Any],
    ) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """
        What an order executed, at what average price and for what fee — read only where volume is. Pure.

        `price` is Kraken's average execution price and is meaningless at zero volume. `fee` is the
        order's total fee in the quote currency, for everything it has executed (#508). Measured
        2026-10-11: present in the first answer that says closed, equal to the sum of the order's
        trade fees, unchanged on later reads. Read where volume is, like the price beside it; an
        answer with volume and no fee field reports none. One rule for the status answer and for an
        order of the open and closed lists, which carry the same per-order shape.

        Args:
            info: One order entry as the venue reported it

        Returns:
            (executed lots, average price, fee) — all None where nothing executed; the fee None
            where the answer carries none
        """
        executed = float(info.get('vol_exec', 0.0) or 0.0)
        if executed <= 0.0:
            return None, None, None
        price = float(info.get('price', 0.0) or 0.0)
        raw_fee = info.get('fee')
        fee = float(raw_fee) if raw_fee not in (None, '') else None
        return executed, price, fee

    @staticmethod
    def _close_instant(info: Dict[str, Any]) -> Optional[datetime]:
        """
        When the venue closed an order: Kraken's `closetm`, epoch seconds. Pure.

        Args:
            info: One order entry as the venue reported it

        Returns:
            The close instant in UTC, or None for an order that carries none (a working one)
        """
        close_seconds = float(info.get('closetm') or 0.0)
        return (datetime.fromtimestamp(close_seconds, tz=timezone.utc)
                if close_seconds > 0.0 else None)

    def _parse_closedorders_response(self, raw: Dict[str, Any]) -> List[BrokerOrder]:
        """
        Parse Kraken ClosedOrders response into List[BrokerOrder]. Pure.

        Kraken shape: {'closed': {txid: {...}}, 'count': N} — the same per-order body as
        OpenOrders, under a different key.

        An unmappable status becomes UNKNOWN rather than PENDING: the venue put this order
        in the CLOSED bucket, so calling it "still working" would be the exact inversion
        the query parser was corrected for on 2026-09-08.

        Args:
            raw: Raw Kraken result dict (output of _do_request_closedorders)

        Returns:
            List of BrokerOrder (empty in dry-run / when the range holds none)
        """
        if raw.get(self._DRY_RUN_SENTINEL) is not None:
            return []

        return [
            self._broker_order_from_entry(txid, info, BrokerOrderStatus.UNKNOWN)
            for txid, info in (raw.get('closed', {}) or {}).items()
        ]

    @classmethod
    def _prices_from_descr(
        cls, kraken_ordertype: str, descr: Dict[str, Any]
    ) -> Tuple[Optional[float], Optional[float]]:
        """
        Split Kraken's two price fields into a limit price and a trigger price. Pure.

        Kraken reports both in one family and their meaning depends on the ordertype:
        `descr.price` is the limit price of a `limit` order but the TRIGGER of every
        stop / take-profit type, and `descr.price2` is the limit price of the `-limit`
        variants. A trailing type reports OFFSETS in the same fields, so neither is a
        price at all and both are left unread — a trailing offset taken for a level is
        wrong by the whole distance to the market and looks entirely plausible.

        Args:
            kraken_ordertype: Raw `descr.ordertype` string as the venue reported it
            descr: The raw `descr` block

        Returns:
            (limit price or None, trigger price or None)
        """
        if kraken_ordertype in cls._OFFSET_PRICED_ORDERTYPES:
            return None, None

        primary = float(descr.get('price', 0.0) or 0.0) or None
        secondary = float(descr.get('price2', 0.0) or 0.0) or None

        if kraken_ordertype in cls._TRIGGER_PRICED_ORDERTYPES:
            return secondary, primary
        if kraken_ordertype in cls._ORDERTYPE_MAP:
            return primary, None
        # An ordertype we cannot name: the fields exist but their meaning does not.
        return None, None

    def _parse_balance_response(self, raw: Dict[str, Any]) -> Dict[str, float]:
        """
        Parse Kraken Balance response into an asset → amount dict. Pure.

        Kraken shape: {asset_code: amount_str}. Zero balances are dropped.
        Asset codes stay in Kraken form (e.g. 'ZUSD', 'XETH') — normalization
        to standard codes is the Reconciler's concern.

        Args:
            raw: Raw Kraken result dict (output of _do_request_balance)

        Returns:
            Balance dict (empty in dry-run)
        """
        if raw.get(self._DRY_RUN_SENTINEL) is not None:
            return {}

        out: Dict[str, float] = {}
        for asset, amount_str in (raw or {}).items():
            try:
                amount = float(amount_str)
            except (TypeError, ValueError):
                continue
            if amount != 0.0:
                out[asset] = amount
        return out

    def _parse_openpositions_response(self, raw: Dict[str, Any]) -> List[BrokerPosition]:
        """
        Parse Kraken OpenPositions response into List[BrokerPosition]. Pure.

        Margin only — empty on Kraken spot. Kraken shape:
        {txid: {pair, type, vol, cost, net, ...}}. entry_price = cost / vol.

        Args:
            raw: Raw Kraken result dict (output of _do_request_openpositions)

        Returns:
            List of BrokerPosition (empty in dry-run / on spot)
        """
        if raw.get(self._DRY_RUN_SENTINEL) is not None:
            return []

        out: List[BrokerPosition] = []
        for txid, info in (raw or {}).items():
            kraken_type = info.get('type', 'buy')
            vol = float(info.get('vol', 0.0))
            cost = float(info.get('cost', 0.0))
            out.append(BrokerPosition(
                symbol=self._resolve_symbol_from_pair(info.get('pair', '')),
                direction=OrderDirection.LONG if kraken_type == 'buy' else OrderDirection.SHORT,
                lots=vol,
                entry_price=(cost / vol) if vol else 0.0,
                broker_ref=txid,
                unrealized_pnl=float(info['net']) if 'net' in info else None,
                margin_used=float(info['margin']) if 'margin' in info else None,
                raw=info,
            ))
        return out

    def _resolve_symbol_from_pair(self, pair: str) -> str:
        """
        Resolve a Kraken pair string back to the standard symbol from broker config.

        Reverse of _resolve_kraken_pair. Falls back to the pair string itself
        when no kraken_pair_name match is found.

        Args:
            pair: Kraken pair string (e.g., 'XETHZUSD')

        Returns:
            Standard symbol (e.g., 'ETHUSD') or the pair string on no match
        """
        if not pair:
            return ''
        symbols = self.broker_config.get('symbols', {}) or {}
        for symbol, symbol_info in symbols.items():
            if symbol_info.get('kraken_pair_name') == pair:
                return symbol
        return pair

    # ============================================
    # Kraken REST API — HTTP + Signing
    # ============================================

    def _fetch_private(self, endpoint: str, data: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Signed POST to Kraken private API — every private call funnels through here.

        Delegates to _do_fetch_private via the broker-agnostic _timed_call wrapper
        so the API monitor (#351) records per-endpoint latency/errors. The timing
        includes the rate-limit throttle (the real event-loop-blocking cost).

        Args:
            endpoint: API path (e.g., '/0/private/AddOrder')
            data: Optional POST data

        Returns:
            API result dict
        """
        return self._timed_call(endpoint, lambda: self._do_fetch_private(endpoint, data))

    def _do_fetch_private(self, endpoint: str, data: Optional[Dict] = None) -> Dict[str, Any]:
        """
        POST request to Kraken private API with HMAC-SHA512 signing.

        A request that did not complete — a transport fault or an HTTP status — raises
        ConnectionAttemptFailedError carrying whether retrying could help (#473), so the
        caller's ladder does not have to guess from a message string; so does an answer the
        venue documents as "not now" (`kraken_error_codes`). Any other error in the answer is
        the venue's answer, raised as ConnectionError.

        Args:
            endpoint: API path (e.g., '/0/private/AddOrder')
            data: Optional POST data

        Returns:
            API result dict
        """
        if data is None:
            data = {}

        # Serialize private calls under one lock: Kraken requires a strictly
        # increasing nonce PER API key. Concurrent calls (worker thread +
        # reconciler) would otherwise collide on the same millisecond or reach
        # Kraken out of nonce order → "Invalid nonce". Holding the lock through
        # the POST guarantees unique nonces AND in-order delivery.
        with self._private_lock:
            self._enforce_rate_limit()
            headers = self._sign_request(endpoint, data)
            url = f'{self._api_base_url}{endpoint}'
            response = send_classified(
                lambda: requests.post(
                    url,
                    headers=headers,
                    data=data,
                    timeout=self._request_timeout_s,
                ),
                endpoint,
            )

        try:
            result = response.json()
        except ValueError as error:
            # The venue answered and the body is no JSON: a write it carried may have been
            # executed, so this is neither a transport fault nor a refusal (#669)
            raise UnreadableVenueAnswerError(
                f'{endpoint} answered HTTP {response.status_code} with a body that is not '
                f'JSON ({error})') from error
        if not isinstance(result, dict):
            raise UnreadableVenueAnswerError(
                f'{endpoint} answered HTTP {response.status_code} with JSON that is no object '
                f'({type(result).__name__})')
        # A Kraken-level error is the VENUE speaking, not a transport fault — it stays a
        # plain ConnectionError and therefore classifies TERMINAL. Retrying "Insufficient
        # funds" forever would report their outage for our order. The exceptions are the codes
        # Kraken documents as the venue not answering at all (#598): a read retries them, a
        # write comes back UNRESOLVED and is resolved by asking
        raise_for_kraken_errors(result.get('error', []))

        return result.get('result', {})

    def _sign_request(self, url_path: str, data: Dict) -> Dict[str, str]:
        """
        Create HMAC-SHA512 signed headers for private API request.

        Args:
            url_path: API endpoint path (e.g., '/0/private/AddOrder')
            data: POST data dict (nonce is added automatically)

        Returns:
            Headers dict with API-Key and API-Sign
        """
        # Strictly increasing per API key: the time component keeps the nonce
        # above the previous session's last value (across restarts); max(.., +1)
        # guarantees a strict increase within this process (same-ms / concurrency).
        # Called only under self._private_lock, so the _last_nonce update is safe.
        nonce_int = max(int(time.time() * 1000), self._last_nonce + 1)
        self._last_nonce = nonce_int
        nonce = str(nonce_int)
        data['nonce'] = nonce

        post_data = urllib.parse.urlencode(data)
        encoded = (nonce + post_data).encode()
        message = url_path.encode() + hashlib.sha256(encoded).digest()

        signature = hmac.new(
            base64.b64decode(self._api_secret),
            message,
            hashlib.sha512,
        )

        return {
            'API-Key': self._api_key,
            'API-Sign': base64.b64encode(signature.digest()).decode(),
        }

    def _enforce_rate_limit(self) -> None:
        """Enforce minimum interval between API calls."""
        now = time.monotonic()
        elapsed = now - self._last_request_time
        if elapsed < self._rate_limit_interval_s:
            time.sleep(self._rate_limit_interval_s - elapsed)
        self._last_request_time = time.monotonic()

    # ============================================
    # Symbol Mapping
    # ============================================

    def _resolve_kraken_pair(self, symbol: str) -> str:
        """
        Resolve standard symbol to Kraken pair name for order API calls.

        Uses kraken_pair_name from broker config (static or live-fetched).

        Args:
            symbol: Standard symbol (e.g., 'BTCUSD')

        Returns:
            Kraken pair name (e.g., 'XBTUSD')
        """
        symbol_info = self.broker_config.get('symbols', {}).get(symbol, {})
        pair_name = symbol_info.get('kraken_pair_name', '')
        if pair_name:
            return pair_name

        # Last resort: return symbol as-is
        return symbol

    def _resolve_quote_currency_from_pair(self, pair: str) -> str:
        """
        Resolve a Kraken pair string to the quote currency from broker config.

        Used by parse_trades_query_response to fill BrokerTrade.fee_currency.
        Iterates broker_config symbols looking for a kraken_pair_name match.
        Falls back to 'USD' if no match (most spot pairs are USD-quoted).

        Args:
            pair: Kraken pair string (e.g., 'XBTUSD', 'XETHZUSD')

        Returns:
            Quote currency code (e.g., 'USD', 'EUR')
        """
        if not pair:
            return 'USD'
        symbols = self.broker_config.get('symbols', {}) or {}
        for symbol_info in symbols.values():
            if symbol_info.get('kraken_pair_name') == pair:
                return symbol_info.get('quote_currency', 'USD')
        return 'USD'

    # ============================================
    # Credentials Loading
    # ============================================

    @staticmethod
    def _load_credentials(credentials_filename: str) -> tuple:
        """
        Load API credentials via cascade: user_configs/credentials/ → configs/credentials/.

        Args:
            credentials_filename: Credentials filename (e.g., 'venues/kraken_credentials.json')

        Returns:
            (api_key, api_secret) tuple
        """
        # The cascade is the framework's, so a venue package carries no copy of it (#328);
        # what this venue adds is which keys it reads from the file.
        cred_path = resolve_credentials_file(credentials_filename)
        if cred_path is None:
            raise FileNotFoundError(
                f"Credentials file not found. Expected at:\n"
                f"  {workspace_credentials_path(credentials_filename)} (user override)\n"
                f"  {tracked_credentials_path(credentials_filename)} (default)\n"
                f"Create one with {{'api_key': '...', 'api_secret': '...'}}"
            )

        assert_real_credential(cred_path, 'Enabling live Kraken execution')

        with open(cred_path, 'r') as f:
            creds = json.load(f)

        api_key = creds.get('api_key', '')
        api_secret = creds.get('api_secret', '')

        if not api_key or not api_secret:
            raise ValueError(
                f"Credentials file missing 'api_key' or 'api_secret': {cred_path}"
            )

        return api_key, api_secret
