# Portfolio

A run ends and the question is what it did to the money. Rebuilding that from the trades means
summing every fill and every fee yourself while keeping each account apart — and the mistake that
cannot be undone further down is the easy one: two accounts added into a figure no account ever
held. This section is the run's headline. One row per unit carrying that unit's whole projection,
and one row per account currency folding those up without ever crossing a currency.

**Routes**

```
GET /api/v1/reports/runs/{run_id}/portfolio
```

**What is not here:** the trades themselves ([trade history](/api/v1/docs/trade-history)), the
money booked per period ([booking periods](/api/v1/docs/booking-periods)), and the cross-section
KPIs a sweep ranks on ([run summary](/api/v1/docs/run-summary)). A backtest's rich per-currency
detail — balances, cost split, execution and pending counts — is
[aggregated portfolio](/api/v1/docs/aggregated-portfolio).

## Two lists, two keys

```json
{ "keys": { "units": ["name"], "aggregates": ["currency"] } }
```

`units` is one row per run unit: a scenario in a backtest, the session in a live run.
`aggregates` folds the units that share one account currency into a single row. See
[row keys](/api/v1/docs/row-keys).

A unit's `name` is a join and is meant as one. The same value identifies that unit in the roster
on [scenario details](/api/v1/docs/scenario-details) and among the absent units on
[run summary](/api/v1/docs/run-summary), so a selection carried by it narrows every section at
once.

## The body names its own run

`run_id` is in the response, not only in the URL you asked with. Two different sweep combinations
produce byte-identical portfolio bodies — measured — so a consumer handed the wrong one has
nothing in the payload to notice it by. The route is not proof; the body is. Assert on it.

## What one unit row says

| Field | Meaning |
|---|---|
| `name` · `symbol` · `currency` | which unit, which instrument, which account currency |
| `data_broker_type` | the broker whose ticks the unit read |
| `data_sentiment_type` | the unit's [signal](/api/v1/docs/signal) source, where it had one |
| `broker_name` · `spot_mode` | the venue the unit traded at, and whether it ran as a spot account |
| `total_trades` · `winning_trades` · `losing_trades` | what the unit **closed** |
| `total_long_trades` · `total_short_trades` | the same population split by direction |
| `total_profit` · `total_loss` · `net_profit` | the winners, the losers, and `total_profit − total_loss` |
| `initial_balance` · `current_balance` | what the unit started with, and the **realised** balance at the end |
| `max_equity` | the peak this account's equity reached |
| `total_commission` · `total_swap` · `total_spread_cost` | the unit's cost split. `total_spread_cost` is measured, not charged, and is **null where the unit read data without a quote** — there no fill crossed a recorded spread, so a zero would look like a measurement; the trade history's per-unit total follows the same rule |
| `total_modelled_spread_cost` | the spread the unit's fills crossed against quotes the backtest modelled for data recorded without one — beside `total_spread_cost`, the two adding up; 0 where nothing was modelled |
| `maker_fee` · `taker_fee` | on a venue that charges per side: the fees for orders that rested before they filled (maker) and for orders that took the book (taker) — booked here rather than in `total_commission` |
| `fill_fees_by_source` | the unit's fills split by where their fee came from — the venue or our estimate; see below |
| `has_error` | the unit produced figures **and** failed |

`has_error` is the one to branch on before rendering anything else as clean. It marks partial
data standing beside an error, so the numbers are real as far as they go and must not be read as
a completed unit. What failed is on [warnings and errors](/api/v1/docs/warnings-errors).

## Two fee totals, and they answer different questions

`total_fees` is the fees of the trades the unit **closed** — the same population every trade row,
every booking period and the ledger sum. `fees_charged` is everything the run charged, the open
positions included. The two differ by exactly the fees of what was still open at the end.

Reading one as the other is how one unit comes to show two fee totals in two places. The split
arrived with contract 18; see [the contract log](/api/v1/docs/contract-log).

## Where each fill's fee came from

A live fill is booked at the fee the venue reported for it, wherever the venue reports one in the
answer that says the order filled, and at our fee model's estimate — the declared rate times the
order's value — where it does not. `fill_fees_by_source` splits a unit's fills by that, so a
reader comparing a live session with a backtest of the same period can see how much of the
session's fee figure is the venue's and how much is estimated:

