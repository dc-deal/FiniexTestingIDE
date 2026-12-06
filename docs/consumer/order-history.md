# Order history

[Trade history](/api/v1/docs/trade-history) shows what worked. It cannot show what was asked for
and refused, what was asked for twice, or what the venue never answered — so a strategy that
wanted twenty positions and was allowed three looks exactly like one that only ever wanted three.
This section is the order log: a row when an order is placed and a row for the way it ended,
including the endings that produced no trade.

**Routes**

```
GET /api/v1/reports/runs/{run_id}/order-history
```

**What is not here:** what a closed position earned — that is
[trade history](/api/v1/docs/trade-history). Orders that were still resting when the run's data
ended are in [pending orders](/api/v1/docs/pending-orders), the per-unit count of each way an order
ended is in [execution stats](/api/v1/docs/execution-stats), and every step between an order's
placing and its end — the venue taking it, a modification, an answer that was lost — is in
[order events](/api/v1/docs/order-events).

## A row is an event, not an order

One order appears several times. It is recorded `pending` when it is placed and once more for the
way it ended — `executed` when it fills — and every close of a position adds a row of its own: a
position closed in three parts produces three close rows.

The rows are in **append order within their unit**, and that position in the list is their
identity. No combination of fields is unique, so `keys` declares `[]` for `orders` — the
position is the identity, a statement in itself rather than an omission: see
[row keys](/api/v1/docs/row-keys). Keep the order the API served, and do not deduplicate.

An order that ends without filling has a row for that ending too: its `status` says which way it
ended, and on a cancelled, expired or unaccounted row `initiator` and `end_reason` say who ended it
and why.

**The last row under an `order_id` is not what became of the position.** It says how the latest of
the orders under that id ended. What the position became is in
[trade history](/api/v1/docs/trade-history) — each closed part, with `close_type` and
`position_closes` — and, for a position still open when the run ended, in
[portfolio](/api/v1/docs/portfolio) under `open_positions`. A position whose entry never executed
appears in neither.

## `order_id` is the position's id, so it repeats

It is minted when the position opens and carried by every later order belonging to that position.
It does not identify a row and it does not identify an order.

An executed row's `scenario_name` and `position_id` together name the same position as a trade
row does. One counter per unit mints it and no id is used twice, so that pair is a reliable join
into [trade history](/api/v1/docs/trade-history).

**A close row and the trade it produced share no key.** They are made in the same step, but
nothing yet connects them — do not pair them by position in the list and do not pair them by
matching their contents.

## What one row carries

| Field | Meaning |
|---|---|
| `scenario_name` | the run unit — a scenario in a backtest, the session in a live run |
| `order_id` | the id of the position this order belongs to |
| `position_id` | the position, once one exists |
| `symbol` | the instrument |
| `direction` | on an open, the direction requested; on a close, the direction of the position being closed |
| `action` | `open` — creates or extends a position · `close` — reduces or closes one |
| `status` | where the order stood at this event |
| `requested_lots` | what the strategy asked for |
| `executed_lots` · `executed_price` | what was actually filled, and at what price |
| `event_time` | when this row's event happened |
| `order_type` | the type the order was asked as — on every row, a refusal included |
| `close_type` | on a close row: whether it closed all of the position or part of it |
| `commission` | the fee this event cost |
| `fee_source` | where `commission` came from: `venue` — the figure the venue reported for the fill, what the account was charged; `estimate` — our fee model's, the declared rate times the order's value. A backtest's is always `estimate` |
| `rejection_reason` · `rejection_message` | why it was refused, as a code and as a sentence |
| `initiator` · `end_reason` | who ended the order, and why — on a cancelled, expired or unaccounted row |
| `order_event_seq` | the event this row records, by its `seq` on the [order events](/api/v1/docs/order-events) — the row's key into the stream |
| `slippage_measured_against` | what the fill is measured against — `submission_mid` for a market order (the mid when it was sent), `limit_price` for a limit (its limit in force at the fill), `trigger_price` for a stop or a stop-limit, `protective_level` for a stop-loss or take-profit close (the level that fired) |
| `slippage_reference_price` | that price |
| `slippage` · `slippage_pct` | how far the fill landed from it, in price units and in percent of it — positive is a cost: a buy that paid more, a sell that received less |

`event_time` runs on the run's own clock, so in a backtest it is the replayed market time and not
the time the backtest was executed. It is the moment of the event this row records — the
submission on a `pending` row, else the fill, the refusal, the cancel, the expiry.

