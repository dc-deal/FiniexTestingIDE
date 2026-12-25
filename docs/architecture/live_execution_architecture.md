# Live Execution Architecture

Order execution on the live execution stack — the `LiveTradeExecutor` every AutoTrader session
runs, mock sessions included — via the broker adapter API. This document covers all components
specific to that stack, the broker polling flow, and its open issues.

For shared architecture (AbstractTradeExecutor, fill processing, portfolio, design decisions): see [architecture_execution_layer.md](architecture_execution_layer.md)
For tick flow comparison (Backtesting vs Live): see [simulation_vs_autotrader_flow.md](simulation_vs_autotrader_flow.md)

---

## LiveTradeExecutor (extends AbstractTradeExecutor)

Live execution via broker adapter API. Delegates pending order management to LiveRequestProcessor.

**Key characteristic:** Routes orders through `adapter.execute_order()`, polls broker via
`adapter.check_order_status()`, and calls the *same*
`_fill_open_order(pending_order, fill_price=broker_price)` /
`_fill_close_order(pending_order, fill_price=broker_price)` from the base — identical portfolio
logic, zero duplication.

**Constructor validation:** Requires `adapter.is_live_capable() == True`. Takes optional `TimeoutConfig` (default: 30s timeout).

**Order flow:**
1. `open_order()` — Validates, calls `adapter.execute_order()`, routes by type:
   - **MARKET** → `LiveRequestProcessor` (short-lived pipeline tracking)
   - **LIMIT** → `_active_limit_orders` (shadow state, inherited from base)
2. `_process_pending_orders()` — Two-phase polling on a tick:
   - **Phase 1**: Polls `LiveRequestProcessor` for MARKET order fills/rejections/timeouts
   - **Phase 2**: `_process_active_orders()` — polls broker for active LIMIT order fills

   The heartbeat asks about both kinds as well, asynchronously: resting orders through
   `_process_active_orders()`, MARKET orders and closes through `_process_pipeline_orders()`.
   A market order at Kraken is answered with a reference alone and its fill shows only to a
   later read, so a status read on ticks only would never see a fill made in a quiet feed.
3. `_handle_broker_response()` — Dispatches FILLED → `_fill_open_order()`, REJECTED → `_order_history`;
   CANCELLED or EXPIRED by the venue books what executed and otherwise drops the order as cancelled —
   never as a rejection
4. `_handle_timeout()` — Asks the venue before it books anything: a final answer is booked by the
   ordinary route, an order still working is cancelled and given up, and an order nobody could ask
   about is handed to the #487 resolution once (see *Timeout Detection* below)
5. `cancel_limit_order()` — Cancels at broker + removes from `_active_limit_orders`