```json
{ "fill_fees_by_source": { "venue":    { "fill_count": 12, "fill_fees": 0.4532 },
                          "estimate": { "fill_count": 1,  "fill_fees": 0.0412 } } }
```

- **One entry per source that occurs.** A missing key means no fill carried that source; an empty
  object means the unit executed nothing. A backtest has only `estimate`: it has no venue to ask.
  In a mock session the `venue` figures are the mock venue's.
- **`fill_count` counts the fills as the [order events](/api/v1/docs/order-events) record them** —
  each event that executed something, under its `fee_source`.
  `fill_fees` is what their fees came to, in the unit's account currency.
- **It is neither of the two fee totals.** Swap is not a fill's fee and is not in it. And a close
  the venue executed for a position no longer held here is in it, at the venue's figure, although
  no fee total holds that fee — nothing could be booked for it.

The per-currency row carries the same split, summed over its units. A run recorded before contract
28 serves an empty object here, whatever it executed — `report_contract` on the
[run list](/api/v1/docs/runs) says which contract a run was written under.

## A trade that realised nothing is neither a winner nor a loser

Trades of `+10`, `0` and `−5` are **1 winner and 1 loser**, with `total_trades` 3. A flat trade is
counted among the trades and in neither outcome, so an average loss is not divided by a trade that
lost nothing.

## `win_rate` and `profit_factor` say "undefined" two different ways

`win_rate` is a ratio between 0 and 1 and is never null. A `0.0` beside `total_trades: 0` means
**not measured** — the discriminator is `total_trades` on the same row, and it is always there.

`profit_factor` is null when it is undefined: either the unit had no losing trade, or it never
traded at all. A `0.0` therefore always means measured and zero. The two halves it is the quotient
of are right beside it as `total_profit` and `total_loss`, which is what lets a rate survive being
folded across rows — [run summary](/api/v1/docs/run-summary) carries the same pair under the names
`gross_profit` and `gross_loss`.

See [nulls](/api/v1/docs/nulls) for the three reasons any field in this API is null.

## The drawdown is the account's, and it may be older than the run

`account_max_drawdown` is the whole account from its high to its low, and `account_max_dd_pct` is
the share that decline was of the peak it fell from. A single trade's own excursion is a different
number and lives on [trade history](/api/v1/docs/trade-history).

A live session inherits its predecessor's equity curve when it starts, so the decline may span a
month of restarts — and nothing in the amount itself says so. Three fields say it instead:

| Field | Meaning |
|---|---|
| `drawdown_carried_from` | where the inherited curve came from; **empty** means this unit began its own |
| `drawdown_restarts` | how many restarts the curve has been carried across |
| `drawdown_started_at` | when the curve began — not when it was last handed over. It is the instant on the run's own clock at which the unit first valued its account: in a backtest an instant of the replayed data, the same in every run of that scenario; in a session the market's time of that pass. **Empty** when a session ended before its first pass, which has no instant to name |

An empty `drawdown_carried_from` is always the case in a backtest: a scenario starts its own
curve.

A live session begins its own curve too when the one it would inherit was written by another kind
of run — a session placing real orders never continues a rehearsal's curve, nor a rehearsal real
money's — when the inherited curve does not say which kind of run wrote it, and when the start was
told `--new-deployment`. In the first two cases its warnings carry `carried_readings_not_continued`,
saying which it was; a new deployment the operator asked for is not warned about.

## The five deepest drawdown periods, not only the deepest

One figure cannot tell an account that fell 12 % once from one that fell 11 % five times.
`account_drawdown_periods` lists the five deepest drawdown periods of the same curve, each from a
peak until the account was back at that peak — two rows never describe one fall — deepest first by
their share of the peak, so rank 1 is the period whose depth `account_max_dd_pct` measures. Its rows
are unique by `rank`, which `account_drawdown_periods_key` declares.