`order_type` is the type that was REQUESTED: a stop-limit order stays `stop_limit` after its stop
triggered, and a close is `market`.

`direction`, `action`, `status`, `fee_source`, `order_type`, `close_type`, `rejection_reason`,
`initiator`, `end_reason` and `slippage_measured_against` are closed vocabularies and appear in the
schema with their values.

**A fill's slippage is measured against a price set before the fill could move it.** A market order
against the mid when it was sent, so every part of a split fill is measured against the same
price; a limit against its limit, which a fill can only meet or beat; a stop against its trigger. A
stop-loss or take-profit close against the level that fired: a backtest fills a take-profit at its
level and reads 0, and a stop-loss at the market of the tick that breaches it, so it reads the gap it
fell through; a live session reads how far past the level the venue filled it — the difference a
comparison of the two runs is after. The [execution statistics](/api/v1/docs/execution-stats)
summarise it per reference.

## What is null, and the one field that never is

A value that does not exist here is **null** — never an empty string and never `0.0`. A zero price
read as a price is a mistake that cannot be undone further down.

| Field | Null when |
|---|---|
| `position_id` | no position exists yet |
| `requested_lots` | the order did not know the size |
| `executed_lots` · `executed_price` | nothing executed |
| `fee_source` | nothing executed, or the row was recorded before the field existed |
| `close_type` | the row is not a close, or the close did not execute |
| `rejection_reason` · `rejection_message` | the order was neither denied nor rejected |
| `initiator` · `end_reason` | the row is not a cancel, an expiry or an order unaccounted for |
| `direction` · `action` · `order_type` | the record did not carry them |
| `order_event_seq` | a `pending` row, which has no event yet, or a row recorded before the field existed |
| `slippage_measured_against` | the row records no fill, or the row was recorded before the field existed |
| `slippage_reference_price` · `slippage` · `slippage_pct` | the row records no fill, the row was recorded before the field existed, or the price it is measured against was not captured — a market order sent before the session's first quote |

The exception is `commission`: it is a plain number and present on every row. For the cost of a
*closed trade*, read the itemised fees in [trade history](/api/v1/docs/trade-history) rather than
summing these.

See [nulls](/api/v1/docs/nulls) for how to render an absence.

## `status`

`pending` is an order that has not ended — on its way, or resting at the venue. Every other value
is one way an order can end, and each has its own word because each is acted on differently:

| `status` | The order |
|---|---|
| `executed` | filled |
| `denied` | was refused before anything was sent — the run's own checks, the lot size, the funds at submission, a close for a position that is not held, a close held back |
| `rejected` | was refused by the venue — in a backtest the simulated one: its funds or margin check at the fill, a stress test |
| `cancelled` | was cancelled — on request, or by the venue |
| `expired` | ran out without filling — the end of a backtest's data, or the venue's own expiry |
| `undelivered` | never reached the venue, as the venue confirms |
| `unaccounted` | was given up on: the session stopped asking, and the venue may still hold it, filled or not |

`denied`, `rejected`, `undelivered` and `unaccounted` are the endings nobody planned for; the run
counts them together as `orders_failed` in [execution stats](/api/v1/docs/execution-stats).

The `status` query parameter takes one of these values and matches it exactly.

## The failed orders, counted

Beside the rows, the report counts the failed rows it lists:

| Field | Meaning |
|---|---|
| `failed_listed` | every failed row in `orders` |
| `failed_by_unit` | per unit: `listed`, how many of its failed rows are here |
| `failed_by_reason` | per `status` and `reason` — the reason a failed row names: its `rejection_reason`, else its `end_reason`, else its status — with its `count`; the most frequent first |

`keys` declares what makes a row of each list unique: `scenario_name` for `failed_by_unit`, `status`
and `reason` for `failed_by_reason`, and nothing for `orders`, whose rows are events identified by
their place in the list.

They count what is LISTED. A long session's history keeps only its newest rows, so these can be
fewer than `orders_failed` in [execution stats](/api/v1/docs/execution-stats), which counts every
one. A filter counts them again over the rows it kept.

## Who ended it, and why — `initiator` and `end_reason`

On a cancelled, expired or unaccounted row, `initiator` says who ended the order — `strategy`,
`framework` (this side: a timeout, the end of the run) or
`venue` — and `end_reason` says why:

