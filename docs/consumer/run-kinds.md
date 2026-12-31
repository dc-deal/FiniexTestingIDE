# Which kind of run this is

Every record this API serves belongs to a run, and runs are not interchangeable. A backtest over
archived ticks, a rehearsal against a live feed that places nothing, and a session trading real
money all produce the same report sections — so a reader who treats them alike will present a
rehearsal's figures as money that moved.

The fields below say which kind you have, and none of them has to be inferred.

| Question | Field on the run list |
|---|---|
| Which pipeline ran it? | `group` |
| Which kind of run is it? | `ticks_from` · `orders_to` |
| Does it stand alone? | `parent_kind` · `parent_id` |
| Which configuration did it run? | `config_snapshot` · `config_id` — the configuration itself is [config](/api/v1/docs/config), and what the run made of it [rendered config](/api/v1/docs/rendered-config) |
| What is it FOR? | `run_purpose` |
| Why does its configuration exist? | `config_description` on that configuration's [directory](/api/v1/docs/directory) row |

## The two axes

| | `orders_to: simulated` | `orders_to: venue` |
|---|---|---|
| **`ticks_from: archive`** | backtest · mock session | — |
| **`ticks_from: venue`** | dry run — a rehearsal on the live feed | real money |

`ticks_from` is where the ticks came from: `archive` is replayed from the tick archive,
`venue` is read from the venue as it happened.

`orders_to` is where the orders went: `simulated` means a simulator filled them, `venue` means
they were placed at the venue. **`venue` on `orders_to` is the only value that means money
moved**, and it is worth branching on explicitly rather than deriving it from anything else. A
deployment lists the values of its sessions in its own `orders_to` — both values mean it mixed a
rehearsal with real money; see [deployments](/api/v1/docs/deployments).

Both are null on a run recorded before these fields existed. See
[nulls](/api/v1/docs/nulls) for what to render then.

## The kinds of run by name

These are the words the documents and a screen use for the fields above.

| The word | What it is |
|---|---|
| backtest | a run of the simulation pipeline: archived ticks, simulated fills, one or more scenarios |
| AutoTrader session | one start of a bot's profile, with one unit; the next three are its kinds |
| mock session | a session that replays archived ticks against a simulated broker. It goes through the same code as a session at a venue and places nothing |
| dry run | a session on the venue's live feed that places nothing: the venue validates each order, and its fill is simulated |
| real-money session | a session whose orders are placed at the venue and move the account |

A backtest and a mock session have the same two values on the two axes; `group` tells them apart.

## `run_purpose` says what the run is FOR

The two axes say what a run did; `run_purpose` says why it was started.

| `run_purpose` | What the run is |
|---|---|
| `regular` | an ordinary run — a backtest, a sweep, a session of a bot |
| `fixture` | a run constructed to show something — every run a test starts, and every run a consumer pins. Its numbers are built, not earned: a failed scenario, a refused order or a strategy change may be there because the run was told to produce it |
| `certificate` | a release-gate run whose record becomes a certificate — never produced again and never deleted |

It is what the configuration the run started from declares, stamped at the start. It never says
whether money moved: a real-money field study is `certificate` with `orders_to: venue`, and a bot
trading real money is `regular` with `orders_to: venue`. A list that leaves out the `fixture` runs
hides every test and reference run and nothing else; a list showing only `regular` would also hide
the real-money `certificate` runs and every run whose purpose is unknown.

For a run recorded before the field, the value is filled in when the run index is rebuilt, from
the CURRENT declaration of its configuration where that configuration can still be read, and is
`null` before that rebuild and where none is found — see [nulls](/api/v1/docs/nulls).

The `fixture` runs this side produces for a consumer to pin come from its fixture catalog, and a
catalog entry is produced again whenever its shape has to follow a contract. The newest catalog
production that passed its check is the current one; `fixture_superseded` on the [run list](/api/v1/docs/runs) says whether a run is
still it.

## `group` is the pipeline, never the nesting

`group` is `simulation` or `autotrader`. It says which of the two execution pipelines produced
the run — **not** whether the run stands alone.

This is the trap: a sweep combination is a `simulation` whose `parent_id` names its sweep, and a
live session that belongs to a deployment is an `autotrader` whose `parent_id` names the
deployment. Grouping by `group` therefore tells you nothing about structure.

## `parent_id` and `parent_kind`

`parent_id` names the thing this run belongs to — a sweep, or a deployment — and is null when the
run stands alone.

`parent_kind` says **which of those** the id names. Every parent id is a prefix plus a timestamp,
so from the id alone the two are indistinguishable. Do not derive the kind from `group`: it is
right today and will stop being right, because a run's parent may later be another run.

Its null carries two meanings. No parent at all, or a run indexed before the field existed, whose
parent kind is unknown rather than absent. `parent_id` tells the two apart: an id with no kind is
the second case.

## `reporting` says whether to expect anything at all

`reporting` is `expected` or `none`. Read it **together** with `artifacts`:

```
artifacts: []      reporting: expected   → still running, or it died before its report phase
artifacts: []      reporting: none       → it was never meant to write any
artifacts: [...]   reporting: expected   → the sections it actually produced
```

Without the pair, a crashed run and a deliberately silent one look identical. A run with no
artifacts at all exists as logs only.

## A unit is one account

In a backtest, each scenario is its own account with its own balance; a run of twenty scenarios
is twenty accounts. A live session is one. This is why a figure that describes one account —
`final_equity`, the drawdown trio — is null where several are folded together, and why a sum
carries a different name. [Nulls](/api/v1/docs/nulls) has the full rule.

A unit is named the same thing everywhere, under four different field names; see
[row keys](/api/v1/docs/row-keys).

## Data windows are declared, not measured

`data_windows` carries one window per unit, recorded when the run **started** — before a tick was
read. It is what the run was asked to cover: from `start_date` to `end_date`, both in UTC, for the
unit `unit_name` names. What a backtest unit actually processed is on
[scenario details](/api/v1/docs/scenario-details).

A session has no scenario details. It serves the length of what it processed,
`tick_timespan_seconds` on the [run summary](/api/v1/docs/run-summary), and not yet its two ends.
Until it does: in a replayed session that reached its close, the last processed tick is the first
booking period's `opened_at` plus `tick_timespan_seconds`. In a session on a live feed it lies
between that instant and the `closed_at` of its `session_end` period. The two lie as far apart as
the session went without a tick at its start and at its end: at most about fifteen seconds in the
sessions recorded by 2026-10-19, and longer on a quiet market. A session that stopped before its
close has no booking periods and no `tick_timespan_seconds`, and no end can be derived for it.

`end_date` is null where the window is open: a run limited by a tick count rather than by a date,
or a session on a live feed, whose window is recorded at its start and never closed on the record.
Where a scenario declares both a tick count and an end date, the tick count decides and the end
date is not applied: the scenario can read past its `end_date`, or stop before it. Read what it
processed, never the declared end.

There is deliberately no single window over all units. A span across several scenarios would
cover the gaps between them and claim the run touched a week none of its scenarios read.
