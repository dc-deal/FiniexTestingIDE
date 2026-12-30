# Introduction to FiniexTestingIDE

FiniexTestingIDE runs one trading strategy in two worlds: in a **backtest** over recorded market
data, and in an **AutoTrader session** against a venue. Its central claim is that the two agree —
the same decision logic and the same workers, fed the same data, make the same decisions. Every
other page in this documentation assumes you can tell the kinds of run apart and that a word
means one thing. This page gives you both, in one place, and links to where each part is
explained.

Not here: how to write a strategy ([Quickstart](user_guides/quickstart_guide.md)), how a
configuration is built up ([Config Cascade](config_cascade_guide.md)), and what the API serves
([API Server](architecture/api_server_architecture.md)). The meaning of each term is in the
[Glossary](glossary.md); look a word up there before you use it for something new.

## Two pipelines, one strategy

```
scenario set ──► simulation pipeline ──► TradeSimulator        (run type `simulation`)
                 batch · one subprocess per scenario · archive data

profile ───────► AutoTrader pipeline ──► LiveTradeExecutor     (run type `autotrader`)
                 one session · one symbol · a mock or a live adapter
```

A **scenario set** describes a backtest: one or more scenarios, each a symbol over its own market
window, with a configuration that cascades from the application defaults over the set's `global`
block to the scenario ([Process Execution](process_execution_guide.md)). An **AutoTrader profile**
describes one bot: one symbol, one broker, one account ([AutoTrader
Configuration](autotrader/autotrader_configuration.md)). Both hand the same kind of decision logic
and workers the same kind of ticks and bars.

## The kinds of run

Two facts separate them, and every run records both at its start, from its resolved
configuration: where its **ticks** came from, and where its **orders** went.

| Kind | Run type | Ticks from | Orders to |
|---|---|---|---|
| Backtest | `simulation` | `archive` | `simulated` |
| Mock session | `autotrader` | `archive` | `simulated` |
| Dry run | `autotrader` | `venue` | `simulated` |
| Real-money session | `autotrader` | `venue` | `venue` |

- **Backtest** — the simulation pipeline runs a scenario set over the tick archive. Each scenario is
  a run unit with its own window; fills come from the trade simulator.
- **Mock session** — an AutoTrader session whose profile sets `adapter_type: mock`. It replays the
  window in its `scenario_settings` from the archive through the whole AutoTrader stack — the live
  executor, the order guard, the safety layer, cold start — against a broker-neutral mock adapter.
  It places no order anywhere, and it is reported like every AutoTrader session, not like a
  one-scenario backtest ([Mock Adapter](architecture/mock_adapter_guide.md)).
- **Dry run** — an AutoTrader session on a live adapter whose `dry_run` resolves true. The ticks are
  real; every order is sent to the venue to be validated and is never placed; a local simulator
  fills it when the market reaches its price. A profile may switch a dry run on, never off: that
  belongs to the broker's own setting. Planned to become the named mode *paper* (#304).
- **Real-money session** — a live adapter with `dry_run` false: orders are placed at the venue and
  move the account. "Live trading" means this, and only this.

AutoTrader profiles live in folders named for their purpose: `mock/` for mock sessions,
`observation/` for dry runs pinned in the profile, `field_study/` for the real-money acceptance
test ([Field Study](tests/live_field_study/field_study_guide.md)), `production/` for the bots that
trade for real.

The code keeps one older word: classes such as `LiveTradeExecutor` say *live* for the execution
stack every AutoTrader session runs, mock sessions included. In prose this documentation never
uses a bare *live* for a kind of run — it says which of the four it means.

## Runs that belong together: sweeps and deployments

- A **sweep** searches a parameter grid. Each combination is an ordinary backtest whose header names
  the sweep as its parent; the sweep itself has no header and is not a run. It is the level above
  the reports — the ranking ([Parameter Optimization](architecture/parameter_optimization_system.md)).
- A **deployment** joins the sessions of one bot into one history. A profile that declares
  `deployment.continuous: true` gives each session a parent: the deployment. Each session is still
  its own run and writes its own rows; the deployment history reads across them. A session that
  belongs to none is **one-off** ([Deployment Ledger](user_guides/deployment_ledger_guide.md)).

## The strategy lifecycle

A strategy is not built once and switched on. Every change to it — a parameter, its code, the
market it trades — goes the same way again, from the step it touches onward, and the IDE is built
around that way:

