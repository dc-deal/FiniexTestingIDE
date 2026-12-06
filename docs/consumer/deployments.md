# Deployments

A live bot does not run once and stop. It restarts — for a deploy, after a crash, when the machine
reboots — and every restart is its own run, with its own id and its own report. Ask the run routes
about a bot that has been trading for a month and you get one session out of a dozen, with nothing
to say the other eleven exist or in which order they ran. A deployment is that sequence, held
together by one identity, and these two routes read it back as a single history.

**Routes**

```
GET /api/v1/deployments
GET /api/v1/deployments/{deployment_id}
```

**What is not here:** the money, day by day. A deployment's trading days are their own route and
their own shape — see [booking periods](/api/v1/docs/booking-periods), which covers both the
run-scoped and the deployment-wide one. A single session's report sections are reached by its
`run_id`; see [runs](/api/v1/docs/runs).

Reached with a grant naming the deployment — `deployments:<deployment_id>`, or `deployments:*`. The
list route has no path parameter for a grant to be about, so it instead requires at least one grant
on that surface; [the server's own routes](/api/v1/docs/server) has the grammar.

## One row is one deployment and one account currency

```json
{ "key": ["deployment_id", "currency"], "deployments": [ … ] }
```

A P&L column added up over two currencies is not a number, so a bot that traded in two of them is
**two rows**, each complete within its own. Key on `deployment_id` alone and the two fold into one,
silently, in the direction that loses data. See [row keys](/api/v1/docs/row-keys).

`sessions` on such a row counts the sessions **in that currency**, not the deployment's sessions in
total. `sessions_without_figures` counts the deployment's sessions that have no booked figures, and
`sessions_failed` how many of those failed before they measured anything — see the next section.
Both describe the deployment, not the currency: on a deployment with two rows they repeat, and are
never added across rows.

The list is newest first. The detail route is oldest first — a life reads forwards.

## From the first session's start: a row that has booked nothing yet

Which sessions a deployment holds comes from the runs that name it, and each session is registered
as it starts. What they booked comes from the run-results ledger, and a session books a trading day
only when that day closes. So a session that has **booked nothing yet**, because it runs before its
first seal or ended before reaching it, stands in both routes with its start and **without
figures**: `currency`, `net_pnl`, `max_drawdown` and `max_drawdown_pct` are null and never zero,
because nothing was measured. `bot` names it already; `bot_id` stays empty until its first seal.
Whether it still runs is what the run list's `recording` says.

A session that **failed before it measured anything** — refused at its start, say — stands with
them. Its ledger row records the failure and no figure, so it shows the same nulls: a zero there
would read like a session that traded and broke even. `booking_state` tells the cases apart:
`failed` for this one, `not_booked_yet` for a session whose first seal has not come, `booked` for
every other session.

None of these sessions has an account currency, and none adds a figure. In the list they are
therefore **counted on the deployment's booked rows** rather than drawn as rows of their own:

```json
{"deployment_id": "deploy_20261022_123713_e5f6a7b8", "currency": "USD", "sessions": 1,
 "sessions_without_figures": 1, "sessions_failed": 0, "net_pnl": -0.10, …}
```

A deployment that has booked nothing — a new one, or one whose sessions all failed — has no booked
row to carry them, so it stands in a row of its own with `currency: null`. At its first seal a
session not booked yet moves into its currency's row and out of the count; a failed one stays in
the count.

```json
{"deployment_id": "deploy_20261103_090000_a1b2c3d4", "currency": null, "sessions": 1,
 "sessions_without_figures": 1, "sessions_failed": 0,
 "first_started": "2026-11-03T09:00:00+00:00", "last_started": "2026-11-03T09:00:00+00:00",
 "net_pnl": null, "max_drawdown": null, "max_drawdown_pct": null, "orders_to": ["simulated"]}
```

## What adds up, and what never does

`net_pnl` is summed over the row's booked sessions. This one genuinely adds up. It is null on the
row of a deployment that has booked nothing.

`max_drawdown` is the **largest** of them and never a sum. Each live session carries the running
decline measured against the peak it inherited, so adding them counts one decline once per session
that was still inside it. The row reports the deepest session's figure, and `max_drawdown_pct` is
that same session's share of the peak standing at the time — not a percentage of anything else on
this row. Only the sessions that measured a drawdown take part; where none did, both are null.

`longest_gap_hours` is the longest stretch the bot was not running, over the gaps that could be
measured; null when none could.

`first_started` and `last_started` are the earliest and the latest start among the row's sessions.

## `changed` is a flag; the advisory and the code summary are its reasons

`changed: true` means the row's sessions did **not** all run alike. Either they did not all run under
one profile — one set of strategy parameters, one operational configuration and one place for their
orders: then `configuration_changed` is true as well, and what moved is on the detail route, as the
advisory. Or they did not all start on one code stand: then `code_summary` says how often and when,
on the row itself. `changed` is a one-bit summary for a list a reader is scanning to decide what to
open.

**`changed: true` with `advisory: null` is a state of its own:** the code moved and the profile held.
Read the reason from `configuration_changed` and `code_summary`, never from the advisory alone.

## Real money or a rehearsal — `orders_to`

`orders_to` on a row lists where its sessions' orders went, each value once: `["venue"]` is a
deployment that traded real money, `["simulated"]` one that rehearsed — a dry run or a mock
session — and both together a deployment that did each in different sessions. A mixed row is also
`changed`, because every figure on it mixes the two: `net_pnl` adds simulated fills to real money,
and `max_drawdown` with `max_drawdown_pct` is the deepest decline of either kind, `sessions` and
`longest_gap_hours` count both. Read such a row by its sessions. Empty when none of its sessions
recorded it — a session recorded before contract 23 does not say. A single run says the same in the
run list, as `orders_to`; see [run kinds](/api/v1/docs/run-kinds).

The sessions themselves no longer mix since contract 41: a session placing real orders begins its
own drawdown curve instead of continuing a rehearsal's, and a rehearsal never continues real
money's, so the session rows' `max_drawdown` restarts where the kind of run changes. A start with
`--new-deployment` begins its own curve as well.

## What one session says

| Field | Meaning |
|---|---|
| `index` | its position in its series, 1-based — see [each currency is its own series](#each-currency-is-its-own-series) |
| `run_id` | the session's own run identity, and the way into its report routes |
| `started` | when it began |
| `ended` | when it stopped |
| `ran_hours` | how long it ran |
| `gap_hours` | hours the bot was **not** running before it |
| `gap_between_starts` | whether that gap could only be measured the coarse way |
| `net_pnl` | realised P&L of that session; null when it has no booked figures, and `booking_state` says why |
| `max_drawdown` / `max_drawdown_pct` | the cumulative account decline as of that session; both are null where the session's rows carry none |
| `orders_to` | where its orders went — `venue` is real money, `simulated` a rehearsal; null when not recorded |
| `strategy_changed` / `operation_changed` / `orders_to_changed` | what differed from the session before |
| `exclusivity_violated_at` | when its start found orders of another owner on the bot's instrument while the account is declared exclusive — it held its entries, or an operator had accepted those orders at an earlier start — its start; its money figures stand, but their denominator is not provably the bot's own. Null where the start found nothing, and on a session recorded before the field existed |
| `code_changes` | which repositories' code differed from the session before, and how far; see [which code the sessions started on](#which-code-the-sessions-started-on) |
| `account_drawdown_periods` | the five deepest drawdown periods of the account's curve as this session read them at its last seal, keyed by `rank` in `account_drawdown_periods_key`; the deployment's own five stand on its list row — see [the deepest drawdown periods of a deployment](#the-deepest-drawdown-periods-of-a-deployment) |
| `drawdown_started_at` | when the curve those periods belong to began, ISO-8601 UTC |
| `bot` / `bot_id` | which bot ran it; `bot_id` is empty until the session has booked a day |
| `currency` | the row's account currency; null when it has no booked figures |
| `booking_state` | whether its figures exist: `booked`; `failed`, it failed before it measured anything; `not_booked_yet`, its first seal has not come |

`key` is `["run_id", "currency"]` — the same two-part identity as the list, one level down.

`max_drawdown` on a session row is **cumulative**, measured against the inherited peak, never that
session's own decline. It is why the list's figure is the largest of these rather than their sum,
and it means `max_drawdown` and `max_drawdown_pct` are the two figures on the row that are not
about that session alone.

## The deepest drawdown periods of a deployment

**A row of the list serves the deployment's five deepest** in its currency:
`account_drawdown_periods`, keyed by `rank` in `account_drawdown_periods_key`, and
`drawdown_started_at`, from when the curve they belong to runs. They are the rows the
[portfolio](/api/v1/docs/portfolio) serves for a unit, chosen on the server, so a reader never has
to choose them.

A session continues its predecessor's equity curve across a restart, and its drawdown periods with
it, so the five are those of the **newest session of the currency that recorded them** — a newer
session that has recorded none yet, because it has not sealed a day or measured its curve, is
passed over. A session that began a curve of its own — a new deployment's first, or one whose start
could not continue the curve — starts that span anew: `drawdown_started_at` moves, and the
deployment's deepest decline over all its sessions, `max_drawdown`, can then lie in an earlier one
than the five describe.

**A session row of the detail carries its own reading** — the five as that session read them at its
last seal, and its curve's start — so the curve's history across the sessions can be followed.

`account_drawdown_periods` and `drawdown_started_at` are null where nothing recorded them: before a
curve's first valuation, on a session without booked figures, and on a session recorded before
contract 67. An empty list is a reading — the curve never fell below its peak.

## Each currency is its own series

`index`, `gap_hours`, the change marks and `code_changes` restart per currency. The first session of
the next currency has no predecessor, so nothing is measured against the last session of the other
one.

The sessions without booked figures are one more series, after the others: oldest first and
numbered from 1. They mark no gap and no change, because there is no figure to compare across.

A fixture captured before this changed holds those figures measured across currencies instead;
[the contract log](/api/v1/docs/contract-log) names the version it moved in.

## The time fields, and the one that overstates

`ended` is when the row of the session's close was written, which is when it stopped. A session
books each trading day as it closes, so a session still running — or one that died before its end —
has rows from its first sealed day on; until the row of its close exists, `ended` and `ran_hours`
are null. Before its first seal it has no rows at all and stands here without figures. Whether the
session is still running or stopped is what the run list's `recording` says. `ended` is also null on
a row written before the stamp existed.

`ran_hours` is derived from the two stamps rather than stored, so it is the session's length **plus
the seconds its reports took**. Null when either end is unknown — an unmeasurable duration reports
as unmeasured rather than as a number nobody can check.

`gap_hours` runs from the predecessor's close to this session's start. It is null for the first
session of a currency series, which has no predecessor, and on a session without booked figures.

`gap_between_starts: true` is the warning on that figure. It means the gap could only be measured
from one **start** to the next, because the predecessor's row predates the close stamp or the
predecessor never wrote its close — so it contains the predecessor's whole runtime and
**overstates** the downtime. A bot that ran 06:00 to 18:00 and came back at 19:00 is a one-hour gap
measured properly, and a thirteen-hour one measured this way. It is marked rather than quietly shown
as the same measure.

`started` is null where the stored timestamp could not be read, and `ran_hours` and `gap_hours`
follow it. See [nulls](/api/v1/docs/nulls).

## The change marks, and what each one means

`strategy_changed` is what the bot **decided** — its parameters differ from the previous session's.

`operation_changed` is what a session **did** without changing what it decided: a safety threshold,
a guard, a timeout, the capital declaration.

`orders_to_changed` is where the orders **went**: a rehearsal followed by real money, or back. It is
false where either of the two sessions did not record it — not recorded is not a change.

All are false on the first session of a currency series, which has nothing to differ from.

## The advisory says whether the profile held across the history

The per-session marks say *where* something changed. The advisory says *whether* the profile held
across the rows — its strategy parameters, its operational configuration, where its orders went —
and it says it **before** the table rather than inside it. On a thirty-day run, eleven sessions with
three parameter changes show three marks somewhere in the middle, and the reader has already added
up the P&L column by the time they reach them.

| Field | Meaning |
|---|---|
| `sessions` | how many sessions it is about — distinct runs, not rows |
| `strategy_stands` | how many distinct parameter sets the deployment ran under |
| `operation_stands` | how many distinct operational configurations |
| `orders_to` | where the sessions' orders went, each value once — both values mean real money and a rehearsal in one history |

**Null is an answer, not a gap.** It means there is nothing to report: one strategy stand, one
operational stand and one place the orders went, across the whole deployment. A deployment of a single session answers null too,
having nothing to compare against. A warning that fires on the normal case is a warning that gets
skipped.

**What the advisory does not compare:** the code each session ran, which `code_changes` and
`code_summary` answer apart ([below](#which-code-the-sessions-started-on)), the broker configuration
it traded under (`config_hash` and `broker_config_id` on its [broker](/api/v1/docs/broker) section)
and the market data it read. Two sessions with no mark and no `code_changes` between them can have
run against a different venue minimum: that means the same profile and the same code, not the same
run. Nor does it compare the backtest a profile names as its test (`tested_by`): naming one, or naming
another, is a declaration about the strategy, not a change of it. Whether a session's strategy matched
that backtest is recorded on the session's own [run header](/api/v1/docs/run-header), as
`twin_pairing`.

It renders no verdict. Whether the halves of a changed history may be compared is a judgement a
person makes with what it reports.

## Which code the sessions started on

A session of a deployment records, per repository, which code it started on: this application's
repository and every other one a strategy or a worker of it came from. That record is its **code
stand**. Two sessions stand on the same code when every repository shows the same commit and the
same uncommitted changes. Every commit counts, a documentation commit too: nobody decides for the
reader which commits mattered, and the message shows at once when one did not. A commit nobody could
read is never the same as anything, not even as another unreadable one, because unknown is not clean.

`code_changes` on a session row holds one entry per repository whose code differs from the session
before it. It stands apart from the change marks: a session can have a code change and no mark, and
the other way round.

| Field | Meaning |
|---|---|
| `repository_label` | which repository: `framework`, `strategy` when the two sessions used one other repository, `strategy` and its directory's name when they used several |
| `old_commit` / `new_commit` | the commit of the session before and of this one; null when nobody could read it, and on the side where `change_direction` says the repository was not used |
| `change_direction` | how the code moved, as below |
| `commits_between` | how many commits apart the two stand on the first-parent line; only on `forward` and `back` |
| `subject` | the message of the commit that made the difference: the newer commit's, on `back` the commit it went back from; null where it could not be read, on `uncommitted` and on `removed` |

| `change_direction` | What happened |
|---|---|
| `forward` | this session's code is `commits_between` commits newer |
| `back` | a rollback: this session's code is `commits_between` commits older |
| `unknown` | the commit moved, and nobody can say how far: the other commit is not in the history the session recorded, usually a clone too shallow to hold it, or a commit could not be read |
| `uncommitted` | one commit, with other uncommitted changes on it: usually a dry run or a mock session, because a real-money start refuses such a tree unless it was explicitly allowed |
| `added` / `removed` | a repository only this session, or only the session before, used |

Compare two commits by their shared beginning and never for equality: one commit can read at two
lengths, in one session as its first 12 characters and in another as a shorter abbreviation.

`code_changes_key` on the detail is empty: an entry's identity is its place in the list.
`repository_label` is a word for reading, not a key. It can repeat where two repositories share a
directory's name, and one repository can read differently for another pair of sessions.

`code_summary`, on a list row and on the detail, is the same comparison over the whole deployment.

| Field | Meaning |
|---|---|
| `code_stands` | how many distinct code stands the sessions started on; a rollback to an earlier one adds none, and an unreadable commit is a stand of its own every time |
| `sessions` | how many sessions the deployment holds: distinct runs, not rows, and in every currency |
| `last_change_at` | when the latest session whose code differs from the one before it started; null where that start could not be read |
| `age_days` | whole days from then to the moment of the answer, null with it |

**Null means under two code stands.** Unlike the advisory it dates the change, because a change half
a year old is still in the history: it stays `changed` for good, and `age_days` is what tells a
maintained deployment from one whose code moved last week.

A session recorded before this existed has no stand. It draws no change, in either direction, and the
sessions on either side of it are compared with each other.

## `unfinished`: the sessions that never reached their close

`unfinished` counts this deployment's runs that never reached their close. A session books each
trading day as it closes and the row of its own close last, so a run killed before that stands
in `sessions` with `ended` null when it sealed at least one day, and without figures when it
sealed none. Every run the count names is therefore in `sessions`, and the two are never added.
Without this one, nothing would tell a session that died from one written before the close
stamp existed, whose `ended` is null as well.

A session running **right now** looks exactly the same — a start record and no close. Render it as
*not completed*, never as *aborted*; whoever reads it knows whether a bot is up.

The count can be low rather than wrong: a run whose record does not say what kind of thing it
belongs to is not counted here, because an unknown kind is not a claim that it is a deployment.
[Run kinds](/api/v1/docs/run-kinds) explains that field and its null.

## `bot` and `bot_id` answer different questions

`bot` is what the profile is **called**, and an operator improves a name. `bot_id` is the
**declared** identity and the only one that does not move; it is empty on a profile that declares
none.

Two deployments sharing one `bot_id` are one bot whose deployment identity was deliberately
restarted. A fresh deployment identity records no link back, so without `bot_id` a deliberate
restart reads as two unrelated bots — and a reader asking *is this the same bot as the row above*
has no other column to ask.

## No reconciliation line, and there cannot be one

A run's booking periods can be checked against the figures the run itself reports. Across many runs
there is no single run summary to sum against, so the second, independent derivation that makes a
check a check does not exist here.

It is stated rather than left out: a missing check read as a passed one is the more expensive
mistake. [Booking periods](/api/v1/docs/booking-periods) describes the check this refers to, and
its deployment-wide route carries the same absence for the same reason.

## Where these rows come from

Which sessions a deployment holds: the runs that name it, registered as each one starts. What they
booked: the run-results ledger, and nothing else. A deployment has no run directory, no header and
no artifacts of its own, so the report routes have nothing to say about one — they are addressed by
`run_id`, which is what every session row carries for exactly that reason.

An identity that no session and no ledger row names answers `404 deployment_not_found`. An
**empty** `/deployments` is a state and not a failure: no session has named a continuous
deployment yet.
