<!-- Built from articles/ — edit the article, then: python python/cli/docs_build_cli.py build -->

# Glossary

A word in this project means one thing. Several of them used to mean several — *live* named a
pipeline, a broker adapter, a recompute cadence and real money, sometimes within one report — and a
reader who learned a word in one place carried the wrong meaning into the next. This page fixes the
meaning of each term; the document linked from an entry is where it is explained.

Where one word has several legitimate meanings, each carries a qualifier and the bare word is not
used alone: the entry for the word lists the qualified terms. A name in the code is used unchanged
when the code is meant (`adapter_type`, `run_type`), and trading vocabulary stays English
everywhere.

What earns an entry is chosen the way a book's index is: by what a reader will look up, not by
completeness. A term is here when a reader meets it without the code — an API field, a line on a
screen or in the console, a configuration key, a heading — and a guess from the word alone would go
wrong, or when the term is this project's own coinage. A word with a second meaning here is listed
always. A word used in its ordinary sense is not, and neither is a name nobody outside its module
sees. A word someone has reached for that is not the one we use points to the one we do (*market
clock* — see *canonical clock*). A term that qualifies is added in the same change that starts using
it, as an article of its own — see [Documentation Articles](documentation_articles_guide.md).

The terms a reader of the API meets are served one by one as well, at `/api/v1/docs/terms`: their
first sentence and the bracket behind the name, without the text that follows here.

Not here: how things work. The [Introduction](introduction_to_the_ide.md) shows how the kinds of run
fit together; the linked documents explain the rest.

---

**A/A** (`divergence_report_cli.py aa`) — One window backtested twice with the same inputs, on the
release a deployment's sessions ran and on the current tree, and the two compared event by event
(#512). Replay is deterministic, so they must be identical; a difference means the instrument
changed, not the market. See [CLI Tools Guide](cli_tools_guide.md).

**accept composite change** (`--accept-composite-change <key>`, served as
`origin.accept_composite_change`) — A start told it may continue what the venue still holds — this
bot's position, its resting orders — under a configuration that defines another *composite* than the
one that opened it. The key names that composite, as the refusal printed it, so the flag accepts
that one change and never a later one. Without it such a start is refused. See
[Unattended Operation](autotrader/unattended_operation.md), and a worked week in
[Changing a Live Bot](user_guides/changing_a_live_bot_guide.md).

**acceptance study** — A real-money session sequence whose record becomes a release certificate: the
*field study* proves the order path, the *security study* the account's protective rules. Both run
on one engine and write one capture format. Not a test suite — the suite only validates the
certificate it left. See [Security Study](tests/security_cert/security_cert_guide.md).

**accepted** (an order event) — The venue took the order: it answered with its reference, the order
started resting, or it filled in its answer. Recorded once per order, before its first fill; in a
backtest when the order arrives at the simulated venue. Not an order-history status — the order
history records how orders end. See [Order-Event Stream](architecture/order_event_stream.md).

**account** — One run unit's own balance. A backtest has one per scenario, each started from its own
capital; an AutoTrader session has one. A figure that means one account's value (`final_equity`,
`max_equity`, the drawdown) is null wherever it would have to speak for several, and a sum over
several is a *total* that says so. See *total final equity*.

**account model** — How an account holds value: `spot` (an inventory of assets) or `margin` (a
balance plus margin arithmetic). Configured as `trading_model`, read at runtime as `spot_mode`. See
[Market Model](architecture/market_model.md).

**active orders** (`active_limit_orders`, `active_stop_orders` on the pending-orders report) — The
orders still resting when a run unit's data ended. In a backtest the same orders are recorded as
*expired* in that same step, so the lists say what was waiting at the end, never that it is still
open. A LIMIT sits in the limit list, a STOP or STOP_LIMIT whose trigger was not reached in the stop
list. See *resting*.