```
  backtest → sweep → confirmation → stress test → rehearsal → dry run → real money ──► divergence
                         ▲   tested_by (rehearsal, dry run, real money)                   │
                         └──── a change: back to the step it touches ◄────────────────────┘

  new code under a running bot, its settings unchanged:  behaviour comparison → check → deploy
```

| Step | What it is | What it proves |
|---|---|---|
| Backtest | the strategy over recorded data | it does what you meant, on data you have |
| Sweep | the backtest over a grid of parameters | which combination did best — on the data it was chosen on |
| Confirmation | the chosen combination over a window the sweep did not see | whether that combination holds beyond the data that chose it |
| Stress test | the same, with faults switched on — rejected orders, silent feeds | that it survives them; its figures are no measure of its result |
| Rehearsal | a mock AutoTrader session over recorded data | the live execution path runs it as the backtest did |
| Dry run | an AutoTrader session on the real feed that places nothing | it behaves on data that arrives as it happens |
| Real money | an AutoTrader session at the venue | what it earns — measured against its backtest afterwards |
| Behaviour comparison | before a deploy of new code: the backtest `tested_by` names, run on the code that runs now and on the new code | whether the new code still makes the bot do the same |

Every AutoTrader profile names the backtest that tested it — after a sweep, the confirmation — in
`deployment.tested_by`, and each start holds its strategy against that backtest
([The backtest a deployment names](autotrader/autotrader_configuration.md#the-backtest-a-deployment-names--tested_by)).
One CORE strategy ships the whole way, file by file
([The whole chain](user_guides/trend_channel_reference_guide.md#the-whole-chain--from-backtest-to-real-money)).
**New code under a running bot is a change too, even where its settings stay.** The configuration
looks the same, and a release may still compute a bar or a fill differently. Before the deploy, the
behaviour comparison measures it, and `check` says whether anybody did; a deploy nobody compared reads
as *not checked*, never as the same
([Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md)).

After a stretch with real money, a backtest of exactly that period measures how far the two parted
([Divergence Report](user_guides/divergence_report_guide.md)).

**Keep a strategy's files together.** A strategy with more than one file gets a folder of its own in
a user algo directory: its logic and workers, and beside them its scenario sets and profiles, each
file name carrying the strategy's name, because a configuration's file name must be unique across
every directory the IDE reads:

```
user_algos/my_strategy/
├── my_strategy_logic.py
├── my_strategy_worker.py
├── my_strategy_backtest.json · my_strategy_grid.json · my_strategy_confirmation.json
└── my_strategy_rehearsal.json · my_strategy_dry_run.json · my_strategy_production.json
```

## What every run leaves behind

Every run gets an id and a directory with a `header.json`, written first — before anything can
fail, because a run that crashed is the one somebody needs to identify. The header says what the
run was: its type, its kind, its market windows, which configuration and which code it started
from ([Run Origin & Code Identity](architecture/run_origin_and_code_identity.md)). Its report
sections land beside the logs, and the two pipelines produce different sets — the run list says
which ones a run has ([Reporting Pipeline](architecture/reporting_pipeline.md)). Its results are
booked into the ledger, one row per booking period and currency
([Accounting Periods](architecture/accounting_periods.md)).

The header answers the main questions about a run, each with a field of its own, so no reader has
to infer one from another:

| Question | Field |
|---|---|
| Which pipeline ran it? | `run_type` — `simulation` or `autotrader` |
| Which kind of run is it? | `ticks_from` · `orders_to` — the table above |
| Does it stand alone? | `parent_kind` · `parent_id` — the sweep or the deployment it belongs to |
| Who started it, and where? | `origin` — channel, client, principal, host |
| Which configuration was it given? | `configuration_name`, the file · `config_id`, its content |
| Which configuration did it run with? | `rendered_config_id` — a session's rendered profile, a backtest's rendered scenario set |
| Which rules group its results with another run's? | `composite_definition_id` · `composite_definition_fingerprint` · `composite_key_version` |
| Which code ran it? | `code_identity` |
| What is it FOR? | `run_purpose` — `regular`; `fixture`, a run constructed to show something (every run a test starts, every run a consumer pins); `certificate`, a release-gate run |
| Why does its configuration exist? | the configuration's own `description` |

`run_purpose` and `description` are declared at the top of a scenario set or a profile; a
configuration that says nothing is `regular`. Every configuration a test runs declares `fixture`,
and the test session refuses a run whose configuration does not. Your own configurations, in
`user_algos/`, never declare one: their runs are always `regular`.

Where each of these lives, and which stores can be rebuilt, is the
[Data Storage Layout](architecture/data_storage_layout.md).

## A run is a record, and an old one stays true

A result is worth keeping only while you can still say what produced it and compare it with the
run that should match it — a real-money session and the backtest of its window are the case this
IDE is built for. Everything a run used changes later: a commit lands, a profile is edited, a
default moves, an import replaces archive files, a venue moves its minimum order size. So a run
does not point at those things. It writes down, when it starts, what it used, and nothing later
rewrites that record from the files on disk today. An old run therefore stays a true account of
what happened, even where running it again today gives another answer — and its record says
why.

| What the run used | Where it is recorded | Kept as |
|---|---|---|
| the code | the header's `code_identity`: the commit of this repository and of every repository a component came from, a hash of any uncommitted change, each component's version; a session's ledger row keeps the commits too (`code_stand`) | the commits, plus the patch that restores an uncommitted change |
| the configuration it was given | the header's `config_id`: the scenario set or AutoTrader profile as written | a frozen copy; a sweep's combinations all name the base set, and what each changed is on its ledger row (`param_hash`, the strategy configuration it ran); a profile run keeps no copy of its generator profiles — the windows it took from them are the header's `data_windows` |
| the configuration it ran with | the header's `rendered_config_id`: for a session the profile with the application defaults merged in and every parameter default filled; for a backtest the same per scenario — the strategy, the blocks it ran with, the broker's market entry and market rules — and every sweep combination its own | a frozen copy, for a session and a backtest alike |
| the broker configuration | the run's broker section: `broker_config_id` beside `config_hash` — the symbol specifications and fee structure it traded with, as they stood when it started | a frozen copy, for a session and a backtest alike; `config_hash` digests every symbol's specification in the configuration, traded or not, and the fee structure, so it moves when any of them changes |
| the rules its results are grouped under | the header's `composite_definition_id`: the composite definition — which settings two accounts must share before their results add up to one — as it stood when the run started, beside the fingerprint of its section for the run's kind and the key version | a frozen copy, for a session and a backtest alike |
| the input data | the header's `data_windows`; on the ledger row the data's format versions, origin classes and file counts; for a session also the warmup history it started from | a description — the tick and bar files are too large to copy |

What no run records is the content of the tick and bar files it read, only their kind and count:
an import that replaces a file changes what a run made later reads. And a live session keeps no
copy of the ticks it consumed — they exist in the collector's archive of that window, which is
what the comparison backtest reads, counting its gaps rather than assuming it saw what the session
saw. What the session missed is recorded instead: every outage of its tick stream, with the venue's
public trade ids around it.

**A comparison asks what two records hold, never when they were made.** Every record also carries
stamps from the clock of the machine that wrote it — when a configuration was fetched, a file
written, an export or a copy taken. They say where a record came from, not what it holds, so a
comparison leaves them out, and two records that differ only there count as the same. The time of
an event — a tick, a bar's close, a decision, a fill — is not such a stamp: it is what a comparison
measures. The comparison of a session with its backtest works this way
([Comparing a Live Bot With Its Backtest](user_guides/divergence_report_guide.md)).

The mechanics stay with each part: the store in
[Data Storage Layout](architecture/data_storage_layout.md), the code in
[Run Origin & Code Identity](architecture/run_origin_and_code_identity.md), the data in
[Data Provenance](architecture/data_provenance.md) and the
[Warmup History](architecture/warmup_history.md), the broker's two identities in
[Broker Configuration](broker_config_guide.md).

## The words

A term in this project means one thing, and the [Glossary](glossary.md) says which. Where one word
had several meanings, each got a qualifier — *price basis* and *compute basis*, *AutoTrader
profile* and *generator profile* — and the bare word is not used on its own. When you need a word
the glossary does not have, add it in the same change: the glossary is built from one article per
term, see [Documentation Articles](documentation_articles_guide.md).

## Where to go next

- Building a strategy? Read [The strategy lifecycle](#the-strategy-lifecycle) above first
- Write a first strategy: [Quickstart](user_guides/quickstart_guide.md)
- Run things from the command line: [CLI Tools](cli_tools_guide.md)
- Understand an AutoTrader session: [AutoTrader Architecture](autotrader/autotrader_architecture.md)
- Find any document: [Documentation Index](documentation_index.md)