| `end_reason` | The order ended because |
|---|---|
| `cancel_requested` | the strategy asked for the cancel |
| `protection_released` | only in a run recorded before contract 46: a stop the framework held at the venue was no longer needed |
| `order_timeout` | it did not fill within the order timeout |
| `resolution_ceiling` | its answer was lost, and the venue never named it however long it was asked |
| `session_end` | the live session ended with the order still out |
| `entries_held` | it would have opened a position while the session held its entries — cancelled by the framework when the hold began |
| `scenario_end` | the backtest's data ended with the order still out |
| `venue_cancelled` | the venue cancelled it on its own |
| `venue_expired` | the venue let it expire |

## Rejections

A refusal carries its side and its symbol, which matters more than it sounds: it means a `symbol`
filter **keeps** the refusals for that instrument instead of silently dropping them.

`rejection_reason` is the code to branch on and `rejection_message` the sentence to show; both are
set on a `denied` and on a `rejected` row. The vocabulary:

```
insufficient_margin · insufficient_funds · invalid_lot_size · symbol_not_tradeable
market_closed · invalid_price · order_type_not_supported · broker_error
rejection_cooldown · stale_market_data · unaccounted_order · entries_held · position_not_found
remainder_below_minimum · order_feature_not_declared
```

Four of them are worth spelling out, because their names do not carry their meaning:

- **`remainder_below_minimum`** — the size asked for is fine, the *leftover* is not. Closing it
  would strand a remainder below the instrument's minimum volume, which could never be sold
  afterwards. It is its own reason rather than `invalid_lot_size` precisely because the lots
  requested are valid, and a reader given the other name would look in the wrong place.
- **`unaccounted_order`** — a new entry was refused because an order this session sent is
  unaccounted for: the venue was asked about it as long as the session said it would ask, and
  never named it. **It may still be resting there.** Closing and protecting what is already held
  continue; only new entries stop.
- **`entries_held`** — a new entry was refused because the session holds its entries, for one of
  three causes. At its start, orders of another owner rested on the bot's own instrument while the
  account is declared exclusive: the hold lasts until those orders are gone or an operator lifts
  it. Or, since contract 65, the session's own record of its orders and trades could not be written
  — a full disk, say: the hold lasts until what it kept in memory is written. Or, since contract 69,
  its start found an order of its own that the venue filled after the session's record was last
  written — a session stopped between sending an order and its fill leaves the coins at the venue —
  or could not finish reading the venue's closed orders: the hold lasts until an operator lifts it at
  a start they watch. Since contract 73, where the start found only a market buy of its own still
  working at the venue, the session takes that order over and the hold ends by itself once the order
  has ended with an outcome the venue reported. The session manages
  and closes what it has and opens nothing new meanwhile. Closing and cancelling are never refused
  for it.
- **`position_not_found`** — a close for a position that is not held. In a backtest the simulated
  venue also refuses a close whose position was closed while the close was on its way.

An answer that never came is not a refusal: the [order events](/api/v1/docs/order-events) follow it
as `unresolved` and `resolved`, and an order whose answer was never found ends `unaccounted`. Which
reasons a run can produce depends on its kind — see [run kinds](/api/v1/docs/run-kinds).

## The filters

Two query parameters narrow the list: `symbol` and `status`, both exact matches on the value.

`count` and `symbols` are rebuilt over the rows that survive the filter, so `count` is the number
of rows served and not the number of events the run recorded.

## Retention: this list has a ceiling

A run keeps its order events in a buffer whose size the server that produced the run sets, and
which that server can also switch off. Where it is set and a run records more events than it
holds, the oldest are discarded and the run logs a warning the first time that happens —
[warnings and errors](/api/v1/docs/warnings-errors) is where a run's warnings are served.

The counts in [execution stats](/api/v1/docs/execution-stats) are kept on counters beside this
list rather than derived from it, so they do not shrink with it. Where the two disagree and no
filter is set, that difference is the buffer, and execution stats is the figure to trust for how
many orders were sent, executed and rejected.

## When there is no report

A run with no order-history artifact answers 404, and the refusal names which of four causes it
was: the run is unknown, it was started without reports, it has produced none yet, or it produced
other sections and not this one. See [errors](/api/v1/docs/errors).

Which of these prices are the venue's decimals and which are computed, and how to round them
for display: [prices](/api/v1/docs/prices).