| Field | Meaning |
|---|---|
| `rank` | 1 for the deepest |
| `peak` | the account value the period fell from |
| `depth` | how far below that peak it went, in the account currency |
| `depth_pct` | that depth as a share of the peak; **null** where the peak was not above zero |
| `started_at`, `trough_at` | the first value below the peak and the deepest one, ISO-8601 UTC on the run's own clock; **null** where a session's clock was not running yet |
| `recovered_at` | the first value back at or above the peak; **null** while the period was still open when the unit ended |
| `to_trough_s` | seconds from `started_at` to `trough_at`; **null** where either is unknown |
| `duration_s` | seconds from `started_at` to `recovered_at`; **null** while the period is still open, and where an instant is unknown or lies before the start, which a session replaying an earlier stretch of data after a restart can produce |

A session that inherits its predecessor's curve inherits its drawdown periods with it, so the five
span the same stretch the three fields above name. A unit with fewer than five periods lists the ones
it had; one that never fell below its peak lists none. The aggregate rows have no such list: a
drawdown period is one account's.

## What was still open when the run ended

A run no longer flattens its positions at the end. In a live session that flatten never reached
the venue, and in a backtest it invented an exit the strategy never chose — so a position still
open is reported as what it is.

`net_profit` stays **realised**. The wealth view stands beside it and is never folded in silently:

- `open_positions` — one entry per position still open
- `unrealized_pnl` — what those positions were worth at the last tick; `0.0` when nothing was open
- `final_equity` — the realised balance plus what the open positions are worth
- `final_equity_valued` — whether `final_equity` is a real mark-to-market
- `open_position_count` — how many positions were still open: on a unit row the length of its
  `open_positions`, on the aggregate row the positions the currency's accounts held

**`final_equity_valued: false` is the one to respect.** It means something was still open that no
tick could price, so the figure is the balance alone with the holding counted at zero — the very
understatement this section exists to remove. Do not present it as a valuation.

Each open position carries `position_id`, `direction`, `lots`, `entry_price`, `entry_time`,
`last_price`, `unrealized_pnl` and `valued`. `unrealized_pnl` here is a **valuation mark, not a result**: it
is what the position was worth at the last tick. `valued` says whether there was a tick to value
it at all — a start that aborted before the first one carries the entry price and no valuation
rather than an invented number.

There is deliberately no flag saying a position was inherited at the session's start. That is
answered by the run's cold-start section, keyed by the same `position_id`.

## Spot: two balances, not one

A spot account holds an inventory, so one balance cannot describe it. `spot_mode` says which model
the unit ran under, and the spot fields are populated for it:

| Field | Meaning |
|---|---|
| `balances` · `initial_balances` | the holdings per asset, at the end and at the start |
| `base_currency` · `quote_currency` | the symbol's split, taken from the broker's own configuration |
| `spot_est_current` · `spot_est_initial` | the estimated account value now and at the start |
| `spot_est_pnl` · `spot_est_pnl_pct` | the change between them, and the share it was |
| `committed_funds` · `usable_funds` | what unfilled orders still claim, and what is left after them |
| `last_price` | the price the value estimate is marked at |

The currency split comes from the broker's own configuration and never from the symbol string. A
split taken three characters from the end of the symbol is wrong for every instrument whose quote
currency is not three characters long.

`usable_funds` is derived for you. It is the balance after what resting orders have already
claimed, which is the number a reader actually wants and the one most easily computed wrongly.

## What the aggregate row can and cannot say

An aggregate over several units is an aggregate over several **accounts** — a backtest of twenty
scenarios is twenty accounts, a live session is one. `unit_count` says how many are folded into
the row.

That is why the row names its figures the way it does:

- **`final_equity` is null over several accounts.** The one-account figure has nothing to
  describe there. The sum stands beside it as `total_final_equity`, next to
  `total_initial_balance`, the cash in the account currency the accounts started with. At spot a
  starting holding of the base asset is not in it, so the two do not subtract to a result —
  `net_profit` is the realised result, and `unrealized_pnl` beside it what was still open.
- **The drawdown trio is the deepest account's**, never a sum, and `account_max_drawdown_unit`
  names which account that was. The amount, that account's highest equity (`max_equity`) and the
  share (`account_max_dd_pct`) all come from that same account — one account's decline shown over
  another's peak was a real defect.
- **Where no account declined**, the trio names the first account and its peak.

Everything that adds up still adds up: trade counts, profit and loss, fees, and `unrealized_pnl`
summed across the currency's units. Nothing is summed across currencies, which is why the list has
one row per currency in the first place.
