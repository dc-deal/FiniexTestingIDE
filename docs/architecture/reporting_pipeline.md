# Reporting Pipeline — One Result Model for Console / File / API (#391)

## Why

Run statistics used to be derived **and** formatted inside the console print step, so the API
would have to re-derive them and the two pipelines (simulation, AutoTrader) drifted apart. The
reporting pipeline separates the three concerns so every consumer renders **identical** data
from one model, with the derivation off the hot loop.

```
CAPTURE  (source-specific, raw)    DERIVE  (shared, pure)                    PRESENT  (thin renderers)
  sim:        List[TradeRecord] ─┐                                             ┌─► console (text)
              per scenario       ├─► postprocessor → per-unit rows ─┐          ├─► CSV (table)
  AutoTrader: List[TradeRecord] ─┘   (off the hot loop)             │          └─► API → frontend (JSON)
              the session              fold, through the fold table ▼
                                       of those rows ──────────► ReportModel ─┘
```

The per-unit rows and the aggregates over them land on the same model: a builder maps the records
of each unit into rows, and every figure that combines rows — a total, a mean, the deepest
drawdown — comes from the fold, which applies the fold table declared for that kind of row. The
read-time views (the run list, the deployments, the sweeps) take the same fold over the ledger's
rows when they are asked for.