**activity** — Two meanings, always qualified by where it stands. *Something running on the
machine*: a backtest, a sweep, an AutoTrader session, an import, a discovery cache build, the test
suite or the API server, entered in the machine's activity list while it runs and keyed by its own
`activity_id` (`activity_kind`, `activity_state`, `activity_label` on `/api/v1/activities`). An
activity can be a run, but it is not one: an import or the test suite writes no run, and an
`activity_state` is not a run outcome. And *how busy a market was* — the activity measure of a bar
or a profile (`primary_activity_metric`, a bar's tick count). See
[What runs on this machine](architecture/activity_registry.md).

**adapter** (broker adapter) — The code that speaks one venue's API behind one interface the rest of
the framework uses. Chosen by `adapter_type`: `mock` for the broker-neutral `MockBrokerAdapter`,
`live` for a real venue's adapter. See
[Adapter Development](user_guides/adapter/adapter_development_guide.md).

**admissible for a parity measurement** (`is_admissible_for_measurement`) — An archived file a
parity measurement may read: data origin `production` with the *evidence grade* `stamped`, the
producer's own stamp. External, development, unknown and attested data never are, however complete.
Not the connection ladder's `inadmissible`, the outcome of a call a run cannot start or continue
without. See [Data Provenance](architecture/data_provenance.md).

**adopted** (`adopted` order event, `orders_adopted`) — An order a previous session sent and this
one took over at its start: a resting order found at the venue under this bot's key, or a market buy
of its own the venue still works at the start, followed until it ends. Counted apart from
`orders_submitted`, which is what this session sent; an execution rate divides by both. See
*carry-over*.

**alert episode** — One symptom as the operator hears it: an *operator alert* when it starts, the
all-clear once it has stayed away for `all_clear_after_s`, and a recurrence before the all-clear
inside the same episode — so a breaker or a feed flapping around its threshold is two messages, not
one per crossing. Not the *disturbance episode* a run report counts (`disturbance_episode_count`),
one per stale stretch of an input: one alert episode can span several of them. See
[Unattended Operation](autotrader/unattended_operation.md) and, for the disturbance episode,
[Outage Handling](user_guides/outage_handling_guide.md).

**algo** — The code of a strategy: its decision logic and its workers, whether shipped with the
framework (CORE) or written by a user. A user's algos are kept in `user_algos/`. See
[User Algo Workspace](user_guides/user_modules_and_hot_reload_mechanics.md).

**algo mask** (`AlgoPosition`, …) — What an algo receives in place of an engine object: a read-only
view that shows a declared set of fields and computes what moves with the market when it is read.
The decision trading API hands out masks, never the engine's own objects, so a field the engine
gains reaches no algo until a mask declares it (#653). Not a pandas boolean mask. See
[Algo Masks](user_guides/algo_masks.md).

**algo pass** (`algo_passes` in the scenario details and the worker-decision report) — One
computation of the algo; in a backtest it computes once for all the ticks that arrived in one
millisecond. There that is once per *data slice* with an unclipped tick, on its last tick (#460).
Not a tick: a sweep through the book is one algo pass over several ticks, and `ticks_processed`
still counts the ticks. A figure per pass divides by algo passes. See *ghost pass* and
[The Loop Core](architecture/loop_core_architecture.md#the-backtests-timeline-460).

**alive stamp** (`FiniexTickCollector.<symbol>`) — The value an MT5 `TickCollector` writes every
second into a global variable of its terminal: the computer's UTC time. The terminal's keepalive
reads it before each ping and pings only while every collected symbol's stamp is fresh, so a
collector that was never started stops the pings too. Not the *heartbeat*, which is the event loop's
idle pass, and not a *liveness ping*, which goes to the monitor. See
[Tick Collector](data_pipeline/tick_collector_guide.md).

**archive** (tick archive) — The imported tick data a backtest and a mock session replay. The one
part of the application that stays backward compatible: data from every collector format ever
accepted is still read. See [Data Import](data_pipeline/data_import_pipeline.md).

**attestation** (`attestations` in `configs/data_origins.json`) — A dated claim we recorded about
archive files written before their producer could stamp its own identity, keyed on the archive and
the last format version written without one. A file it covers has the *evidence grade* `attested`,
never `stamped`. See [Data Provenance](architecture/data_provenance.md).

**audience** — Who a *documentation article* is written for, declared in its header: `algo`, whoever
writes an algorithm; `consumer`, whoever calls the API from outside and cannot open the repository;
`code`, whoever develops this project itself. An article can name several. Not a permission: what a
caller of the API may read is decided by the grants of its token, never by who a text was written
for. See [Documentation Articles](documentation_articles_guide.md#the-header).

**AutoTrader session** — One start of an AutoTrader profile: one run, run type `autotrader`, one run
unit. A mock session, a dry run or a real-money session. See
[AutoTrader Architecture](autotrader/autotrader_architecture.md).

**backlog coalescing** — What an AutoTrader session does with the ticks that arrived while a pass
was still running: they become one *data slice* — split only at a timer's due time, between whole
arrivals — so the broker path and the bars see every tick and the algo computes once, on the newest
(#461). The tick queue holds one item per arrival — one venue message, whose trades came in together
— and the ticks of every arrival before the newest are the session's *clipped* ticks. A replay never
coalesces: its queue fills because it runs faster than real time, so each of its arrivals — one
arrival millisecond, put whole — is a slice of its own, as in a backtest. See
[The Loop Core](architecture/loop_core_architecture.md#the-autotraders-timeline-461).

**backtest** — A run of the simulation pipeline over a scenario set, on archived ticks with
simulated fills. See [Process Execution](process_execution_guide.md).

**balance · equity · holding · position** — A *balance* is an amount of one asset or currency in the
account. *Equity* is the account's value (in code, the account value): balance plus unrealised P&L
at margin, quote balance plus base asset times mid at spot. A *holding* is a spot base-asset
balance, which the venue cannot describe as a position. A *position* is our record of one open
exposure. See [Capital and Safety](autotrader/autotrader_capital_and_safety.md).

**basis** — Never used alone. The qualified terms: *compute basis*, *decision basis*, *price basis*,
*signal basis*, *time basis*, *trade window basis* — each below.

**batch status** (`batch_status` on the warnings-and-errors outcome) — Whether none, some or all of
a run's units failed: `success`, `partial`, `failed`. A description of two counts, not a grading —
how the run ended is its *run outcome*, which also weighs logged errors. See
[Warnings & Errors](architecture/warnings_errors_tiers.md).

**behaviour comparison** (`behaviour_comparison_cli.py compare`) — One fixed backtest run on two
code stands — the code that runs now and the code that is to be deployed, a framework commit and a
strategy commit each — from throwaway trees against scratch data homes, to see whether what a
strategy does changed, not only its code. Not the *code stand* comparison of a deployment's
sessions, which says where the code moved and not whether it mattered, and not the divergence
report's A/A, which holds a deployment's own window on its release and on this tree. Its result
names each kind of record `IDENTICAL` or `DIFFERENT`, as the A/A does, or *unstable*, *reshaped* or
*unseen*. See
[Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md).

**booking period** — One sealed period of one run unit, bounded by the market's trading day and
numbered from 1; the ledger holds one row per booking period, in its account's currency. Every
trading day of the market calendar has one, a day without a tick included (`tick_count` 0). In code
`BookingPeriod` and `period_no`. See [Accounting Periods](architecture/accounting_periods.md).

**booking state** (`booking_state`) — Whether a deployment's session has booked figures, and if not,
why: `booked`; `failed`, the run failed before it measured anything, so its ledger row holds no
figure; `not_booked_yet`, its first booking period has not closed. Not the state of a booking
period. In code `SessionBookingState`. See the served document on deployments
(`docs/consumer/deployments.md`).

**boot read** — What an AutoTrader start reads of the venue's closed orders since its carry-over was
last written: which orders of its own the venue finished while no session was there, each filed
against the book the carry-over holds — *accounted for*, an unbooked entry or close, or unclear —
and a market order of its own still working at the venue is filed *in flight*. A buy it can prove —
whole, priced, with no doubt beside it — the start books as the position the stopped session would
have written (`booked_position_id` on the cold-start record's fill: a position the start booked, not
*booking state*, which says whether a deployment's session has booked figures), and a market buy of
its own in flight with nothing executed it *adopts* and follows (`adopted_order_id`). Any other fill
the book does not hold, an order in flight, or a read that could not finish, holds the session's
entries (`unbooked_fill`). Not a *reconciliation*, which runs during a session; the boot read runs
once, before the first order. See
[When the Venue's Account and the Bot's Book Disagree](autotrader/venue_account_divergence.md).

**broker** (`broker_type`) — One venue and product as this project names it, such as `kraken_spot`
or `mt5`. Our configuration entry in `market_config.json`. Not the same as the venue. The broker
whose ticks a unit read is its *data broker*. See [Broker Config](broker_config_guide.md).

**broker configuration** (`broker_config_id`) — The symbol specifications and fee structure a run
trades with, assembled at its start: for a dynamic broker (`kraken_spot`) the runtime cache's specs
and the seed's fees — in a live-adapter session with `auto_detect_fee_tier` on, the venue's fee tier
replaces the seed's rates; for a static broker, and for a mock session, the seed file. `config_hash`
digests its symbol specifications and fee structure; every run, a session and a backtest alike,
freezes the content in the run-config store and names it as `broker_config_id` in its broker
section. See [Data Storage Layout](architecture/data_storage_layout.md).

**broker ref** (`broker_ref`) — The venue's own handle for an order, such as a transaction id at
Kraken or a ticket at MT5. One name for all of them above the *adapter*. Known once the venue has
answered; an amend that replaces it is recorded as `modified` with the old handle in
`previous_broker_ref`. Not the *client order id*, which is ours.

**broker truth** (`broker_truth` lines of the order-event stream) — What the venue reported when a
live session asked it: its open orders, its balances and, on a margin account, its positions,
written beside the session's own steps on the same counter. `read_reason` says when —
`session_start`, `session_end`, or `reconcile` when the reconciliation picture changed. Each part is
a value (an empty one says the venue holds nothing), unread (`null` and named in `unread_parts`), or
not read on that occasion (`null`, unnamed). Never in a backtest, whose venue is its own book, and
never in a dry run against a real venue, whose account reads never reach it. See
[Order events](consumer/order-events.md) and *venue account*.

**cache** — A derived store of computed results. Deleting it loses nothing; a "cache" whose deletion
loses data is misfiled. See [Data Storage Layout](architecture/data_storage_layout.md).

**cadence** — How often something recurs; always said with WHAT recurs, because the word means
different things in different places. The *state frame*'s cadence is a setting:
`state_frames.cadence_timeframe` in a profile (`M1` by default), one frame per period of that
timeframe on the *canonical clock*, served as `cadence_timeframe` and `cadence_s`. A signal source's
`cadence_seconds` is a measurement: the median distance between its snapshots in the archive. How
often a worker computes — on every tick or once per closed bar — is served as its `compute_basis`
(`live` · `bar_close`). See [State frames](consumer/state-frames.md).

**canonical clock** — The one clock a decision logic, a worker and the execution layer read:
`get_current_time()`. It is the stamp of the *instant* being run, on the receipt axis, and never
goes back: in a backtest the recorded arrival of the instant's ticks; in an AutoTrader session the
wall clock at arrival live, and in a mock session's replay its recorded arrival — between two ticks
the last one plus the real time since, so a mock session stays in replay time. A timer's instant
takes its due time. See *ts_init* (on a loop event), *wall clock*, and
[Live Execution](architecture/live_execution_architecture.md#canonical-clock--the-sessions-timeline-360-461).

**carry-over** — What one session hands the next session of the same bot: the algo's memory, and the
framework's record of keys, positions, the risk baseline and the drawdown curve. Keyed by the bot,
overwritten, and never kept per run. A document written under another profile name is not this
bot's, except for a *declared continuation*. The baseline and the curve follow the kind of run: a
rehearsal's never reach real money. See [Data Storage Layout](architecture/data_storage_layout.md).

**cascade** — How a configuration value is layered: the *configuration layers* a pipeline's merge
steps lay over one another. For a scenario: application defaults, then the set's `global` block,
then the scenario. For an AutoTrader profile: `app_config.autotrader` defaults under the profile.
The workspace copy of a shipped file is a configuration layer too, but the file's reader lays it
before the cascade starts; no cascade step does. See [Config Cascade](config_cascade_guide.md).

**catalog production** — One production of a fixture: the runs it made, and whether they carried
every property the fixture promises. What the fixture catalog's `produce` does for one entry. The
newest one that passed is the entry's *current fixture*. Not a *production* profile, which trades
real money. See [Fixture Catalog](architecture/fixture_catalog.md).

**certificate run** (`run_purpose: certificate`) — A release-gate run whose record becomes a release
certificate, such as a stage of an *acceptance study*. Never produced again and never deleted. Not
the certificate itself, which is a file beside the gate's test suite. See *run purpose*.

**checkpoint** (of a behaviour comparison) — What a comparison of two code stands leaves behind for
a deployment: its result, and what the new stand computed on which inputs, so a deploy nobody
compared reads as not checked and the next comparison need not run that stand again. Kept by
`compare --profile`, looked up by `check`. No run and no carry-over: a session continues from its
cold-start state, never from a checkpoint. See
[Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md).

**client order id** (`client_order_id`) — Our key for an order, sent with it on the wire so the
venue's answers and its list of open orders can be matched back to us — and to this session, whose
run id it carries a piece of, beside a counter. Live only; a backtest sends none. Not the *order id*
(`pos_btcusd_47`), which never goes on the wire, and not the *broker ref*, which is the venue's.

**clipping · clipped tick** — A tick the algo did not compute on, while the broker path and the bars
still saw it. In a backtest, a tick the tick-processing budget flagged (`is_clipped`), because the
algo would still have been busy — simulated. In an AutoTrader session, a tick of an arrival — one
venue message — that waited behind a newer arrival of its slice, mostly because a pass was running
(#461) — observed, never simulated; the trades of one message are never clipped against each other,
and a replay never clips. The session's `clipping_ratio` is its clipped ticks over all its ticks.
See *backlog coalescing*, and
[Observability](autotrader/autotrader_observability.md#clipping-monitor-197).

**close type** (`close_type` on an order-history row and a trade) — Whether a close took the whole
position (`full`) or part of it (`partial`). Set once the close fills; empty on every other row.

**closed** (a run) — A run that wrote its *footprint*, its very last step: everything it was going
to write is written. Not *completed*, which means its results reached the ledger — the step just
before. See
[Store Entry Members](architecture/store_entry_members.md#the-footprint-a-run-closes-with).

**closed externally** (`close_reason: closed_externally`; `external_closes`;
`origin.book_closed_externally`) — A spot position whose holding an operator sold outside the bot,
by hand at the venue, booked as closed when a start was told so (`--book-closed-externally`) and the
venue's balances confirmed the coins were gone. Booked at the entry price with *exit observed*
false, and without moving a balance, because the venue already shows the sale. Not *external*, which
is the origin of archived data.

**code stand** (`code_stand` on a session's ledger row, `code_stands` on a deployment) — Which code
a session started on, per repository: the commit, any uncommitted changes on it, the commit's
message and the commits before it. The ledger's short form of the run header's code identity. Two
sessions stand on the same code when every repository shows the same commit and the same uncommitted
changes; a commit nobody could read is a stand of its own. The deployment view compares each
session's with the previous session's. See
[Deployment Ledger](user_guides/deployment_ledger_guide.md#a-code-change-draws-one-row-per-repository-and-one-dated-warning).

**collected since** (`collected_since` on a symbol's coverage) — The instant our own collection
takes over from a venue's published history for that symbol. That is the *seam*, as the bar files
record it. A bar opening before it was rendered from the venue's record, not ours; `null` where the
symbol's bars hold no external history before collected data. See
[Market data](consumer/market-data.md).

**combination** — One point of a sweep's parameter grid, run as one ordinary backtest. See
[Parameter Optimization](architecture/parameter_optimization_system.md).

**complete at** (a bar) — A bar is complete at an instant when its period has ended by then: its
opening time plus its timeframe's duration lies at or before that instant. A bar is stamped with the
instant its period opens but known only when it ends, so a bar that *opened* before a start is not
therefore complete at it — the bar holding the start opened before it and closes after. See
[Warmup History](architecture/warmup_history.md).

**composite** — Several separate accounts read as one result. What happened in them adds up and the
ratios are recomputed from the added parts; a reading of one account (`final_equity`,
`unrealized_pnl`) has no answer across them. The term is the one the Global Investment Performance
Standards (GIPS) use, where a composite holds the accounts managed to one strategy. The scenarios of
one backtest run are folded this way. See
[Reading the Results Ledger](user_guides/results_ledger_guide.md); how a live bot's composite
changes with its configuration, in [Changing a Live Bot](user_guides/changing_a_live_bot_guide.md).

**composite definition** (`composite_definition_id` on a run's header) — Which settings must agree
before two accounts' results add up to one *composite*, one section per kind of document: a
backtest's scenario and a session's profile. Kept in `configs/composite_definition.json`. Each
setting is `defining` (part of the *composite key*), `neutral` (not part of it), or `excluding` (the
account is left out while it is switched on); a few settings are the floor, which always splits and
which no definition can loosen. A run *freezes* the definition it starts under and its header names
the copy, so editing the file changes the next run and never a recorded one. See
[The run header](consumer/run-header.md).

**composite key** — The fingerprint of everything an account's results must share with another's
before the two add up to one *composite*, in four parts recorded apart — strategy, conditions,
account, run axes — so two runs can be compared on everything but one part. It is made from the
account's rendered configuration under the *composite definition*; a setting the two pipelines write
under different paths, such as the signal source, is read under one name, so a backtest and a
session running the same strategy have one strategy part. Not the `param_hash` on a ledger row,
which covers the strategy alone and every value of it.

**composite key version** (`composite_key_version`) — Which version of the method the run's
composite keys are made with. The method is the projection from the configuration to its *composite
key*. The version moves when the projection changes what a key covers, and a key is compared only
with a key of the same version.

**compute basis** — When a worker recomputes: `live` on every tick (the forming bar included) or
`bar_close` only when a bar closes. Not a kind of run. See
[Worker Naming](user_guides/worker_naming_doc.md).

**config description** (`config_description`; `description` in the file) — Why a configuration
exists, in its own words, declared at the top of a scenario set or a profile; Markdown allowed.
Served on the configuration's directory row. Not the one-sentence description of a validation check.
See [Directory](consumer/directory.md).

**config hash** (`config_hash`) — Eight characters over two parts of a broker configuration: every
symbol's specification in it, traded or not, and the fee structure — never when a value was fetched,
and not the account terms (leverage, margin levels). Two runs with the same hash traded under the
same specifications and fees, but the hash cannot give them back — `broker_config_id` names the copy
that can. Where the symbols carry a fetch time, as on `kraken_spot`, its values shifted once when
the fetch time left the digest, so an older run's hash differs from a newer run's over the same
values. See [Broker Config](broker_config_guide.md).

**config id** (`config_id`) — The identity of the content of the configuration a run was given. That
is the scenario set or profile as written, *frozen* when the run started, not what it ran with — an
AutoTrader session's configuration with every default filled is `rendered_config_id`, and a sweep's
combinations all name the base set; what each changed is on its ledger row (`param_hash`,
`strategy_config_json`).

**config snapshot** — The FILE NAME of the configuration a run started from, recorded in its header
(`config_snapshot`). The *configuration name* says which file it was. The full strategy
configuration a ledger row carries is a different field, `strategy_config_json`; the copy served at
`/reports/runs/{run_id}/config` is the *frozen* configuration the run was given (`config_id`). See
[Data Storage Layout](architecture/data_storage_layout.md).

**configuration conflict** (`config_conflicts`) — Something in a configuration file that no run
accepts and that the files show without being loaded, such as a misspelt key or a variant's missing
base. The configuration directory lists it on the file's row, which stays `readable`. A file without
one is not promised to start: a missing field or a value of the wrong type shows only when it is
loaded. Not two files of one name, which are two rows. See
[Configuration Cascade](config_cascade_guide.md#-what-a-file-shows-before-a-run).

**configuration layer** (`rendered_config_layers`) — Any source a configuration value can come from:
a model's default (`code_default`), a shipped file, the operator's workspace copy of it, a scenario
set's own top level (`scenario_set`, for its declarations such as `run_purpose`), its `global`
block, a scenario, a variant, a profile, what the start works out itself (`resolved`), or a flag an
AutoTrader session was started with (`command_line`). Each pipeline declares the order it lays them
in, and every merge step names the one it lays; a carry-over check names the layer a changed value
came from. The *cascade* is the part its merge steps lay. See
[The layers, named in the code](config_cascade_guide.md#the-layers-named-in-the-code).

**configuration name** (`configuration_name`) — The configuration file, named by its path in the
project. The path starts below the data home or the project root, as the project writes it:
`user_algos/my_algo/my_set.json`. The folder belongs to it, because file names repeat. A run records
it, and the config directory and a `directory` grant name a file by it. A command, a variant and a
profile accept a shorter form where only one file fits. Not the *config snapshot*, which is the file
name alone, and not the name a file declares inside itself (`scenario_set_name`, `profile_name`).
See [Naming a configuration](user_configs_override_system.md#naming-a-configuration).

**continuous** — Never used alone. *Continuous mode*: a generator strategy that makes one window per
continuous data region. *Continuous data region*: a stretch of ticks with no interrupting gap.
*Continuous deployment*: the sessions of a bot declared `deployment.continuous: true` — in prose
simply a *deployment*. `sources.<id>.continuous` in `sentiment_config.json`: a signal source that
runs around the clock. See
[Scenario Generator](generator/generator_block_splitting_architecture.md).

**CORE / type string** — How a configuration names a worker or a decision logic: `CORE/<name>` for
one shipped with the framework, a file path for any other. The former `USER/` namespace no longer
exists. See [Worker Naming](user_guides/worker_naming_doc.md).

**cost_min** (on a symbol's specification) — The smallest order VALUE a venue accepts, in the quote
currency — Kraken's `costmin`; `0.0` where the venue declares none. A second minimum beside
`volume_min`, which counts lots — base units where `contract_size` is 1, as on Kraken spot: an order
has to meet both. Not a fee. See [Broker Configuration](broker_config_guide.md).

**data broker** (`data_broker_type`) — The broker whose tick archive a scenario or a mock session
reads, and the key the bar routes are addressed by. A backtest simulates its orders against the same
broker's configuration; a mock session may trade against another one (`broker_type`); a venue
session reads its own broker's feed. In a report it is each unit's `data_broker_type`; in the
configuration directory, a row's `data_broker_types`.

**data home** (`FINIEX_DATA_HOME`) — The directory the operator's state lives in, apart from the
code: the workspace (`user_configs/`), the strategy directories and every store root resolve under
it, so a deploy into a new code tree finds them again. Unset, it is the working directory. Not the
operating system's home directory (`~`), where the list of what runs on the machine lives. See
[Data Storage Layout](architecture/data_storage_layout.md).

**data origin** (`data_origin_class`, `data_origin_classes`) — Whose recording archived data is:
`production` or `development` for a collector of our own, `external` for a venue's published
history, `unknown` where nobody has said. Its *evidence grade* says how well that is known. Stamped
at import as `origin_class`, carried into every run's consumption record, and served as
`data_origin_class` on a gap and `data_origin_classes` on what a run read. Not the *broker*, and not
whether a signal was real or generated: that is the signal row's `data_nature`. See
[Data Provenance](architecture/data_provenance.md).

**data slice** (`DataSliceEvent`) — The ticks of one *instant*, as one event of the loop core: in a
backtest and in a mock session's replay, the ticks that arrived in one millisecond (#460); live,
every arrival that waited on the queue when the loop took it, which can span several venue messages
under one stamp (*backlog coalescing*, #461). The broker path and the bars see each tick, the algo
computes once, on the newest. A sweep through the book prints several trades with one stamp, and as
one slice the broker path still sees each of them while the algo computes once. See
[Loop Event Tests](tests/framework/loop_events_tests.md).

**data source** — One of the inputs a scenario reads, named by its key: its *data broker* for the
ticks, its `data_sentiment_type` for the signals. A stale-data stress event names the one it makes
stale in `stale_data_source`. See [Stress Test](stress_test.md).

**data window** — The market window one run unit was declared to cover (`data_windows` on the run
header): a start, and an end unless it is open. Not a span over several units. On this side a
*window* is always a span of TIME — the served `window_start`, `window_end`, `window_count` and
`windows` mean the same — never a docked panel: that is the FiniexViewer's *panel*, defined in its
own glossary.

**day record** — One trading day of a session's stream, sealed when the day ends: an immutable
parquet file in the run's `days/<day>/` folder, holding every line of the day as it was written, at
the path the stream has in the run (`days/20261102/io/order_events.parquet`). The stream's own file
holds the running day. A backtest writes none. See
[Day Records](architecture/run_stream_day_records.md).

**decision basis** — The fresh / stale / blind counts of the inputs a decision was made on. See
[Signal Data Source](data_pipeline/signal_data_source.md).

**decision logic** — The part of a strategy that turns the values of its workers into decisions. One
class per strategy. See [Quickstart](user_guides/quickstart_guide.md).

**decisions stopped** — What a *session's stop* says once it began: no tick reaches the decision
logic any more. Not "no new orders": a hook can still send one during the wait for the orders on
their way, under the same bound. See
[Unattended operation](autotrader/unattended_operation.md#a-stop--what-it-says-while-it-runs).

**declared continuation** (`carry_over_from` in an AutoTrader profile) — A later stage of one bot
that starts from what an earlier stage left: the later profile names the earlier one, and the two
share the bot's carry-over in both directions. Allowed only between a release study's stages or a
test's fixtures, and held at boot to the conditions that keep it from being mistaken for a copy. See
[AutoTrader Configuration](autotrader/autotrader_configuration.md).

**deficiency** (`DataDeficiency`; `deficiencies` in the tick index) — What an archived file LACKS:
`no_quote`, `no_arrival_time`, `arrival_time_reconstructed`, `arrival_time_offset`,
`missing_trades`, `synthetic`. Measured from the data, never inferred from a format version, and
counted once per run. Not a gap in time, and not a property of the venue. See
[Data Provenance](architecture/data_provenance.md).

**denied** (an order status and an order event) — Refused HERE, before anything was sent: a lot size
the venue would not take, funds already committed, the order guard. Never submitted, so a denied
order event carries no `submitted_seq`. A refusal the venue made is *rejected*.

**deployment** — The sessions of one bot joined into one history by a `deployment_id`, because its
profile declares `deployment.continuous: true`. Not itself a run. See
[Deployment Ledger](user_guides/deployment_ledger_guide.md).

**discovery** — An analysis the IDE derives from the archive, such as the coverage report or the
spread estimate: regenerable at any time and cached against its source. Not a store of its own —
every family lives in the `discovery_caches` store — and never something the IDE records about
itself: a run, a certificate or a carry-over is not a discovery, because deleting it loses what
happened. See [Discovery System](discovery_system.md).

**disturbance origin** (`disturbance_origin`, `disturbance_origins`) — Whether an outage a run saw
in one of its data sources really happened (`live-real`) or was injected by a stress test
(`stress-injected`). Not what caused it. `live-real` is also what a backtest records for a hole in
the archive it reads: nobody injected it. See *origin* for who started a run and *data origin* for
whose data it read.

**divergence report** — A live deployment held against backtests of exactly its windows, each built
from what its sessions recorded (#512): a gate that refuses an incomparable backtest, the measures —
each day's decision, each order, the account values — and a verdict by bounds fixed before the run.
Each measure ends *passed*, *failed* or *not checked*; "passed" reads "no divergence beyond the
bounds over the compared days", never "parity proven". Kept under `runs/divergence/<report_id>/`.

**documentation article** (`DocArticle`) — One text file under `articles/` that documentation is
built from: a glossary term or a whole document. The file under `docs/` is its result and is never
edited. Not a news article, which a signal's producer read and scored. See
[Documentation Articles](documentation_articles_guide.md).

**drawdown** — How far an account fell below an earlier, higher value; the word is never used
without saying which value that is. Three readings carry it, each against its own reference. The
*account drawdown* is the fall of the account's equity curve below its running peak, the peak raised
by every tick — `account_max_drawdown` and `account_max_dd_pct` on a portfolio unit, the *drawdown
periods*, and `account_drawdown_pct` on a state frame. The *safety drawdown* is the circuit
breaker's reading against the baseline its configuration names, which can be a fixed starting value
— `safety_drawdown_pct`. The *period drawdown* is a booking period's own deepest fall against its
own peak — `period_max_drawdown`. See [State frames](consumer/state-frames.md).

**drawdown period** (`account_drawdown_periods` on a portfolio unit and a deployment's session row)
— One stretch of the account's equity curve below its running peak, from the first value below that
peak until the curve is back at or above it; a new peak is the boundary, so two periods never share
a fall. Its depth is how far below the peak it went, as an amount and as a share of that peak; how
long it took, as `to_trough_s` to its deepest value and `duration_s` to its recovery, which a period
still open does not have yet. A unit lists its five deepest, ranked by that share. Not a trade's
excursion (MAE/MFE), which describes one position, and not a continuous losing stretch, which some
books call an individual drawdown. Where a document says "the decline", it means a depth — the
amount — not a period. See [Portfolio](consumer/portfolio.md).

**dry run** — An AutoTrader session on a venue's live feed that places no order: the venue validates
each one, and its fill is simulated. A session on a live adapter whose `dry_run` resolves true. A
mock session is not called a dry run, although the `dry_run` flag reads true for it too. To be
renamed *paper* (#304). See [AutoTrader Configuration](autotrader/autotrader_configuration.md).

**durable write** — A file written so that a crash of the MACHINE cannot leave it empty: its bytes
forced to the disk before it is renamed over its target, and the rename after it. Every write is
atomic — a crash of the process leaves the old file or the new one — but only a store whose kind
needs it writes durably: a record, a carry-over, an archive, and the SPECIAL stores that say so. See
[Data Storage Layout](architecture/data_storage_layout.md), *Five kinds*.

**end reason** (`end_reason`) — Why the order ended without a fill, or why its cancel was asked for.
The reasons are the strategy's cancel, the order timeout, the resolution ceiling, an *entry hold*,
the end of the session or of the backtest's data, or the venue's own cancel or expiry. It stands
beside *initiator* on the same row or event.

**entry hold** (`entries_held` as a rejection and an end reason) — A session that runs and opens
nothing new: it manages and closes its position, and every order that would open one is refused at
the order path. Its alerts are headed Entries held and Entries lifted. A start holds its entries
when orders of another owner rest on the bot's own instrument while the account is declared
exclusive; a running session holds them while its money record — the order events and the trades —
cannot be written (`record_unwritable`), until the lines it kept in memory are on the disk; and a
start holds them when its *boot read* finds a fill of its own the book does not hold, or cannot
finish (`unbooked_fill`), until an operator lifts it at a start they watch — or, where it holds over
market buys the start adopted in flight and nothing else, until each has ended with an outcome the
venue reported. A hold is *lifted* — by its cause measurably gone, or by the operator — and never by
time. *Hold* here is the verb of withholding: not a *holding*, which is a spot balance, and lifting
a hold is not a *release* of the software. See
[Capital and Safety](autotrader/autotrader_capital_and_safety.md).

**entry member** — One file a store entry may hold, declared by the store: its path, its shape (a
*snapshot member*, a stream, a report output, a log), which pipeline writes it and when, and which
column of the run index lists it. A run's directory and a sweep's are declared this way, and the
writers build their paths from the same names. Never *member* alone — an archive's members and an
enum's are other things. See [Store Entry Members](architecture/store_entry_members.md).

**error count** (`error_count`) — How many errors the run logged. These are the ERROR records in its
error pot. A unit that failed without logging an error shows in the *run outcome*, not here. See
[Warnings & Errors](architecture/warnings_errors_tiers.md).

**event loop** — The loop that drives a pipeline: it takes one *instant* at a time from its timeline
and hands it to the *loop core*'s dispatcher — `execute_event_loop` for a backtest scenario,
`AutotraderEventLoop` for an AutoTrader session (#460, #461). Before 1.6 it was the *tick loop*, the
name older issues use. Not `asyncio`'s event loop, on which the Kraken tick source reads its
WebSocket (`_asyncio_loop`). See [The Loop Core](architecture/loop_core_architecture.md).

**event time** (`event_time` on an order-history row and an order event) — When the event a row
records happened, on the run's own clock. That is the *canonical clock*. On an order-history row it
is the submission on a `pending` row, the fill on an `executed` one, and on every other row the
moment the order ended without a fill — refused, cancelled, expired, undelivered or unaccounted. On
an order event, when that step happened; empty only on a line written before the session's first
market data — an order adopted at its start, and the `session_start` *broker truth* line. A point in
time — not the *execution time*, which is a duration.

**evidence grade** (`origin_evidence`; `data_origin_evidence_grades` on a run) — How well an
archived file's *data origin* is known: `stamped`, its producer wrote its identity into the file;
`attested`, a dated claim covers it; `unknown`, nobody has said anything. The dated claim is an
*attestation*. Not how good the data is. Its `unknown` is not the origin class `unknown`, which
means no producer could be named, and a grade is not the *evidence runs* of a certificate. A run
counts its files without a stamp in `unstamped_input_files`. See
[Data Provenance](architecture/data_provenance.md).

**evidence runs** (`evidence_runs` on a study certificate) — The runs a release certificate rests
on, each with its run id, the commit its code came from and its start. A declared release fails when
it is generated on another commit than theirs, and its `valid_until` counts from the first one's
start. Not the *evidence grade* of a run's data. See
[Field Study](tests/live_field_study/field_study_guide.md#certificate).

**excursion · MAE · MFE** (`mae_pnl`, `mfe_pnl`, `largest_mae`) — How far a trade stood in loss at
its worst moment (MAE) and in profit at its best (MFE) while it was open. *Maximum adverse
excursion* and *maximum favourable excursion*. As an amount, both are the result before fees at that
moment. They say what the result alone cannot: a trade that closed flat may have been deep in loss
first. A drawdown is the account's decline, never one trade's.

**execution time** — How long a run or one of its units took in real time: `execution_time_ms` for a
scenario, `execution_time_s` for a whole backtest run. Measured on the machine, like the *wall
clock*, never in market time. It says nothing about how much market time was processed — that is the
*tick timespan* — and it is never a point in time: when an order's event happened is its *event
time*.

**exit level** (`exit_level` on a trade row) — The stop or target a close fired at: the level a
backtest's position carried, or the one a logic named for its own exit. Empty on every other close.
A trade's exit slippage is measured against it. See *own exit*.

**exit observed** (`exit_observed` on a trade row) — Whether the bot saw a trade's exit: false only
for a position *closed externally*, whose exit price, gross P&L and fees are then not measurements.
Not *observation*, a dry run on a real feed.

**external** (`data_origin_class: external`) — Data no instance of ours recorded: a venue's
published history, brought in by a converter that stamps its own identity. A backtest reads it only
where `admitted_origin_classes` admits it, and it is never admissible for a parity measurement. Not
*unknown*, which means nobody could be named. See
[Data Provenance](architecture/data_provenance.md). Not *closed externally*, a position sold outside
the bot.

**features beyond venue** (`features_beyond_venue`) — The order features a scenario set allows
beyond what its venue's API holds. A backtest of that set may use them although the venue does not
offer them: a declared exception, recorded in the run's header and ledger row, warned about in its
report and refused by a certificate. A session cannot declare one. See
[Config Cascade Guide](config_cascade_guide.md).

**fee report** (`fee_report`) — Where a venue reports the fee it charged for a fill, as its adapter
declares it: `status_answer` — in the answer that reports the order filled, as Kraken does;
`executions` — only with the order's executions, after the fill; `not_reported` — no fee per fill,
as at a spread broker. A declaration, not a report of fees: it decides whether a live fill can carry
the venue's own figure (*fee source*). The broker section serves it for every run, beside
`venue_fee_expected` — whether the run's fills carry the venue's own fee — and a field study's
capture records it in its header. See [Broker Trade Records](architecture/broker_trade_records.md).

**fee source** (`fee_source`, `fill_fees_by_source`) — Where the fee booked for a fill came from:
`venue` — the figure the venue reported for that fill, in the answer that reported it, which is what
the account was charged; `estimate` — our fee model's, the declared rate times the order's value. A
backtest is always `estimate`; a live fill is `venue` wherever its venue reports the fee there.
Where the venue does is declared on the adapter (`fee_report`). On the portfolio report,
`fill_fees_by_source` counts a unit's fills per fee source (`fill_count`) and what their fees came
to (`fill_fees`) — neither of the two fee totals: swap is not a fill's fee. Not a *source* in the
signal sense. See [Portfolio](consumer/portfolio.md).

**fees charged · total fees** (`fees_charged`, `total_fees`) — What a run paid in fees, counted two
ways: on the trades it closed, or on everything it was charged for, open positions included. *Total
fees* are the fees of the trades it CLOSED — the population every trade row, booking period and
trade analytic sums. *Fees charged* are everything the run charged, entry and exit fees and swap on
every position, open ones included. They differ by the fees of what is still open.

**field catalog** (`GET /api/v1/fields`) — What the API says about its own fields, one row per
served key: the label a screen shows, the sentence for a tooltip, the words for each value and what
null means. A key has one label in every response that serves it, and the label is the display term,
never a suggestion. Not the fixture catalog, which lists the runs a test client reads. See
[API Server](architecture/api_server_architecture.md).

**field study** — The real-money acceptance test of the live execution stack, whose record becomes a
release certificate. See [Field Study](tests/live_field_study/field_study_guide.md).

**figure** — A number a report serves about a run or a part of it: a P&L, a count, a drawdown, a
rate. What a *fold table* declares per figure is how it combines when several rows are read as one.
Not a *field*, which is any attribute a served model carries — an id and a label are fields, not
figures — and not the robustness or ranking *metric*, the one figure a sweep or a robustness run is
judged by. See [Reporting Pipeline](architecture/reporting_pipeline.md).

**file identity** (tick index: `file_size_bytes`, `file_mtime_ns`) — A tick file's size and
modification time as the tick index records them. An index update keeps the entry of a file whose
size and time are unchanged and reads every other file again; an index that records none is rebuilt
in full once. Not the *code identity* of a run, and not an `IDENTITY` column of the ledger.

**filled area** (`filled_areas` on an *indicator series*) — The area between two plots, or between
two price lines, of one series, such as the channel between the upper and lower Bollinger bands.
Never between a plot and a price line. See [Indicator series](consumer/indicator-series.md).

**fingerprint** — A hash over content: two equal fingerprints mean equal content. Which content
matters. `composite_definition_fingerprint` on a run's header covers the one section of the
*composite definition* that applies to the run's kind — two runs whose fingerprints agree group
their results by the same rules. It is not the *composite definition*'s id
(`composite_definition_id`), which names the frozen copy of the whole definition and moves when any
section of it changes. The ids a run names — `config_id`, `rendered_config_id`,
`composite_definition_id`, `broker_config_id` — are fingerprints of a whole document too, and are
called ids because a frozen copy can be read back by them.

**first start** (`--first-start`, served as `origin.first_start`) — A start declared the bot's
first: the one way a session trading real money starts without a carry-over to continue. A declared
first start that finds a usable carry-over is refused. See
[Unattended Operation](autotrader/unattended_operation.md).

**fixture** — Never used alone. *Fixture run* (`run_purpose: fixture`): a run constructed to show
something — every run a test starts, and every run a consumer pins; its numbers are built, not
earned. *Test fixture*: the data a test reads from `tests/fixtures/`, or a pytest fixture in a
`conftest.py`. A consumer's *fixtures* are the answers it captured from this API to test against. A
*current fixture* is the run a catalog entry's newest verified production made — see
[Fixture Catalog](architecture/fixture_catalog.md); a *superseded* one (`fixture_superseded: true`)
was made by an older or a failed production. See *run purpose*.

**fold table** — How one kind of row combines into a served aggregate, declared: per figure its
reduction, where it is read on a row, what it answers when no row carries a value and how its values
are added, beside the derivations of its rates and what one served entry is grouped by. The
aggregates of the run's report sections fold through one; `figure_tables.py` lists them. See
[Reporting Pipeline](architecture/reporting_pipeline.md#aggregates-are-their-own-stage-and-they-serve-both-outputs).

**footprint** (`footprint.json` in a run directory) — A run's own record of what it wrote, written
as its very last step: every file it held, with its size, and for each file written only sometimes
whether this run expected it and why. A run with one is *closed*. Not the folder's listing, which
anyone can take; the footprint is what the run itself said. `store_cli.py run-footprint` reads a run
against it. See
[Store Entry Members](architecture/store_entry_members.md#the-footprint-a-run-closes-with).

**fragment** — One ledger file, written per run. Nothing else is called a fragment.

**free space** (`free_bytes` in the machine view's `disks`, `storage.min_free_gb_to_start`,
`storage.warn_free_gb`) — The room on a filesystem that a process which is not root may still write.
Not the filesystem's whole free space: the last few percent are reserved for root, and a session
running as root would write into them until the very last byte. See
[Unattended Operation](autotrader/unattended_operation.md#the-disk-under-the-records).

**frozen** — Kept by a run, at its start, as a copy in the run-config store and named by its
content: the configuration it was given (`config_id`), the one an AutoTrader session ran with
(`rendered_config_id`), the broker configuration (`broker_config_id`). A frozen copy is never
rewritten, so an old run keeps saying what it used. Not the fee seed's `_fee_structure_frozen`,
which records when a declared fee rate was set, and not a *golden sample*'s freeze, which copies a
fixture production into the code tree. See [Introduction](introduction_to_the_ide.md).

**ghost pass** (`ghost_passes`) — A heartbeat logic's decision between two ticks, on the loop's
heartbeat: it runs with no tick and the workers' last results. Only a logic that opts in
(`wants_heartbeat()`) gets one, and a backtest makes none across a gap longer than the gap
threshold. Not an *algo pass*. See
[Simulation vs AutoTrader Flow](architecture/simulation_vs_autotrader_flow.md).

**golden sample** — A fixture-catalog entry's production frozen into
`tests/fixtures/golden_samples/` by `fixture_catalog_cli.py freeze`: its runs' report sections,
ledger and run-index rows and the read-time views composed from them, with the code and the time
they came from. A suite rebuilds the aggregates from it on every commit and compares field by field,
so a change that moves a number shows which; what cannot be rebuilt from a sample says why. See
[Fixture Catalog](architecture/fixture_catalog.md#golden-samples--a-productions-aggregates-frozen).

**host id** (`host_id` on `/health`, `origin_host` on a row) — Which installation an answer or a row
comes from: an identity minted once per installation, so it stays across a restart, an update and a
new address. It is kept in the installation's *data home*, which a redeploy leaves alone. Neither a
machine's name nor its address. `host_name`, beside it on `/health`, is a name for people to read,
from the installation's configuration, and never a key.

**in flight** — A pending order that was sent and not yet acknowledged: in a backtest the latency
simulator still holds it, in a session the venue has not yet answered. `in_flight_ms` on an order
event is how long that took, on the acceptance or refusal that answers the submission — the modelled
delay in a backtest, measured live, and empty where the answer was learned by asking. See
[Pending Orders](architecture/pending_order_architecture.md).

**inbox** — Three different places, so the bare word is not used alone:
- **import inbox** — the one folder a producer's files wait in until an import takes them:
  `data/raw/`, flat, for tick exports and signal JSONL alike, loose or in zips; each file goes to
  the import of its kind. An import writes the archive from it, and every import drains it: a file
  the archive took — written, or skipped as a duplicate — moves to `data/finished/`, one it refused
  or failed on to `data/refused/` with its reason beside it; a zip there is unpacked and moves on
  the same way. The import screen's first step scans it. See
  [Data Import Pipeline](data_pipeline/data_import_pipeline.md#the-import-screen-its-log-and-its-estimate).
- **signal inbox** (`SignalInbox`) — the buffer between a signal stream's transport thread and the
  loop: it holds the snapshots that arrived until the loop takes them. See
  [Signal Data Source](data_pipeline/signal_data_source.md).
- **executor inbox** — where a session's broker answers (acknowledgements, fills, query results)
  wait until the executor drains them, on every pass of the loop, tick and heartbeat alike. See
  [Live Execution](architecture/live_execution_architecture.md).

**index** — A derived single file, `<store>_index.parquet`, at the root of its store and rebuilt
from the store's own entries. See [Data Storage Layout](architecture/data_storage_layout.md).

**indicator series** (`indicator_series` in a unit's recorded streams) — One worker's outputs drawn
on a run's chart the way a chart draws an indicator: one value per closed bar of the worker's
timeframe, on the candles or in a *pane* of its own, with its scale, its price lines and a legend.
The worker declares it; the run records it. Not the bars the bars route serves, and not a worker's
output read by a decision. See [Indicator series](consumer/indicator-series.md).

**initiator** (`initiator`) — Who ended the order without a fill, or asked for its cancel. One of
`strategy`, `framework` or `venue`. Who asked for a cancel stands on the cancel request in the
order-event stream. See *end reason*.

**instant** (of the loop's timeline) — Everything the loop's timeline holds at one stamp, handed
over and run together: a *data slice*, a fill or a scheduled change coming due, a venue's answers, a
timer — or several of them. The clock jumps from one instant to the next, in a backtest (#460) as in
an AutoTrader session (#461). The plain word keeps its ordinary meaning elsewhere. See
[The Loop Core](architecture/loop_core_architecture.md).

**intake lane** — One of the two inputs of an AutoTrader session's timeline (#461), each with its
own loss policy: the *market-data lane*, the tick queue, read whole and coalesced into one slice
when the loop fell behind; and the *execution lane*, the venue's answers in the executor's inbox,
never dropped or merged. Not the bare *lane*, which the configuration cascade guide uses for
something else. See
[The Loop Core](architecture/loop_core_architecture.md#the-autotraders-timeline-461).

**journal · ledger · closing** — The three bookkeeping levels. The *journal* is every booking in
order (the trade records); the *ledger* holds the period summaries (one row per booking period, in
its account's currency — the results table across runs, one fragment per run); the *closing* is the
figures over many periods, such as a deployment's total or a month's drawdown. Sealing one booking
period is *closing a period*. See [Accounting Periods](architecture/accounting_periods.md) and
[Reading the Results Ledger](user_guides/results_ledger_guide.md).

**kill** (`supervisor_kill_after_s`, `Kill` on a stop's panel) — The supervisor's end of a session's
stop: what it sends once the period after its signal is over, which the process cannot catch and is
never told in advance. Not the session's own act, and not a venue's kill switch, which cancels
orders and blocks new ones. Once the declared time has gone by the panel reads it `overdue`; a stop
no signal asked for, a strategy's own end, keeps to the same time with no kill coming,
`not signalled`. See
[Unattended operation](autotrader/unattended_operation.md#a-stop--what-it-waits-for-and-the-kill-it-has-to-fit-under).

**layer** — Never used alone. A *configuration layer* is one source a configuration value comes from
(see *configuration layer* and *cascade*); the *execution layer* is the code that turns an order
into a fill — the executors, the portfolio and the pending orders; and a *drawing layer* is one
switchable set of drawings on a run's chart — the framework's, the algo's (its decision logic's own
drawings) or one worker instance's (#379) — the sense of the viewer's Layers panel.

**limit fill evidence** (`limit_fill_evidence` on a broker row) — What a venue counts as proof that
a resting limit order filled: `public_trade`, a public trade through its price (a print below a buy
limit, above a sell limit), or `quote`, only the quote crossing it. The trade is a *public trade*,
and the adapter declares the value on its `OrderCapabilities`. The quote crossing a limit fills it
under both. A venue's declaration, which the backtest and a dry run fill by; a tick with no traded
price is judged on the quote. See [Market model](architecture/market_model.md).

**live** — Never used alone for a kind of run. In code identifiers — `LiveTradeExecutor`,
`ExecutorMode.LIVE`, `live_types/` — it names the live execution stack that every AutoTrader session
runs, mock sessions included. For the kinds of run say *AutoTrader session*, *live-adapter session*
or *real-money session*; for the other senses see *compute basis*, *live transport*, *stream state*
and *live telemetry*. A signal's `data_nature` is `live` when the producer's output was real and
`synthetic` when it was generated; the producer's own envelope calls it `data_origin`, which is not
the *data origin* entry.

**live telemetry** — The real-time view of a run while it runs, in both pipelines: the progress
display of a backtest batch and the dashboard of an AutoTrader session, fed by the stats a run
exports as it goes. Here *live* means "as it happens", which is why the code under this name
(`live_progress_display`, `live_stats_*`, `process_live_export`) belongs to every kind of run. See
[Live Telemetry](architecture/live_telemetry_architecture.md).

**live trading** — A real-money session. Nothing else is called live trading.

**live transport** — Signals arriving over the network from the producer, as opposed to a mounted
archive. See [Signal Data Source](data_pipeline/signal_data_source.md).

**live-adapter session** — An AutoTrader session on a real venue's adapter: a dry run or a
real-money session.

**liveness ping** — The ping an AutoTrader session sends a monitoring service every interval while
its event loop is still passing; the monitor raises the alarm when pings stop. It vouches for the
LOOP, not the process, so a hung session goes silent too — and for one bot: each bot pings a check
of its own. Not the *heartbeat*: that is the tick loop's idle pass when no tick arrives. See
[Unattended Operation](autotrader/unattended_operation.md).

**log warning count** (`log_warning_count`) — How many warnings the run logged. These are the
WARNING records in its log pot, Tier 2 — ignorable by design. Not the *warning count*. See
[Warnings & Errors](architecture/warnings_errors_tiers.md).

**loop core** — The part of both pipelines that decides what happens in which order: the event model
and its one timeline, and the dispatcher that owns the order of a pass. The two *event loops* are
its drives: each takes the instants of its pipeline's timeline and hands every one to the
dispatcher. Not the *event loop* itself, which is a pipeline's drive. See
[The Loop Core](architecture/loop_core_architecture.md).

**lost request** (`lost_request` on an order event) — Which request's answer an `unresolved` or
`resolved` event is about: `submit`, `cancel`, `modify`, or `status_read` — the read with which an
order that waited too long for its fill is asked about. See
[Order events](consumer/order-events.md).

**mark** — Never used alone. A *valuation mark* is what an open position is worth at the price it is
marked at — an `unrealized_pnl` is a valuation mark, not a result (see *plane*: the valuation
plane). A deployment's *change marks* say what changed from one session to the next: the strategy,
the operation, or where the orders went. A *chart mark* is something drawn on a run's chart: the
framework's trades and levels, read from the record routes, or an algo's or a worker's drawing
(#379).

**market clock** — Not a term here: see *canonical clock* for the clock a decision reads, and *tick
timespan* for the market time a unit processed.

**mock session** — An AutoTrader session that replays archived ticks against a simulated broker: it
places nothing, and is reported like every AutoTrader session. Its profile declares
`adapter_type: mock`, and the `scenario_settings` window goes from the archive through the whole
AutoTrader stack against the `MockBrokerAdapter`. See
[Mock Adapter](architecture/mock_adapter_guide.md).

**modelled spread** (`modelled_spread_cost`, `modelled_spread_factor`) — The spread a backtest
charges where the data recorded no quote: such a tick is given bid and ask half the spread estimated
for the previous day below and above its traded price, times the factor, and a fill against it
crosses that spread. Reported as its own figure beside `spread_cost`, which stays what was measured
against a recorded quote — the two add up. Not *synthetic*, which here means generated data. See
[Discovery System](discovery_system.md).

**modify · amend** — *Modify* is this project's word for changing a working order's price or size,
where a venue may say amend: `modify_requested`, `modified`, `modify_rejected`, and `modify` as a
lost request. *Amend* is one venue's name for the same request and stays inside that venue's
adapter.

**never confirmed** (`total_never_confirmed`, `never_confirmed_orders` on the pending-orders report)
— A submission the venue never confirmed: `undelivered` (it confirmed it never received the order)
or `unaccounted` (we stopped asking, and it may still hold the order — the case to check by hand).
Live only: a simulated venue answers every order.

**next_from** (on a unit's recorded-streams window) — Where the records a page left out begin: the
start of the millisecond the first of them falls in, set only when the page left some out
(`truncated`). The next page is asked from it; a page never ends inside a millisecond, so no record
is repeated or skipped. See [recorded streams](consumer/recorded-streams.md).

**observation** — A dry run whose profile pins `dry_run: true`, kept in
`configs/autotrader_profiles/observation/`.

**on its way** (`Waiting for` on a stop's panel, `on their way` in its lines) — What a *session's
stop* waits for: an order in the request processor's pipeline, or a resting order with an operation
in flight or no reference yet. Wider than *in flight*, which ends with the venue's first answer: an
order the venue took and has not filled is still on its way. Not an order at the resolution ceiling,
which nothing asks about any more. In the code it is an `AwaitedOrder`, told apart by its id and its
action, and `get_awaited_orders` lists them. See
[Session End](architecture/session_end_policy.md#what-waits-and-for-what).

**one-off** — A session that belongs to no deployment.

**opening equity** (`opening_equity`) — What the account was worth when the booking period or the
run unit began. A period opens with the previous one's close, read at the same instant, and the
first one with the unit's first observed value. Stamped, never `final_equity − net_pnl`, which would
drop what was still open. See [Accounting Periods](architecture/accounting_periods.md).

**operator alert** — A message an AutoTrader session sends its operator out of band, over Telegram:
a start that failed or was refused, an abort, an emergency stop, the breaker, stale inputs, a
stalled loop, the session's end. Always *operator* alert — `AwarenessLevel.ALERT` is a display
severity, `alert_only` a reconciliation mode, and `on_give_up: alert` a connection's give-up rule
(log an error and go on — for the alert channel's own ladder, the one message is dropped); none of
them sends anything. A symptom is one *alert episode*. See
[Unattended Operation](autotrader/unattended_operation.md).

**order event · order-event stream** — One step in an order's life, such as submitted, accepted or
filled; a run's order-event stream holds every one of them in order. The other steps: triggered, a
cancel or a modification asked for and how it was answered, an answer lost and the asking that
settled it, an ending without a fill. The stream is the run's file `io/order_events.jsonl`, written
as the steps happen in a live session and with the report in a backtest. The *order history* keeps a
row for each submission and for each way an order ended; the stream keeps every step. See
[Order-Event Stream](architecture/order_event_stream.md).

**order feature** (`OrderFeature`, `get_required_order_features`, `offered_order_features`) — What
an order or a position carries beyond its type and a venue's API holds or does not: today a
stop-loss and a take-profit level held for the position. A decision logic declares the ones it uses,
an adapter states the ones its API takes, and a run refuses a declared one its venue lacks. Not an
*own exit*, which no venue holds. See [Quickstart — Own Exits](user_guides/quickstart_guide.md).

**order history** — The run's order-lifecycle records: one row per EVENT of an order, not one per
order. An order appears as `pending` when it enters the pipeline and once more for the way it ended
— `executed` when it fills, else `denied`, `rejected`, `cancelled`, `expired`, `undelivered` or
`unaccounted` — and a `close` row per close; a refused order states its side and symbol like any
other row. Rows are in the order they happened within their unit, and that position is their
identity — the order id repeats.

**order id** (`order_id` on an order-history row) — Not an order's own id: the id of the POSITION
the order belongs to, minted when the position opens and carried by every later order of it, so it
repeats across that position's rows. An open the run refused still consumed its number, so no id is
used twice within a run unit. A close refused before it was sent says `close_<position id>`, a guard
refusal `guard_…`. With its `scenario_name` it names the same position as a trade's `position_id`.

**order type** (`order_type`) — How the order was asked to execute: its type, kept after a stop
triggered. One of `market`, `limit`, `stop`, `stop_limit`, `trailing_stop` or `iceberg`. `unknown`
is a resting order the venue reports under a type this project cannot name: reported, with no
prices, and never acted on. What a venue offers of the types is its order capabilities.

**order wait** (`order_wait_s`, `Order wait` on a stop's panel) — How long a *session's stop* waits
for the orders *on their way* before it books them unaccounted. Shorter under a declared *kill*. One
bound covers what the logic sends from the session-end event as well. Not the fill timeout, which
does not act once a stop is under way. See
[Unattended operation](autotrader/unattended_operation.md#a-stop--what-it-waits-for-and-the-kill-it-has-to-fit-under).

**orders to** (`orders_to`) — Where the run's orders went. Either `simulated` or `venue`, and
`venue` is the only value that means real money. Recorded on every run header and every ledger row;
a deployment lists the values of its sessions, and both together mean it mixed a rehearsal with real
money. See [Introduction](introduction_to_the_ide.md#the-kinds-of-run).

**origin** (`origin`) — Who started a run or an activity: how (`cli`, `sweep`, `direct`, `api`),
which client, for which account and on which installation — the block every run header records at
its start, served on the run list and the activity list as `origin_channel`, `origin_client`,
`origin_principal` and `origin_host`. The word alone keeps this one meaning. Whose recording a run's
data is, is its *data origin*; whether an outage was real or injected is its *disturbance origin*;
in which place a configuration file lives is its `config_origin`. See
[Run Origin & Code Identity](architecture/run_origin_and_code_identity.md).

**own exit · own level** (`OwnExitLevels`, `close_position(..., exit=OwnExit(...))`) — A stop or a
target a decision logic keeps itself and checks on every tick, closing through its own
`close_position` when the market reaches it — the exit on a venue whose API holds no level for a
position, as Kraken's does not. No order carries it and the position does not either: the trade
keeps its `sl_triggered` / `tp_triggered` reason and names the level that fired (its exit slippage
is measured against it), while `stop_loss` / `take_profit` on the position and the trade stay empty,
and so do the R-multiple and, where no trade has one, `expectancy`. Counted in `sl_tp_triggered`
like a close the framework's own level check made, once when the close goes out. See
[Quickstart — Own Exits](user_guides/quickstart_guide.md).

**package service** (`package_service`; `packages` in a peer's config file) — A peer that serves its
files as packages the import fetches with `--fetch`: the data collector (tick packages) and the RAG
engine (signal packages). Each is declared in its own peer's file with an `enabled` switch, off
until a workspace copy turns it on; `data_index_cli.py package-sources` lists them. Not the
*service* account kind of the API. See
[Data Import Pipeline](data_pipeline/data_import_pipeline.md#fetching-from-the-package-services).

**pane** (`pane` on an *indicator series*) — One stacked area of a run's chart with its own scale:
`price`, the candles' pane, or one under it named for the series drawn there. Not a *panel*, which
is a block of a screen, such as a stop's panel in the console.

**paper** — The planned name for a dry run, not yet a configuration value (#304).

**parent** (`parent_id`, `parent_kind` on a run) — The sweep or the deployment a run belongs to:
`parent_id` names it, `parent_kind` says which of the two it is. A *combination* names its sweep, a
session of a continuous bot its deployment, and a run that stands alone names none. Neither parent
is a run itself. The kind is recorded because the ids look alike. An *activity* has a parent of
another kind, the activity it runs inside (`parent_activity_id`). See
[Run Kinds](consumer/run-kinds.md#parent_id-and-parent_kind).

**partial** — Never used alone. *Partial close*: part of a position was closed. *Partial fill*: part
of an order was executed. *Partially failed batch*: some scenarios of a backtest failed. *Partial
envelope*: the signal producer answered for some symbols only.

**passage** — In the documentation search, one chunk of a served document: the text under one
heading, which is what a hit names and what the ranking scores. Deliberately not *section*, which in
this project means one section of a run report. See
[Reading the documentation from the API](consumer/docs.md).

**pending order** — Any order that is not yet finished. Its phases: *in flight*, then *resting* —
and while a modify or a cancel of a resting order is on its way, that operation is in flight too.
See [Pending Orders](architecture/pending_order_architecture.md).

**pending-order counters** (`total_submitted`, `total_accepted`, `total_rejected`,
`total_never_confirmed`, `total_expired` on the pending-orders report) — How a unit's submissions
were answered, counted by the venue's first word on each: it took the order, refused it, never
confirmed it, or the data's end met it on its way. That first word ends the order's *in flight*
phase; the counts are derived from the unit's order-event stream. The four add up to
`total_submitted`. An order a previous session sent is *adopted*, not submitted, and is not counted.
Not a fill count: an accepted limit order may still rest, expire or be cancelled. See
[Pending orders](consumer/pending-orders.md).

**plane** — Never used alone. *Strategy plane* and *valuation plane*: which price a site reads on a
venue with a spread — the traded price for bars and decisions, the mid for equity and risk (see
[Market Model](architecture/market_model.md)). *Record plane* (`record_plane` on an order event):
whose account a record is — `bot`, what this process did and was told, or `broker_truth`, what the
venue reported when it was asked.

**plot** (`plots` on an *indicator series*) — One output of a worker drawn as one line, histogram,
area or baseline, named by the output's own name. The plots of one series switch together.

**pressure level** (`pressure_level`) — How close the machine's memory is to the limit that binds
it: `ok`, `warn` from one threshold, `critical` from the next. Memory alone is graded — a busy
processor is the machine doing its work, while memory that runs out is the moment the operating
system ends a process. Not a log level, and not the machine's *host* identity (see
[Asking the server about itself](consumer/server.md)).

**price · mid · last** — `tick.price` is what the market trades at: the traded price where the venue
prints one, else the mid. The *mid* is `(bid + ask) / 2`; *last* is the traded price, absent (never
zero) where the venue prints none. Strategies read the price, valuation reads the mid. See
[Market Model](architecture/market_model.md).

**price basis** — Which price a bar was rendered from, stamped on the bar file: the traded price for
an order-driven venue, the mid for a quote-driven one. See
[Market Model](architecture/market_model.md).

**price formation** — How a venue forms its prices: `order_driven` (a central order book, every
trade prints) or `quote_driven` (a dealer quotes both sides, nothing prints). See
[Market Model](architecture/market_model.md).

**price line** (`price_lines` on an *indicator series*) — A horizontal reference line at a fixed
value on a series' scale, such as RSI's 30 and 70. Not a price the market traded at.

**principal** (`origin.principal`, served as `origin_principal`) — On whose behalf a run was
started: `operator`, the console's own principal, or the account an API token acts for — which may
be a person or a service. Not *person*, which in the account vocabulary is a KIND of account, and
not *account* in this glossary's sense, a run unit's balance. See *origin*.

**profile** — Never used alone outside the AutoTrader context. *AutoTrader profile*: one bot's
configuration file. *Generator profile*: a set of generated scenario windows, run by a *profile
run*. *Volatility profile*: a discovery cache of volatility statistics. *Profile picture*: the
picture shown beside an API account (below). *Profiling*: measuring where tick-processing time goes.

**profile picture** (`profile_picture` on an API account and on `/caller`) — The picture shown
beside an account: the `picture_id` of one of the Finiex marks the server carries
(`/api/v1/pictures`), such as `brand.signet-round`; null when the account names none. The pictures
are copies of the Finiex mascot set and keep its ids. See [Server](consumer/server.md).

**public trade** (`public_trade_id`) — One print of the venue's market, as its public trade channel
reports it, numbered by the venue with ids rising per pair — not every id becomes a public trade
(Kraken's `trade_id`; the tick archive's `trade_id` column, from collector format 1.7.0; the tick
index's `trade_id_gaps`). Not a *trade* (one close of our own position) and not the `trade_id` of
one of OUR executions on an order event or an execution row. A live session records the public trade
ids around each outage of its tick stream, never on a tick. See
[AutoTrader Data Intake](autotrader/autotrader_data_intake.md).

**R · R-multiple** (`r_multiple`, `expectancy`, `avg_win_r`) — A trade's result measured in what it
risked: 1 R is the loss its stop loss would have taken. A trade that risked 50 and earned 75 made
+1.5 R; one stopped out at its level lost about 1 R. It makes trades of different sizes comparable.
A trade whose position carried no stop loss has no R — undefined, not zero — so every average in R
rests on fewer trades than closed, and the count beside it says on how many.

**reading** (`reading` of a divergence report) — The rules a comparison is read by: `run`, the
thirty-day run, every binding measure judged over at least 25 compared days; `rehearsal`, the run
before it, with no floor of days and measure 2 described rather than judged. Not the reading of a
file.

**real-money session** — An AutoTrader session whose orders are placed at the venue and move the
account. A live-adapter session with `dry_run` false.

**reconciliation** — Two comparisons share the word, told apart by where they stand. A live
session's *venue reconciliation* compares its own books with what its venue reports, cycle by cycle;
its lines and its totals (`reconciliation`: `cycles_compared`, `cycles_skipped`, `divergences_seen`)
are served in the *venue account*. The booking-periods section's `reconciles` checks that the
periods add up to the figures the run reports — that nothing went missing between them — and asks no
venue. See [Venue account](consumer/venue-account.md) and
[Booking periods](consumer/booking-periods.md).

**record_no** (on every record of a unit's recorded-streams window) — A record's position in its
unit's stream, counted from 1 over the sealed trading days in order and then the running file. It
identifies the record in every answer — two state frames may share an instant — keeps its value when
its day is sealed, and the newest one equals the timeline's `record_count`. Derived when read, not
written into the record.

**recorded stream** (`stream_kind`, `stream_name` on a unit's recorded-streams timeline) — A stream
a run records over time for one of its units — a session, or one scenario of a backtest — and serves
by time window, such as its state frames or its *indicator series*. Algo events and a strategy's
tables are to join. Not the run list's *stream files*, which names files, and not the producer's
*stream state*. See [recorded streams](consumer/recorded-streams.md).

**recording** (`recording` wherever a unit's state frames are served) — Whether a unit is still
recording its state frames, as the route judges it when it answers: `current`, `stopped` or `ended`.
Never a yes or no: `current` when the latest *state frame* is younger than three of its cadences,
`stopped` when it is older and not the last one (the session hangs or its process died; the activity
list tells which), `ended` when the latest frame is the one written at the unit's end. Null before
the end of a session replaying recorded data and of a backtest's scenario, whose frames come at
replay speed. The run list carries the same verdict on every row that records state frames, and a
unit's recorded-streams timeline beside its streams. Not the staleness contract's `stale`, which
judges the session's INPUTS and travels inside the frame. See
[state frames](consumer/state-frames.md).

**refused at the first tick** (`refused_at_first_tick`) — A live-adapter session that stopped at its
first tick because its *warmup history* could not be completed there: the venue had not yet
committed the period that ended since the boot read, or could not be read again. A refusal of the
SESSION, never of an order — no order is *denied* or *rejected* by it. Graded `failed` like any
emergency. The tick's workers and decision did not run, but a heartbeat pass before it may have sent
an order. Not a start refused before the loop — by the cold start or the Field Study's preflight:
that one is graded by what it logged, and its operator alert reads STARTUP REFUSED. See
[Warmup History](architecture/warmup_history.md).

**rendered configuration** (`rendered_config_id`) — What a run ran with, as opposed to the file it
was given: its configuration with every default filled in and the application's own settings merged
under it. For an AutoTrader session that is the profile with the `app_config.autotrader` layer
merged in, every parameter's schema default filled, and the broker's `market_config.json` entry; for
a backtest the same per scenario — the strategy with every default filled, the blocks the scenario
ran with, the broker's entry and the market rules of its market type — with every sweep combination
rendering its own. A strategy component given as a file is named the way the configuration names it,
never by the absolute path a machine resolved. Frozen in the run-config store at the run's start and
named by its header. A record of what ran, not a schema — a later algo version may drop a parameter
and the document stays true. See [Data Storage Layout](architecture/data_storage_layout.md).

**rendered configuration layers** (`rendered_config_layers_id`) — Which source set each value of a
run's *rendered configuration*, such as a default, the scenario set, one scenario or the profile. A
document of the rendered document's shape with a *configuration layer* at each value, naming the
rendered document it describes. Frozen beside it at the run's start and named by the header. Not
part of the rendered configuration or of its id — which layer set a value is no setting. See
[Which layer set each value](config_cascade_guide.md#which-layer-set-each-value).

**replay** — Feeding archived data through a pipeline in recorded order: a backtest replays its
scenarios, a mock session its window. The producer's *replay window* — envelopes re-sent after a
reconnect — is a different thing.

**report contract** (`report_contract`) — The API contract the run's reports were written under.
Stamped at the run's start. Compared with the contract the server answers with, it tells an old run
from a wrong one: a figure a later contract added reads `0` or `null` on an older run. See
[Contract Log](consumer/contract-log.md).

**report section** (served as a route segment and in a run's `artifacts`) — One part of a run's
report: `trade-history`, `portfolio`, `booking-periods` and the rest. Which sections a run holds
depends on its pipeline, so `artifacts` is read before a section is asked for. Not to be confused
with a *passage*, the unit the documentation search returns. See
[Reporting Pipeline](architecture/reporting_pipeline.md).

**reshaped** (a behaviour comparison's verdict) — No value of a kind of record differs between the
two stands' runs, but its shape does: a field, a whole record or a schema version only one stand
writes. Not a change of what was computed. See
[Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md).

**resolved · unresolved** — Two meanings, told apart by where they stand. On an order event,
`unresolved` is a request whose answer was lost or named nothing, and `resolved` the asking that
settled it — the request is in `lost_request`. On a broker answer, `UNRESOLVED` means the request
got no usable answer — the venue could not be reached, its answer could not be read, or the request
worker crashed on the job — so the answer says nothing about the order, which the venue may hold.

**resting** — A pending order the venue (or the trade simulator) has accepted and that waits for its
price: a resting limit, a resting stop. See
[Pending Orders](architecture/pending_order_architecture.md).

**run** — One execution with an id of its own: a backtest, or one AutoTrader session. Its record
begins with its `header.json`, which holds the id. See
[Batch Data Flow](architecture/batch_data_flow.md).

**run entry census** — The test suite that makes real runs and holds what they wrote to the run
store's *entry members*, in both directions: no file without a member, and no member that no run
writes. Not a count of runs. See
[Run Entry Census Tests](tests/framework/run_entry_census_tests.md).

**run outcome** (`run_outcome`) — How the run ended. Graded once by the run's own pipeline:
`success`, `finished_with_errors` (it completed, but errors were logged), `failed` (units failed, or
the session ended in an emergency) or `crashed` (the process did not complete). The exit code says
the same. See [Warnings & Errors](architecture/warnings_errors_tiers.md).

**run purpose** (`run_purpose`) — What a run is for, as its configuration declares it. One of
`regular`, `fixture` or `certificate`, declared at the top of the file and stamped on the run's
header. Absent means `regular`, and a configuration the user owns never declares one. It never says
whether money moved; `orders_to` does. See *fixture*, *certificate run* and
[Run Kinds](consumer/run-kinds.md).

**run type** (`run_type`, served as `group`) — The pipeline that produced a run: `simulation` or
`autotrader`.

**run unit · unit name** — What every report section maps over: a scenario in a backtest, the one
session in the AutoTrader. The unit name is the scenario's `scenario_name`, or the profile's
`profile_name`; report rows carry it as `name`, `scenario_name` or `unit_name`, one identity under
three field names. See [API Server](architecture/api_server_architecture.md).

**scenario · scenario set** — A scenario is one symbol over one market window with its merged
configuration; a scenario set is the file that declares one or more of them for a backtest. The file
holds a `global` block and the scenarios (`scenario_set_name`, and `scenario_name` for each). See
[Process Execution](process_execution_guide.md).

**seal** (of a trading day) — The close of a booking period at its trading day's boundary: stamped
with the boundary instant, whichever event noticed it, and read as the account stood before that
event. A session books each sealed day into the ledger at once, and in the same step moves its
streams' lines of that day into *day records*; the log lines say `Booking period 001 sealed` and
`Day records sealed for …`. See
[Accounting Periods](architecture/accounting_periods.md#where-a-trading-day-ends).

**seam** (of data origins) — Where one origin's tick files end and another's begin: Kraken's
published history and our first collected tick, for instance. A gap there takes the origin class of
the file before it. The coverage report words it as "where the external data ends and the production
data begins", and the gaps route serves two different classes in `data_origin_class` and
`data_origin_class_after`; "seam" is the documents' word for it, and a symbol's coverage serves its
instant as *collected since*. A gap ending at or before it lies in the venue's history and is
admitted by the scenario validation and the generator whatever its category. Not the seam of the
code — a point where a later change attaches, such as the hard stop's hook for its latch — which
stays inside the code and its documents.

**security study** — The *acceptance study* that provokes the account's protective rules with real
money — the order guard's refusals and cooldown, the circuit breaker's soft block and hard stop, the
risk baseline across a restart — in a sequence of sessions called *stages*, and certifies each rule
live, offline or as waiting for a margin account. See
[Security Study](tests/security_cert/security_cert_guide.md).

**segment** — In the drawing channel (#379), a price held from one time to another: `from`, `to`,
`price`. A span of time with no price is not a segment. Until contract 12 the API served a booking
period's fields as `segment_*`; they are `period_*` since, and parts of the code still call a period
a segment. Not a *route segment*, one part of a URL path, such as `trade-history` in
`/api/v1/docs/trade-history`.

**seq** (on a loop event) — The submission order of the loop's events, which breaks ties between
events with an equal stamp; the stamp orders first. Unlike an order event's `seq`, it is not the
order of a stream on its own. See [Loop Event Tests](tests/framework/loop_events_tests.md).

**seq · submitted_seq** (on an order event) — `seq` numbers a run unit's order events and IS the
order of the stream; never sort by time instead, because several steps often carry the same instant.
`submitted_seq` is the `seq` of the submission an event belongs to — of the adoption, for an adopted
order — and is how the steps of one order are grouped, since the *order id* repeats across a
position's orders.

**server clock** (`server_clock`) — The clock a venue stamps its own data with, declared per broker
in `market_config.json` as an IANA zone and the whole hours the server runs ahead of it. The MT5
server is `America/New_York` + 7 — UTC+2 in US winter, UTC+3 in summer — so its times are converted
per tick by that rule, never by one fixed offset. Not the *canonical clock* and not a collector
machine's own clock. See [Data Import Pipeline](data_pipeline/data_import_pipeline.md).

**session** — Never used for a backtest. An *AutoTrader session* is one start of a profile; a
*market session* is Sydney, Tokyo, London or New York; a *console session* (`console_session` on the
activity list) is the terminal session an activity was started from, where an installation names an
environment variable that carries one.

**session-end order outcome** (`on_session_end_order_outcome`, `SessionEndOrderOutcomeEvent`) — How
an order a strategy sent from `on_session_end` ended: `executed`, `rejected`, `undelivered`,
`unaccounted`, `cancelled` (withdrawn) or `expired`, told once after the session-end event, in a
backtest as in a session (#642). Not the *run outcome*, which grades how the whole run ended.

**shared fill** (`shared_by`) — An execution that several trade rows of one unit carry: a partial
close copies the position's entry fills onto every record it produces. `shared_by` counts them per
unit, because two scenarios on one symbol mint the same synthetic ids.

**short** — A direction (a short position), or a data gap under half an hour (a *short gap*).

**signal** — A worker output that feeds a decision. The *SIGNAL worker* is the type that reads
external, pre-collected data such as sentiment. See
[Signal Data Source](data_pipeline/signal_data_source.md). In a decision logic's statistics the word
means something else: `buy_signals`, `sell_signals` and `flat_signals` count what its decisions
asked for, and a *non-flat signal* (`non_flat_signals`, `total_non_flat_signals`) is a decision that
asked to buy or sell. One word for two things; the decision's meaning keeps its served names until
one name per quantity is settled (#657).

**signal basis** — A signal row's quality grade from the producer (`llm`, `no_data`, `degraded`).

**slippage** (`slippage`, `slippage_pct`) — How far a fill landed from the price it is measured
against, signed so that a positive figure is a cost. What it is measured against is named beside it
(`slippage_measured_against` on an order-history row, `measured_against` in the execution
statistics' `fill_slippage`): `submission_mid`, the mid when a market order was sent; `limit_price`,
the limit in force at the fill; `trigger_price`, the trigger in force for a stop or a stop-limit;
`protective_level`, the stop-loss or take-profit level that closed the position. A trade's
`entry_slippage` and `exit_slippage` (and their `_pct`) measure its entry and exit price against the
submission mid, except a protective exit, which is measured against its level — where a backtest's
take-profit reads 0, because it fills there, and its stop-loss the gap it fell through. See
[Order history](consumer/order-history.md).

**snapshot** — Several meanings, each qualified. A *snapshot member* is an *entry member*'s shape: a
file that says what is true now and is replaced whole, never appended to — a run's header, a
session's warmup history. A *signal snapshot* is one archived line of a signal source: the
producer's envelope with the stamp of its receipt. A *broker-truth snapshot* is what one read of the
venue returned: its open orders and positions. The *config snapshot* names the configuration file a
run started from.

**stale · blind** (a run's market data or signal) — An input that was too old when a decision used
it is stale; one that held no value at all yet is blind. Too old means past the run's staleness
threshold. Counted beside `fresh` over the ticks a unit processed, these are its *decision basis*.
Only a signal can be blind; market data is stale or not (`market_stale` on a state frame). Not the
`stale_orders` and `stale_positions` of a *reconciliation*, which the session and the venue both
hold and describe differently.

**state frame** (`frame` on the state-frame route, `state_frames` in a unit's recorded streams) —
What a run held and decided at one moment: its account, its open positions and resting orders, every
worker output and its decision. Kept in `io/state_frames.jsonl`; a session's profile sets it up
under `state_frames`, and a backtest that switches it on writes one file per scenario. Written on a
cadence of the canonical clock, when a bar closes, when the decision sends an order, and once at the
end (#579). A session's are the live side of a comparison with a backtest, which unlike the backtest
cannot be run again; its latest frame is served with its age while it runs (#611, see *recording*).
Not the dashboard's *frame*, which is built only while a display runs and keeps only the latest. See
[Live Telemetry](architecture/live_telemetry_architecture.md#the-recorded-state-frame--not-this-stream).

**stop** — Never used alone where its meanings could meet. A *stop order* rests until the price
crosses its *stop trigger*. A *session's stop* is how an AutoTrader session ends on a signal or on
its strategy's request; its settings are a profile's `shutdown` block, and the findings about them
carry that word (`shutdown_…`) so that they cannot be read as a stop order's. A *hard stop* is the
circuit breaker ending a session at EMERGENCY severity, which does not wait for the orders *on their
way*.

**stop budget** (`supervisor_kill_after_s`, `reserve_for_records_s` in a profile's `shutdown`) — The
time a *session's stop* has before its supervisor kills the process. No supervisor tells a process
that time, so the operator declares it; the wait for the orders on their way, the cancels and the
venue's last read then take what is left after a reserve for the records, which is time and not
funds. Undeclared, no budget applies. See
[Unattended operation](autotrader/unattended_operation.md#a-stop--what-it-waits-for-and-the-kill-it-has-to-fit-under).

**stop trigger** (`trigger_price` on an order event, `stop_price` on a venue order) — The price at
which a stop order activates. A triggered stop fills at the market, not at its trigger — the
distance the price moved through it is real cost; a stop-limit becomes a limit at its limit price.
The `triggered` order event records the moment, in a backtest only: a live venue does not report it.

**stop trigger basis** (`stop_trigger_basis` on a broker row) — Which price a venue watches to fire
a stop: `last`, its last traded price, or `bid_ask`, the quote. The adapter declares it on its
`OrderCapabilities`. A venue's declaration, which the backtest and a dry run fire by; a tick with no
traded price is judged on the quote. Not the *stop trigger*, the price itself. See
[Market model](architecture/market_model.md).

**store** — One registered place where persistent bytes live, of exactly one kind: *record*,
*carry-over*, *archive*, *derived* or *special*. Where one entry is a directory of files — a run, a
sweep — the store also declares each file it may hold (*entry member*). `store_cli.py catalog` lists
them. See [Data Storage Layout](architecture/data_storage_layout.md).

**strategy** — A decision logic with its workers and all their parameters: exactly what
`strategy_config` holds. A *bot* is a strategy bound to one AutoTrader profile.

**strategy files** (`strategy_files/` in a run directory) — The files a strategy keeps with its run
through `self.strategy_file(name)`: written at once, replaced whole, never read or served by the
framework, one folder per scenario in a backtest. Not the *strategy* configuration a run records,
and not its diagnostics tables. See
[Store Entry Members](architecture/store_entry_members.md#strategy-files).

**strategy lifecycle** — The way every change to a strategy goes: backtest, sweep, a confirmation
over a window the sweep did not see, a stress test, a rehearsal, a dry run, real money, and
afterwards the divergence of real money from its backtest — each change again from the step it
touches. Every AutoTrader profile names the backtest that tested it (*twin pairing*). Not the
*lifecycle* of an order, which its order events record. See
[Introduction](introduction_to_the_ide.md#the-strategy-lifecycle).

**stream files** (`stream_files` on the run list) — The files a run keeps beside its report
artifacts and that the API serves while it runs — such as the order-event stream, which a live
session writes as it runs and a backtest with its report, or a session's state frames. A backtest's
state frames and indicator series are not among them: the list names one file per run, and those are
one per scenario, found on the scenario's *recorded streams*. Kept apart from `artifacts`, whose
emptiness marks a run that never reached its report. A session's other records — its warmup history,
its tick stream record — are neither: listed nowhere on the run list. The run store declares which
of its *entry members* are stream files. Not the producer's stream (see *stream state*).

**stream state** — The producer's stream: `replay` while missed envelopes catch up, `live` once they
arrive as they happen.

**sweep** — A parameter search that runs one backtest per combination, each naming the sweep as its
parent. Not itself a run. See
[Parameter Optimization](architecture/parameter_optimization_system.md).

**tick package** — One weekly delivery of the data collector's finished tick files: a zip per
collector with a manifest naming every file and its SHA-256, sealed at a UTC cutoff (#120). The
import fetches it, imports it like any zip and acknowledges it with the zip's hash. Not a Python
package, and not the *data package* a user downloads to run the IDE out of the box (#564). The RAG
engine's signal packages follow the same contract; both come from a *package service*. See
[Data Import Pipeline](data_pipeline/data_import_pipeline.md#fetching-from-the-package-services).

**tick source** — The AutoTrader component that feeds ticks into the loop, chosen by
`tick_source.type`: the replaying `mock` source or a venue feed.

**tick timespan** — The market time a unit actually processed, from its first to its last processed
tick (`tick_timespan_seconds`). MEASURED, where the *data window* is DECLARED: a tick-limited
scenario or a quiet market ends earlier than its window. On a run it is the units' spans COVERED
together — a stretch two scenarios share counts once — and `tick_timespan_total_seconds` is their
sum, the work.

**ticks from** (`ticks_from`) — Where the run's ticks came from. Either `archive` or `venue`,
recorded on every run header. See [Introduction](introduction_to_the_ide.md#the-kinds-of-run).

**time basis** — What a bar's time stamp marks: the open of its period.

**total final equity** (`total_final_equity`) — What all accounts were worth at the end, added up.
Beside it stands `total_initial_balance`. No single *account* held the sum. On a run with one
account it equals that account's `final_equity`. The results ledger carries it per run and currency,
so a sweep can rank by its combinations' end equity.

**trade** — One close of a position, as the trade history records it: a full close books one, each
partial close one more, so a trade is not its position. Its key is the unit, the position and the
tick it closed on (`scenario_name`, `position_id`, `exit_tick_index`). The order history's `close`
row and the trade are made in the same step; the row does not carry the trade's tick yet.

**trade window basis** — Whether a trade is placed in a window by its entry or its exit.

**ts_event** (on a loop event) — The source stamp of an event, in UTC epoch milliseconds: a tick's
venue stamp, a timer's due instant. No pipeline orders the loop's timeline by it since #460 and
#461; a backtest falls back to it only for a tick whose file recorded no arrival it can trust. Not
the order history's *event time*, which is a row's instant on the *canonical clock*. See *ts_init*.

**ts_event** (on an order event) — When the venue says a step happened, on the venue's own clock, as
ISO-8601. The loop event's field of the same name is in epoch milliseconds. Live only, and only
where the venue's answer gives a time: today a fill in full, at the time the venue closed the order
(#461). Null in a backtest, a mock session and a dry run. Kept beside the step's time on the
*canonical clock* and our receipt (`ts_init`), never in place of either. See
[Order events](consumer/order-events.md).

**ts_init** (on a loop event) — The receipt stamp of an event, in UTC epoch milliseconds: when this
process received or made it — live, the wall clock as a tick's message was parsed or an answer
landed; a tick's collection stamp in a backtest and a replay, or its *ts_event* where none was
recorded or data preparation cleared one it cannot trust. Set in a backtest too, from the recorded
data, unlike the order event's, and an archived tick's is the recording collector's. Both pipelines
order the loop's timeline by it — a backtest by the receipt it recorded (#460), a session by its own
receipt (#461). See *ts_event*.

**ts_init** (on an order event) — When this process saw the step, on the machine's clock. That is
the *wall clock*. Live only; empty in a backtest, which has to come out the same every time it runs.
Kept beside the step's own time on the *canonical clock*, never in its place.

**twin pairing** (`deployment.tested_by` in an AutoTrader profile) — A deployment naming the
backtest that tested its strategy, and the check at every start whether that backtest runs the
strategy the session runs. The named scenario set is loaded and rendered, and its strategy part of
the *composite key* held against the session's — *same*, *different*, *not checked* or *not
declared*. The value is a scenario set's path, the recipe, not a run; after a sweep it names the
confirmation backtest of the chosen combination, never the sweep. `_by` here names a means, as in
`detected_by`, not an actor as in `attested_by`. It informs and never refuses a start. The run
header records the result as `twin_pairing`, written once at the start. See
[AutoTrader Configuration](autotrader/autotrader_configuration.md).

**unaccounted** (an order status and an order event) — We stopped asking about an order and do not
know how it ended: its answer was lost and the venue was asked until the resolution ran out, or the
session ended with it unconfirmed. The venue may still hold it, filled or not. Never a refusal.

**undefined · unmeasured** (an empty figure) — The two things a null figure can mean, declared per
ledger column. *Undefined*: no value exists for the row — a profit factor without a losing trade, a
mean over no trades, a reading of one account over several. *Unmeasured*: a value existed and was
not recorded — a row written before its column, a day sealed before the account's first valuation. A
sweep's ranking refuses an undefined figure as its objective and ranks an unmeasured one over the
combinations that carry it, counting the rest in `unranked`. Not JavaScript's `undefined`.

**undelivered** (an order status and an order event) — The venue confirms it never received the
order: its answer was lost, and asking by our own key after the venue's records had settled found
nothing. Never a refusal — the venue refused nothing.

**unseen** (a behaviour comparison's verdict) — What a behaviour comparison cannot say: a kind of
record empty in both runs — no trade, no signal. It never decides the comparison's result. See
[Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md).

**unstable** (a behaviour comparison's verdict) — The new stand's two runs of one backtest disagree
on a value: the new code does not reproduce itself there, so one run of it says nothing about what
it would do after the deploy. Ends the comparison with exit 3, as a difference does. See
[Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md).

**variant** (`base_scenario_set`, `variant_kind`) — A configuration file that names a scenario set
as its base and changes only the sections its kind allows; everything else is read from the base. A
*sweep* spec is one kind and changes `strategy_config`; a **stress variant** lays a
`stress_test_config` over every scenario of its base and runs as one backtest named by the variant
file. Its run's source is the variant and the base together — the base embedded under
`base_scenario_set_content` — so its `config_id` names the pair. A variant's base is always a
scenario set, never another variant. The configuration directory lists a stress variant as a row of
its own, with its base's scenarios, and no sweep. Not a *combination*, which is one of a sweep's
runs. See
[Configuration Cascade](config_cascade_guide.md#-variants--a-file-derived-from-a-scenario-set).

**venue** — The real marketplace behind a broker entry: Kraken, an MT5 broker.

**venue account** — The account as its venue reported it to a live session: what it held at the
session's start and at its end — open orders and positions counted, its balances as they came — and
the reconciliation lines between, derived from the *broker truth* and served as the `venue-account`
section. Not the session's own books, which are its *account*. See
[Venue account](consumer/venue-account.md).

**venue API performance** (the `venue-api-performance` section) — How the venue's API answered one
live session, endpoint by endpoint: the calls, how long they took, how many were slower than the
session's threshold, and how many failed. *Venue*, because the IDE serves an API of its own, which
this says nothing about. Only a session that watched its venue's API has it. See
[Venue API performance](consumer/venue-api-performance.md).

**venue ledger** — The account's ledger as its venue keeps it: every movement of a balance the venue
booked — each leg of a trade, a deposit, a withdrawal, a conversion, a reward — with the order
behind each trade. The divergence report reads it to find what moved the account that is no order of
the bot. Not the results ledger our runs write, and not the session's own books.

**venue trade** — One trade a venue published for a symbol on its public trade list: two parties met
at a price, numbered by the venue. Not a *trade* of ours, which is one close of a position. Read to
tell a trade our collector missed from a number the venue allocated and never published.

**wall clock** — The machine's clock. It stamps when WE did or saw something (`ts_init`, a run's
`start_time`) and measures durations — on its monotonic form, because the wall clock itself can step
backwards. Never the time a decision reads — that is the *canonical clock*. Where the one enters the
other is in
[Live Execution](architecture/live_execution_architecture.md#canonical-clock--the-sessions-timeline-360-461).

**warmup history** — The bars of each timeframe a run hands its workers before their first tick: the
last N bars *complete at* that tick, N being what the most demanding worker reading the timeframe
requires. A backtest and a mock session select it from the archive, a live-adapter session reads it
from the venue. Not the *warmup requirement* a worker declares (that N), and not the history a
recursive average needs before it forgets its seed. See
[Warmup History](architecture/warmup_history.md).

**warning count** (`warning_count`) — How many warnings the validators raised about the run. These
are the Tier-1 findings: advisories a validator decided. Not the log's warnings, which are its *log
warning count*. See [Warnings & Errors](architecture/warnings_errors_tiers.md).

**winning trade · losing trade** — A trade whose realised net P&L is above zero, or below it. A
trade that realised exactly nothing is neither, so it counts toward `total_trades` and toward no
side: `win_rate` is winners over all trades, and `avg_loss` divides by the losers alone.

**worker** — The part of a strategy that computes named values as ticks arrive: an indicator from
bars and ticks, or a signal from pre-collected external data. A class, one per file; its two types
are INDICATOR and SIGNAL. See [Worker Naming](user_guides/worker_naming_doc.md).

**worker instance** — One named use of a worker in a strategy, with parameters of its own.
`worker_instances` maps the instance name (`rsi_fast`) to its type string (`CORE/rsi`), and the
instance's parameters sit under `workers.<instance name>`. One strategy may use the same worker type
twice under two names. See [Worker Naming](user_guides/worker_naming_doc.md).

**worker/decision tracking** (`worker_decision_tracked`; the switch is
`performance_tracking.worker_decision_tracking`) — Whether a run unit timed its workers and counted
its decisions. Off by default in a backtest, because the tracker sits on the hot path. Untracked,
those counters are null in every report — the logic still decided on every tick, nobody counted it —
while the logic's name and the processed ticks are known either way.

**zone** (of a per-order measure in a divergence report) — Where measures 2b, 2c and 2d end:
*green*, every compared order within its bound; *yellow*, one or two outside it, each named with its
delays and passing once traced to its cause; *red*, more than two, failing. Measure 1 and 2a have no
zone.