**Feature gating:** MARKET, LIMIT, STOP and STOP_LIMIT supported (#500). TRAILING_STOP and ICEBERG
are rejected — Kraken offers both, this pipeline builds neither, and the pre-flight intersects the
adapter's declaration with the executor's own set so the message names whichever side is short.

**Testable via MockBrokerAdapter** — no real broker needed for pipeline verification.

---

## LiveRequestProcessor (extends AbstractPendingOrderManager)

Live-specific pending order manager. Adds broker reference tracking, timeout detection, and fill/rejection marking from broker responses.

**Internal state:** `_broker_ref_index: Dict[str, str]` maps broker_ref → order_id for O(1) lookup when broker responds.

**What it adds** — the methods themselves stand in `live_request_processor.py`; these are the roles:
- **The pending book by broker reference:** an order is registered when it is sent (`register_pending_open`,
  `register_pending_close`), indexed by the reference the venue gives it, and leaves when the venue's answer
  ends it (`mark_filled`, `mark_rejected`); `check_timeouts()` returns orders past their fill-timeout deadline on
  the monotonic clock without removing them — the caller decides.
- **The request worker:** every write and read to the venue — submit, modify, cancel, position modify, status
  query, the resolution's read, the trades query — goes into an outbox as a job (`submit_*_async`), runs on one
  worker thread, and its answer comes back through an inbox the main thread drains on each pass
  (`drain_inbox`), so a slow venue never blocks the loop.

**The worker survives every job (#669).** A job whose dispatcher raises is logged at ERROR — it reaches the
session's error pot, so the run grades `FINISHED_WITH_ERRORS` — and is answered as unknown: a write `UNRESOLVED`,
which the resolution of a lost answer (#487) takes over by asking the venue, a read as a failed read, asked
again. The worker takes the next job; it ends only through `stop_worker()`. Each dispatcher puts its answer once,
as its last step, so a crashed job is never answered twice.

**Only what the venue refused is a refusal.** A write's answer depends on where it failed:

| Stage | Raised | Answer |
|---|---|---|
| building the request | nothing was sent | `REJECTED`, "not sent", ERROR |
| the venue call | a transport fault | `UNRESOLVED` (#473) |
| the venue call | the venue's refusal (Kraken raises it in its call layer) | `REJECTED` |
| the venue call | `UnreadableVenueAnswerError` — the venue answered and its body could not be read | `UNRESOLVED`, ERROR — on the synchronous write paths too |
| reading the answer (`parse_*`) | the call returned, so the venue may hold the order | `UNRESOLVED`, ERROR |

A submit's request is built on the caller's thread, so a submit starts at the call. A position modify is refused
as not supported, before anything is sent, while no adapter implements it.

The calls the loop makes on its own thread — the fill timeout's status read and cancel, a stop's give-up — answer
the same way: an answer that cannot be read is a failed read or an `UNRESOLVED` write, and the order goes to the
resolution. It never ends the loop's pass with an exception, which in a live session would end the session.

---

## Broker Reference Lifecycle (Poll-Flow)

The `broker_ref` is the bridge between our internal order tracking and the broker's system. This is the concrete flow for a live order from submission to fill:

### 1. Order Submission → broker_ref Received

```
LiveTradeExecutor.open_order(request: OpenOrderRequest)
    │
    ├── adapter.execute_order(symbol, direction, lots, order_type, **order_kwargs)
    │   └── BrokerResponse(broker_ref="MT5-12345", status=PENDING)
    │
    └── order_tracker.submit_order(
            order_id="USDJPY_1",          # internal ID
            broker_ref="MT5-12345",        # broker's reference
            symbol="USDJPY", direction=LONG, lots=0.1
        )
        └── _broker_ref_index["MT5-12345"] = "USDJPY_1"   # O(1) index
```

### 2. Next Tick → Broker Polling

```
live_executor.resolve_due(stamp)          # after the instant's ticks (#461)
    └── _process_pending_orders()
        │
        ├── for pending in order_tracker.get_pending_orders():
        │       │
        │       └── adapter.check_order_status(pending.broker_ref)
        │           └── BrokerResponse(status=FILLED, fill_price=156.500)
        │
        └── _handle_broker_response(pending, response)
                │
                ├── FILLED:
                │   ├── order_tracker.mark_filled(broker_ref="MT5-12345", fill_price=156.500)
                │   │   └── removes from _pending_orders + _broker_ref_index
                │   │   └── returns PendingOrder for fill processing
                │   └── _fill_open_order(pending, fill_price=156.500)   # shared base method
                │
                ├── REJECTED:
                │   ├── order_tracker.mark_rejected(broker_ref, reason)
                │   └── rejection → _order_history
                │
                └── PENDING: no action, keep polling next tick
```

### 3. Timeout Detection

A timeout does not decide an order's fate — the venue does. Before anything is booked the
order's status is read, because an order may well have filled while no read reached the venue:
in a quiet feed, or through a REST outage that outlasted the timeout.

```
heartbeat() / _process_pending_orders()
    └── timed_out = order_tracker.check_timeouts()        # monotonic deadline
        └── for pending in timed_out:
                ├── read the status ─► filled / rejected / cancelled / expired
                │                        └── booked by _handle_broker_response
                ├── still working ─► cancel, and READ the cancel's answer
                │       ├── cancelled, nothing executed ─► booked cancelled (framework, order_timeout)
                │       └── refused ("Unknown order") or executed in part ─► read again, book it
                └── no answer ─► handed to the #487 resolution, once per order
                        └── unanswerable the second time ─► booked unaccounted — it may have filled
```

A status read that FAILS is never an answer about the order: `_failure_response` makes every
read failure UNRESOLVED, whatever the connection ladder calls it, and only the log level follows
the ladder. A write is different — "Insufficient funds" on a submit is the venue refusing it.

### 4. Immediate Fill (Synchronous Broker)

Some brokers fill market orders synchronously. In that case:

```
adapter.execute_order(...)
    └── BrokerResponse(status=FILLED, fill_price=156.500, broker_ref="MT5-12345")

LiveTradeExecutor:
    ├── order_tracker.submit_order(...)        # register briefly
    ├── order_tracker.mark_filled(...)         # immediately mark filled
    └── _fill_open_order(pending, fill_price)  # process fill
    └── return OrderResult(status=EXECUTED)     # caller sees instant fill
```

---

## Live Error Handling

Error handling follows the same patterns as simulation, using the shared infrastructure from AbstractTradeExecutor:

```
1. open_order() → adapter.execute_order() → PendingOrder in LiveRequestProcessor
2. Broker doesn't respond / rejects
3. _process_pending_orders() polls adapter → detects timeout / rejection
4. Same handling logic as simulation stress test
```

The advantage: Error-handling logic is tested in the simulator first (stress test: "reject every 3rd trade"), then runs identically in a live-adapter session with real broker errors.

What only live has — a venue that executed an order whose answer then failed, or a job that crashed the request
worker — is answered as unknown and resolved by asking the venue: see *LiveRequestProcessor* above.

---

## PendingOrder: Live-Specific Fields

The shared `PendingOrder` dataclass has optional fields for each mode. Live sets:

- `submitted_at: datetime` — UTC timestamp when order was sent to broker
- `broker_ref: str` — Broker's order reference (MT5 ticket, Kraken order ID)
- `order_timeout_deadline_monotonic: float` — When to consider the order timed out: a `time.monotonic()` reading plus `order_timeout_seconds`. A timeout is a duration, so it reads neither the wall clock nor the canonical clock, which a mock session runs in replay time

Simulation fields (`placed_at_msc`, `broker_fill_msc`) remain None on the live execution stack.

---

## AbstractAdapter: Live Execution Interface (Tier 3)

The `AbstractAdapter` abstract class organizes methods in tiers. Live execution is Tier 3:

**Tier 3 — Optional (live execution):** `execute_order()`, `check_order_status()`, `cancel_order()`, `modify_order()`, `is_live_capable()` — default `NotImplementedError` / `False`

Adapters that only serve backtesting (KrakenAdapter, Mt5Adapter) implement Tier 1+2. Live-capable adapters additionally implement Tier 3.

### MockBrokerAdapter (extends AbstractAdapter, for testing)

Mock adapter in `python/framework/testing/mock_broker_adapter.py`. Implements all three tiers with configurable behavior. Constructed without a config it uses a
minimal Kraken-BTCUSD-shaped specification (the unit tests); a mock AutoTrader session passes the
broker's own static JSON and reports that broker's type.

**Execution modes (MockExecutionMode):**
- `INSTANT_FILL` — `execute_order()` returns FILLED immediately
- `DELAYED_FILL` — Returns PENDING, `check_order_status()` returns FILLED on next call
- `REJECT_ALL` — Returns REJECTED
- `TIMEOUT` — Returns PENDING, `check_order_status()` stays PENDING forever

Used by `MockOrderExecution` utility (`python/framework/testing/mock_order_execution.py`) to create pre-configured LiveTradeExecutor instances for testing.

---

## Live Limit Order Modification

`LiveTradeExecutor.modify_limit_order()` modifies resting limit orders at the broker via `adapter.modify_order()` and updates the local shadow state.

### Flow

```
modify_limit_order(order_id, new_price)
    │
    ├── 0. A level on the request? → ORDER_FEATURE_NOT_DECLARED, no broker call (#625)
    │
    ├── 1. Scan _active_limit_orders for order_id → broker_ref
    │      → Not found? → LIMIT_ORDER_NOT_FOUND
    │
    ├── 2. UNSET → None translation (adapter uses None=no change)
    │
    ├── 3. adapter.modify_order(broker_ref, new_price)
    │      → Exception? → INVALID_PRICE
    │
    ├── 4. BrokerResponse.is_rejected?
    │      → Yes: INVALID_PRICE
    │
    ├── 5. Update local shadow state (entry_price)
    │
    ├── 6. Update broker_ref if broker returns new ref (defensive; Kraken AmendOrder keeps it)
    │
    └── 7. Success → ModificationResult(success=True)
```

### Design Notes

- **No SL/TP on a live order** — the executor refuses a level before any broker call, so there is
  nothing to validate. A simulation validates a level locally against the limit price.
- **Local shadow state update** — after successful broker modify, the `PendingOrder` in
  `_active_limit_orders` is updated with the new price. This keeps the local state
  consistent for `get_active_orders_snapshot()` and `get_active_order_counts()`.
- **Broker ref update** — Kraken uses `AmendOrder` (in-place), so the `broker_ref` stays the same across a modify. The swap path remains defensive for brokers that return a new ref on modify.
- **UNSET sentinel** — The `_UnsetType`/`UNSET` pattern from `PortfolioManager` is translated to `None` at the adapter boundary. Adapters don't know about UNSET.
- **Order lookup** — broker_ref is resolved by scanning `_active_limit_orders` (O(n), typically very small list). `LiveRequestProcessor` is no longer involved in LIMIT order tracking.

### MockBrokerAdapter.modify_order()

Mock behavior:
- `REJECT_ALL` mode: Returns REJECTED
- Other modes: Returns FILLED (modification accepted) if broker_ref exists in `_mock_pending`
- Unknown broker_ref: Returns REJECTED

---

## PortfolioManager on the Live Execution Stack

The simulation and the live execution stack share the same PortfolioManager. On the live stack it
acts as the
**local shadow state** — the system's internal view of what the broker should have. The shadow state
is kept current by the fast fill path; the Reconciler (#151) verifies it against broker truth on a
separate cadence (see *Fill Detection & Reconciliation* below).

---

## Fill Detection & Reconciliation (Two Layers)

The live stack's state stays correct through two distinct layers — do not conflate them:

**Layer 1 — Fast fill path (primary truth source).** A fill is detected via the executor's order
path: the broker response (poll today, #320 cadence) marks the order filled (`mark_filled` →
`_fill_open_order`) and updates the shadow state. The fill is then delivered to the decision logic
**immediately** through the #348 Decision Event Channel — drained each tick and during idle
heartbeats. This is where the bot learns the truth and the algo reacts.

**Layer 2 — Reconciler (trust net).** The Reconciler (#151) pulls broker truth (`get_broker_orders`,
and `get_broker_positions` on a margin account) on a separate hybrid cadence (every N ticks OR M
seconds) and diffs it against the shadow state. That cadence reads the balances only when its
picture crosses between clean and divergent, for the broker-truth line it then writes (#362);
otherwise the venue's balance sheet is read at boot and at shutdown — by every live session's
broker-truth reads (not a dry run against a real venue, whose adapter answers its account reads
itself and declares so in `reads_venue_account()`), by the field study (through the reconciler's flatness check) and by the
cold-start cross-check. It does **not** learn the fill first — it verifies
after the fact and reports divergence (`ghost` / `orphan` / `stale`). Today it runs **ALERT_ONLY**
(detect + log + SESSION panel), validated on real money.

**Whose order is it? (#355 Phase 1.)** The order diff joins on the **client order id** before
`broker_ref`, because our own key still answers that question when the venue's reference never
arrived (#473). A resting broker order therefore splits four ways instead of being an anonymous
ghost:

| Bucket | Meaning | Divergence? |
|---|---|---|
| `attributed` | our key, and a local pending is still waiting for its reference — the lost submit answer | no, a repair |
| `abandoned` | our key, this session, nothing local left | yes |
| `foreign_session` | our key shape, another session's discriminator — an earlier session of this bot | yes (boot adoption is #355 Phase 2) |
| `ghost` | no key **of ours** — none at all, or one that is not our shape: somebody else's order, or one placed by hand | yes, unchanged |

The operator's SESSION panel aggregates `abandoned + foreign_session + unconfirmed` as "N ours, unaccounted" (current cycle). An attribution is deliberately NOT in that number: it is a repair, and it appears in the log and the final summary instead.

Plus one local bucket: `unconfirmed` — a pending whose submit was never answered and which the
broker does not show either. It is never dropped (the venue may still hold it) but it keeps
`has_pending_orders()` true, so it is reported once into the session error pot; resolving it needs
the targeted status query in #487.

**The Reconciler still writes nothing.** An attribution is applied by the executor
(`apply_order_attributions`), called by the event loop with what the cycle matched, and it only ever
fills a `broker_ref` that is `None` — overwriting a settled one would be correction, which is #349.

**A changed picture is written to the order-event stream (#362).** A cycle marks itself
`broker_truth_due` when its picture — clean, or the divergence by identity — differs from the one
last written and `broker_truth_min_interval_seconds` have passed since; a change inside that
distance waits for the next cycle after it. The event loop hands a due cycle to the executor, which
numbers the line on the stream's counter. A clean cycle forgets the last divergence, so one that
returns is warned and written again rather than called unchanged. See
[Order-Event Stream](order_event_stream.md#what-the-venue-said--broker-truth).

**Detection source is transparent to the algo.** Poll today (#320); WebSocket push (#331) becomes
the V1.4 primary, with polling demoted to a resilience fallback. Both feed the same executor hooks
and the same #348 channel, so the decision logic reacts identically regardless of source.

**Correction is V1.4 (#349).** `AUTO_CORRECT` (stale-field + partial-fill delta-apply) and
`HALT_TRADING` (with operator-confirm-to-resume). Ghost/orphan positions always escalate to HALT —
adopting an unknown position with a synthetic entry price corrupts P&L permanently.

---

## Cold Start — Rebuilding the Shadow at Boot (#355 / #493)

On boot the executor's shadow is empty while the venue still holds what an earlier session
left there. A bot that starts anyway trades beside its own open orders without seeing them.
The boot step (`cold_start_setup.py` → `ColdStartAdopter`) runs once, before the event loop:

> **This pairs with the session-end policy (#492), and the pair is checked at startup.**
> Adoption only has something to adopt if the previous session LEFT it — so
> `session_end.orders` and `cold_start.adoption_mode` are two halves of one decision.
> `orders: "leave"` together with `adoption_mode: "operator_confirm"` and nobody declared
> present means the orders stay at the venue and the next boot refuses to touch them:
> `session_end_validator.py` refuses that combination before the session starts, naming both
> settings. An `on_cold_start` that accounts for the inherited orders (#493) lifts the
> refusal, so a correctly built bot is not caught by it. See
> [autotrader_runtime_model.md](../autotrader/autotrader_runtime_model.md) — *Session End*.

```
BOOT
 ├─ RECONCILIATION (#151)         the truth-pull surface exists here
 ├─ ALGO STATE PERSISTENCE (#354) the algo's own memory is restored FIRST, so the hook
 │                                below can read it
 ├─ COLD START (#355) — nothing is APPLIED until the boot is allowed to proceed
 │    ├─ pull the venue's open orders            (connection ladder; unreachable → refuse to start)
 │    ├─ decide what the note OFFERS             (spot only; margin comes from the venue)
 │    ├─ pull balances, cross-check the book     (report only, never adjust)
 │    ├─ split the orders by OWNERSHIP           (ours / unknown session / in flight / foreign)
 │    ├─ ask the decision logic  (#493)          (may loosen the refusal, never tighten)
 │    ├─ ── decision point ──                    a refusal leaves the executor untouched
 │    ├─ restore the book, adopt the orders, lift the id counter
 │    └─ file the situation in the run record    (`io/cold_start.json`)
 ├─ FIELD STUDY                   excluded — it asserts a flat book itself (#332)
 └─ EVENT LOOP
```

### Ownership, not existence, decides

| | Existence | Ownership decidable? | Consequence |
|---|---|---|---|
| Resting order | the venue lists it | **yes** — it carries the client order id we minted (#473) | **adopted** |
| Market buy still in flight | the venue lists it working | **yes** — the same key | **adopted** and followed until it ends; the entries stay held until then (#652) |
| Spot balance | the venue lists `0.014 BTC` | **no** — a coin carries no owner tag | never adopted; a declared SHARE instead (#489) |
| Margin position | a real object at the venue | **yes** — via MT5's `magic` | adoption is truthful there (#209) |

A resting order that carries our key SHAPE from a session the carry-over cannot place is
neither: it is reported as an ERROR and left standing. The causes, most likely first, are in
`data_storage_layout.md` — an operator meeting this once should not have to derive them.

### The position book: at spot you remember, at margin it sits in the market

Kraken knows balances and orders; a *position* — direction, entry price, fee, "still open" —
is our own record, derived from our own fills. So it is written to the framework carry-over on
every change and materialised back at boot. No tick and no clock are needed: every field was
known when the position was opened. Details, including the one-sided balance cross-check and
why the note is faithful rather than minimal: `data_storage_layout.md`.

### The algo's say — `on_cold_start`

The framework knows what it FOUND; it does not know what the strategy can cope with. So a
decision logic that declares a resting order type (`get_required_order_types()` → LIMIT / STOP
/ STOP_LIMIT) must implement `on_cold_start(situation) -> ColdStartVerdict`, enforced at
startup in both pipelines by `validators/decision_logic_hook_validator.py`. A MARKET-only
logic is never asked — it cannot find anything resting.

Two rules make it safe:

- **It may only LOOSEN.** The framework's refusal is the floor. `accounted_for=True` lifts
  exactly one refusal — `adoption_mode='operator_confirm'` with nobody declared present, the
  only case where the framework declines for lack of an ANSWER rather than for lack of
  knowledge. It never overrides an operator who answered in person, and it can never make the
  framework refuse.
- **No case DISAPPEARS through a yes.** The situation reaches the session channel and the run
  record whether the algo accounted for it or not — a refused boot included, which is the
  outcome that matters most to whoever reads the run afterwards. Otherwise "the algo says it
  is fine" and "nothing was found" would look identical to a reader.
- **A yes has to be SPECIFIC.** It must NAME every adopted order in `accounted_order_ids` and
  carry a `note`; a yes that leaves one unaccounted, or gives no reason, is not honoured and
  the framework falls back to its own policy. That is deliberate friction: it makes the author
  loop over `situation.adopted` instead of returning a constant, and partial accounting is
  not accounting.

Why the decision point sits where it does: a refusal must leave the executor exactly as it was
found. Restoring the book first meant a refused boot left positions behind for the shutdown
cleanup — which runs before the first tick and prices its closes from the tick it does not
have yet.

The hook is asked on every boot that found anything — an order at the venue, a position read
back from the carry-over, or a book the account no longer covers — including `auto` mode,
where there is no refusal to lift, because `auto` is what an unattended thirty-day run uses.

**The worked example is real code, not a sketch:**
`decision_logic/core/trend_channel_reference.py` → `on_cold_start` — it arms at most one
resting entry, so exactly one adopted order of its configured type is the state it left
behind; anything else it declines. Note what it does NOT do: it only JUDGES, it does not
update its own internal state from the situation. That is deliberate for a teaching example —
a production bot compares the situation against its persisted memory (#354) — and it is the
reason the guide says so out loud. `cautious_macd.on_cold_start` shows the other valid shape:
a written, reasoned decline, because the MACD state that set its stop levels is not persisted.

### Adoption mode

```json
"cold_start": { "enabled": true, "path": "data/runtime/cold_start_state",
                "adoption_mode": "operator_confirm", "book_drift_interval_ticks": 500,
                "boot_read_skew_s": 5.0 }
```

`operator_confirm` asks only where a human DECLARED themselves present
(`autotrader_cli.py --attended`) — presence is never inferred from a TTY, because this
project's own container sets `tty: true` and the prompt would block forever in exactly the
unattended case it guards. Unattended running is a conscious `"auto"`.

`boot_read_skew_s` is the margin around the carry-over's write that the start's read of the venue's
closed orders allows for the skew between our clock and the venue's (#652): a fill closed within it
that nothing else explains is filed unclear and holds the entries — *A fill the book does not hold*
in [When the Venue's Account and the Bot's Book Disagree](../autotrader/venue_account_divergence.md).

---

## Canonical Clock & the Session's Timeline (#360, #461)

`get_current_time()` is **loop-injected**: every instant the session's timeline hands over sets
the clock to the instant's stamp, once, forward only. The stamp lies on the **receipt axis** —
when something reached the session — the axis a backtest orders by since #460:

- **Live**, a tick's receipt is the wall clock, read once per trade while its WebSocket message is
  parsed. The venue's own stamp stays on the tick as `ts_event`, as data, and the bars still form
  on it. A venue's answer is stamped when it lands in the executor's inbox, on the same axis.
- **A replay** carries the receipt its collector recorded (`collected_msc`, else the venue's
  stamp). Between two ticks its time is the last tick it put on the queue plus the real time since
  (#616), so a pause in a replay — the outage drill, a throttled replay — moves the clock by the
  pause and the records stay on the replay's day. A venue's answer in a replay is stamped on that
  time too, never on the wall clock, which lies months ahead of it.

This is the one place the wall clock is read for an AutoTrader session's time; decision logic and
workers only ever call `get_current_time()`. Before #461 a tick set the clock to the venue's stamp
and an idle pass to the wall clock, two axes a feed's latency apart — the booking-period
mis-booking of 2026-09-22 came from exactly that. In simulation the injected time is the recorded
arrival, keeping backtests reproducible.

**The timeline** (`loop/intake/live_event_intake.py`) waits until the next of its timers falls due
and is woken when a tick or a venue's answer arrives, so an answer is resolved on arrival, never
at the next tick or heartbeat — except while a stopping session waits for its last orders, which
reads them a heartbeat apart. The heartbeat falls due one `heartbeat_interval_ms` after the last
instant with ticks or the last heartbeat — a venue's answer does not hold it off — (default 500 ms
for the AutoTrader; 1000 ms is the simulation ghost-pass default):
`heartbeat()` drains the inbox, checks timeouts and **re-polls resting orders and the MARKET
orders and closes the venue has acknowledged**, the staleness check runs, and a decision
**ghost-pass** runs (`tick=None`, cached worker results) for logics that opt in via
`wants_heartbeat()`. The reconciliation, the state persistence and the state frames' cadence are
timers of their own. Its lanes, its timers and how a backlog becomes one slice are in
[The Loop Core](loop_core_architecture.md#the-autotraders-timeline-461).

The **single main-loop consumer** is untouched: a producer thread only puts and notes, and every
state change happens on the loop's thread. No synthetic market tick is fed into the pipeline and no
tick state is mutated on a heartbeat (the #320 contract). The per-order `poll_interval_ms` still
gates the actual broker I/O, so a faster heartbeat does not multiply API calls.

---

## Deferred Cancel — cancel-vs-submit-in-flight (#361)

A cancel can be requested while the order's submit is still in-flight (`broker_ref=None`). The
cancel cannot be dispatched yet (no broker reference), but it must **not** be dropped — dropping it
orphans the order (the order rests once the submit confirms, with no cancel ever issued; proven as
the Field Study `#13`/`#15` cert blocker).

`cancel_limit_order` therefore **defers** such a cancel: it parks the intent on the PendingOrder
(`cancel_requested=True`) and returns `True` (accepted). When `_handle_resting_submit_response`
confirms the `broker_ref`, it auto-issues the parked cancel (`PENDING_CANCEL` → `submit_cancel_order_async`),
which resolves via `_handle_cancel_response` and removes the order. **FILLED-precedence:** if the
submit response is a sync-fill, the fill wins and the deferred cancel is discarded (a filled order
is never cancelled). The deferred cancel fires inside `drain_inbox` on the main loop — single
consumer, no race. This is one concrete slice of the broader #361 order-lifecycle state machine.

---

## Order Lifecycle Matrix — submit → cancel (incl. failure cases)

The map of every step a LIMIT order can pass through with a cancel in play. Two planes:
**local** = `_active_limit_orders` + the worker queues (what we believe); **broker** = what
actually exists at Kraken. The cancel needs the broker's `broker_ref` (txid), which arrives only with
the submit response — so during submit-in-flight the order is locally visible but un-actionable.

| # | Step / event | Local state | Broker state (probable) | Handling (issue) |
|---|---|---|---|---|
| **Submit** | | | | |
| 1 | Submit in-flight | in list, `broker_ref=None`, `PENDING_SUBMIT` | maybe not received yet | counts as active; **not cancellable**; a cancel here → **deferred** (parked, fired on confirm) ✓ |
| 2 | Submit resp = PENDING + txid | `broker_ref` set, RESTING; a parked cancel **fires now** | order resting (open) | normal; poll for fills |
| 3 | Submit resp = REJECTED | removed, rejection recorded, `_rejected_flag` | never created | algo sees reject (sync / #348); parked cancel = no-op (order gone) |
| 4a | Submit unanswered — **MARKET/CLOSE** (latency queue) | in the processor's dict, `broker_ref=None`, `PENDING_SUBMIT` | **UNKNOWN** — may exist | handed to the **#487** resolution, which asks the venue for it: named → the reference is restored and polling resumes; never taken → booked **`undelivered`**; still unknown at the ceiling → booked **`unaccounted`**, removed from the tracker, and new entries are blocked for the session. Nothing blames the venue for a lost answer (#362). The truth pull can never attribute it: `get_active_orders()` does not carry it |
| 4b | Submit unanswered — **resting LIMIT** (World 2) | in `_active_limit_orders`, `broker_ref=None`, `PENDING_SUBMIT` | **UNKNOWN** — may exist | **no fill timeout** — it stays, deliberately (#473: a lost answer is not a refusal). It is not silent either: after `unresolved_report_after_s` it is reported ONCE into the session error pot as a standing condition (#505). The truth pull either ATTRIBUTES it by `cl_ord_id` (reference restored, polling resumes, a parked cancel is issued) or reports it as `unconfirmed` (**#355**); the #487 resolution may name it first, with the same consequences. Since the reconciler also counts it as in-flight while its reference is missing, an ordinary submit round trip no longer reads as "placed and forgotten" |
| **Resting** | | | | |
| 5 | Resting, no cancel | RESTING, polled | resting, may fill anytime | poll → fill |
| 6 | Fill detected (poll/push) | removed as FILLED, position, `on_order_filled` #348 | closed (filled) | algo reacts to the position |
| **Cancel** | | | | |
| 7 | Cancel sent (with txid) | `in_flight_operation=PENDING_CANCEL` | cancel processing | await CancelResponse |
| 8 | Cancel resp = SUCCESS | removed, `on_order_cancelled` #348 | open order gone | clean; `active_limits → 0` ✓ |
| 9 | Cancel resp = "already filled" | stays in list, in-flight cleared → query → FILLED | filled (cancel too late) | FILLED-precedence → `on_order_filled` #348; cancel-vs-fill (**#361**) |
| 10 | Cancel resp = "unknown order" | in-flight cleared, stays for poll | not (yet) existing / already terminal | poll resolves real state; benign (the stale-QueryResponse warnings) |
| 11 | Cancel TIMEOUT | stuck in `PENDING_CANCEL` | **UNKNOWN** — cancel may/may not have applied | asked about until the resolution ceiling (#487), which abandons a parked close — `check_timeouts` never sees a resting order; **Reconciler #151** backstop. A status read that finds the order `canceled` confirms the cancel exactly as its answer would have — `order_cancelled`, the parked close is sent; a resolution that names the order still resting ends the operation and abandons the close |
| **Partial** | | | | |
| 12 | Partial fill then cancel | filled portion = position, remainder | part filled, part resting → cancel kills the remainder | **#342** surfaces `PARTIALLY_FILLED`; today partly via volume reconcile |

**Implemented + green against the real venue:** #1 (defer) + #2 (fire on confirm). **Works today
poll/reconcile-based, explicit machine pending:** #9 cancel-vs-fill (#361), #11 cancel-timeout, #4
submit-timeout orphan (#151 backstop; `cl_ord_id` cleaner, #355), #12 partial (#342). The common
thread: wherever the broker state is "UNKNOWN", the **Reconciler (#151)** is the net and the **algo
reacts** to the resolved event — it never pre-empts the race.

**Testing:** these cases are driven against `MockBrokerAdapter` (controllable: `INSTANT_FILL` /
`DELAYED_FILL` / `REJECT_ALL` / `TIMEOUT`; extend for already-filled / unknown / partial), not real
Kraken. The real-broker contract is the separate `tests/live_adapters/` release gate.

---

## Open Issues (Live-Specific)

### Reconciliation Layer — Resolution + Push (#349, V1.4)
**Shipped (#151, Phase 1–2):** broker truth-pull + Reconciler in ALERT_ONLY — detects and reports divergence (ghost / orphan / stale), validated on real money. The shadow state is verified, not yet auto-corrected.
**Pending (#349, Phase 3–5):** `AUTO_CORRECT` + `HALT_TRADING` (+ operator-confirm-to-resume) + real-time push via #331. Ghost/orphan always escalate to HALT.
- Affects: Reconciler, SafetyCircuitBreaker, LiveTradeExecutor, PortfolioManager shadow state

### Push-Based Order Status (#331, V1.4)
**Today:** REST polling (#320) detects fills with 1–5 s latency. **Planned:** Kraken WebSocket Private `executions` channel as the primary push source (sub-second); polling demoted to resilience fallback. Feeds the same #348 channel.

---

## Glossary (Live Execution Stack Terms)

The project-wide vocabulary is in the [Glossary](../glossary.md); the terms below are specific to
the live execution stack and are not repeated there.

| Term | Meaning |
|------|---------|
| **LiveRequestProcessor** | The live execution stack's pending-order manager, with broker tracking |
| **Shadow State** | Local portfolio tracking what we believe the broker state to be |
| **Reconciliation** | Comparing shadow state with actual broker state and resolving differences |
| **BrokerResponse** | Standardized response from broker adapter (fill, rejection, status) |
| **TimeoutConfig** | Configurable thresholds for order timeout detection |
| **MockBrokerAdapter** | Test adapter with configurable execution modes (instant_fill, reject_all, etc.) |
| **broker_ref** | Broker's order reference string (MT5 ticket number, Kraken order ID) — bridges internal tracking to broker system |