The migrated slices are **trade-history**, **order-history**, **portfolio**, **execution-stats**,
**pending-orders**, **scenario-details**, and the cross-section **run-summary**. The `RunUnit`
abstraction (#391 Phase 2, done) lets sim + AutoTrader share the *same* extraction for every section —
see *Pipeline in detail* below.

> **Report pipeline ≠ live streaming export.** This pipeline is about the *report* — the
> derived artifact written at run end (and later snapshotted, #392). It is **not** the live
> telemetry stream ([live_telemetry_architecture.md](live_telemetry_architecture.md)), which
> pushes per-tick data into a queue for the live console view. The two never share code:
> one is a coherent, post-derived report; the other is a fast, lossy live feed.

## The pieces

| Layer | Module | Role |
|---|---|---|
| Model | `framework/types/api/report_types.py` | the canonical, Pydantic, serializable models (the same models the API serves and the console/CSV render). **Every artifact model inherits `RunScopedReport`, whose one required field is `run_id`** (#475): a body that does not name its run cannot be checked against the run that was asked for — measured, two sweep combinations produce byte-identical portfolio bodies, so a consumer receiving the wrong one has nothing to notice it by. The route is not proof; the payload is. Inheriting also puts `run_id` FIRST in every serialized artifact, and the three CSVs carry it as their first COLUMN, on every row, because a CSV is the format that gets exported and merged. Models: `TradeHistoryReport`, `OrderHistoryReport`, `PortfolioReport` (full per-unit projection), `ExecutionStatsReport`, `PendingOrdersReport`, `ScenarioDetailsReport`, `RunSummary` (cross-section KPIs), `WorkerDecisionReport` (per-unit worker + decision performance — incl. the #420 cadence telemetry: per-worker `compute_basis`, compute/tick ratio, last-compute idle), `ProfilingReport` (per-unit operation timing + inter-tick + clipping + run-level aggregate + warmup, sim-only) |
| Run units | `framework/reporting/builders/run_unit.py` — `RunUnit` (+ `run_units_from_batch` / `run_units_from_session`) | the **unified per-unit source** (#391 Phase 2): the run extracted once into units (sim: N scenarios; AutoTrader: 1 session), each carrying `name` · `symbol` · the raw trade / order / portfolio / execution sources. Every builder maps from these — no per-section extraction, no flat variants |
| Postprocessor | `framework/reporting/builders/{trade_history,order_history,portfolio,execution_stats,pending_orders,worker_decision,scenario_details,profiling,broker,warnings_errors,aggregated_portfolio}_report_builder.py` | **pure** derivation: `RunUnit`s → report. One `build_*_report(run_id, units, …)` per section — `run_id` leads, because the model requires it. The shared filter (trade / order) lives here. `scenario_details` / `profiling` / `broker` / `warnings_errors` are the exceptions — not via `RunUnit`: they read the batch directly (failed scenarios carry no `RunUnit`; `warnings_errors` reads the validation channels + log pots — the verdicts are decided by validators upstream, never here). `aggregated_portfolio` rolls up the per-unit portfolio / execution / pending **rows** |
| Aggregators | `framework/reporting/builders/report_aggregators.py` | the **measures** over the report rows — one pure `aggregate_*(rows)` per section (trade analytics per currency incl. P&L totals, execution totals, the lean portfolio per-currency roll-up + the rich `aggregate_full_portfolio` for #397). Each is a thin caller of the fold through its section's fold table; ratios are recomputed from summed components |
| Fold tables | `framework/reporting/aggregation/tables/` — one `*_figure_table.py` per family, listed in `figure_tables.py`; the ledger's figures in `figure_catalog.py` | the **declarations** of how rows combine (#557) — data, not code. One table per kind of row (a trade, a portfolio unit, a ledger row, a fill): per figure its reduction, where it is read on a row, what it answers when no row carries a value, how its values are added, which figure a companion follows, which count weights a mean; beside them the derivations of its rates, its grain — what one served entry is grouped by — the model it serves and the fields it leaves to the family. A test holds every table to the model it serves, both ways, and every source to a field of its row. The catalog #657 serves to readers, through #582 |
| Fold | `framework/reporting/aggregation/aggregation_fold.py` — `fold_rows`, `fold_keyed`, `fold_group`, `aggregate_ledger_rows` | the **one engine** that applies a fold table — the same way for every table, a function per reduction. Resolves each table once and refuses a declaration it cannot apply. The aggregates of the run's report sections and of the read-time views all go through it |
| Run summary | `framework/reporting/builders/run_summary_builder.py` — `build_run_summary()` | the **cross-section KPI** composer (#390 prework): joins the per-section aggregates (portfolio roll-up + trade analytics + execution totals) into one run-wide `RunSummary` (per-currency KPIs + global counts) — composes, never re-derives. The single object the sweep / API / console headline reads |
| Shared core | `framework/reporting/shared_report_coordinator.py` — `SharedReportCoordinator.derive_and_persist(run_id, units, writer, signal_scenario_map)` — `writer` is the run's `RunEntryWriter`, which places each section where the run store declares it (+ `builders/unified_reports.py` — `UnifiedReports`) | the **units-derived DERIVE+PERSIST core both pipelines delegate to** (#403): builds + writes the sections identical across sim + AutoTrader (trade / order / portfolio / pending / execution-stats / run-summary / worker-decision / signal / feed-stability) and returns them as `UnifiedReports`, which each coordinator reuses for its own console + ledger. Its `record_run_artifacts(run_dir)` is called LAST by each pipeline — deliberately not inside `derive_and_persist`, because both pipelines write further artifacts of their own after it returns, so a list taken there would be short by exactly those |
| IO | `framework/reporting/io/` — `artifact_specs.py` (one spec per artifact: file name + model; which files a run lists as artifacts or streams is the run store's declaration, [Store Entry Members](store_entry_members.md)) · `report_artifact_io.py` (`write_artifact` / `read_artifact`, generic and typed) · `report_csv_io.py` (the CSV surfaces) · `report_filters.py` (the API row filters) · `order_event_stream_io.py` + `order_event_stream_writer.py` + `jsonl_stream_writer.py` (the order-event stream — written as it happens in a live session, with the report in a backtest — [Order-Event Stream](order_event_stream.md)) | write the artifact(s); read back + filter (the API path). One writer and one reader for every artifact since #486 — it used to be one module per artifact, eighteen of them differing in a file name and a model class |
| Store | `framework/reporting/store/report_store.py` — `ReportStore` | resolves a run's artifacts through the **run index** (`run_index.py`), never by walking the tree: a run is looked up by id, and its directory is a column. The lookup is an EXACT match against the index, and that is the guard: the id arrives from a URL and was previously interpolated into a glob (`'*'` matched the first run). Membership in a table of known ids is strictly stronger than a shape check, which accepts anything well-formed. The depth-dependent search this used to need is gone with it. **One typed getter serves every artifact** (#486): `get(run_id, BROKER_ARTIFACT)` is statically `Optional[BrokerReport]`. The two artifacts the API filters server-side keep their own methods — `get_trade_history` / `get_order_history` — because filtering is a store concern, so console, file and API cannot disagree. The order-event stream is not an artifact and has its own reader, `get_order_events`, which also serves a run that is still going |
| Ledger | `framework/reporting/store/run_results_ledger.py` — `RunResultsLedger` | the **cross-run** PERSIST sink (#390): appends one flat row per booking period and currency — its key is `(run_id, unit, period_no, currency)` — the `RunSummary` KPIs + provenance (`param_hash`, `profile_hash`, git, a session's `code_stand`, component versions, the strategy configuration as `strategy_config_json`, sweep tagging) — to `runs/ledger/` as one parquet fragment per run. Separate from the per-run API artifacts above; it is the substrate the Parameter Optimization system ranks over. Since #518 the row also records **which DATA the run was produced over** (`input_plane`, the distinct format versions / origin classes / evidence grades, the input-file counts, and `price_bases` — which price the bars it read were rendered from) — recorded here rather than in the run header, which is written before anything is mounted and cannot know. Provenance via `store/run_provenance_builder.py` — `build_run_provenance` (sim) / `build_run_provenance_from_session` (AutoTrader, #403 · 5.a); **both pipelines append**. See [Parameter Optimization System](parameter_optimization_system.md) |
| Console | `framework/reporting/console/run_console_renderer.py` — `RunConsoleRenderer` (+ the `*_summary` sub-presenters) | the **PRESENT** layer: `RunConsoleRenderer` owns the one canonical end-of-run section order both pipelines render through (#403 Phase 2). A `None` slot is skipped (render-if-present → the AutoTrader omits the sim-only sections); the per-currency AGGREGATE blocks render only for a multi-unit run (`unit_count > 1`); the closing block is pipeline-specific — `sim_executive_summary` (sim) / `autotrader_session_summary` (AutoTrader) |
| Persist (sim) | `framework/batch/batch_report_coordinator.py` — `BatchReportCoordinator.generate_and_log()` | consumes the finished `BatchExecutionSummary`; delegates the shared sections to `SharedReportCoordinator`, derives + writes its sim-only sections, writes the order-event stream the scenarios carried back, renders the console via `RunConsoleRenderer` (Executive Summary closing), and appends to the ledger |
| Persist (AutoTrader) | `framework/autotrader/run_record/autotrader_report_coordinator.py` — `AutotraderReportCoordinator.generate_and_log()` | the AutoTrader mirror: consumes the finished `AutoTraderResult`; same shared core, writes its AutoTrader-specific sections, renders the **same** `RunConsoleRenderer` (the shared sections in sim order + the AutoTrader Session Summary closing, #403 Phase 2), and appends to the ledger (5.a) |
| API | `python/api/endpoints/reports_router.py` | `GET /api/v1/reports/runs/{run_id}/<section>` — one route per persisted section, some with section-specific filters, and `…/order-events` for the stream. Not listed here: each route declares the document that describes it, and the documents served at `/api/v1/docs` are the route reference ([API Server Architecture](api_server_architecture.md), *Endpoints*) |

The reporting home is organized by pipeline stage: `builders/` (DERIVE — the `build_*_report`
modules + `report_aggregators` + `run_unit` + `run_summary_builder` + `unified_reports`),
`aggregation/` (the fold, its tables under `tables/` with their index `figure_tables.py`, and
the ledger's figure catalog), `io/`
(PERSIST — the per-section `*_report_io` writers), `store/` (the read-master `report_store` + the
cross-run `run_results_ledger` + `run_provenance_builder`), and `console/` (PRESENT); the
`shared_report_coordinator.py` at the top owns the shared DERIVE+PERSIST core (#403). The other
`framework/reporting/*` files are unrelated reporting utilities (diagnostics CSV, event-stream
CSV, field-study, …).

### Where a value is produced — source fields at the source, calculations in the builder

A field the process already owns — a broker-config fact, an event stamp, an authoritative
lookup — is stamped onto the record where it is known, resolved once from its owner. Everything
DERIVED from those fields is computed in the section's builder, off the run. The reason is cost,
not tidiness: work the run does not need must not run inside the run. The exception is a value
the process itself consumes (a decision or an execution path reads it) — that one is computed
where it is used, and the report treats it as a source field like any other. When in doubt, put
it in the builder: moving a calculation out of the run is always safe, moving one in is not.

Worked example (#265 + #391): a spot unit's estimated portfolio value needs the instrument's
base / quote split. The split is a broker-config FACT, so `PortfolioManager`'s stats carry
`base_currency` / `quote_currency`, stamped once per unit after the event loop. The ESTIMATE over
those balances is a calculation, so it lives in `portfolio_report_builder`. The renderer prints
both and computes neither — and, critically, never splits the symbol string itself.

### Aggregates are their own stage, and they serve both outputs

A per-currency / per-worker roll-up is computed once — by the fold, through the fold table of the
rows it combines — lands on the model, and is then available to the aggregated block AND to every
single-unit render — a per-scenario view may show the run's aggregate beside its own figures
without recomputing it. A renderer that builds its own aggregate is the defect this rule prevents.

How a report's aggregates come about, and how the read-time views fold the ledger:

```
BUILD — at the end of a run
  run's records (trades, orders, positions, counters)                    CAPTURE
     │
     ▼
  build_*_report             → one row per unit (TradeHistoryRow, PortfolioUnitRow, …)   DERIVE
     │
     ▼
  the family (aggregate_*)   → fold_rows(rows, TABLE)  ◄── the fold table: figures, derivations, grain
     │                         the one engine, aggregation_fold.py
     ▼
  the model (TradeAnalytics, PortfolioAggregateRow, …) on the report section
     │                         + its computed fields: shares, differences, counts of its own lists
     ├─► io/        the section's JSON in the run directory                          PERSIST
     ├─► console/   formats, computes nothing — not a count, not a share, not a sum  PRESENT
     └─► API        GET /api/v1/reports/runs/{run_id}/<section> serves that JSON

READ — when a list is asked for
  ledger rows (one per booking period)
     │  aggregate_ledger_rows (the ledger's table)  → one row per run and currency
     ▼
  fold_rows(…, the deployment, sweep or run-list table)
     ▼
  the route reads the stores, composes (compose_*), serves the JSON
```

What the API serves today is the fold's RESULT — the same fields as before the tables existed. The
tables themselves are what #657 serves next (through #582): per figure its reduction, its unit,
what its empty value means and what one row is, so a reader that combines figures itself — a total
over a selection, the sessions of a deployment — follows the declaration instead of a formula of
its own.

### What a console may do — and what it may not (#557)

The console is one surface among the file, the CSV and the API, so it gets no number the others do
not. Every figure it prints is a field of the model — a COUNT included: the number of positions
still open, of resting orders, of periods, of workers is a field beside its list
(`open_position_count`, `active_order_count`, `period_count`, `worker_count`), served to every
surface, never a `len()` a renderer takes while it prints.

What a renderer may still do — and nothing more:

- **format one value:** a unit (ms → s, s → h → d, bytes → GB), a ratio as a percent, a sign, a
  rounding, a width, a bar's length;
- **loop over a served list:** sort or group it for display, find a row by its key;
- **choose whether a line prints** from whether something is empty;
- **choose a colour or an order** by a threshold — presentation, as long as the threshold never
  decides whether a warning fires.

Where a figure lives, by what it is read from:

| The figure reads | It is | Example |
|---|---|---|
| fields of ONE model — a share, a difference, the count or the sum of its own list | a computed field on that model (`@computed_field`): derived where the model is, served with it, unable to drift from what it reads; a stored artifact written before the field existed answers it rightly when it is read | `ScenarioDetailsRow.non_flat_signal_pct`, `AggregatedPortfolioRow.total_costs`, `WorkerDecisionUnitRow.worker_time_ms`, `ProfilingReport.warmup_total_s` |
| ROWS — a total, a mean, the slowest of them | a figure of the rows' fold table, stored; a field added later is OPTIONAL and null on an artifact written before it, never a zero that claims a measurement | `TradeAnalytics.winning_trades`, `DecisionTotals`, `WorkerDecisionBottlenecks` |
| SEVERAL sections | derived once in the coordinator, when every section it reads exists | the run's throughput on the run meta (`derive_run_throughput`), the worker/decision breakdown on the profiling report |
| something outside the run — configuration, the machine | read once at DERIVE and carried on the model | the batch's parallelism and the machine reading on the run meta |

A verdict — does this warrant a warning? — is a validator's, never a renderer's. Where the console
and a validator both need the same classification, it is declared once, beside its members, and
both read it: `BatchStatus.of_counts`, `WalkForwardClass.of`.

**The lock is a test.** `tests/framework/reporting/test_consoles_compute_nothing.py` walks every
console module the two report coordinators reach, through their imports, and refuses an aggregate
call in one — a `sum`, a `max` over values, a mean; a `max` over string lengths, which sizes a
column, passes. A console added to the end-of-run report is covered the moment a coordinator
imports it.

**A new aggregate is a fold table, not a loop.** Its figures are declared under
`aggregation/tables/`, the table is listed in `figure_tables.py`, and its family calls the fold.
A test then holds the table to the model it serves, both ways — a served field nobody folds or
names, and a figure nobody serves or names, both fail — and holds a figure the fold can answer
empty to an optional field. Where a figure today folds differently from the same quantity
elsewhere — a sum beside a latest value, a zero beside a None, a loop beside the compensated sum —
its declaration says so, so each difference is one line to change rather than a search.

**An aggregate over several units is an aggregate over several ACCOUNTS.** A backtest's scenarios
each trade their own balance; an AutoTrader session is one account. So a figure keeps its name only
while it describes one account — `final_equity`, `max_equity`, the drawdown — and names that
account where several were folded (`account_max_drawdown_unit`). A figure over several accounts is
a TOTAL and says so (`total_final_equity` beside `total_initial_balance`); a flow adds up either
way. Where a one-account figure would have to speak for several, it is `None`: measured before
contract 17, one run served three different "final equities" — a sum nobody held, the last row's
account, and whichever account closed last.

### Undefined KPIs — `None`, never a sentinel

A KPI that has no value carries `None`, and the field comment says what `None` means. It is
never a stand-in number and never `float('inf')`: **infinity has no JSON representation**, and
Pydantic serializes it to `null` on write while the reader declares a plain `float` — so the
artifact cannot be read back. Measured 2026-08-29 on `profit_factor` (gross profit / gross loss,
undefined when a run has no losing trade): 5 of 1083 persisted runs were unreadable, and three
API routes answered 500 for them.

The rule applies to the whole chain, not just the model — the value is minted as `None` at the
producing site (`portfolio_manager`, `report_aggregators`), stays `None` through DERIVE, and the
PRESENT layer renders it as `n/a` / `∞ (no losses)`. One spelling end to end; a translation at a
boundary is how the two drift apart again. Same convention as `signal_fresh_ratio`, where `None`
means no SIGNAL worker was involved and deliberately not `1.0`.

### An ambiguous field ships with its discriminator

If a reader cannot tell two different states apart from a field's value, the field that
separates them belongs on the model beside it. The console may know the difference from an
object the API never sees — that is exactly how a surface ends up displaying a state nobody
is in. Measured 2026-08-29: `shutdown_mode` is `'emergency'` after an operator Ctrl+C *and*
after a crash, so a run graded `SUCCESS` shipped `'emergency'` with nothing to explain it;
`AutoTraderResult.operator_interrupted` had existed all along and simply never reached
`WarningsErrorsOutcome`. See [Warnings & Errors — Tier Taxonomy](warnings_errors_tiers.md).

An AutoTrader-only field on a sim run is `''` / `False` and means **not applicable**, not *unknown* —
the same distinction the `None` rule above makes, one level down.

### Artifact encoding — UTF-8 always, the process locale never

Report artifacts are JSON, and JSON is UTF-8 by RFC 8259. Every `*_report_io` writer names
`encoding='utf-8'` explicitly, and every reader hands **bytes** to Pydantic
(`model_validate_json(path.read_bytes())`) so the decode follows the spec rather than the
platform. The CSV surfaces name their encoding for the same reason.

This is not theoretical tidiness: a run is written by one process and read back by another,
and the API server is the one component an operator may start outside the container. With a
locale-dependent read, an artifact written as UTF-8 and read on a Windows host decodes as
cp1252 — `—` becomes `â€"`, and `⚠️` **raises**, because UTF-8's `0x8F` has no cp1252 mapping
at all. One artifact class corrupts quietly, the other 500s. Guarded by
`tests/framework/reporting/test_report_io_encoding.py`, including a drift check that no IO
module reintroduces the platform default.

## Section map — shared vs pipeline-specific (#403)

What each coordinator owns vs delegates. The DERIVE+PERSIST of the eight units-derived sections is
shared (`SharedReportCoordinator`); the end-of-run **console order** is shared too
(`RunConsoleRenderer`), with sim-only slots simply absent on the AutoTrader side (render-if-present).

| Report section | Built from | Sim | AutoTrader | Outcome |
|---|---|:--:|:--:|---|
| Trade / order / portfolio / pending / execution-stats / run-summary / worker-decision / signal / feed-stability | `units` (+ the prepared signal map) | ✓ | ✓ | **SharedReportCoordinator** (9 sections → `UnifiedReports`) |
| Warnings/errors · Broker | batch / session (differs) | from_batch | from_session | build pipeline-side · **shared writer** |
| Run meta · scenario details · profiling · aggregated portfolio · block-splitting | batch | ✓ | — | **sim-only** |
| Run-results ledger append (#390) | run_summary + provenance | ✓ | ✓ | **both** (AutoTrader via `build_run_provenance_from_session`, 5.a) |
| events.csv | trade/order history | per-scenario `events/` | single `events.csv` | pipeline-side (different shape) |
| Diagnostics CSV (#376) | decision sinks | during run | flush at end | pipeline-side |
| End-of-run console order | report models | rich | enriched (sim order) | **RunConsoleRenderer** (shared order; per-currency aggregates **+ the cross-scenario bottleneck analysis** gated on `unit_count > 1`; the **Warnings & Errors** section is the shared `WarningsSummary` in both, always rendered — clean zero-state when none) |
| Closing block | run-level | Executive Summary | AutoTrader Session Summary | pipeline-specific slot (last) |

## Pipeline in detail (with RunUnit)

The flow has four stages. **CAPTURE** is the only source-specific part; from the `RunUnit`
list onward everything is shared, so sim and AutoTrader produce identical reports by construction.

```
CAPTURE  (source-specific, raw)
   sim:  BatchExecutionSummary           AutoTrader:  AutoTraderResult
         (N scenario results)                         (1 session)
              │                                            │
              │  run_units_from_batch                      │  run_units_from_session
              │  (symbol ← index-synced scenario)          │  (name/symbol ← profile)
              ▼                                            ▼
   ┌─────────────────────────────────────────────────────────────────┐
   │  List[RunUnit]   — the unified per-unit source (#391 Phase 2)      │
   │     each unit:  name · symbol                                      │
   │                 trade_history · order_history                      │
   │                 portfolio_stats · execution_stats                 │
   └─────────────────────────────────────────────────────────────────┘
        │                 │                  │                  │
DERIVE  │  pure, off the hot loop — one builder per section, maps ONE unit
        ▼                 ▼                  ▼                  ▼
  build_trade_      build_order_       build_portfolio_   build_execution_
  history_report    history_report     report_from_*      stats_report
  (units, filters)  (units, filters)   (units, aggs)      (units)
        │                 │                  │                  │
        ▼                 ▼                  ▼                  ▼
  TradeHistory      OrderHistory       PortfolioReport    ExecutionStats
  Report            Report             (units + per-      Report
  (+ analytics)                         currency aggs)    (units + totals)
        └─────────────────┴─────────┬────────┴──────────────────┘
                                     │  the canonical models
PRESENT  (thin renderers — the SAME models on every surface)
                                     ├─► console      (BatchSummary / post-session)
                                     ├─► file log     (captured stdout, ANSI-stripped)
                                     ├─► CSV          (flat per-unit tables)
                                     └─► JSON artifact ─► ReportStore ─► API (reports_router)
```

- **CAPTURE → RunUnit:** the two `run_units_from_*` extractors are the *only* place that knows
  `BatchExecutionSummary` from `AutoTraderResult`. They resolve the per-unit identity once — the
  sim symbol comes from the index-synced `SingleScenario` (`ProcessResult` carries none); a
  scenario without an event-loop result is skipped.
- **DERIVE:** each builder maps a single unit's source to rows; the **array model** keeps the
  units (sim: N, AutoTrader: 1). Trade / order rows are tagged with their unit name (grouping);
  portfolio + execution carry the unit explicitly. The aggregates (portfolio per-currency
  roll-up, execution totals, trade analytics) are the shared **`report_aggregators`** — one pure
  `aggregate_*(rows)` per section (facts → measures), recomputing ratios from summed components,
  never re-deriving per surface. The cross-section run-wide KPI roll-up (`RunSummary`, #390
  prework) composes these once and is the seam every consumer reads (sweep objective, dashboard
  headline, in-run snapshot).
- **PRESENT:** every surface renders the *same* model — the file log is the captured console
  stdout (ANSI-stripped), CSV is the flat per-unit table, the API serves the persisted JSON via
  `ReportStore`. Adding a surface = adding a renderer over the model, never a re-derivation.

### Where the aggregates + run summary are wired in (one place)

Both coordinators' `generate_and_log()` is the **single composition point** (the DERIVE stage):
it builds the `RunUnit`s once, calls each section builder (whose `aggregate_*` produces that
section's per-currency / total **measures**, e.g. `TradeAnalytics`, the portfolio roll-up,
`ExecutionStatsTotals`), and finally `build_run_summary(...)` composes those aggregates into the
run-wide `RunSummary`. The **same model objects** are then both (a) **injected into the console
renderers** (`BatchSummary` → the per-section presenters) and (b) **persisted as JSON** for the
API/`ReportStore`. So a console renderer **never re-computes a total it can read off the model** —
e.g. the per-currency trade P&L totals come straight from `TradeAnalytics`, not a row re-sum.

- **sim:** `framework/batch/batch_report_coordinator.py` — `BatchReportCoordinator.generate_and_log()`
- **AutoTrader:** `framework/autotrader/run_record/autotrader_report_coordinator.py` — `AutotraderReportCoordinator.generate_and_log()`

Both granularities are model-served, by their own aggregate: the **per-currency** trade totals
live on `TradeAnalytics`, the **per-scenario** table footer on `TradeScenarioTotals` — so neither
the console nor a frontend re-sums. **Ordering** (sorting the rows) is the one thing that stays a
*presentation* concern in each renderer: the model carries the rows, not a fixed sort (the console
sorts chronologically; a frontend may sort differently).

## Realised vs valued — the accounting rule (#492)

A run may end while it still HOLDS something. Since #492 neither pipeline force-closes at the
end (the AutoTrader never reached the venue when it tried; simulation invented an exit the
strategy never chose), so the model has to answer two different questions without mixing them:

```
trade statistics (count, win rate, profit factor)  →  COMPLETED trades only
account view      net_profit                       →  realised
wealth view       final_equity                     →  realised + what is still held, valued
```

**Realised and valued are never summed into one number without the number saying so.** This is
the mark-to-market norm every professional system follows: a position open at the period end is
valued and never recorded as a completed trade.

Three consequences worth knowing before touching a figure here:

- **Valuation needs a price, and the price is the last tick.** `OpenPositionRow.valued` is False
  where no tick ever arrived (a boot that aborted before the first one) — the row then carries
  the entry price and no mark, never an invented one.
- **The equity sample at run end is SPOT-AWARE, and this is a trap.** `_max_equity` /
  `_max_drawdown` were only ever written when a position CLOSED, so the force-close used to
  contribute the last point. `PortfolioManager.sample_equity()` replaces it — and it must use
  the spot portfolio value, not the margin-style `balance + unrealized_pnl`: in spot mode
  `balance` is the QUOTE balance alone, so a held coin contributes only its unrealised gain and
  never its value. Measured on a 1000 USD account buying 0.01 BTC: **1.57 USD** the right way
  (fee plus spread, real) against **603 USD** the wrong way — 384×, and the wrong one looks
  like a 60 % drawdown caused by a purchase.
- **The drawdown, defined.** The reported figure is the largest peak-to-trough decline of the
  ACCOUNT's equity curve — what the word means outside this repository. Three properties are
  load-bearing and none of them is obvious from the number:
  - It is sampled on **every tick in both pipelines**, before the clipping gate. A drawdown
    measures what the market did, not whether the algo was looking.
  - Its **percentage is carried per sample**, measured against the peak standing at that
    moment — never `max_drawdown / max_equity` at the end. Those two floats belong to
    different instants, and dividing them understates every run that recovered, which is
    every profitable one.
  - **An AutoTrader figure may span several sessions.** A restart used to open a new curve at
    whatever the account was worth on boot, so a resumed session reported no loss at all.
    The peak, the deepest decline and its percentage now travel through the cold-start
    carry-over, governed by `safety.persist_baseline`. `drawdown_carried_from` and
    `drawdown_restarts` on the unit say which period the number covers — without them a
    month and an afternoon render identically. Both are always empty in the simulation: a
    backtest starts at its own start, and a peak read from outside its inputs would make two
    runs over identical data disagree. Crash-safety between the store's write points is
    #476's subject, not this one.
  - **The five deepest drawdown periods travel with it** (#529). One figure cannot tell an account
    that fell 12 % once from one that fell 11 % five times, so the same sample also keeps the
    curve's drawdown periods: a period opens with the first sample below the running peak and
    closes with the first sample back at or above it, and the five deepest by share of the peak
    are kept, the open one among them — `account_drawdown_periods` on the unit. The per-sample
    cost is two comparisons; the clock is read only when a period opens, deepens or closes. The
    kept periods and the open one ride the same carry-over as the peak. Each period says how long
    it took to its trough and, once recovered, to its recovery. Every
    booking period's seal records the five and the curve's start in the ledger, so a deployment's
    newest session holds its five; a state frame records how far its equity lies below the same
    peak (`account_drawdown_pct`), which is not the circuit breaker's `safety_drawdown_pct`.
  - **An AutoTrader ledger row is therefore CUMULATIVE over its deployment, not session-local**, and
    that decides how to read several of them. Each session writes its own fragment under its
    own run id; the rows are grouped by the deployment identity the run header carries as its
    `parent_id` — the same field, and the same kind of parent, a sweep's combinations use.
    Because every row holds the RUNNING figure against the inherited peak, **`max()` is the
    right reduction over a deployment's rows and `sum()` or `mean()` would count one decline
    several times.** The identity `max(rows) == the carried figure` holds only while the peak
    stays inherited; a per-session peak would read more naturally and break it silently, which
    is why a test asserts it rather than a comment.
    The row carries `max_equity` and `account_max_drawdown_pct` beside the amount, because the
    percentage cannot be re-derived from the other two — it was measured against the peak
    standing at the time.
  Two other readings exist and are deliberately NOT this one: a TRADE's own excursion
  (`TradeRecord.mae_pnl`, #389, measured against that one position's entry) and the AutoTrader
  SAFETY reading (measured against a configured baseline, `fixed` or `high_water_mark`).
  Each renders under its own label; merging them is the defect #497 removed.
- **The ledger carries both.** `unrealized_pnl`, `final_equity` and `open_position_count` are
  ledger columns, because a sweep ranking on `net_pnl` alone rates a combination still HOLDING a
  winner below one that closed it — the same distortion the force-close caused in the other
  direction. Which KPI a sweep ranks on by default is #32's decision.

---

## The booking period — a derivation that deliberately runs INSIDE the loop (#537)

One rule of this pipeline is bent here, on purpose, and the exception is narrow enough to state
in three lines.

The rule is that calculations belong in DERIVE, off the run. A booking period's figures are
derived at the **seal**, inside the event loop. What still moves out is the **write**: the
coordinator writes every period at once at the end, so no parquet write lands in what the
throughput benchmark measures, and the simulation's subprocess can carry its periods back over
the process bridge exactly like every other result.

Why the arithmetic stays: `trade_history_max` bounds the record deque. A thirty-day session
derived after the fact would be one whose first days' records are already gone — so the figures
are captured while their records still exist, and the deque cap stops being a limit on what can
be booked at all.

The seal also writes **one INFO line per period into the session log**, carrying every figure
the row will carry. That line is the safety net the deferred write leaves open: a process that
dies before the report phase still leaves its periods recoverable.

```
Event loop, at the seal      derive (memory) · collect BookingPeriod · log the line
        ↓ process bridge (sim) / directly (AutoTrader)
Coordinator, at the end     ONE write over all periods · one line about the write itself
```

### The table is PERSISTED, and the reconciliation is why (#539)

The section was the one that was derived and then thrown away: rendered to the console and the
summary log, written to no artifact, so nothing but a person reading that log could see it. It
now writes `io/booking_periods.json` like every other section, and `/reports/runs/{run_id}/
booking-periods` serves that file.

Rebuilding it later from the ledger rows would look equivalent and is not. The check compares
the periods against a figure the run keeps beside them, and that figure exists only while the
run does. Rebuilt from the ledger the same line would be `sum(rows) − sum(rows)`, a control
total that holds by construction and can never fail. A check that cannot fail is worse
than no check, because it is read as a passed one.

**What that check proves is COMPLETENESS, not arithmetic — corrected 2026-09-22.** The two
figures are not two derivations of the money. `realized_pnl = position.unrealized_pnl` is
computed once at the close and handed to BOTH the trade record and the statistics counter three
lines apart, so they carry one value along two routes. What the left route has been through and
the right has not is retention (the trade deque is capped), windowing (`exit_time` in
`[opened, closed)`) and transport (the sim's process bridge) — and that is exactly the class of
fault a disagreement names. An injected 30 % arithmetic defect moves both figures together and
the check stays green. The genuinely independent second derivation exists one method away and
nothing compares it yet: at SPOT the balance moves by `lots × price ± fee` while the P&L comes
from mark-to-market.

## The summary FILE gets everything; only the CONSOLE is trimmed

A section renders INSIDE `RunConsoleRenderer.render_all`, never after a coordinator's stdout
capture. Both coordinators capture that one call and write the ANSI-stripped result to the run's
summary log — so a section printed outside the capture reaches the terminal and nothing else, and
the file silently omits it. Nothing in the artifact says a section is missing, which is the worst
shape a record can have: it looks complete.

The simulation coordinator renders TWICE for exactly this reason:

```
render_all(summary_detail=True)   →  captured  →  scenario_summary.log      ALWAYS full
render_all(summary_detail=cfg)    →  captured  →  the terminal              trimmed by config
```

`console_logging.summary.detail` therefore governs the CONSOLE alone. It exists because a
terminal has a height and a file does not — never to decide what is recorded. The AutoTrader
coordinator renders once with detail ON, so its terminal and its file agree.

What a section drops when it is trimmed is its own decision, and the rule is the same one
everywhere: drop the DETAIL, keep the CHECK. The booking periods drop their rows and keep the
reconciliation; the portfolio drops its per-scenario blocks and keeps the aggregate.

## Report sections — domain & migration status

Every section eventually flows through the pipeline so a frontend can render it — including
the per-pipeline ones. **Domain** says whether a section's data is shared (both pipelines) or
specific to one. **Status** tracks what is already on the model.

**Model** = a section has a derived model + JSON/CSV/API (#391/#389). **Console (#393)** = the
console + file-log render *from* that model (vs. their own inline derivation). **Remaining** = the
open work to finish migrating the section (issue ref where one exists; ✅ = done).

| Section | Domain | Model | Console | Remaining work |
|---|---|---|---|---|
| Trade History (#389 analytics) | unified | ✅ | ✅ — the slippage block sits in the aggregated statistics of a multi-unit run and follows the trade table of a single unit, so an AutoTrader session prints it too; it renders the execution statistics' `fill_slippage_totals`, one line per reference kind, and computes nothing (#631). The trade breakdown — direction, outcome and close counts, the per-trade averages, the holding time in ticks — is on `TradeAnalytics`, and the failed orders by unit and by reason are on the order history (#557) | — |
| Order History | unified | ✅ | ✅ | — a row names the order event it was booked with (`order_event_seq`, stamped where the row is booked), so a fill's row carries that fill's slippage against the reference its order names (#631): derived in `fill_slippage` from the unit's order events and the level each stop-loss or take-profit close fired at, which the executor keeps per fill as it books it — uncapped, unlike the trade history — in both pipelines; served and in the CSV, not printed |
| Portfolio — per-unit | unified | ✅ | ✅ (linear, boxes removed) | — `max_dd_pct`, the spot dual-balance estimate and `final_equity` are derived in the builder; the renderer's `symbol[-3:]` currency split was replaced by the broker-config split stamped at capture (#265). Carries `open_positions` / `unrealized_pnl` / `session_end_policy` (#492) |
| Portfolio — aggregated (by currency) | sim | ✅ (`AggregatedPortfolioReport`) | ✅ from the model (byte-identical; `PortfolioAggregator` retired) | — |
| Pending Orders / Active | unified — both pipelines since the counters are derived from the order-event stream (#362) | ✅ | ✅ | — |
| Execution Stats — per-unit | unified | ✅ | ✅ | — `fill_slippage` per unit and reference kind, and `fill_slippage_totals` per kind re-derived over every unit's fills, never a mean of the units' means (#631) — a hand-written reduction, because fills are not ledger rows; served, not printed |
| Execution — aggregated ORDER EXECUTION | sim | ✅ (in `AggregatedPortfolioReport`) | ✅ from the model | — (folded into the portfolio aggregate, #397) |
| Scenario Details | **sim-only** | ✅ | ✅ (linear, incl. failed + `account_currency` hint) | — |
| Run Summary (#390) | unified | ✅ | ✅ executive headline | — |
| Worker / Decision (#398/#399) | unified | ✅ (`WorkerDecisionReport`) | ✅ — `performance_summary` (worker details / aggregated / bottleneck) + the breakdown read the model (overhead Total from the profiling model, #399); the duplicate per-scenario worker list was removed. Per-worker cadence (`compute_ratio_pct`, `ticks_idle`) and `parallel_avg_saved_per_tick_ms` are derived in the builder. The AGGREGATED STATS block reads `decision_totals` and `worker_totals`, the bottleneck scan `bottlenecks` (#557) | — |
| Profiling — operations + inter-tick + clipping (#399) | **sim-only** | ✅ (`ProfilingReport`) | ✅ from the model | — |
| Warmup phases (#399) | **sim-only** | ✅ (in `ProfilingReport`) | ✅ from the model (`ProfilingSummary.render_warmup`; `warmup_phase_summary` retired) | — |
| Block-Splitting Disposition | **sim-only** (Profile Run) | ⏳ | ✅ inline | **separate follow-up** — generation-quality metric (`generator_profiles` + the event loop's open positions / trade history), not runtime profiling |
| Robustness Validation (#367) | **sim-only** (robustness mode) | ✅ (`RobustnessReport`) | ✅ from the model (`RobustnessSummary`; ROBUST/⚠/OVERFIT display class only) | — verdict is a decision in `PostRunValidator` (`_check_robustness`, gated on the block-splitting disposition); reuses `build_run_summary` per window |
| Broker Configuration | unified | ✅ (`BrokerReport`) | ✅ from the model (sim full table · AutoTrader compact line) | — the row carries the venue's `fee_report` declaration and `venue_fee_expected`: the executor's answer in a session, false in a backtest (#631) |
| Signal Configuration (#433) | unified | ✅ (`SignalReport`) | ✅ from the model (`SignalSummary`) | — Part C (fresh/stale/blind per tick) + Part A (the section) done; Part D moved to its own section below (#451) |
| Feed Stability (#451) | unified | ✅ (`FeedStabilityReport`) | ✅ from the model (`FeedStabilitySummary`) | — the disturbance episodes of **both** staleness domains (tick stream #436 + every SIGNAL source #434) in one per-source table, plus the tick-domain fresh/stale counters and the `RunSummary` totals behind the executive line. Rendered only when the run saw an episode |
| Warnings & Errors | unified | ✅ (`WarningsErrorsReport`) | ✅ from the model — tiered (errors / Tier-1 major / Tier-2 minor); executive failed-scenario headline reads the model outcome; warnings lifted into validators (`PostRunValidator`), the orchestrator keeps only a thin global-log line (#395). Each Tier-1 row carries its ORIGIN (`check` / `domain`) from the `ValidationFinding` that produced it. The ERROR pot reaches the model as `LogEntryRow`s (level / both times / scope / message), mapped by one shared helper for both pipelines — a reduction to the message here would put those fields out of reach of every surface behind DERIVE | **both pipelines render the shared `WarningsSummary`** (always shown — clean zero-state when none, #403 Phase 2); AutoTrader messages get the logger prefix stripped in the builder |
| Executive — detailed portfolio-performance block | **sim-only** | ✅ (`AggregatedPortfolioReport`) | ✅ from the model (margin / spot / mixed preserved, byte-identical) | — (#397); the profit factor is read from the model instead of recomputed with a divergent formula, and the order execution rate is carried as `execution_rate_pct` |
| Cold start (inherited at boot) | **autotrader-only** | ✅ `ColdStartReport` | ✅ inside `AutotraderSessionSummary` | complete (#355 / #493): what was adopted, what was left alone with its reason, what the position book restored, the book shortfall, and the decision logic's verdict with its note. Filed whether the algo accounted for the situation or not — a yes must not make the case invisible — and it carries `applied`, so a boot that REFUSED is not read as one that inherited a book. Absent for sim, dry run and Field Study |
| Safety (risk baseline + limits) | **autotrader-only** | ✅ `SafetyReport` | ✅ inside `AutotraderSessionSummary` | complete (#356 / #314): the baseline RECORD the session measured against — kind, stamp, origin, and on spot the price and holdings its value can be re-derived from — beside the extremes the account actually reached. The extremes are RUNNING MAXIMA captured by the event loop, not the value at the end: a session that touched 18 % at hour three and recovered would otherwise be indistinguishable from one that never moved. The absolute and the percentage low are two separate instants, because a high-water mark moves. One row per trading day, each naming its own day-start baseline — a maximum across thirty days would be a maximum across thirty denominators. Written whenever a baseline was taken, including for a session whose limits were OFF, because that record is what says what would have fired. No HTTP endpoint yet, same as cold start |
| Venue account (broker truth) | **autotrader-only** | ✅ `VenueAccountReport` | ✅ inside `AutotraderSessionSummary` | complete (#362): what the venue held at the session's start and at its end — open orders and positions counted, the balances as the venue reported them, a part the read gave up on named as unread rather than shown as empty — and the reconcile lines between: how many, how many divergent, where the last one left the books, and the latest divergence by identity. Derived in `venue_account_report_builder` from the broker-truth lines of the order-event stream, which the session reads back once the stream is closed; served by `/reports/runs/{run_id}/venue-account`. Absent for sim, whose venue is its own book, and for a dry run against a real venue, whose adapter answers its account reads itself. Since #631 the row also carries the reconciliation's totals over the session (`reconciliation`: switched on or off, cycles compared and skipped, divergences seen), stamped on the session's result by `_collect_results` from `Reconciler.get_totals()` — None in a dry run, whose cycles asked no venue — and the console's venue block prints them |
| Venue API performance | **autotrader-only** | ✅ `VenueApiPerformanceReport` | — | complete (#631): how the venue's REST API answered the session, per endpoint — calls, latency, slow calls, failed calls — and the threshold a call was judged slow against, from the snapshot the session's API monitor holds at its end, stamped on the result by `_collect_results`. Built in `venue_api_performance_report_builder`, served by `/reports/runs/{run_id}/venue-api-performance`. Written whenever the session watched its venue API; a mock profile switches the monitor off unless it sets it |
| Booking periods | **unified** | ✅ `BookingPeriodsReport` | ✅ `BookingPeriodsSummary` | the run's ledger: one line per closed booking period, and a total line that RECONCILES against the run's own figure derived by the independent path. Silent when the run booked none. Derived in `booking_periods_report_builder`; the periods themselves come from the event loop's seals (#537). PERSISTED since #539 — `io/booking_periods.json`, served by `/reports/runs/{run_id}/booking-periods`; the stored artifact carries the reconciliation, which a rebuild from the ledger could not (see the section above) |
| Shutdown / Emergency / Session | **autotrader-only** | ✅ | ✅ `AutotraderSessionSummary` | the AutoTrader closing block of the unified `RunConsoleRenderer` (#403 Phase 2): session stats + warnings/errors (the session buffers — the error pot) + output locations; #389 analytics line model-sourced |
| **Final:** directory consolidation | — | — | — | ✅ **#396 DONE** — `batch_reporting/` folded into `framework/reporting/` by stage: `run_reports/` (DERIVE) · `io/` (PERSIST) · `console/` (PRESENT) |
| Shared coordinator + folder split | — | — | — | ✅ **#403 DONE** — the units-derived DERIVE+PERSIST core extracted into `SharedReportCoordinator` (both pipelines delegate, returning `UnifiedReports`); the home re-split into `builders/` (DERIVE) · `io/` (PERSIST writers) · `store/` (read-master + cross-run ledger + provenance). AutoTrader ledger append wired (5.a) |
| IO collapse onto the store model | — | — | — | ✅ **#486 DONE** — the eighteen `*_report_io.py` modules became four: `artifact_specs.py` (name + model per artifact), `report_artifact_io.py` (one generic typed `write_artifact` / `read_artifact`), `report_csv_io.py` (the 3 CSV surfaces), `report_filters.py` (the 2 API filters). `ReportStore`'s fifteen getters became one `get(run_id, spec)` plus the two filtered ones; every response model and endpoint is unchanged. The "artifact present but undecodable is NAMED" guard existed for one getter and is now the rule for all |

The **array model** is the unifier: a run is a list of units (sim: N scenarios; AutoTrader: 1
session). Where a section carries per-unit meaning (portfolio breakdown) the model keeps the
units; for flat record lists (trades, orders) every row carries its `symbol` and the list is
filtered, not grouped. The generic `RunUnit` abstraction that deduplicates the per-source
extraction is **implemented** (`builders/run_unit.py`); every builder maps from it.

## Reporting is OPTIONAL in simulation and MANDATORY in the AutoTrader — on purpose

The two pipelines differ in **who decides that a report is written**, and the difference is a
decision, not an oversight:

```
SIM          orchestrator.run()                    → the CALLER then chooses to build
                                                     BatchReportCoordinator, or not
AUTOTRADER   autotrader_main.run() calls           → no way past it
             self._generate_reports(result) internally
```

**A backtest can be run again; its report may be optional.** The simulation test path relies on
exactly this — it stops after `orchestrator.run()` and writes no artifacts, which is how ~35 of
the tree's runs legitimately carry none. Run again, a backtest gives the same result only while
nothing it read has changed since — the code, the configuration and the defaults beneath it, the
broker configuration, the archive — and a run without a report records the least of that: its
header names the configuration it was given and its log the broker configuration it froze, but it
carries no code identity and writes no ledger row
([A run is a record, and an old one stays true](../introduction_to_the_ide.md#a-run-is-a-record-and-an-old-one-stays-true)).

**A real-money session cannot be repeated. Its report is the only record that real money
moved.** If the call sat with the caller, "forgotten" would be a reachable state, and the price of
reaching it is a real-money session with no record. So the AutoTrader pipeline does not offer the
choice.

Making the two symmetric would mean either lifting the AutoTrader call out — which introduces exactly
that footgun — or making the sim call mandatory, which the test path cannot afford. The
asymmetry is the correct shape, and it is recorded here so it reads as a decision.

**What the two DO share** is that the decision is now *declared*: `RunHeader.reporting` is
`expected` or `none`, written at run start by whoever knows. Read it together with the index's
`artifacts` list:

```
reporting=none      + artifacts=[]   →  as commissioned          (a consumer greys it out)
reporting=expected  + artifacts=[]   →  still running, or DIED before reporting
reporting=expected  + artifacts=18   →  complete
```

Without the pair, an empty artifact list means all three at once — and a crashed run is then
indistinguishable from an intentionally silent one.

**Retention is deliberately opposite between the two stores (#390, #482).** The run TREE is
finite and prunable — `run_index_cli.py prune` removes runs and rebuilds the index afterwards,
because the index is derived and follows the tree rather than being edited beside it. The
cross-run LEDGER (`runs/ledger/`) keeps its row for every run that ever finished, including
runs whose directory is long gone: 430 fragments against 94 runs in the tree, measured. That gap
is the design, not a leak — nobody should later "fix" it.

The `reporting` field is what makes pruning safe, but it is the **guard** rather than the
selector: `reporting=expected` with no artifacts is a run that crashed before reporting, and no
flag may reach it. What the operator actually selects by is redundancy (`--keep-last`) and
directories that are not runs at all (`--orphans`).

## Both pipelines write the same artifacts

The shared inputs are the executor's `get_trade_history()` / `get_order_history()` and the
portfolio stats — the same objects both pipelines already produce. Each pipeline builds the
reports and persists them into its run directory:

- **Simulation** — `BatchReportCoordinator.generate_and_log()` aggregates records across scenarios
  and writes `trade_history.{json,csv}`, `order_history.{json,csv}`, `portfolio.json`, and
  `execution_stats.{json,csv}` at the run dir root (next to `events/`). The aggregated per-currency
  portfolio (`aggregated_portfolio.json`, #397) is rolled up from the per-unit rows — `PortfolioAggregator` retired.
- **AutoTrader** — `autotrader_main._collect_results()` builds the `AutoTraderResult`, then
  `AutotraderReportCoordinator.generate_and_log()` writes the same artifacts at session end (the
  single session = one portfolio unit, which is its own currency aggregate). The two coordinators
  are the symmetric per-pipeline persist modules — same model, same artifacts, one per pipeline.

The `ReportStore` resolves runs at `runs/{simulation,autotrader}/<owner>/<run_id>/`, so
the API serves either pipeline's run by `run_id`.

**Cross-run ledger (#390).** Beyond the per-run artifacts, both coordinators append the run to the
**Run Results Ledger** (`runs/ledger/`) via `RunResultsLedger.append()` — the same `RunSummary`
model plus provenance. This is a separate, accumulating store (one parquet fragment per run), the
substrate the Parameter Optimization system ranks over. Both pipelines append (#403 · 5.a): the
`AutotraderReportCoordinator` writes its session row through the same sink via
`build_run_provenance_from_session`, whose `param_hash` is comparable to the backtest. See
[Parameter Optimization System](parameter_optimization_system.md).

## Consumers — same data everywhere

- **API** — serves the Pydantic models (→ JSON), filters applied server-side so the frontend
  renders rather than derives.
- **CSV** — the flat tables (`trade_history.csv`, `order_history.csv`) have the exact columns of
  their models. Portfolio is JSON-only — units + per-currency aggregates are two sections, not one
  flat table.
- **Console** — the API/CSV trade table is the lean *trade list*. The console's existing
  `trade_history_summary` per-scenario table is a richer **P&L-verification** view (more columns).
  With the trade-analytics column set now settled (#389 done), migrating it onto the model is
  **#393**'s job. The richer per-pipeline console boxes stay console-specific until their sections
  migrate (see the taxonomy table).

## Tests

- `tests/framework/reporting/` — the postprocessors + IO + store, with hand-built fixtures (no run
  required): mapping (incl. None-safe / rejected orders), the filter paths, CSV mirror, the
  portfolio array model (units + per-currency aggregates), the run-summary composition, the
  scenario-details rows, the broker configuration rows, artifact resolution, and the signal
  section (`test_signal_report.py`: archive plane + decision-basis counters + the weakest-channel
  aggregate, over a REAL analyzed `SignalCoverageReport`).
- `tests/framework/api/test_reports_endpoint.py` — the endpoints via TestClient against fixture
  artifacts (happy path, filtering, 404, invalid-input) across the migrated sections.

## Phasing (#391)

1. **Trade / order / portfolio slices (done)** — models + postprocessors + IO/store + API
   endpoints + persist in both pipelines.
2. **`RunResult` split (done)** — the per-unit extraction is unified in
   `builders/run_unit.py` (`RunUnit` + `run_units_from_batch` / `run_units_from_session`):
   the run is extracted into units once (symbol resolved from the index-synced scenario for
   sim), and every section builder maps from the shared units — no per-source duplication, no
   flat builder variants. The aggregate handling (portfolio per-currency roll-up) is the next
   target (the aggregator layer).
3. **Trade analytics (#389, done)** — MAE/MFE **tracked** on the Position each tick (runtime,
   shared layer) + `initial_risk` stamped at close; R-multiple / expectancy **derived** in the
   postprocessor. Surfaced as per-row columns (`mae_*`/`mfe_*`/`r_multiple`) + a `TradeAnalytics`
   aggregate on `TradeHistoryReport`. Console display follows with #393. The MAE/MFE distance is
   now **exact (#167, done)**: the authoritative per-symbol `pip_size` + report unit label
   (`price_unit`) are stamped on the `TradeRecord` at the source (position open), so the row's
   `mae_distance` / `mfe_distance` render in the correct unit (`pip` on Forex, `tick` on crypto) on
   every surface — the builder no longer approximates with `10^-(digits-1)`.
4. **In-run on-demand snapshot (#392)** — bounded in-memory window + flush, so a months-long session
   can render the report at any time (between-ticks consistent read).
5. The remaining report sections (block-splitting / the executive's detailed portfolio block)
   migrate to the model; the visual channel (#379) consumes the API.
6. **Console / file renderers from the model (#393, in progress)** — **done:** **trade-history**
   (audit table + #330 execution sub-lines + #389 analytics block), **order rejections**,
   **portfolio** per-scenario (linear, boxes removed), **scenario-details** (linear, incl. failed
   scenarios), **pending-orders**, **execution-stats** per-scenario, the **AutoTrader**
   post-session #389 line, the **run-summary** headline opening the executive section, the
   **worker/decision** breakdown (fully model-fed — overhead Total from the profiling model, #399),
   **profiling** (operations + inter-tick + clipping, #399), **warmup** (folded into the profiling
   model, `warmup_phase_summary` retired, #399 3c), **performance** (worker/decision detail +
   aggregate + bottleneck now model-fed, the duplicate per-scenario worker list removed, #399 3d),
   and the **broker** configuration section (`BrokerReport`, both pipelines — sim renders the full
   table, the AutoTrader post-session summary a compact broker/symbol line; `broker.json` written
   by both, the AutoTrader `broker_config` threaded in from the executor), and **warnings & errors**
   (`WarningsErrorsReport`, both pipelines — tiered; the inline warning checks were lifted into
   `PostRunValidator`, the executive failed-headline reads the model outcome, the orchestrator keeps
   a thin global-log line, #395). The decision **smells** in the already-migrated profiling /
   worker-breakdown renderers were eliminated too: the `is_high_overhead` (>50%) and the bottleneck
   `critical/optimize/review` **verdicts** moved into `PostRunValidator` advisories — the reports now
   show only the calculation (overhead %, bottleneck frequency) plus a display class (hot-path vs
   infra); `EXPECTED_OPERATIONS` consolidated to one source. **#397 done:** the cross-domain
   **portfolio aggregated** + ORDER EXECUTION block + the executive's **detailed** portfolio block
   render from `AggregatedPortfolioReport` (built from the per-unit rows, byte-identical, margin /
   spot / mixed preserved); `PortfolioAggregator` retired; the multi-currency + time-divergence
   notices moved to `PostRunValidator`. The cost breakdown now splits the **maker / taker** fee
   (spot): `CostBreakdown` / `PortfolioStats` / the portfolio rows carry `maker_fee` + `taker_fee`
   (`PortfolioManager._record_fee_cost` categorizes every fee — maker/taker by `is_maker`), and all
   five categories (spread · commission · swap · maker · taker) render together (zeros where n/a), so
   the spot fee that used to fold invisibly into `total_fees` is now itemized. Since #508 the
   AMOUNT of a live fill's fee is the venue's own wherever its answer reports one, while the
   category still comes from how the order filled — the venue states maker or taker per execution
   only. A backtest's fees are the model's estimate throughout; every order event says which with
   `fee_source`, so a live-versus-backtest comparison of fees can tell the two apart. The portfolio
   row folds those events into `fill_fees_by_source` — fills and their fees per source, through
   the fee-source table — and the
   order-history row carries `fee_source` beside its `commission`.
   Block-splitting disposition is also model-fed now (`BlockSplittingReport`, Profile Runs only).
   File-logs follow automatically (captured stdout).
7. **Directory consolidation (#396, final, structural) — DONE.** `framework/batch_reporting/` was
   folded into one `framework/reporting/` home organized by stage: `run_reports/` (DERIVE — builders
   + `report_aggregators` + `run_unit`) · `io/` (PERSIST — the artifact specs + generic artifact IO + `report_store`) ·
   `console/` (PRESENT — the `*_summary` presenters). The former `BatchSummary` orchestrator was
   dissolved into `BatchReportCoordinator` (sub-presenters stay; render orchestration in
   `generate_and_log`). Pure file-move + import refactor; the models stay in `types/api/report_types.py`.
   **On disk:** the persisted report artifacts (JSON + CSV) now live in the run's **`io/`** subfolder
   (`<run_dir>/io/`, where the run store's declaration places them) — both pipelines write there and
   `ReportStore` reads from there; `events/`, `scenario_logs/` and the run logs stay at the run-dir root.
8. **Shared coordinator + folder split (#403, structural) — DONE.** The units-derived DERIVE+PERSIST
   sequence both coordinators copy-pasted (the 7 sections trade / order / portfolio / pending /
   execution-stats / run-summary / worker-decision) was extracted into one `SharedReportCoordinator.derive_and_persist(units, io_dir)`
   that returns a `UnifiedReports` DTO; each coordinator delegates the shared core and keeps only its
   pipeline-specific sections + console + ledger (composition, not a base class). The `framework/reporting/`
   home was re-split by stage: `run_reports/` → **`builders/`** (DERIVE), `io/` keeps the per-section
   writers, and a new **`store/`** holds the read-master `report_store` + the cross-run `run_results_ledger`
   + `run_provenance_builder`. Pure refactor — every `io/` artifact stays byte-identical (sim + AutoTrader).
   The AutoTrader pipeline now also appends to the run-results ledger (5.a): `build_run_provenance_from_session`
   mirrors the sim provenance, so an AutoTrader session's `param_hash` is directly comparable to the backtest.
